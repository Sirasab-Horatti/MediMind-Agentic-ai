"""
MediMind 6.5 - deterministic local assistant engine.

This module extracts the conversational logic that previously lived only
in ``backend/routes/chat.py`` so BOTH the original ``/chat/message``
endpoint and the AI gateway's fallback path execute the exact same code.

It is deliberately NOT a language model. Responses are composed from:

  * intent classification (greeting / help / assessment)
  * the NLP symptom extractor with negation handling
  * the local ML model (only when the user explicitly runs an assessment)
  * safe, pre-written templates

Because it is fully deterministic and local, it keeps working when any
external AI provider is down, slow, or not configured at all.
"""

from __future__ import annotations

from agents.graph import AgentGraph
from agents.state import AssessmentState

# Shared graphs: one analysis-only, one with the ML model
_analysis_graph: AgentGraph | None = None
_assessment_graph: AgentGraph | None = None


def _graphs() -> tuple[AgentGraph, AgentGraph]:
    global _analysis_graph, _assessment_graph
    if _analysis_graph is None:
        _analysis_graph = AgentGraph(load_model=False)
    if _assessment_graph is None:
        _assessment_graph = AgentGraph(load_model=True)
    return _analysis_graph, _assessment_graph


def local_chat_reply(message: str, collected_symptoms: list[str] | None = None,
                     start_assessment: bool = False, language: str = "en") -> dict:
    """One deterministic assistant turn. Returns a ChatMessageResponse-shaped dict."""
    analysis_graph, assessment_graph = _graphs()
    collected_symptoms = list(collected_symptoms or [])

    # MediMind 5.0: canonicalize non-English input into the English phrasing
    # the Interaction/Symptom agents already parse. Voice and typed input
    # follow the exact same pipeline.
    from nlp.language_service import canonicalize

    canonical = canonicalize(message, language)
    text = canonical.translated_text.strip()

    # ---------------------------------------------------------------
    # 1. Explicit request to run the assessment with collected symptoms
    # ---------------------------------------------------------------
    if start_assessment:
        state = AssessmentState(user_message=text, intent="assess")
        state.selected_symptoms = list(collected_symptoms)
        assessment_graph.run(state)
        return _assessment_reply(state, collected=state.extracted_symptoms or list(collected_symptoms))

    # ---------------------------------------------------------------
    # 2. Classify intent
    # ---------------------------------------------------------------
    from agents.interaction_agent import classify_intent

    intent = classify_intent(text)

    if intent in ("greet", "empty"):
        return {
            "reply": (
                "Hello! I'm the MediMind health assistant. Describe how "
                "you're feeling - for example \"I have a headache and "
                "mild fever\" - and I'll help organise your symptoms for "
                "a preliminary assessment. I cannot provide medical "
                "diagnoses or treatment."
            ),
            "intent": "greet",
            "extracted_symptoms": [],
            "collected_symptoms": collected_symptoms,
            "negated_symptoms": [],
            "suggested_symptoms": [],
            "assessment": None,
        }

    if intent == "help":
        return {
            "reply": (
                "Here's how I can help:\n"
                "1. Tell me your symptoms in your own words - I'll identify "
                "the relevant ones.\n"
                "2. Review the organised symptom list and add anything "
                "missing.\n"
                "3. When you're ready, press \"Run preliminary assessment\" "
                "and my analysis agents will generate a preliminary health "
                "assessment with general guidance.\n\n"
                "Important: I provide AI-based preliminary assessments for "
                "decision support - not medical diagnoses. For emergencies, "
                "contact your local emergency number immediately."
            ),
            "intent": "help",
            "extracted_symptoms": [],
            "collected_symptoms": collected_symptoms,
            "negated_symptoms": [],
            "suggested_symptoms": [],
            "assessment": None,
        }

    # ---------------------------------------------------------------
    # 3. Normal message - extract symptoms and continue the conversation
    # ---------------------------------------------------------------
    state = AssessmentState(user_message=text, intent=intent)
    analysis_graph.run_analysis(state)

    collected = list(collected_symptoms)
    for symptom in state.extracted_symptoms:
        if symptom not in collected:
            collected.append(symptom)
    # A negation in the newest message removes a previously collected symptom
    for symptom in state.negated_symptoms:
        if symptom in collected:
            collected.remove(symptom)

    suggestions = analysis_graph.symptom_agent.suggest_related(collected)

    # Compose the reply from what was actually understood
    parts: list[str] = []
    if state.extracted_symptoms:
        listed = ", ".join(state.extracted_symptoms)
        parts.append(f"I've noted: {listed}.")
        if state.negated_symptoms:
            parts.append(
                f"I've ignored: {', '.join(state.negated_symptoms)} "
                "(you mentioned you don't have these)."
            )
        if not collected_symptoms or collected != collected_symptoms:
            parts.append("Would you like to add any other symptoms?")
        else:
            parts.append("You can run the preliminary assessment whenever you're ready.")
    else:
        parts.append(
            "I couldn't identify specific symptoms in that message. Try "
            "describing how you feel with common terms like fever, "
            "headache, cough, nausea, or fatigue."
        )
    if state.duration:
        parts.append(f"Duration noted: {state.duration}.")

    return {
        "reply": " ".join(parts),
        "intent": intent,
        "extracted_symptoms": state.extracted_symptoms,
        "collected_symptoms": collected,
        "negated_symptoms": state.negated_symptoms,
        "suggested_symptoms": suggestions,
        "assessment": None,
    }


def _assessment_reply(state, collected: list[str]) -> dict:
    """Build the chat reply for a completed assessment."""
    if state.emergency_warning:
        reply = state.emergency_warning
    elif state.predicted_condition:
        # MediMind 12.0: the model's top class is never named here. Whether a
        # condition may be named at all is decided by the assessment gate in
        # the route, over structured evidence only.
        reply = (
            "Assessment complete. Based on the symptoms you described "
            f"({', '.join(state.extracted_symptoms)}), I have prepared a "
            "structured preliminary assessment. The model's top statistical "
            "match is not a diagnosis and is not shown as one; naming a "
            "possible condition depends on how much specific evidence is "
            "available. This is a preliminary assessment, not a diagnosis - "
            "please consult a doctor."
        )
    else:
        reply = (
            "I couldn't complete the assessment. Please describe your "
            "symptoms with more specific terms and try again."
        )

    return {
        "reply": reply,
        "intent": "assess",
        "extracted_symptoms": state.extracted_symptoms,
        "collected_symptoms": collected,
        "negated_symptoms": state.negated_symptoms,
        "suggested_symptoms": [],
        "assessment": state.summary() if state.predicted_condition or state.emergency_warning else None,
    }
