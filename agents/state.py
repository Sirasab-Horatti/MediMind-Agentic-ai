"""
MediMind Agents - shared workflow state.

The agent workflow passes a single mutable state dictionary between
agents (inspired by LangGraph's state-graph pattern, implemented in pure
Python so the project has no heavyweight dependency).

Each agent reads the fields it needs and writes back its results under a
well-defined key. `AssessmentState` adds typed accessors and helpers so
agents never manipulate raw dicts blindly.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class AssessmentState:
    """Shared state flowing through the multi-agent assessment graph.

    Fields are grouped by the agent that produces them:

      Interaction Agent      -> user_message, intent, clarifications
      Symptom Analysis Agent -> raw_text, extracted_symptoms, ...
      Preprocessing Agent    -> model_input, unknown_tokens
      Diagnosis Agent        -> predicted_condition, confidence, ...
      Recommendation Agent   -> recommendations, emergency_warning, ...
    """

    # --- Input -----------------------------------------------------
    user_message: str = ""
    intent: str = "assess"          # assess | chat | greet | help
    patient_age: int | None = None
    patient_gender: str | None = None

    # --- Symptom Analysis Agent ------------------------------------
    raw_text: str = ""
    extracted_symptoms: list[str] = field(default_factory=list)
    negated_symptoms: list[str] = field(default_factory=list)
    unknown_fragments: list[str] = field(default_factory=list)
    duration: str | None = None
    severity: str | None = None

    # --- Preprocessing Agent ---------------------------------------
    model_input: str = ""

    # --- Diagnosis Agent -------------------------------------------
    predicted_condition: str | None = None
    confidence: float | None = None
    alternative_conditions: list[dict[str, Any]] = field(default_factory=list)
    model_name: str | None = None

    # --- Recommendation Agent ---------------------------------------
    recommendations: list[str] = field(default_factory=list)
    precautions: list[str] = field(default_factory=list)
    emergency_warning: str | None = None

    # --- Interaction Agent replies / errors -------------------------
    clarifications: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    # --- Structured form input (Symptom Checker UI) -----------------
    selected_symptoms: list[str] = field(default_factory=list)
    selected_severity: str | None = None

    # --- Control flags ----------------------------------------------
    executed_agents: list[str] = field(default_factory=list)
    completed: bool = False

    # ----------------------------------------------------------------
    # Helpers
    # ----------------------------------------------------------------

    def add_error(self, message: str) -> None:
        """Record a non-fatal error for surfacing in the final response."""
        if message not in self.errors:
            self.errors.append(message)

    @property
    def has_symptoms(self) -> bool:
        return bool(self.extracted_symptoms)

    @property
    def is_emergency(self) -> bool:
        return bool(self.emergency_warning)

    def summary(self) -> dict[str, Any]:
        """Plain-dict snapshot of the state (for API responses/logs)."""
        return {
            "user_message": self.user_message,
            "intent": self.intent,
            "patient_age": self.patient_age,
            "patient_gender": self.patient_gender,
            "extracted_symptoms": self.extracted_symptoms,
            "negated_symptoms": self.negated_symptoms,
            "unknown_fragments": self.unknown_fragments,
            "duration": self.duration,
            "severity": self.severity,
            "predicted_condition": self.predicted_condition,
            "confidence": self.confidence,
            "alternative_conditions": self.alternative_conditions,
            "model_name": self.model_name,
            "recommendations": self.recommendations,
            "precautions": self.precautions,
            "emergency_warning": self.emergency_warning,
            "clarifications": self.clarifications,
            "errors": self.errors,
            "executed_agents": self.executed_agents,
            "completed": self.completed,
        }
