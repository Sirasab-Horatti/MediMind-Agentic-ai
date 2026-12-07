"""
MediMind backend - symptom analysis routes.

    POST /symptoms/analyze  - NLP-only analysis (Interaction + Symptom agents)
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from agents.graph import AgentGraph
from agents.state import AssessmentState
from backend.models.symptom import SymptomAnalyzeRequest, SymptomAnalyzeResponse

router = APIRouter(prefix="/symptoms", tags=["Symptoms"])


@router.get("/vocabulary")
def symptom_vocabulary():
    """Dataset-derived symptom names (for structured form selection)."""
    from nlp.symptom_extractor import load_symptom_vocabulary

    return {"symptoms": list(load_symptom_vocabulary())}

# A lightweight graph without the ML model for pure text analysis
_analysis_graph: AgentGraph | None = None


def get_analysis_graph() -> AgentGraph:
    """Lazily build an analysis-only agent graph (no ML model loaded)."""
    global _analysis_graph
    if _analysis_graph is None:
        _analysis_graph = AgentGraph(load_model=False)
    return _analysis_graph


@router.post("/analyze", response_model=SymptomAnalyzeResponse)
def analyze_symptoms(payload: SymptomAnalyzeRequest):
    """Extract structured symptoms from natural-language text.

    MediMind 5.0: non-English input is first canonicalized into the exact
    English phrasing the existing NLP pipeline understands; extraction
    itself is unchanged.
    """
    from nlp.language_service import canonicalize

    canonical = canonicalize(payload.text, payload.language)
    state = AssessmentState(user_message=canonical.translated_text, intent="auto")
    graph = get_analysis_graph()
    graph.run_analysis(state)

    message = None
    if not state.extracted_symptoms:
        message = (
            "No known symptoms were detected. Try describing how you feel "
            "with common terms such as fever, headache, cough, or nausea."
        )

    return SymptomAnalyzeResponse(
        extracted_symptoms=state.extracted_symptoms,
        negated_symptoms=state.negated_symptoms,
        duration=state.duration,
        severity=state.severity,
        suggested_symptoms=graph.symptom_agent.suggest_related(state.extracted_symptoms),
        clarifications=state.clarifications,
        message=message,
    )
