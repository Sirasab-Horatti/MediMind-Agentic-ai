"""
MediMind 8.0 - clinical history service (§16) + ClinicalQueryService (§38).

The single place that answers longitudinal questions from STRUCTURED rows:

    get_latest(parameter)        latest measurement for a patient
    get_previous(parameter)      the one before the latest
    get_history(parameter)       full ordered history
    compare_values(a, b)         factual change (no medical significance)
    build_timeline()             patient measurement timeline
    detect_repeated_observations()  frequently reported symptoms

Hard rules:
  * reports FACTUAL changes only - never labels a trend medically
    significant on its own (§16/§48);
  * unit conversions only via the explicit safe table (§10); incompatible
    units are reported as INCOMPATIBLE_UNIT, never silently converted;
  * queries filter soft-deleted rows and enforce caller scope (§34/§43).
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.database.tables import (
    Alert,
    ClinicalMeasurement,
    MedicalHistory,
    MedicalReport,
    MonitoringRecord,
    Prediction,
    ReportObservation,
    SymptomOccurrence,
)

# ----------------------------------------------------------------------
# Unit normalization (§10): explicit, safe conversions ONLY.
# Adding a conversion here is a deliberate, reviewable act.
# ----------------------------------------------------------------------

_UNIT_CONVERSIONS: dict[tuple[str, str], float] = {
    ("g/dl", "g/l"): 10.0,          # hemoglobin-style concentration
    ("mg/dl", "mmol/l"): None,       # analyte-dependent factor - UNSAFE, blocked
}

SAFE_UNIT_CONVERSIONS = {
    key: factor for key, factor in _UNIT_CONVERSIONS.items() if factor is not None
}


def normalize_unit(value: float, original_unit: str | None,
                   target_unit: str | None) -> tuple[float, str] | None:
    """Convert ONLY along an explicitly defined safe path.

    Returns (converted_value, target_unit) or None when no safe conversion
    exists. Never guesses an analyte-dependent factor.
    """
    if value is None or not original_unit or not target_unit:
        return None
    key = (original_unit.strip().lower(), target_unit.strip().lower())
    factor = SAFE_UNIT_CONVERSIONS.get(key)
    if factor is None:
        return None
    return (value * factor, target_unit)


def unit_compatible(unit_a: str | None, unit_b: str | None) -> bool:
    """True when two units may be compared without conversion."""
    if not unit_a or not unit_b:
        return True  # absence of units is not an incompatibility
    return unit_a.strip().lower() == unit_b.strip().lower()


# ----------------------------------------------------------------------
# Longitudinal engine (§15/§16)
# ----------------------------------------------------------------------

def _base_query(db: Session, patient_id: int, parameter_code: str | None = None):
    query = (
        db.query(ClinicalMeasurement)
        .filter(
            ClinicalMeasurement.patient_id == patient_id,
            ClinicalMeasurement.deleted_at.is_(None),
            ClinicalMeasurement.value_numeric.isnot(None),
        )
    )
    if parameter_code:
        query = query.filter(ClinicalMeasurement.parameter_code == parameter_code)
    return query


def get_latest(db: Session, patient_id: int, parameter_code: str) -> ClinicalMeasurement | None:
    return (
        _base_query(db, patient_id, parameter_code)
        .order_by(ClinicalMeasurement.observed_at.desc(), ClinicalMeasurement.id.desc())
        .first()
    )


def get_previous(db: Session, patient_id: int, parameter_code: str) -> ClinicalMeasurement | None:
    rows = (
        _base_query(db, patient_id, parameter_code)
        .order_by(ClinicalMeasurement.observed_at.desc(), ClinicalMeasurement.id.desc())
        .limit(2)
        .all()
    )
    return rows[1] if len(rows) > 1 else None


def get_history(db: Session, patient_id: int, parameter_code: str,
                limit: int = 50) -> list[ClinicalMeasurement]:
    return (
        _base_query(db, patient_id, parameter_code)
        .order_by(ClinicalMeasurement.observed_at.desc(), ClinicalMeasurement.id.desc())
        .limit(limit)
        .all()
    )


def compare_values(previous, current) -> dict | None:
    """FACTUAL comparison of two measurements - no medical judgment.

    Incompatible units are reported, never converted (§10)."""
    if previous is None or current is None:
        return None
    if previous.value_numeric is None or current.value_numeric is None:
        return None
    if not unit_compatible(previous.unit, current.unit):
        return {
            "parameter": current.parameter_code,
            "previous": {"value": previous.value_numeric, "unit": previous.unit,
                         "observed_at": previous.observed_at.isoformat()},
            "current": {"value": current.value_numeric, "unit": current.unit,
                        "observed_at": current.observed_at.isoformat()},
            "comparable": False,
            "reason": "INCOMPATIBLE_UNIT",
        }
    delta = current.value_numeric - previous.value_numeric
    change_percent = (
        (delta / previous.value_numeric * 100.0)
        if previous.value_numeric not in (0, 0.0) else None
    )
    return {
        "parameter": current.parameter_code,
        "previous": {"value": previous.value_numeric, "unit": previous.unit,
                     "observed_at": previous.observed_at.isoformat()},
        "current": {"value": current.value_numeric, "unit": current.unit,
                    "observed_at": current.observed_at.isoformat()},
        "change": round(delta, 4),
        "change_percent": round(change_percent, 2) if change_percent is not None else None,
        "comparable": True,
        "note": (
            "Factual change only - the clinical meaning of any change must be "
            "discussed with a healthcare professional."
        ),
    }


def build_timeline(db: Session, patient_id: int, parameter_codes: list[str] | None = None,
                   limit: int = 200) -> list[dict]:
    """Chronological measurement timeline (factual ordering only)."""
    query = _base_query(db, patient_id)
    if parameter_codes:
        query = query.filter(ClinicalMeasurement.parameter_code.in_(parameter_codes))
    rows = (
        query.order_by(ClinicalMeasurement.observed_at.asc(), ClinicalMeasurement.id.asc())
        .limit(limit)
        .all()
    )
    return [
        {
            "parameter": row.parameter_code,
            "value": row.value_numeric,
            "unit": row.unit,
            "observed_at": row.observed_at.isoformat(),
            "source": row.source,
            "source_id": row.source_id,
            "report_id": row.report_id,
        }
        for row in rows
    ]


def detect_repeated_observations(db: Session, patient_id: int,
                                 limit: int = 10) -> list[dict]:
    """Symptoms reported more than once (§6/§50). Frequency is reported
    factually - never interpreted as a disease pattern."""
    rows = (
        db.query(
            SymptomOccurrence.canonical_symptom,
            func.count(SymptomOccurrence.id).label("times"),
            func.min(SymptomOccurrence.created_at).label("first_reported"),
            func.max(SymptomOccurrence.created_at).label("last_reported"),
        )
        .filter(
            SymptomOccurrence.patient_id == patient_id,
            SymptomOccurrence.deleted_at.is_(None) if hasattr(SymptomOccurrence, "deleted_at") else True,
        )
        .group_by(SymptomOccurrence.canonical_symptom)
        .having(func.count(SymptomOccurrence.id) > 1)
        .order_by(func.count(SymptomOccurrence.id).desc())
        .limit(limit)
        .all()
    )
    return [
        {
            "symptom": row.canonical_symptom,
            "times_reported": int(row.times),
            "first_reported": row.first_reported.isoformat() if row.first_reported else None,
            "last_reported": row.last_reported.isoformat() if row.last_reported else None,
        }
        for row in rows
    ]


# ----------------------------------------------------------------------
# ClinicalQueryService (§38): the facade routes use
# ----------------------------------------------------------------------

class ClinicalQueryService:
    """Structured clinical queries (authorization enforced by routes)."""

    # -- cardiac / parameter queries --------------------------------------

    @staticmethod
    def get_latest_cardiac_values(db: Session, patient_id: int) -> dict:
        """Latest value per cardiac parameter (from measurements)."""
        parameters = [
            row[0]
            for row in db.query(ClinicalMeasurement.parameter_code)
            .filter(
                ClinicalMeasurement.patient_id == patient_id,
                ClinicalMeasurement.deleted_at.is_(None),
                ClinicalMeasurement.parameter_id.isnot(None),
            )
            .distinct()
            .all()
        ]
        latest: dict[str, dict] = {}
        for parameter in parameters:
            row = get_latest(db, patient_id, parameter)
            if row is not None:
                latest[parameter] = _measurement_dict(row)
        return latest

    @staticmethod
    def get_cardiac_history(db: Session, patient_id: int, parameter_code: str,
                            limit: int = 20) -> list[dict]:
        return [
            _measurement_dict(row)
            for row in get_history(db, patient_id, parameter_code, limit)
        ]

    @staticmethod
    def get_parameter_comparison(db: Session, patient_id: int,
                                 parameter_code: str) -> dict | None:
        previous = get_previous(db, patient_id, parameter_code)
        latest = get_latest(db, patient_id, parameter_code)
        return compare_values(previous, latest)

    @staticmethod
    def get_recent_diabetes_values(db: Session, patient_id: int) -> dict:
        """Diabetes-ready parameters (empty until that analyzer exists - no
        fabrication, §14)."""
        diabetes_parameters = ["fasting_glucose", "hba1c", "post_meal_glucose"]
        values: dict[str, dict] = {}
        for parameter in diabetes_parameters:
            row = get_latest(db, patient_id, parameter)
            if row is not None:
                values[parameter] = _measurement_dict(row)
        return values

    # -- report history -----------------------------------------------------

    @staticmethod
    def get_report_history(db: Session, patient_id: int, limit: int = 20) -> list[dict]:
        reports = (
            db.query(MedicalReport)
            .filter(
                MedicalReport.user_id == patient_id,
                MedicalReport.deleted_at.is_(None),
            )
            .order_by(MedicalReport.uploaded_at.desc())
            .limit(limit)
            .all()
        )
        return [
            {
                "id": row.id,
                "report_type": row.report_type,
                "status": row.status,
                "uploaded_at": row.uploaded_at.isoformat() if row.uploaded_at else None,
                "review_status": row.review_status,
                "observation_count": (
                    db.query(ReportObservation)
                    .filter(ReportObservation.report_id == row.id)
                    .count()
                ),
            }
            for row in reports
        ]

    @staticmethod
    def get_report_observations(db: Session, report_id: int) -> list[dict]:
        rows = (
            db.query(ReportObservation)
            .filter(ReportObservation.report_id == report_id)
            .order_by(ReportObservation.parameter_code.asc())
            .all()
        )
        return [_observation_dict(row) for row in rows]

    # -- alerts / timeline / monitoring ---------------------------------------

    @staticmethod
    def get_recent_alerts(db: Session, patient_id: int, limit: int = 10) -> list[dict]:
        rows = (
            db.query(Alert)
            .filter(Alert.patient_id == patient_id)
            .order_by(Alert.created_at.desc())
            .limit(limit)
            .all()
        )
        return [
            {
                "id": row.id,
                "alert_type": row.alert_type,
                "severity": row.severity,
                "title": row.title,
                "status": row.status,
                "source": row.source,
                "source_record_id": row.source_record_id,
                "rule_code": row.rule_code,
                "rule_version": row.rule_version,
                "created_at": row.created_at.isoformat() if row.created_at else None,
            }
            for row in rows
        ]

    @staticmethod
    def get_patient_timeline(db: Session, patient_id: int, limit: int = 100) -> list[dict]:
        """Merged clinical timeline: measurements + reports + assessments."""
        events: list[dict] = []
        for row in (
            db.query(ClinicalMeasurement)
            .filter(
                ClinicalMeasurement.patient_id == patient_id,
                ClinicalMeasurement.deleted_at.is_(None),
            )
            .order_by(ClinicalMeasurement.observed_at.desc())
            .limit(limit)
            .all()
        ):
            events.append({
                "at": row.observed_at.isoformat(),
                "type": "measurement",
                "label": f"{row.parameter_code}: {row.value_numeric} {row.unit or ''}".strip(),
                "source": row.source,
                "source_id": row.source_id,
            })
        for row in (
            db.query(MedicalReport)
            .filter(MedicalReport.user_id == patient_id, MedicalReport.deleted_at.is_(None))
            .order_by(MedicalReport.uploaded_at.desc())
            .limit(30)
            .all()
        ):
            events.append({
                "at": row.uploaded_at.isoformat() if row.uploaded_at else None,
                "type": "report",
                "label": f"{row.report_type} report uploaded",
                "source": "REPORT",
                "source_id": row.id,
            })
        for row in (
            db.query(Prediction)
            .filter(Prediction.user_id == patient_id)
            .order_by(Prediction.created_at.desc())
            .limit(30)
            .all()
        ):
            events.append({
                "at": row.created_at.isoformat() if row.created_at else None,
                "type": "assessment",
                "label": f"Assessment: {row.predicted_condition}",
                "source": "AI_DERIVED",
                "source_id": row.id,
            })
        events.sort(key=lambda e: e.get("at") or "", reverse=True)
        return events[:limit]

    # -- patient history / profile ---------------------------------------------

    @staticmethod
    def get_medical_history(db: Session, patient_id: int) -> list[dict]:
        rows = (
            db.query(MedicalHistory)
            .filter(
                MedicalHistory.patient_id == patient_id,
                MedicalHistory.deleted_at.is_(None),
            )
            .order_by(MedicalHistory.created_at.desc())
            .all()
        )
        return [
            {
                "id": row.id,
                "category": row.category,
                "description": row.description,
                "status": row.status,
                "source": row.source,
                "start_date": row.start_date.isoformat() if row.start_date else None,
                "end_date": row.end_date.isoformat() if row.end_date else None,
                "created_at": row.created_at.isoformat() if row.created_at else None,
            }
            for row in rows
        ]

    @staticmethod
    def get_monitoring_for_report(db: Session, patient_id: int, report_id: int) -> list[dict]:
        rows = (
            db.query(MonitoringRecord)
            .filter(
                MonitoringRecord.user_id == patient_id,
                MonitoringRecord.medical_report_id == report_id,
            )
            .order_by(MonitoringRecord.created_at.desc())
            .all()
        )
        return [
            {
                "id": row.id,
                "agent_status": row.agent_status,
                "created_at": row.created_at.isoformat() if row.created_at else None,
            }
            for row in rows
        ]


def _measurement_dict(row: ClinicalMeasurement) -> dict:
    return {
        "parameter": row.parameter_code,
        "value": row.value_numeric,
        "unit": row.unit,
        "original_value": row.original_value,
        "original_unit": row.original_unit,
        "observed_at": row.observed_at.isoformat() if row.observed_at else None,
        "source": row.source,
        "source_id": row.source_id,
        "report_id": row.report_id,
    }


def _observation_dict(row: ReportObservation) -> dict:
    return {
        "id": row.id,
        "parameter": row.parameter_code,
        "parameter_name": row.parameter_name,
        "value": row.value_numeric,
        "value_text": row.value_text,
        "unit": row.unit,
        "reference_text": row.reference_text,
        "status": row.status,
        "specialty": row.specialty_code,
        "extraction_confidence": row.extraction_confidence,
        "observed_at": row.observed_at.isoformat() if row.observed_at else None,
        "report_id": row.report_id,
    }
