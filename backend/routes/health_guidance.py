"""
MediMind 9.2 - Safe Medicine & Healthcare Guidance API.

Patient-facing (authenticated):

    POST /clinical/health-guidance/assess     suggestions FIRST, medicine second
    GET  /clinical/health-guidance/conditions the five enabled conditions
    GET  /clinical/health-guidance/medicines approved entries only

Clinical review workflow (doctor or admin only):

    GET  /admin/medicines                     all statuses + review provenance
    POST /admin/medicines                     create a DRAFT entry
    PUT  /admin/medicines/{id}                edit a DRAFT/REJECTED entry
    POST /admin/medicines/{id}/submit-review  DRAFT/REJECTED -> PENDING
    POST /admin/medicines/{id}/review         APPROVED / REJECTED / RETIRED
    GET  /admin/medicines/{id}/history        immutable review history

Authorization reuses the 8.0/9.1 patient-access guard. Audit entries contain
metadata only - never symptom text, allergy text or medicine lists.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.database.connection import get_db
from backend.database.tables import (
    MEDICINE_REVIEW_DECISIONS,
    ROLE_DOCTOR,
    MEDICINE_STATUS_APPROVED,
    MEDICINE_STATUS_DRAFT,
    MEDICINE_STATUS_PENDING,
    MEDICINE_STATUS_REJECTED,
    MEDICINE_STATUS_RETIRED,
    SUPPORTED_MEDICINE_STATUSES,
    ClinicalSource,
    HealthcareGuidanceItem,
    MedicineConditionLink,
    MedicineContraindication,
    MedicineEntry,
    MedicineInteraction,
    MedicineReview,
    PatientProfile,
    SupportedCondition,
    User,
)
from backend.routes.clinical import authorize_patient_access
from backend.services import health_guidance
from backend.services.patient_context import collect_patient_context
from backend.utils import audit
from backend.utils.authentication import require_admin, require_doctor, require_user

router = APIRouter(
    prefix="/clinical/health-guidance",
    tags=["Safe Medicine & Healthcare Guidance (9.2)"],
)
admin_router = APIRouter(
    prefix="/admin/medicines",
    tags=["Medicine Review (9.2)"],
)


# ----------------------------------------------------------------------
# Request models
# ----------------------------------------------------------------------

class HealthGuidanceRequest(BaseModel):
    text: str | None = Field(default=None, max_length=2000)
    language: str = Field(default="en", max_length=10)
    canonical_symptoms: list[str] | None = None
    patient_id: int | None = None
    age: int | None = Field(default=None, ge=0, le=120)
    sex: str | None = Field(default=None, max_length=20)
    weight_kg: float | None = Field(default=None, gt=0, le=400)
    duration: str | None = Field(default=None, max_length=120)
    severity: str | None = Field(default=None, max_length=40)
    allergies: str | list[str] | None = None
    existing_conditions: str | list[str] | None = None
    current_medications: str | list[str] | None = None
    pregnant: bool | None = None
    breastfeeding: bool | None = None
    liver_problems: bool | None = None
    kidney_problems: bool | None = None


class MedicinePayload(BaseModel):
    medicine_id: str | None = Field(default=None, max_length=60)
    generic_name: str | None = Field(default=None, max_length=160)
    active_ingredient: str | None = Field(default=None, max_length=200)
    condition_keys: list[str] | None = None
    symptoms_relieved: list[str] | None = None
    intended_population: str | None = Field(default=None, max_length=400)
    approved_usage: str | None = None
    contraindications: list[str] | None = None
    side_effects: list[str] | None = None
    allergy_warnings: list[str] | None = None
    interaction_warnings: list[str] | None = None
    pregnancy_precaution: str | None = None
    breastfeeding_precaution: str | None = None
    liver_precaution: str | None = None
    kidney_precaution: str | None = None
    age_restriction: str | None = Field(default=None, max_length=400)
    min_age_years: int | None = Field(default=None, ge=0, le=120)
    max_age_years: int | None = Field(default=None, ge=0, le=120)
    source_id: int | None = None
    source_organization: str | None = Field(default=None, max_length=200)
    official_source_url: str | None = Field(default=None, max_length=500)
    evidence_publication_date: str | None = Field(default=None, max_length=40)
    dosage_information: str | None = None
    dosage_source_id: int | None = None
    dosage_verified: bool | None = None
    prescription_required: bool | None = None
    is_antibiotic: bool | None = None
    required_context: list[str] | None = None
    notes: str | None = None


class ReviewRequest(BaseModel):
    decision: Literal["APPROVED", "REJECTED", "RETIRED"]
    comments: str | None = Field(default=None, max_length=2000)


class ReviewerVerificationRequest(BaseModel):
    """Administrative verification of a doctor's clinical credential.

    The admin confirms the credential record; the clinical judgement remains
    the doctor's. This never makes an ADMIN account a clinical reviewer.
    """

    credential: str = Field(min_length=3, max_length=160)
    note: str | None = Field(default=None, max_length=1000)


def _assert_clinical_reviewer(user: User) -> None:
    """Raise 403 unless the caller may approve clinical medicine content."""
    if user.role != ROLE_DOCTOR:
        raise HTTPException(
            status_code=403,
            detail=(
                "Clinical approval requires a verified clinical reviewer "
                "account. Administrator permissions do not grant clinical "
                "review authority."
            ),
        )
    if not user.clinical_reviewer_verified:
        raise HTTPException(
            status_code=403,
            detail=(
                "This doctor account has not been verified as a clinical "
                "reviewer. Ask an administrator to verify your professional "
                "credential before approving clinical content."
            ),
        )


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------

def _json_list(value) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item) for item in value]
    try:
        parsed = json.loads(value)
    except (TypeError, ValueError):
        return [str(value)]
    return [str(item) for item in parsed] if isinstance(parsed, list) else [str(parsed)]


def _age_from_dob(date_of_birth) -> int | None:
    if date_of_birth is None:
        return None
    today = date.today()
    return today.year - date_of_birth.year - (
        (today.month, today.day) < (date_of_birth.month, date_of_birth.day)
    )


def _patient_profile_context(db: Session, patient_id: int, user: User) -> dict:
    """Authorized patient context with per-field provenance (9.4).

    Reuses the stored profile and active medical-history rows so the patient
    is not asked again for information MediMind already holds. Missing
    values stay missing and are reported by ``collect_patient_context``.
    """
    patient = db.query(User).filter(User.id == patient_id).first()
    if patient is None:
        raise HTTPException(status_code=404, detail="Patient not found.")
    authorize_patient_access(db, patient_id, user)
    return collect_patient_context(db, patient_id)


def _merge(primary, fallback):
    """Explicit request values win; otherwise the authorized profile value."""
    if primary not in (None, "", []):
        return primary
    return fallback


# ----------------------------------------------------------------------
# POST /clinical/health-guidance/assess
# ----------------------------------------------------------------------

@router.post("/assess")
def assess_guidance(
    payload: HealthGuidanceRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    """Healthcare suggestions first, then clinically gated medicine info."""
    if not (payload.text or "").strip() and not (payload.canonical_symptoms or []):
        raise HTTPException(
            status_code=422, detail="Provide 'text' or 'canonical_symptoms'.")

    age, sex = payload.age, payload.sex
    allergies = payload.allergies
    conditions = payload.existing_conditions
    medications = payload.current_medications
    context_flags = {"patient_context": False}
    collected = None

    # A patient's own stored context is reused automatically; nothing is
    # asked twice. A doctor/admin must name the patient explicitly.
    effective_patient_id = payload.patient_id
    if effective_patient_id is None and user.is_patient:
        effective_patient_id = user.id

    if effective_patient_id is not None:
        collected = _patient_profile_context(db, effective_patient_id, user)
        context_flags = {
            "patient_context": True,
            "patient_id": effective_patient_id,
            "self_context": payload.patient_id is None,
            "fields": collected["fields"],
            "reused": collected["reused"],
            "missing": collected["missing"],
            "previous_assessments": collected["previous_assessments"],
        }
        age = _merge(age, collected["context"]["age"])
        sex = _merge(sex, collected["context"]["sex"])
        allergies = _merge(allergies, collected["context"]["allergies"])
        conditions = _merge(conditions, collected["context"]["existing_conditions"])
        medications = _merge(medications, collected["context"]["current_medications"])
        audit.record_audit(
            db, action=audit.ACTION_PATIENT_CONTEXT_USED, user=user,
            resource_type="patient_context", resource_id=effective_patient_id,
            metadata={
                "used_as": "health_guidance",
                "self_context": payload.patient_id is None,
                "reused_fields": collected["reused"],
                "missing_fields": collected["missing"],
            },
        )

    result = health_guidance.assess(
        db,
        text=payload.text,
        language=payload.language,
        canonical_symptoms=payload.canonical_symptoms,
        age=age,
        sex=sex,
        weight_kg=payload.weight_kg,
        duration=payload.duration,
        severity=payload.severity,
        allergies=allergies,
        existing_conditions=conditions,
        current_medications=medications,
        pregnant=payload.pregnant,
        breastfeeding=payload.breastfeeding,
        liver_problems=payload.liver_problems,
        kidney_problems=payload.kidney_problems,
    )
    result["context_sources"] = context_flags
    if collected is not None:
        result["personalization"]["patient_context"] = {
            "reused": collected["reused"],
            "missing": collected["missing"],
            "sources": {
                name: info["source"] for name, info in collected["fields"].items()
            },
            "note": collected["note"],
        }
        result["patient_safety"]["reused_from_stored_profile"] = collected["reused"]
        context_flags["previous_assessments"] = collected["previous_assessments"]

    medicine = result["medicine_guidance"]
    audit.record_audit(
        db, action=audit.ACTION_HEALTH_GUIDANCE_GENERATED, user=user,
        resource_type="health_guidance",
        metadata={
            "symptom_count": len(result["recognized_symptoms"]),
            "condition_count": len(result["matched_conditions"]),
            "suggestion_count": sum(
                len(category["items"])
                for group in result["healthcare_suggestions"]
                for category in group["categories"]
            ),
            "red_flag_count": len(result["emergency"]["red_flags"]),
            "urgent": result["emergency"]["required"],
            "personalization_limited": result["personalization"]["limited"],
            "medicine_status": medicine["status"],
            "medicine_options": len(medicine["options"]),
            "patient_context": context_flags["patient_context"],
            "language": (payload.language or "en")[:10],
        },
    )
    return result


# ----------------------------------------------------------------------
# GET /clinical/health-guidance/conditions
# ----------------------------------------------------------------------

@router.get("/conditions")
def supported_conditions(
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    rows = db.query(SupportedCondition).filter(
        SupportedCondition.active.is_(True)).order_by(SupportedCondition.id).all()
    result = []
    for row in rows:
        result.append({
            "condition_key": row.condition_key,
            "label": row.label,
            "description": row.description,
            "disease_id": row.disease_id,
            "is_symptom_not_disease": bool(row.is_symptom_not_disease),
            "trigger_symptoms": _json_list(row.trigger_symptoms_json),
            "guidance_item_count": db.query(HealthcareGuidanceItem).filter(
                HealthcareGuidanceItem.condition_id == row.id,
                HealthcareGuidanceItem.active.is_(True),
            ).count(),
        })
    return {
        "conditions": result,
        "count": len(result),
        "note": (
            "Only these common conditions receive healthcare and medicine "
            "guidance. Fever is treated as a symptom that needs cause assessment."
        ),
    }


# ----------------------------------------------------------------------
# GET /clinical/health-guidance/medicines
# ----------------------------------------------------------------------

def _approved_medicine_brief(db: Session, entry: MedicineEntry) -> dict:
    condition_ids = [
        row.condition_id for row in db.query(MedicineConditionLink).filter(
            MedicineConditionLink.medicine_id == entry.id).all()
    ]
    condition_rows = db.query(SupportedCondition).filter(
        SupportedCondition.id.in_(condition_ids)).all() if condition_ids else []
    source = db.query(ClinicalSource).filter(
        ClinicalSource.id == entry.source_id).first() if entry.source_id else None
    return {
        "medicine_id": entry.medicine_id,
        "generic_name": entry.generic_name,
        "active_ingredient": entry.active_ingredient,
        "related_conditions": [row.condition_key for row in condition_rows],
        "may_relieve": _json_list(entry.symptoms_relieved_json),
        "intended_population": entry.intended_population,
        "approved_usage": entry.approved_usage,
        "contraindications": _json_list(entry.contraindications_json),
        "side_effects": _json_list(entry.side_effects_json),
        "allergy_warnings": _json_list(entry.allergy_warnings_json),
        "interaction_warnings": _json_list(entry.interaction_warnings_json),
        "pregnancy_precaution": entry.pregnancy_precaution,
        "breastfeeding_precaution": entry.breastfeeding_precaution,
        "liver_precaution": entry.liver_precaution,
        "kidney_precaution": entry.kidney_precaution,
        "age_restriction": entry.age_restriction,
        "approval_status": entry.approval_status,
        "last_reviewed_date": (
            entry.last_reviewed_date.isoformat()
            if entry.last_reviewed_date else None
        ),
        "source": {
            "source_key": source.source_key,
            "name": source.name,
            "organization": source.organization,
            "url": source.official_url,
        } if source is not None else None,
        "official_source_url": entry.official_source_url,
        "dosage_information": (
            entry.dosage_information
            if entry.dosage_verified and entry.dosage_source_id
            and entry.dosage_approved_by else None
        ),
        "dosage_note": (
            "No dose is provided. Ask a doctor or pharmacist."
            if not (entry.dosage_verified and entry.dosage_source_id
                    and entry.dosage_approved_by)
            else "Verified and professionally approved."
        ),
        "prescription_required": bool(entry.prescription_required),
        "is_antibiotic": bool(entry.is_antibiotic),
        "not_a_prescription": True,
    }


@router.get("/medicines")
def approved_medicines(
    condition: str | None = Query(default=None, max_length=40),
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    """APPROVED entries only - drafts, pending and rejected rows never appear."""
    query = db.query(MedicineEntry).filter(
        MedicineEntry.active.is_(True),
        MedicineEntry.approval_status == MEDICINE_STATUS_APPROVED,
    )
    if condition:
        condition_row = db.query(SupportedCondition).filter(
            SupportedCondition.condition_key == condition.lower()).first()
        if condition_row is None:
            raise HTTPException(status_code=404, detail="Condition not supported.")
        query = query.join(
            MedicineConditionLink,
            MedicineConditionLink.medicine_id == MedicineEntry.id,
        ).filter(MedicineConditionLink.condition_id == condition_row.id)
    rows = query.distinct().order_by(MedicineEntry.generic_name).all()
    audit.record_audit(
        db, action=audit.ACTION_MEDICINE_INFO_VIEWED, user=user,
        resource_type="medicine_directory",
        metadata={"condition": condition, "count": len(rows)},
    )
    return {
        "medicines": [_approved_medicine_brief(db, row) for row in rows],
        "count": len(rows),
        "note": (
            "Only clinically approved generic entries are listed. This is "
            "medicine information, not a prescription or a recommendation."
        ),
    }


# ----------------------------------------------------------------------
# Admin / clinical review workflow
# ----------------------------------------------------------------------

_LIST_FIELDS = {
    "symptoms_relieved": "symptoms_relieved_json",
    "contraindications": "contraindications_json",
    "side_effects": "side_effects_json",
    "allergy_warnings": "allergy_warnings_json",
    "interaction_warnings": "interaction_warnings_json",
    "required_context": "required_context_json",
}

_SCALAR_FIELDS = (
    "generic_name", "active_ingredient", "intended_population", "approved_usage",
    "pregnancy_precaution", "breastfeeding_precaution", "liver_precaution",
    "kidney_precaution", "age_restriction", "min_age_years", "max_age_years",
    "source_id", "source_organization", "official_source_url",
    "dosage_information", "dosage_source_id", "prescription_required",
    "is_antibiotic", "notes",
)


def _medicine_admin_view(db: Session, entry: MedicineEntry) -> dict:
    condition_ids = [
        row.condition_id for row in db.query(MedicineConditionLink).filter(
            MedicineConditionLink.medicine_id == entry.id).all()
    ]
    condition_keys = [
        row.condition_key for row in db.query(SupportedCondition).filter(
            SupportedCondition.id.in_(condition_ids)).all()
    ] if condition_ids else []
    source = db.query(ClinicalSource).filter(
        ClinicalSource.id == entry.source_id).first() if entry.source_id else None
    return {
        "id": entry.id,
        "medicine_id": entry.medicine_id,
        "generic_name": entry.generic_name,
        "active_ingredient": entry.active_ingredient,
        "condition_keys": condition_keys,
        "symptoms_relieved": _json_list(entry.symptoms_relieved_json),
        "intended_population": entry.intended_population,
        "approved_usage": entry.approved_usage,
        "contraindications": _json_list(entry.contraindications_json),
        "side_effects": _json_list(entry.side_effects_json),
        "allergy_warnings": _json_list(entry.allergy_warnings_json),
        "interaction_warnings": _json_list(entry.interaction_warnings_json),
        "pregnancy_precaution": entry.pregnancy_precaution,
        "breastfeeding_precaution": entry.breastfeeding_precaution,
        "liver_precaution": entry.liver_precaution,
        "kidney_precaution": entry.kidney_precaution,
        "age_restriction": entry.age_restriction,
        "min_age_years": entry.min_age_years,
        "max_age_years": entry.max_age_years,
        "source": {
            "source_id": source.id,
            "source_key": source.source_key,
            "name": source.name,
            "organization": source.organization,
            "url": source.official_url,
        } if source is not None else None,
        "source_organization": entry.source_organization,
        "official_source_url": entry.official_source_url,
        "evidence_publication_date": (
            entry.evidence_publication_date.date().isoformat()
            if entry.evidence_publication_date else None
        ),
        "approval_status": entry.approval_status,
        "last_reviewed_date": (
            entry.last_reviewed_date.isoformat()
            if entry.last_reviewed_date else None
        ),
        "reviewed_by": entry.reviewed_by,
        "reviewed_at": entry.reviewed_at.isoformat() if entry.reviewed_at else None,
        "review_comments": entry.review_comments,
        "dosage_information": entry.dosage_information,
        "dosage_source_id": entry.dosage_source_id,
        "dosage_verified": bool(entry.dosage_verified),
        "dosage_approved_by": entry.dosage_approved_by,
        "prescription_required": bool(entry.prescription_required),
        "is_antibiotic": bool(entry.is_antibiotic),
        "required_context": _json_list(entry.required_context_json),
        "notes": entry.notes,
        "clinical_validation": health_guidance.validate_medicine_entry(db, entry),
        "contraindication_rows": [
            {
                "kind": row.kind,
                "term": row.term,
                "description": row.description,
                "severity": row.severity,
            }
            for row in db.query(MedicineContraindication).filter(
                MedicineContraindication.medicine_id == entry.id).all()
        ],
        "interaction_rows": [
            {
                "substance": row.interacting_substance,
                "warning": row.warning,
                "severity": row.severity,
            }
            for row in db.query(MedicineInteraction).filter(
                MedicineInteraction.medicine_id == entry.id).all()
        ],
        "active": bool(entry.active),
    }


def _apply_payload(db: Session, entry: MedicineEntry, payload: MedicinePayload,
                   provided: dict) -> None:
    """Apply only supplied fields; JSON list fields are serialized."""
    for field in _SCALAR_FIELDS:
        if field in provided:
            setattr(entry, field, provided[field])
    if "dosage_verified" in provided and provided["dosage_verified"] is not None:
        entry.dosage_verified = bool(provided["dosage_verified"])
    for field, column in _LIST_FIELDS.items():
        if field in provided:
            value = provided[field]
            setattr(entry, column, json.dumps(value) if value is not None else None)
    if "evidence_publication_date" in provided:
        raw = provided["evidence_publication_date"]
        if raw:
            try:
                parsed = date.fromisoformat(raw)
            except ValueError:
                raise HTTPException(
                    status_code=422,
                    detail="evidence_publication_date must be YYYY-MM-DD.",
                ) from None
            entry.evidence_publication_date = datetime(
                parsed.year, parsed.month, parsed.day, tzinfo=timezone.utc)
        else:
            entry.evidence_publication_date = None

    if entry.dosage_verified and not entry.dosage_source_id:
        raise HTTPException(
            status_code=422,
            detail=(
                "A verified dosage requires a dosage_source_id. Dosage cannot be "
                "marked verified without an approved clinical source."
            ),
        )
    if "condition_keys" in provided and provided["condition_keys"] is not None:
        _set_condition_links(db, entry, provided["condition_keys"])


def _set_condition_links(db: Session, entry: MedicineEntry,
                         condition_keys: list[str]) -> None:
    rows = db.query(SupportedCondition).filter(
        SupportedCondition.condition_key.in_(
            [key.lower() for key in condition_keys]),
        SupportedCondition.active.is_(True),
    ).all()
    found = {row.condition_key for row in rows}
    unknown = [key for key in condition_keys if key.lower() not in found]
    if unknown:
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported condition(s): {', '.join(unknown)}.",
        )
    db.query(MedicineConditionLink).filter(
        MedicineConditionLink.medicine_id == entry.id).delete()
    for row in rows:
        db.add(MedicineConditionLink(
            medicine_id=entry.id, condition_id=row.id))
    db.flush()


def _get_medicine_or_404(db: Session, medicine_pk: int) -> MedicineEntry:
    entry = db.query(MedicineEntry).filter(MedicineEntry.id == medicine_pk).first()
    if entry is None:
        raise HTTPException(status_code=404, detail="Medicine entry not found.")
    return entry


@admin_router.get("")
def list_medicines(
    status: str | None = Query(default=None, max_length=30),
    db: Session = Depends(get_db),
    user: User = Depends(require_doctor),
):
    query = db.query(MedicineEntry).order_by(MedicineEntry.generic_name)
    if status:
        status_value = status.upper()
        if status_value not in SUPPORTED_MEDICINE_STATUSES:
            raise HTTPException(status_code=422, detail="Unsupported status filter.")
        query = query.filter(MedicineEntry.approval_status == status_value)
    rows = query.all()
    return {
        "medicines": [_medicine_admin_view(db, row) for row in rows],
        "count": len(rows),
        "statuses": list(SUPPORTED_MEDICINE_STATUSES),
        "note": "Only APPROVED entries are visible to patients.",
    }


@admin_router.post("", status_code=201)
def create_medicine(
    payload: MedicinePayload,
    db: Session = Depends(get_db),
    user: User = Depends(require_doctor),
):
    if not payload.medicine_id or not payload.generic_name or not payload.active_ingredient:
        raise HTTPException(
            status_code=422,
            detail="medicine_id, generic_name and active_ingredient are required.",
        )
    exists = db.query(MedicineEntry).filter(
        MedicineEntry.medicine_id == payload.medicine_id).first()
    if exists is not None:
        raise HTTPException(status_code=409, detail="medicine_id already exists.")

    entry = MedicineEntry(
        medicine_id=payload.medicine_id,
        generic_name=payload.generic_name,
        active_ingredient=payload.active_ingredient,
        approval_status=MEDICINE_STATUS_DRAFT,
        active=True,
    )
    db.add(entry)
    db.flush()
    provided = payload.model_dump(exclude_unset=True)
    _apply_payload(db, entry, payload, provided)
    audit.record_audit(
        db, action=audit.ACTION_MEDICINE_DRAFT_CREATED, user=user,
        resource_type="medicine", resource_id=entry.id,
        metadata={"medicine_id": entry.medicine_id},
    )
    db.commit()
    db.refresh(entry)
    return _medicine_admin_view(db, entry)


@admin_router.put("/{medicine_pk}")
def update_medicine(
    medicine_pk: int,
    payload: MedicinePayload,
    db: Session = Depends(get_db),
    user: User = Depends(require_doctor),
):
    entry = _get_medicine_or_404(db, medicine_pk)
    if entry.approval_status not in (MEDICINE_STATUS_DRAFT, MEDICINE_STATUS_REJECTED):
        raise HTTPException(
            status_code=409,
            detail="Only DRAFT or REJECTED entries can be edited. Submit a new review instead.",
        )
    _apply_payload(db, entry, payload, payload.model_dump(exclude_unset=True))
    audit.record_audit(
        db, action=audit.ACTION_MEDICINE_UPDATED, user=user,
        resource_type="medicine", resource_id=entry.id,
        metadata={"medicine_id": entry.medicine_id,
                  "status": entry.approval_status},
    )
    db.commit()
    db.refresh(entry)
    return _medicine_admin_view(db, entry)


@admin_router.post("/{medicine_pk}/submit-review")
def submit_for_review(
    medicine_pk: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_doctor),
):
    entry = _get_medicine_or_404(db, medicine_pk)
    if entry.approval_status not in (MEDICINE_STATUS_DRAFT, MEDICINE_STATUS_REJECTED):
        raise HTTPException(
            status_code=409,
            detail="Only DRAFT or REJECTED entries can be submitted for review.",
        )
    if not entry.official_source_url:
        raise HTTPException(
            status_code=422,
            detail="An official source URL is required before clinical review.",
        )
    previous = entry.approval_status
    entry.approval_status = MEDICINE_STATUS_PENDING
    audit.record_audit(
        db, action=audit.ACTION_MEDICINE_SUBMITTED, user=user,
        resource_type="medicine", resource_id=entry.id,
        metadata={"medicine_id": entry.medicine_id,
                  "previous_status": previous},
    )
    db.commit()
    db.refresh(entry)
    return _medicine_admin_view(db, entry)


@admin_router.post("/{medicine_pk}/review")
def review_medicine(
    medicine_pk: int,
    payload: ReviewRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require_doctor),
):
    """Doctor/admin decision. Approval requires a cited source; dosage is
    gated on verification plus a professional approver."""
    entry = _get_medicine_or_404(db, medicine_pk)
    decision = payload.decision
    if decision not in MEDICINE_REVIEW_DECISIONS:
        raise HTTPException(status_code=422, detail="Unsupported review decision.")
    if entry.approval_status == decision:
        raise HTTPException(
            status_code=409,
            detail=f"Entry is already {decision}.",
        )
    if decision in (MEDICINE_STATUS_REJECTED, MEDICINE_STATUS_RETIRED):
        if not (payload.comments or "").strip():
            raise HTTPException(
                status_code=422,
                detail="Comments are required when rejecting or retiring an entry.",
            )
    if decision == MEDICINE_STATUS_APPROVED:
        # 9.4: only a verified DOCTOR may approve; ADMIN is not a clinician.
        _assert_clinical_reviewer(user)
        if not entry.source_id or not entry.official_source_url:
            raise HTTPException(
                status_code=422,
                detail=(
                    "Approval requires a registered clinical source and an "
                    "official source URL."
                ),
            )
        if entry.dosage_information and not entry.dosage_verified:
            raise HTTPException(
                status_code=422,
                detail=(
                    "Dosage text cannot be approved unless it is marked verified "
                    "against a cited source."
                ),
            )
        if entry.dosage_information and not entry.dosage_source_id:
            raise HTTPException(
                status_code=422,
                detail=(
                    "Dosage text cannot be approved without a dosage source. "
                    "Remove the dose or attach a verified source."
                ),
            )
        if entry.dosage_information:
            entry.dosage_approved_by = user.id

    previous = entry.approval_status
    now = datetime.now(timezone.utc)
    entry.approval_status = decision
    entry.reviewed_by = user.id
    entry.reviewed_at = now
    entry.last_reviewed_date = now
    entry.review_comments = payload.comments

    db.add(MedicineReview(
        medicine_id=entry.id,
        reviewer_id=user.id,
        reviewer_role=user.role,
        previous_status=previous,
        new_status=decision,
        decision=decision,
        comments=payload.comments,
        review_date=now,
    ))
    audit.record_audit(
        db, action=audit.ACTION_MEDICINE_REVIEWED, user=user,
        resource_type="medicine", resource_id=entry.id,
        metadata={
            "medicine_id": entry.medicine_id,
            "previous_status": previous,
            "new_status": decision,
            "comments_provided": bool(payload.comments),
            "clinical_reviewer_verified": bool(user.clinical_reviewer_verified),
        },
    )
    db.commit()
    db.refresh(entry)
    return {
        "medicine": _medicine_admin_view(db, entry),
        "previous_status": previous,
        "new_status": decision,
        "reviewed_by": user.id,
        "reviewed_at": now.isoformat(),
        "clinical_reviewer_verified": bool(user.clinical_reviewer_verified),
        "note": (
            "Only APPROVED entries appear in patient-facing guidance. "
            "Approval is restricted to verified clinical reviewers."
        ),
    }


# ----------------------------------------------------------------------
# Clinical reviewer qualification (9.4, Phase 4)
# ----------------------------------------------------------------------

reviewer_router = APIRouter(
    prefix="/admin/clinical-reviewers",
    tags=["Clinical Reviewer Qualification (9.4)"],
)


@reviewer_router.get("")
def list_clinical_reviewers(
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """Reviewer roster for administrators (credential status only)."""
    rows = db.query(User).filter(User.role == ROLE_DOCTOR).order_by(User.id).all()
    return {
        "reviewers": [
            {
                "id": row.id,
                "name": row.name,
                "email": row.email,
                "role": row.role,
                "clinical_credential": row.clinical_credential,
                "verified": bool(row.clinical_reviewer_verified),
                "verified_at": (
                    row.clinical_reviewer_verified_at.isoformat()
                    if row.clinical_reviewer_verified_at else None
                ),
                "verified_by": row.clinical_reviewer_verified_by,
            }
            for row in rows
        ],
        "policy": (
            "Clinical medicine approval requires a DOCTOR account whose "
            "professional credential an administrator has verified. An "
            "ADMIN account is never a clinical reviewer by virtue of its "
            "administrative permissions."
        ),
    }


@reviewer_router.post("/{user_id}/verify")
def verify_clinical_reviewer(
    user_id: int,
    payload: ReviewerVerificationRequest,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """Record that an administrator checked a doctor's credential."""
    target = db.query(User).filter(User.id == user_id).first()
    if target is None:
        raise HTTPException(status_code=404, detail="User not found.")
    if target.role != ROLE_DOCTOR:
        raise HTTPException(
            status_code=422,
            detail=(
                "Clinical reviewer verification applies only to DOCTOR "
                "accounts. Administrator permissions are not clinical "
                "qualifications."
            ),
        )
    now = datetime.now(timezone.utc)
    target.clinical_credential = payload.credential.strip()
    target.clinical_reviewer_verified = True
    target.clinical_reviewer_verified_at = now
    target.clinical_reviewer_verified_by = admin.id
    audit.record_audit(
        db, action=audit.ACTION_CLINICAL_REVIEWER_VERIFIED, user=admin,
        resource_type="clinical_reviewer", resource_id=target.id,
        metadata={
            "reviewer_id": target.id,
            "credential_recorded": True,
            "note_provided": bool(payload.note),
        },
        commit=False,
    )
    db.commit()
    db.refresh(target)
    return {
        "id": target.id,
        "verified": True,
        "clinical_credential": target.clinical_credential,
        "verified_at": now.isoformat(),
        "verified_by": admin.id,
        "note": (
            "Verification records the credential check. Clinical decisions "
            "remain the reviewer's responsibility."
        ),
    }


