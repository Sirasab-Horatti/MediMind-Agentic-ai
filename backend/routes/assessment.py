"""
MediMind 12.0 - guided assessment API.

    POST /assessment/start                        begin a staged assessment
    GET  /assessment/{session_id}                 resume it (refresh-safe)
    POST /assessment/{session_id}/answers         stage 2 answers / skips
    POST /assessment/{session_id}/history         stage 3 history & context
    POST /assessment/{session_id}/report          link an uploaded report
    POST /assessment/{session_id}/report/confirm  confirm extracted findings
    POST /assessment/{session_id}/report/skip     continue without a report
    POST /assessment/{session_id}/finalize        stage 5 gated assessment

Every response is built by ``assessment_workflow`` from the single gate in
``assessment_gate``. Mid-workflow responses contain no condition name at all;
the final response contains one only when the gate authorizes a possibility.

Privacy: sessions are owner-only. Any other caller (including a doctor or an
admin) receives 404 - the same answer as a session that does not exist - so an
id cannot be used to probe or read another patient's assessment.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.database.connection import get_db
from backend.database.tables import AssessmentSession, MedicalReport, User
from backend.services import assessment_workflow
from backend.utils import audit
from backend.utils.authentication import require_user

router = APIRouter(prefix="/assessment", tags=["Guided Assessment (12.0)"])


class AssessmentStartRequest(BaseModel):
    text: str = Field(default="", max_length=2000)
    symptoms: list[str] = Field(default_factory=list, max_length=30)
    age: int | None = Field(default=None, ge=1, le=120)
    gender: str | None = Field(default=None, pattern="^(Male|Female|Other)$")
    sex: str | None = Field(default=None, max_length=20)
    severity: str | None = Field(default=None, max_length=20)
    duration: str | None = Field(default=None, max_length=120)
    language: str = Field(default="en", max_length=8)


class AssessmentAnswersRequest(BaseModel):
    # {question_id: answer} or [{question_id, answer}]
    answers: dict[str, str | None] | list[dict] | None = None
    skipped: list[str] = Field(default_factory=list)


class AssessmentHistoryRequest(BaseModel):
    conditions: str | list[str] | None = None
    previous_diagnoses: str | list[str] | None = None
    medications: str | list[str] | None = None
    allergies: str | list[str] | None = None
    family_history: str | None = Field(default=None, max_length=500)
    pregnancy: bool | None = None
    travel_endemic: bool | None = None
    exposures: list[str] | None = None
    previous_tests: dict[str, str] | None = None
    # 13.8 - optional values the patient can read from their own report. The
    # service validates the code, unit and plausibility window; anything else
    # is ignored and reported back, never coerced.
    lab_values: dict[str, dict] | None = None


class ReportLinkRequest(BaseModel):
    report_id: int = Field(ge=1)


class ReportConfirmRequest(BaseModel):
    confirmed: bool
    # Required when the document appears to name someone else.
    confirm_identity: bool = False


def _owned(db: Session, session_id: str, user: User) -> AssessmentSession:
    """Owner-only lookup; a non-owner sees the same 404 as a missing session."""
    row = assessment_workflow.get_session(db, session_id)
    if row is None or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="Assessment session not found.")
    return row


def _audit(db: Session, user: User, action: str, session: AssessmentSession,
           **metadata) -> None:
    """Metadata only - never symptom text, answers or report values."""
    audit.record_audit(
        db,
        action=action,
        user=user,
        resource_type="assessment_session",
        resource_id=session.id,
        metadata=metadata,
    )


@router.post("/start")
def start_assessment(
    payload: AssessmentStartRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    if not (payload.text or "").strip() and not payload.symptoms:
        raise HTTPException(
            status_code=422, detail="Describe your symptoms or select at least one symptom.")

    sex = payload.sex or payload.gender
    if sex == "Other":
        sex = None  # 'Other' carries no sex-specific clinical meaning

    result = assessment_workflow.start(
        db,
        user.id,
        text=payload.text,
        symptoms=payload.symptoms,
        age=payload.age,
        sex=sex,
        severity=payload.severity,
        duration=payload.duration,
        language=payload.language,
    )
    session = _owned(db, result["session_id"], user)
    _audit(
        db, user, audit.ACTION_ASSESSMENT_STARTED, session,
        stage=result["stage"],
        assessment_status=result["assessment_status"],
        symptom_count=len(result["symptoms"]),
        question_count=len(result["questions"]),
    )
    return result


@router.get("/{session_id}")
def get_assessment(
    session_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    session = _owned(db, session_id, user)
    return assessment_workflow.load(db, session)


@router.post("/{session_id}/answers")
def submit_answers(
    session_id: str,
    payload: AssessmentAnswersRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    session = _owned(db, session_id, user)
    if session.stage == "ASSESSMENT":
        raise HTTPException(
            status_code=409,
            detail="This assessment is already complete. Start a new assessment to continue.",
        )
    result = assessment_workflow.submit_answers(
        db, session, payload.answers, payload.skipped)
    session = _owned(db, session_id, user)
    _audit(
        db, user, audit.ACTION_ASSESSMENT_STAGE_COMPLETED, session,
        stage=result["stage"],
        assessment_status=result["assessment_status"],
        answered=len(result.get("answers") or {}),
        skipped=len(result.get("skipped_questions") or []),
        question_round=result["question_round"],
    )
    return result


@router.post("/{session_id}/answers/correct")
def correct_answers(
    session_id: str,
    payload: AssessmentAnswersRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    """Correct answers already given, before the assessment is finalised."""
    session = _owned(db, session_id, user)
    if session.stage == "ASSESSMENT":
        raise HTTPException(
            status_code=409,
            detail=(
                "This assessment is already complete. Start a new assessment "
                "to apply a correction."
            ),
        )
    result = assessment_workflow.correct_answers(
        db, session, payload.answers)
    session = _owned(db, session_id, user)
    _audit(
        db, user, audit.ACTION_ASSESSMENT_STAGE_COMPLETED, session,
        stage=result["stage"],
        assessment_status=result["assessment_status"],
        corrected=len(result.get("corrected_questions") or []),
    )
    return result


@router.post("/{session_id}/history")
def save_history(
    session_id: str,
    payload: AssessmentHistoryRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    session = _owned(db, session_id, user)
    result = assessment_workflow.save_history(db, session, payload.model_dump())
    session = _owned(db, session_id, user)
    _audit(
        db, user, audit.ACTION_ASSESSMENT_HISTORY_SAVED, session,
        stage=result["stage"],
        conditions_reported=len(result.get("context", {}).get("conditions") or []),
        medications_reported=len(result.get("context", {}).get("medications") or []),
        pregnancy_provided=result.get("context", {}).get("pregnancy") is not None,
    )
    return result


@router.post("/{session_id}/report")
def link_report(
    session_id: str,
    payload: ReportLinkRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    session = _owned(db, session_id, user)
    report = (
        db.query(MedicalReport)
        .filter(
            MedicalReport.id == payload.report_id,
            MedicalReport.user_id == user.id,
            MedicalReport.deleted_at.is_(None),
        )
        .first()
    )
    if report is None:
        # Same answer for "not yours" and "does not exist".
        raise HTTPException(status_code=404, detail="Medical report not found.")
    result = assessment_workflow.attach_report(db, session, report)
    session = _owned(db, session_id, user)
    snapshot = result.get("report") or {}
    _audit(
        db, user, audit.ACTION_ASSESSMENT_REPORT_LINKED, session,
        report_id=report.id,
        report_type=report.report_type,
        readable=snapshot.get("readable"),
        relevant=snapshot.get("relevant"),
        mapped_tests=len(snapshot.get("mapped_tests") or []),
    )
    return result


@router.post("/{session_id}/report/confirm")
def confirm_report(
    session_id: str,
    payload: ReportConfirmRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    session = _owned(db, session_id, user)
    if not session.report_json:
        raise HTTPException(status_code=409, detail="No report is linked to this assessment.")
    result = assessment_workflow.confirm_report(
        db, session, confirmed=payload.confirmed,
        confirm_identity=payload.confirm_identity)
    session = _owned(db, session_id, user)
    _audit(
        db, user, audit.ACTION_ASSESSMENT_REPORT_CONFIRMED, session,
        confirmed=payload.confirmed,
        stage=result["stage"],
    )
    return result


@router.post("/{session_id}/report/skip")
def skip_report(
    session_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    session = _owned(db, session_id, user)
    result = assessment_workflow.skip_report(db, session)
    session = _owned(db, session_id, user)
    _audit(db, user, audit.ACTION_ASSESSMENT_STAGE_COMPLETED, session,
           stage=result["stage"], report="skipped")
    return result


@router.post("/{session_id}/finalize")
def finalize_assessment(
    session_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    session = _owned(db, session_id, user)
    result = assessment_workflow.finalize(db, session)
    session = _owned(db, session_id, user)
    _audit(
        db, user, audit.ACTION_ASSESSMENT_FINALIZED, session,
        assessment_status=result["assessment_status"],
        condition_named=bool((result.get("assessment") or {}).get("condition")),
        prediction_id=result.get("prediction_id"),
    )
    return result


__all__ = ["router"]
