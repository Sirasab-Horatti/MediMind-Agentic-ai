"""
MediMind 9.4 - authorized patient context reuse (Phase 3).

Patients should not have to retype information MediMind already stores. This
module assembles the context an assessment may use, with PER-FIELD
provenance, and reports what is still missing instead of inferring it.

Sources, in order of precedence
-------------------------------
  1. PatientProfile snapshot (explicitly entered by the patient)
  2. MedicalHistory rows (active conditions / allergies / medicines,
     patient-entered or report-extracted - the row's own ``source`` is kept)
  3. The account's age/gender fields

Nothing is estimated. A field with no stored value is reported as
``not_provided`` and appears in ``missing``; it never receives a default.

The caller is responsible for authorization (patient self, assigned doctor
or admin) before calling :func:`collect_patient_context`.
"""

from __future__ import annotations

import json
from datetime import date

from sqlalchemy.orm import Session

from backend.database.tables import (
    MedicalHistory,
    PatientProfile,
    Prediction,
    User,
)

FIELD_ORDER = ("age", "sex", "allergies", "existing_conditions", "current_medications")

FIELD_LABELS = {
    "age": "Age",
    "sex": "Sex",
    "allergies": "Known allergies",
    "existing_conditions": "Existing medical conditions",
    "current_medications": "Current medicines",
}

_HISTORY_CATEGORY = {
    "allergies": "allergy",
    "existing_conditions": "condition",
    "current_medications": "medication",
}

# Public field name -> PatientProfile column
PROFILE_COLUMN = {
    "allergies": "allergies",
    "existing_conditions": "known_conditions",
    "current_medications": "current_medications",
}


def _json_list(value) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item) for item in value]
    try:
        parsed = json.loads(value)
    except (TypeError, ValueError):
        return [str(value)]
    if isinstance(parsed, list):
        return [str(item) for item in parsed]
    return [str(parsed)]


def age_from_dob(date_of_birth) -> int | None:
    if date_of_birth is None:
        return None
    today = date.today()
    return today.year - date_of_birth.year - (
        (today.month, today.day) < (date_of_birth.month, date_of_birth.day)
    )


def _history_values(db: Session, patient_id: int, category: str) -> list[str]:
    rows = (
        db.query(MedicalHistory)
        .filter(
            MedicalHistory.patient_id == patient_id,
            MedicalHistory.category == category,
            MedicalHistory.deleted_at.is_(None),
            MedicalHistory.status.in_(["ACTIVE", "ONGOING"]),
        )
        .order_by(MedicalHistory.created_at.desc())
        .all()
    )
    values: list[str] = []
    for row in rows:
        text = (row.description or "").strip()
        if text and text.lower() not in {value.lower() for value in values}:
            values.append(text)
    return values


def _previous_assessments(db: Session, patient_id: int) -> dict:
    query = db.query(Prediction).filter(Prediction.user_id == patient_id)
    count = query.count()
    latest = query.order_by(Prediction.created_at.desc()).first()
    if latest is None:
        return {"count": 0, "last": None}
    return {
        "count": count,
        "last": {
            "id": latest.id,
            "predicted_condition": latest.predicted_condition,
            "confidence": latest.confidence,
            "review_status": latest.review_status,
            "created_at": latest.created_at.isoformat() if latest.created_at else None,
        },
        "note": (
            "Previous assessments are shown for continuity only. They are "
            "never used to guess a missing allergy, condition or medicine, "
            "and a past prediction is not treated as a diagnosis."
        ),
    }


def collect_patient_context(db: Session, patient_id: int) -> dict:
    """Assemble stored context with provenance; never fills gaps with defaults."""
    patient = db.query(User).filter(User.id == patient_id).first()
    if patient is None:
        return {"patient_id": patient_id, "fields": {}, "context": {},
                "reused": [], "missing": list(FIELD_ORDER),
                "previous_assessments": {"count": 0, "last": None},
                "note": "Patient not found."}

    profile = (
        db.query(PatientProfile)
        .filter(
            PatientProfile.user_id == patient_id,
            PatientProfile.deleted_at.is_(None),
        )
        .first()
    )

    fields: dict[str, dict] = {}

    def record(name: str, value, source: str) -> None:
        provided = value not in (None, "", [])
        fields[name] = {
            "label": FIELD_LABELS[name],
            "value": value if provided else None,
            "provided": provided,
            "source": source if provided else "not_provided",
        }

    age = age_from_dob(profile.date_of_birth) if profile and profile.date_of_birth else None
    if age is not None:
        record("age", age, "patient_profile")
    else:
        record("age", patient.age, "account_profile")

    sex = (profile.sex if profile and profile.sex else None) or patient.gender
    record("sex", sex, "patient_profile" if profile and profile.sex else "account_profile")

    for name in ("allergies", "existing_conditions", "current_medications"):
        column = PROFILE_COLUMN[name]
        value = _json_list(getattr(profile, column)) if profile else []
        if value:
            record(name, value, "patient_profile")
            continue
        history = _history_values(db, patient_id, _HISTORY_CATEGORY[name])
        record(name, history, "medical_history" if history else "not_provided")

    reused = [name for name in FIELD_ORDER if fields[name]["provided"]]
    missing = [name for name in FIELD_ORDER if not fields[name]["provided"]]
    previous = _previous_assessments(db, patient_id)

    return {
        "patient_id": patient_id,
        "fields": fields,
        "context": {
            "age": fields["age"]["value"],
            "sex": fields["sex"]["value"],
            "allergies": fields["allergies"]["value"],
            "existing_conditions": fields["existing_conditions"]["value"],
            "current_medications": fields["current_medications"]["value"],
        },
        "reused": reused,
        "missing": missing,
        "previous_assessments": previous,
        "note": (
            "Only information you or your care team already stored is reused. "
            "Missing information is listed so you can add it - it is never "
            "assumed, and no medicine is assessed as suitable without it."
        ),
    }


__all__ = [
    "FIELD_ORDER",
    "FIELD_LABELS",
    "PROFILE_COLUMN",
    "collect_patient_context",
    "age_from_dob",
]
