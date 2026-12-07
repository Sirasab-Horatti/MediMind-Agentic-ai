"""
MediMind Agents - workflow orchestration (the agent graph).

Wires the five agents into a controlled, sequential workflow:

    Interaction -> Symptom Analysis -> Preprocessing -> Diagnosis -> Recommendation

Each agent receives and returns the shared `AssessmentState`, mirroring a
state-graph design (LangGraph-style, implemented in pure Python). The graph
records which agents ran so the workflow is observable and independently
testable. If one agent raises, the error is captured in the state and the
workflow continues with the remaining agents wherever that is safe.
"""

from __future__ import annotations

from agents.diagnosis_agent import DiagnosisAgent
from agents.interaction_agent import InteractionAgent
from agents.preprocessing_agent import PreprocessingAgent
from agents.recommendation_agent import RecommendationAgent
from agents.state import AssessmentState
from agents.symptom_agent import SymptomAnalysisAgent


class AgentGraph:
    """Sequential multi-agent workflow for health assessments."""

    def __init__(self, load_model: bool = True):
        self.interaction_agent = InteractionAgent()
        self.symptom_agent = SymptomAnalysisAgent()
        self.preprocessing_agent = PreprocessingAgent()
        self.diagnosis_agent = DiagnosisAgent() if load_model else None
        self.recommendation_agent = RecommendationAgent()

    # ------------------------------------------------------------------
    # Individual stage runners (used by the API for partial workflows)
    # ------------------------------------------------------------------

    def run_interaction(self, state: AssessmentState) -> AssessmentState:
        """Interaction Agent only (conversation quality checks)."""
        return self.interaction_agent.run(state)

    def run_analysis(self, state: AssessmentState) -> AssessmentState:
        """Interaction + Symptom Analysis (no prediction)."""
        self.interaction_agent.run(state)
        self.symptom_agent.run(state)
        return state

    # ------------------------------------------------------------------
    # Full pipeline
    # ------------------------------------------------------------------

    def run(self, state: AssessmentState) -> AssessmentState:
        """Execute the complete assessment workflow."""
        state.executed_agents = []

        steps = [
            ("interaction_agent", self.interaction_agent),
            ("symptom_agent", self.symptom_agent),
            ("preprocessing_agent", self.preprocessing_agent),
        ]
        if self.diagnosis_agent is not None:
            steps.append(("diagnosis_agent", self.diagnosis_agent))
        steps.append(("recommendation_agent", self.recommendation_agent))

        for name, agent in steps:
            try:
                agent.run(state)
                state.executed_agents.append(name)
            except Exception as exc:  # keep workflow alive, surface the error
                state.add_error(f"{agent.name} failed: {exc}")

        return state

    def run_from_payload(self, payload: dict) -> dict:
        """Convenience: build state from an API payload and run everything.

        Returns the plain-dict summary for JSON serialisation.
        """
        state = AssessmentState(
            user_message=payload.get("text", "") or "",
            intent="auto",
            patient_age=payload.get("age"),
            patient_gender=payload.get("gender"),
        )
        # Structured selections take precedence over re-parsing
        state.selected_symptoms = payload.get("symptoms") or []
        state.selected_severity = payload.get("severity")

        self.run(state)
        result = state.summary()
        result["suggested_symptoms"] = self.symptom_agent.suggest_related(
            state.extracted_symptoms
        )
        return result
