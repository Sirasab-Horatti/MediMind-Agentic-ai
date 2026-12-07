"""
MediMind backend - Pydantic schemas for prediction endpoints.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class PredictionRequest(BaseModel):
    """Full assessment request (free text and/or structured selections)."""

    text: str = Field(default="", max_length=2000)
    symptoms: list[str] = Field(default_factory=list, max_length=30)
    age: int | None = Field(default=None, ge=1, le=120)
    gender: str | None = Field(default=None, pattern="^(Male|Female|Other)$")
    severity: str | None = Field(default=None, pattern="^(mild|moderate|severe)$")
    duration: str | None = Field(default=None, max_length=120)
    save_history: bool = True
    # MediMind 5.0: language of `text` ('auto' = script detection). Text in
    # a supported Indian language is canonicalized into English before the
    # agent pipeline runs, so voice/typed multilingual input reaches the
    # SAME ML model as typed English.
    language: str = Field(default="en", max_length=8)
    # MediMind 6.0: include the latest uploaded cardiac report as CONTEXT
    # (document-sourced values shown alongside the assessment). Only used
    # after EXPLICIT user confirmation - never silently.
    use_medical_report: bool = False
    medical_report_id: int | None = None


class AlternativeCondition(BaseModel):
    condition: str
    probability: float


class AssessmentResponse(BaseModel):
    """Complete multi-agent assessment result."""

    extracted_symptoms: list[str]
    negated_symptoms: list[str] = []
    duration: str | None = None
    severity: str | None = None
    predicted_condition: str | None = None
    confidence: float | None = None
    alternatives: list[AlternativeCondition] = []
    model_name: str | None = None
    precautions: list[str] = []
    recommendations: list[str] = []
    emergency_warning: str | None = None
    clarifications: list[str] = []
    errors: list[str] = []
    suggested_symptoms: list[str] = []
    executed_agents: list[str] = []
    disclaimer: str = (
        "This is a preliminary AI-generated assessment for educational "
        "decision-support only. It is not a medical diagnosis. Please "
        "consult a qualified healthcare professional."
    )
    symptom_record_id: int | None = None
    prediction_id: int | None = None
    created_at: datetime | None = None
    # Feature-based explainability derived from the real model (Phase 6)
    explanation: dict | None = None
    # MediMind 6.0: document-sourced context (only when explicitly consented)
    medical_report_context: dict | None = None
    # Lets the UI show the consent prompt without an extra request
    medical_report_available: bool = False
    # MediMind 9.0 (§24): provenanced disease knowledge linked to the ML
    # prediction - context only, the model's result is never overridden
    disease_knowledge_link: dict | None = None
    # MediMind 12.0: the single patient-facing assessment gate. `predicted_
    # condition` above is retained as the model's internal statistical match
    # (clinical record / evaluation); it is NEVER the patient-facing result.
    # Only `patient_assessment.condition` may name a condition, and only when
    # the strict gate authorizes it.
    assessment_status: str | None = None
    patient_message: str | None = None
    leading_consideration: dict | None = None
    patient_assessment: dict | None = None
    model_output_is_patient_facing: bool = False
    model_top_match: dict | None = None
