"""
MediMind backend - AI assistant (chat) routes.

    POST /chat/message  - conversational interaction with the assistant
    POST /chat/report-question - CONTROLLED report Q&A (6.0, unchanged)

The assistant is transparent about what it is: a rule-based interaction
agent backed by the NLP symptom extractor and the trained ML model. It
does NOT call an external LLM - responses are generated from:

  * intent classification (greeting / help / assessment)
  * NLP symptom extraction with negation handling
  * optional full agent workflow when the user asks for an assessment

MediMind 6.5: the conversation logic now lives in
``backend/services/local_assistant.py`` so the AI gateway's deterministic
fallback executes the exact same code path as this endpoint. This module
keeps the Pydantic contracts and thin routing layer.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.database.connection import get_db
from backend.database.tables import User
from backend.utils.authentication import get_optional_user

router = APIRouter(prefix="/chat", tags=["AI Assistant"])


class ChatMessageRequest(BaseModel):
    # Message may be empty when start_assessment is used with collected symptoms
    message: str = Field(default="", max_length=2000)
    # Conversation context maintained by the frontend
    collected_symptoms: list[str] = Field(default_factory=list)
    start_assessment: bool = False
    # MediMind 5.0: language of `message` ('auto' = script detection);
    # non-English text is canonicalized before the existing pipeline runs
    language: str = Field(default="en", max_length=8)


class ChatMessageResponse(BaseModel):
    reply: str
    intent: str
    extracted_symptoms: list[str] = []
    collected_symptoms: list[str] = []
    negated_symptoms: list[str] = []
    suggested_symptoms: list[str] = []
    assessment: dict | None = None  # full assessment when run


def _patient_gate(db: Session, assessment: dict) -> dict | None:
    """MediMind 12.0: gate the chat's one-shot assessment.

    The chat assistant can summarise what the model produced, but it may not
    name a condition unless the same central gate that protects the guided
    workflow authorizes one.
    """
    try:
        from backend.services import assessment_gate, clinical_intelligence

        clinical = clinical_intelligence.assess(
            db,
            text=(assessment.get("user_message") or "")[:2000],
            language="en",
            canonical_symptoms=assessment.get("extracted_symptoms") or [],
            age=assessment.get("patient_age"),
            sex=assessment.get("patient_gender"),
            duration=assessment.get("duration"),
            severity=assessment.get("severity"),
        )
        return assessment_gate.evaluate(clinical, final=True)
    except Exception:
        return None


def _gated_reply(gate: dict | None, fallback: str) -> str:
    if not gate:
        return fallback
    if gate["status"] == "POSSIBLE_CONDITION":
        return f"{gate['patient_message']} This is a preliminary assessment, not a diagnosis."
    if gate["status"] == "EMERGENCY":
        return gate["patient_message"]
    return (
        f"{gate['headline']}. {gate['patient_message']} "
        "This is a preliminary assessment, not a diagnosis. Continue with the "
        "guided assessment so the follow-up questions can be used."
    )


@router.post("/message", response_model=ChatMessageResponse)
def send_message(
    payload: ChatMessageRequest,
    db: Session = Depends(get_db),
    current_user: User | None = Depends(get_optional_user),
):
    """Handle one assistant conversation turn (deterministic local engine)."""
    from backend.services.local_assistant import local_chat_reply

    result = local_chat_reply(
        payload.message,
        payload.collected_symptoms,
        payload.start_assessment,
        payload.language,
    )

    assessment = result.get("assessment")
    if assessment:
        gate = _patient_gate(db, assessment)
        if gate:
            assessment["patient_assessment"] = gate
            assessment["assessment_status"] = gate["status"]
            assessment["leading_consideration"] = gate.get("condition")
            assessment["model_output_is_patient_facing"] = False
            result["reply"] = _gated_reply(gate, result["reply"])
    return result
