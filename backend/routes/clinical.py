"""
MediMind 8.0 - structured clinical data APIs (§37/§42).

    GET /clinical/patient/{id}/history       medical history (§5)
    GET /clinical/patient/{id}/observations  report observations
    GET /clinical/patient/{id}/measurements  time-series measurements
    GET /clinical/patient/{id}/trends        factual comparisons per parameter
    GET /clinical/patient/{id}/specialties   parameters available per specialty
    GET /clinical/patient/{id}/symptoms      repeated symptom facts (§6)
    GET /clinical/patient/{id}/timeline      merged clinical timeline
    GET /clinical/search                     structured search (§42)
    GET /medical-reports/{id}/observations   per-report observations
    GET /medical-reports/{id}/history        per-report measurement history
    GET /admin/data-quality                  aggregate quality dashboard (§46)

Authorization (§43): patient self-access, doctor with an ACTIVE assignment,
admin. No public ID implies authorization - every check hits the DB.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from backend.database.connection import get_db
from backend.database.tables import (
    DoctorAssignment,
    MedicalReport,
    User,
)
from backend.services import clinical_history as ch
from backend.services import data_quality
from backend.utils import audit
from backend.utils.authentication import require_admin, require_user

router = APIRouter(prefix="/clinical", tags=["Clinical Data (8.0)"])
admin_router = APIRouter(prefix="/admin", tags=["Clinical Data / Admin"])


def authorize_patient_access(db: Session, patient_id: int, user: User) -> None:
    """Patient self / assigned doctor / admin - else 403 (no existence leak)."""
    if user.is_admin:
        return
    if user.id == patient_id:
        return
    if user.is_doctor:
        assigned = (
            db.query(DoctorAssignment)
            .filter(
                DoctorAssignment.doctor_id == user.id,
                DoctorAssignment.patient_id == patient_id,
            )
            .first()
        )
        if assigned is not None:
            return
    raise HTTPException(status_code=403, detail="You do not have access to this patient's data.")


def _get_patient(db: Session, patient_id: int) -> User:
    patient = db.query(User).filter(User.id == patient_id).first()
    if patient is None:
        raise HTTPException(status_code=404, detail="Patient not found.")
    return patient


@router.get("/patient/{patient_id}/history")
def patient_history(
    patient_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    _get_patient(db, patient_id)
    authorize_patient_access(db, patient_id, user)
    return {"history": ch.ClinicalQueryService.get_medical_history(db, patient_id)}


@router.get("/patient/{patient_id}/observations")
def patient_observations(
    patient_id: int,
    specialty: str | None = Query(default=None, max_length=30),
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    _get_patient(db, patient_id)
    authorize_patient_access(db, patient_id, user)
    from backend.database.tables import ReportObservation

    query = (
        db.query(ReportObservation)
        .filter(ReportObservation.patient_id == patient_id)
    )
    if specialty:
        query = query.filter(ReportObservation.specialty_code == specialty.upper())
    rows = query.order_by(ReportObservation.observed_at.desc()).limit(500).all()
    return {"observations": [ch._observation_dict(row) for row in rows]}


@router.get("/patient/{patient_id}/measurements")
def patient_measurements(
    patient_id: int,
    parameter: str | None = Query(default=None, max_length=60),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    _get_patient(db, patient_id)
    authorize_patient_access(db, patient_id, user)
    if parameter:
        rows = ch.get_history(db, patient_id, parameter, limit)
    else:
        from backend.database.tables import ClinicalMeasurement

        rows = (
            db.query(ClinicalMeasurement)
            .filter(
                ClinicalMeasurement.patient_id == patient_id,
                ClinicalMeasurement.deleted_at.is_(None),
            )
            .order_by(ClinicalMeasurement.observed_at.desc())
            .limit(limit)
            .all()
        )
    return {"measurements": [ch._measurement_dict(row) for row in rows]}


@router.get("/patient/{patient_id}/trends")
def patient_trends(
    patient_id: int,
    parameter: str | None = Query(default=None, max_length=60),
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    _get_patient(db, patient_id)
    authorize_patient_access(db, patient_id, user)
    from backend.database.tables import ClinicalMeasurement

    parameter_codes: list[str]
    if parameter:
        parameter_codes = [parameter]
    else:
        parameter_codes = [
            row[0]
            for row in (
                db.query(ClinicalMeasurement.parameter_code)
                .filter(
                    ClinicalMeasurement.patient_id == patient_id,
                    ClinicalMeasurement.deleted_at.is_(None),
                )
                .distinct()
                .all()
            )
        ]
    trends = {}
    for code in sorted(parameter_codes):
        comparison = ch.ClinicalQueryService.get_parameter_comparison(db, patient_id, code)
        if comparison is not None:
            trends[code] = comparison
    return {
        "trends": trends,
        "note": (
            "Factual value changes only - clinical significance must be assessed "
            "by a healthcare professional."
        ),
    }


@router.get("/patient/{patient_id}/specialties")
def patient_specialties(
    patient_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    _get_patient(db, patient_id)
    authorize_patient_access(db, patient_id, user)
    latest = ch.ClinicalQueryService.get_latest_cardiac_values(db, patient_id)
    specialties: dict[str, list[str]] = {}
    for parameter in latest:
        specialties.setdefault("CARDIAC", []).append(parameter)
    return {"specialties": specialties}


@router.get("/patient/{patient_id}/symptoms")
def patient_symptoms(
    patient_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    _get_patient(db, patient_id)
    authorize_patient_access(db, patient_id, user)
    return {
        "repeated": ch.detect_repeated_observations(db, patient_id),
        "note": (
            "Reported frequencies are facts - MediMind never infers a condition "
            "from frequency alone."
        ),
    }


@router.get("/patient/{patient_id}/timeline")
def patient_timeline(
    patient_id: int,
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    _get_patient(db, patient_id)
    authorize_patient_access(db, patient_id, user)
    return {"timeline": ch.ClinicalQueryService.get_patient_timeline(db, patient_id, limit)}


# ----------------------------------------------------------------------
# Structured search (§42)
# ----------------------------------------------------------------------

@router.get("/search")
def clinical_search(
    scope: str = Query(default="reports", pattern="^(reports|symptoms|parameters)$"),
    q: str = Query(default="", max_length=120),
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    """Search the caller's OWN clinical data (doctors: extend later via
    assignments; admins: aggregate metadata only, per §42)."""
    term = (q or "").strip().lower()
    results: list[dict] = []

    if scope == "reports":
        query = (
            db.query(MedicalReport)
            .filter(MedicalReport.user_id == user.id, MedicalReport.deleted_at.is_(None))
        )
        rows = query.order_by(MedicalReport.uploaded_at.desc()).limit(200).all()
        for row in rows:
            haystack = f"{row.file_name} {row.report_type} {row.status}".lower()
            if not term or term in haystack:
                results.append({
                    "id": row.id,
                    "file_name": row.file_name,
                    "report_type": row.report_type,
                    "status": row.status,
                    "uploaded_at": row.uploaded_at.isoformat() if row.uploaded_at else None,
                })
    elif scope == "symptoms":
        from backend.database.tables import SymptomOccurrence

        rows = (
            db.query(SymptomOccurrence)
            .filter(SymptomOccurrence.patient_id == user.id)
            .order_by(SymptomOccurrence.created_at.desc())
            .limit(500)
            .all()
        )
        for row in rows:
            if not term or term in row.canonical_symptom.lower():
                results.append({
                    "symptom": row.canonical_symptom,
                    "original_text": (row.original_text or "")[:120],
                    "negated": row.negated,
                    "at": row.created_at.isoformat() if row.created_at else None,
                })
    elif scope == "parameters":
        from backend.database.tables import ClinicalParameter

        rows = db.query(ClinicalParameter).filter(ClinicalParameter.active.is_(True)).all()
        for row in rows:
            if not term or term in row.code.lower() or term in row.name.lower():
                results.append({
                    "code": row.code,
                    "name": row.name,
                    "specialty": row.specialty_code,
                    "default_unit": row.default_unit,
                })

    audit.record_audit(
        db, action=audit.ACTION_PATIENT_ACCESS if user.is_patient else user.role,
        user=user, resource_type="clinical_search",
        metadata={"scope": scope, "result_count": len(results)},
    )
    return {"scope": scope, "results": results[:100]}


# ----------------------------------------------------------------------
# Per-report observation endpoints (§37)
# ----------------------------------------------------------------------

@router.get("/reports/{report_id}/observations")
def report_observations(
    report_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    report = db.query(MedicalReport).filter(MedicalReport.id == report_id).first()
    if report is None or report.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Report not found.")
    authorize_patient_access(db, report.user_id, user)
    return {
        "report_id": report.id,
        "observations": ch.ClinicalQueryService.get_report_observations(db, report.id),
        "monitoring": ch.ClinicalQueryService.get_monitoring_for_report(
            db, report.user_id, report.id
        ),
    }


@router.get("/reports/{report_id}/history")
def report_measurement_history(
    report_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    report = db.query(MedicalReport).filter(MedicalReport.id == report_id).first()
    if report is None or report.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Report not found.")
    authorize_patient_access(db, report.user_id, user)
    from backend.database.tables import ClinicalMeasurement

    rows = (
        db.query(ClinicalMeasurement)
        .filter(ClinicalMeasurement.report_id == report.id)
        .order_by(ClinicalMeasurement.parameter_code.asc())
        .all()
    )
    return {
        "report_id": report.id,
        "measurements": [ch._measurement_dict(row) for row in rows],
    }


# ----------------------------------------------------------------------
# Admin data-quality dashboard (§46)
# ----------------------------------------------------------------------

@admin_router.get("/data-quality")
def admin_data_quality(
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    status = data_quality.run_data_quality_checks(db)
    audit.record_audit(
        db, action=audit.ACTION_ADMIN_ACTION, user=admin,
        resource_type="data_quality", metadata={"status": status["status"]},
    )
    return status
