"""
MediMind backend - Pydantic schemas for symptom analysis endpoints.
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class SymptomAnalyzeRequest(BaseModel):
    """Request for NLP-only analysis (no prediction)."""

    text: str = Field(min_length=3, max_length=2000)
    # MediMind 5.0: UI language the text was written/spoken in ('auto'
    # detects the script). Non-English text is canonicalized into the
    # English phrasing the existing pipeline understands BEFORE analysis;
    # the original text is what gets stored/displayed.
    language: str = Field(default="en", max_length=8)


class SymptomAnalyzeResponse(BaseModel):
    """Structured result of the NLP analysis stage."""

    extracted_symptoms: list[str]
    negated_symptoms: list[str]
    duration: str | None = None
    severity: str | None = None
    suggested_symptoms: list[str] = []
    clarifications: list[str] = []
    message: str | None = None
