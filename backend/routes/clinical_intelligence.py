"""
MediMind 9.1 - context-aware differential assessment & report-knowledge APIs.

    POST /clinical/differential/assess       ranked considerations + explanation
    GET  /clinical/diseases/{id}/knowledge   full provenanced knowledge model
    GET  /clinical/red-flags/rules           deterministic red-flag catalogue
    GET  /clinical/report-integration/types  report types + analyzer honesty
    POST /clinical/report-integration/analyze report values -> disease knowledge

Composition (nothing is replaced):

    existing 5.0 multilingual NLP  ->  9.1 symptom normalizer
      -> provenanced disease knowledge (disease_symptoms/disease_findings)
      -> authorized patient context (age/sex/history/labs) when supplied
      -> the EXISTING ML artifact (top-k, shown separately)
      -> independent red-flag engine (never model-dependent)
      -> existing 9.0 recommendation engine (safe categories + evidence)

Safety invariants:
  * every endpoint requires authentication;
  * patient/report context requires the same authorization as the 8.0
    clinical layer (self / assigned doctor / admin) - no existence leak;
  * audit entries record metadata only, never symptom text or values;
  * output is POSSIBLE considerations, never a diagnosis.

Route conflicts: paths are distinct from the 9.0 router's
``/clinical/diseases/{id}`` and use fixed prefixes before any parameterized
segment, so FastAPI resolution is unambiguous.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.database.connection import get_db
from backend.database.tables import MedicalReport, ReportObservation, User
from backend.routes.clinical import authorize_patient_access
from backend.services import clinical_intelligence
from backend.services import red_flag_engine
from backend.services import report_disease_bridge
from backend.utils import audit
from backend.utils.authentication import require_user

router = APIRouter(prefix="/clinical", tags=["Clinical Intelligence (9.1)"])


# ----------------------------------------------------------------------
# Request models
# ----------------------------------------------------------------------

class DifferentialAssessRequest(BaseModel):
    """Free text, canonical symptoms, or both.

    Only explicitly supplied context is used; absent fields are reported as
    missing information rather than estimated.
    """

    text: str | None = Field(default=None, max_length=2000)
    language: str = Field(default="en", max_length=10)
    canonical_symptoms: list[str] | None = None
    patient_id: int | None = None
    report_id: int | None = None
    age: int | None = Field(default=None, ge=0, le=120)
    sex: str | None = Field(default=None, max_length=20)
    duration: str | None = Field(default=None, max_length=120)
    severity: str | None = Field(default=None, max_length=40)
    medical_history: str | list[str] | None = None
    family_history: str | list[str] | None = None
    existing_conditions: str | list[str] | None = None
    measurements: dict | None = None
    lab_values: dict | list | None = None
    jurisdiction: str | None = Field(default=None, max_length=20)
    # MediMind 10.0 - structured evidence. Only explicitly supplied values are
    # used; an omitted field is missing information, never a negative finding.
    negative_findings: list[str] | None = None
    exposures: list[str] | None = None
    duration_days: int | None = Field(default=None, ge=0, le=3650)
    test_results: dict[str, str] | None = None
    # MediMind 11.0 - patient history, medicines and pregnancy as structured
    # evidence. Omitted values stay missing; they are never assumed absent.
    conditions: list[str] | None = None
    medications: list[str] | None = None
    pregnancy: bool | None = None
    answers: dict[str, str] | list[dict] | None = None
    # Patient history is only read for an authorized patient context.
    include_patient_history: bool = True


class ReportAnalyzeRequest(BaseModel):
    report_id: int | None = None
    observations: list[dict] | None = None
    report_type: str | None = Field(default=None, max_length=30)
    patient_id: int | None = None
    age: int | None = Field(default=None, ge=0, le=120)
    sex: str | None = Field(default=None, max_length=20)


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------

def _get_patient_or_404(db: Session, patient_id: int) -> User:
    patient = db.query(User).filter(User.id == patient_id).first()
    if patient is None:
        raise HTTPException(status_code=404, detail="Patient not found.")
    return patient


def _age_from_dob(date_of_birth) -> int | None:
    if date_of_birth is None:
        return None
    from datetime import date

    today = date.today()
    return today.year - date_of_birth.year - (
        (today.month, today.day) < (date_of_birth.month, date_of_birth.day)
    )


def _patient_demographics(db: Session, patient_id: int) -> tuple[int | None, str | None]:
    """Age/sex from the healthcare profile only (never inferred)."""
    from backend.database.tables import PatientProfile

    patient = _get_patient_or_404(db, patient_id)
    profile = db.query(PatientProfile).filter(
        PatientProfile.user_id == patient_id,
        PatientProfile.deleted_at.is_(None),
    ).first()
    date_of_birth = profile.date_of_birth if profile else None
    sex = (profile.sex if profile and profile.sex else None) or patient.gender
    return _age_from_dob(date_of_birth), sex


def _patient_profile_context(db: Session, patient_id: int) -> dict:
    """Explicitly entered profile fields used as context (JSON lists/strings)."""
    import json as _json

    from backend.database.tables import PatientProfile

    profile = db.query(PatientProfile).filter(
        PatientProfile.user_id == patient_id,
        PatientProfile.deleted_at.is_(None),
    ).first()
    if profile is None:
        return {}

    def _as_list(value) -> list[str]:
        if not value:
            return []
        try:
            parsed = _json.loads(value)
        except (TypeError, ValueError):
            return [str(value)]
        if isinstance(parsed, list):
            return [str(item) for item in parsed if str(item).strip()]
        return [str(parsed)]

    return {
        "known_conditions": _as_list(profile.known_conditions),
        "family_history": (profile.family_history or "").strip(),
    }


def _patient_history_entries(db: Session, patient_id: int) -> list[dict]:
    """Authorized longitudinal history (best-effort - never required)."""
    try:
        from backend.services.clinical_history import ClinicalQueryService

        return ClinicalQueryService.get_medical_history(db, patient_id)
    except Exception:
        return []


def _get_report_or_404(db: Session, report_id: int) -> MedicalReport:
    report = (
        db.query(MedicalReport)
        .filter(MedicalReport.id == report_id, MedicalReport.deleted_at.is_(None))
        .first()
    )
    if report is None:
        raise HTTPException(status_code=404, detail="Report not found.")
    return report


def _report_lab_values(db: Session, report_id: int) -> dict:
    """Verbatim numeric observation values keyed by parameter code."""
    values: dict[str, dict] = {}
    rows = db.query(ReportObservation).filter(
        ReportObservation.report_id == report_id).all()
    for row in rows:
        if not row.parameter_code or row.parameter_code in values:
            continue
        if row.value_numeric is None and not row.value_text:
            continue
        values[row.parameter_code] = {
            "value": row.value_numeric if row.value_numeric is not None else row.value_text,
            "unit": row.unit,
        }
    return values


def _history_text(entries: list[dict]) -> list[str]:
    """Only active/relevant free text from stored history, verbatim."""
    text: list[str] = []
    for entry in entries:
        description = (entry.get("description") or "").strip()
        if not description:
            continue
        status = (entry.get("status") or "").strip().lower()
        if status in ("resolved", "inactive", "ruled_out"):
            continue
        text.append(description[:200])
    return text


# ----------------------------------------------------------------------
# POST /clinical/differential/assess
# ----------------------------------------------------------------------

@router.post("/differential/assess")
def differential_assess(
    payload: DifferentialAssessRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    """Context-aware, explainable differential assessment.

    The existing ML prediction path is untouched: the artifact is read only
    (top-k is merged as a separate, labelled signal) and no model is
    retrained or promoted here.
    """
    if not (payload.text or "").strip() and not (payload.canonical_symptoms or []):
        raise HTTPException(
            status_code=422, detail="Provide 'text' or 'canonical_symptoms'.")

    age, sex = payload.age, payload.sex
    medical_history = payload.medical_history
    context_flags: dict[str, bool] = {
        "patient_context": False,
        "patient_history": False,
        "report_context": False,
    }

    # ---- authorized patient context --------------------------------
    if payload.patient_id is not None:
        _get_patient_or_404(db, payload.patient_id)
        authorize_patient_access(db, payload.patient_id, user)
        context_flags["patient_context"] = True
        demo_age, demo_sex = _patient_demographics(db, payload.patient_id)
        age = age if age is not None else demo_age
        sex = sex or demo_sex
        profile = _patient_profile_context(db, payload.patient_id)
        if payload.existing_conditions is None and profile.get("known_conditions"):
            payload.existing_conditions = profile["known_conditions"]
        if payload.family_history is None and profile.get("family_history"):
            payload.family_history = profile["family_history"]
        if payload.include_patient_history:
            entries = _patient_history_entries(db, payload.patient_id)
            history_lines = _history_text(entries)
            if profile.get("known_conditions"):
                history_lines = list(history_lines) + list(profile["known_conditions"])
            if history_lines:
                context_flags["patient_history"] = True
                if medical_history is None:
                    medical_history = history_lines
                elif isinstance(medical_history, list):
                    medical_history = list(medical_history) + history_lines
                else:
                    medical_history = [medical_history, *history_lines]
        audit.record_audit(
            db, action=audit.ACTION_PATIENT_CONTEXT_USED, user=user,
            resource_type="patient_context", resource_id=payload.patient_id,
            metadata={"used_as": "differential_assessment",
                      "history_used": context_flags["patient_history"]},
        )

    # ---- authorized report context ---------------------------------
    lab_values = payload.lab_values
    report_link = None
    if payload.report_id is not None:
        report = _get_report_or_404(db, payload.report_id)
        authorize_patient_access(db, report.user_id, user)
        context_flags["report_context"] = True
        report_age, report_sex = _patient_demographics(db, report.user_id)
        age = age if age is not None else report_age
        sex = sex or report_sex
        if not lab_values:
            lab_values = _report_lab_values(db, report.id)
        report_link = report_disease_bridge.analyze(
            db, report=report, age=age, sex=sex)
        audit.record_audit(
            db, action=audit.ACTION_EVIDENCE_USED, user=user,
            resource_type="medical_report", resource_id=report.id,
            metadata={"used_as": "differential_context"},
        )

    result = clinical_intelligence.assess(
        db,
        text=payload.text,
        language=payload.language,
        canonical_symptoms=payload.canonical_symptoms,
        age=age,
        sex=sex,
        duration=payload.duration,
        severity=payload.severity,
        medical_history=medical_history,
        family_history=payload.family_history,
        existing_conditions=payload.existing_conditions,
        measurements=payload.measurements,
        lab_values=lab_values,
        jurisdiction=payload.jurisdiction,
        negative_findings=payload.negative_findings,
        exposures=payload.exposures,
        duration_days=payload.duration_days,
        test_results=payload.test_results,
        conditions=payload.conditions,
        medications=payload.medications,
        pregnancy=payload.pregnancy,
        answers=payload.answers,
    )

    # Report-derived knowledge links are additive and clearly labelled.
    result["report_integration"] = report_link
    result["context_sources"] = context_flags
    result["ml_prediction_unchanged"] = True
    result["disclaimer"] = result["disclaimer"] + (
        " The ML prediction path is unchanged; this layer only enriches "
        "and explains it."
    )

    audit.record_audit(
        db, action=audit.ACTION_DIFFERENTIAL_ASSESSED, user=user,
        resource_type="differential_assessment",
        metadata={
            "symptom_count": len(result["recognized_symptoms"]["canonical"]),
            "candidate_count": len(result["possible_conditions"]),
            "red_flag_count": len(result["red_flags"]),
            "urgent": result["urgent_warning"],
            "assessment_status": result["assessment_status"],
            "insufficient_information": result["evidence_assessment"][
                "insufficient_to_identify_likely_condition"],
            "followup_questions": len(result["follow_up"]["questions"]),
            "model_available": result["model"]["available"],
            "patient_context": context_flags["patient_context"],
            "report_context": context_flags["report_context"],
            "language": (payload.language or "en")[:10],
        },
    )
    return result


# ----------------------------------------------------------------------
# GET /clinical/diseases/{id}/knowledge
# ----------------------------------------------------------------------

@router.get("/diseases/{disease_id}/knowledge")
def disease_knowledge(
    disease_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    """Full Phase-2 knowledge model, every relationship with provenance."""
    detail = clinical_intelligence.disease_knowledge_detail(db, disease_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Disease not found.")
    audit.record_audit(
        db, action=audit.ACTION_DISEASE_RETRIEVED, user=user,
        resource_type="disease_knowledge", resource_id=disease_id,
        metadata={"symptoms": len(detail["symptoms"]),
                  "risk_factors": len(detail["risk_factors"])},
    )
    return detail


# ----------------------------------------------------------------------
# GET /clinical/red-flags/rules
# ----------------------------------------------------------------------

@router.get("/red-flags/rules")
def red_flag_rules(
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    """Deterministic red-flag catalogue + persisted 9.0 flag count.

    Transparency only: no patient data is read or returned.
    """
    from backend.database.tables import ClinicalRedFlag

    combination_rules = red_flag_engine.rules_catalogue()
    db_count = db.query(ClinicalRedFlag).filter(
        ClinicalRedFlag.active.is_(True)).count()
    audit.record_audit(
        db, action=audit.ACTION_CLINICAL_RULE_USED, user=user,
        resource_type="red_flag_rules",
        metadata={"combination_rules": len(combination_rules),
                  "persisted_flags": db_count},
    )
    return {
        "combination_rules": combination_rules,
        "persisted_flag_count": db_count,
        "independent_of_model": True,
        "note": (
            "Combination rules are evaluated deterministically before any model "
            "output. A fired rule escalates care seeking; it is never a diagnosis."
        ),
    }


# ----------------------------------------------------------------------
# GET /clinical/report-integration/types
# ----------------------------------------------------------------------

@router.get("/report-integration/types")
def report_integration_types(user: User = Depends(require_user)):
    """Which report types have real analyzers vs knowledge-linking only."""
    from backend.database.tables import SUPPORTED_REPORT_TYPES

    bridge = report_disease_bridge.supported_report_types()
    return {
        **bridge,
        "stored_report_types": list(SUPPORTED_REPORT_TYPES),
        "note": (
            "Only CARDIAC and DIABETES have full specialty analyzers today. "
            "CBC, renal, liver, thyroid and general-lab reports are linked to "
            "provenanced knowledge without claiming an analyzer."
        ),
    }


# ----------------------------------------------------------------------
# POST /clinical/report-integration/analyze
# ----------------------------------------------------------------------

@router.post("/report-integration/analyze")
def report_integration_analyze(
    payload: ReportAnalyzeRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    """Link extracted report values to provenanced disease knowledge."""
    if payload.report_id is None and not (payload.observations or []):
        raise HTTPException(
            status_code=422, detail="Provide 'report_id' or 'observations'.")

    report = None
    age, sex = payload.age, payload.sex
    context_flags = {"patient_context": False, "report_context": False}

    if payload.patient_id is not None:
        _get_patient_or_404(db, payload.patient_id)
        authorize_patient_access(db, payload.patient_id, user)
        context_flags["patient_context"] = True
        demo_age, demo_sex = _patient_demographics(db, payload.patient_id)
        age = age if age is not None else demo_age
        sex = sex or demo_sex

    if payload.report_id is not None:
        report = _get_report_or_404(db, payload.report_id)
        authorize_patient_access(db, report.user_id, user)
        context_flags["report_context"] = True
        report_age, report_sex = _patient_demographics(db, report.user_id)
        age = age if age is not None else report_age
        sex = sex or report_sex

    result = report_disease_bridge.analyze(
        db,
        report=report,
        observations=payload.observations,
        age=age,
        sex=sex,
        report_type=payload.report_type or (report.report_type if report else None),
    )
    result["context_sources"] = context_flags

    audit.record_audit(
        db, action=audit.ACTION_REPORT_KNOWLEDGE_LINKED, user=user,
        resource_type="medical_report",
        resource_id=payload.report_id,
        metadata={
            "report_type": result.get("report_type"),
            "supported": result.get("supported"),
            "values_used": len(result.get("values_used") or []),
            "candidates": len(result.get("candidates") or []),
            "unmapped": len(result.get("unmapped_parameters") or []),
        },
    )
    return result


__all__ = ["router"]