@reviewer_router.post("/{user_id}/revoke")
def revoke_clinical_reviewer(
    user_id: int,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """Withdraw clinical-review authority (safety control)."""
    target = db.query(User).filter(User.id == user_id).first()
    if target is None:
        raise HTTPException(status_code=404, detail="User not found.")
    target.clinical_reviewer_verified = False
    target.clinical_reviewer_verified_at = None
    target.clinical_reviewer_verified_by = None
    audit.record_audit(
        db, action=audit.ACTION_CLINICAL_REVIEWER_REVOKED, user=admin,
        resource_type="clinical_reviewer", resource_id=target.id,
        metadata={"reviewer_id": target.id}, commit=False,
    )
    db.commit()
    return {"id": target.id, "verified": False}


@admin_router.get("/{medicine_pk}/history")
def medicine_history(
    medicine_pk: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_doctor),
):
    entry = _get_medicine_or_404(db, medicine_pk)
    rows = db.query(MedicineReview).filter(
        MedicineReview.medicine_id == entry.id,
    ).order_by(MedicineReview.review_date.desc()).all()
    return {
        "medicine_id": entry.medicine_id,
        "current_status": entry.approval_status,
        "reviews": [
            {
                "reviewer_id": row.reviewer_id,
                "reviewer_role": row.reviewer_role,
                "previous_status": row.previous_status,
                "new_status": row.new_status,
                "decision": row.decision,
                "comments": row.comments,
                "review_date": row.review_date.isoformat() if row.review_date else None,
            }
            for row in rows
        ],
        "count": len(rows),
        "note": "Review history is append-only; historical rows are never deleted.",
    }


__all__ = ["router", "admin_router"]
