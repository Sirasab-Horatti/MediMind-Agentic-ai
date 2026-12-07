"""
MediMind tests - NLP extraction and the multi-agent workflow.
"""

from __future__ import annotations

import pytest

from nlp.symptom_extractor import (
    extract_symptom_details,
    extract_symptoms,
    load_symptom_vocabulary,
)
from nlp.text_processor import extract_duration, extract_severity, normalize


# ----------------------------------------------------------------------
# Text processing
# ----------------------------------------------------------------------


def test_normalize_lowercases_and_strips_punctuation():
    assert normalize("I have SEVERE Headache!!") == "i have severe headache"


def test_normalize_handles_non_string():
    assert normalize(None) == ""
    assert normalize(42) == ""


def test_extract_duration():
    assert extract_duration("fever for two days") is not None
    assert "two days" in extract_duration("fever for two days")
    assert extract_duration("I feel fine") is None


def test_extract_severity():
    assert extract_severity("unbearable headache") == "severe"
    assert extract_severity("mild fever") == "mild"
    assert extract_severity("headache") is None


# ----------------------------------------------------------------------
# Symptom extraction
# ----------------------------------------------------------------------


def test_vocabulary_is_dataset_derived():
    vocabulary = load_symptom_vocabulary()
    assert len(vocabulary) > 100
    assert "fever" in vocabulary
    # Multi-word symptoms present and longest-first ordering
    assert any(" " in symptom for symptom in vocabulary)
    assert vocabulary[0].find(" ") != -1 or len(vocabulary) == 1


def test_extract_basic_symptoms():
    symptoms = extract_symptoms("I have fever, headache and nausea.")
    assert {"fever", "headache", "nausea"}.issubset(set(symptoms))


def test_extract_multi_word_symptom():
    symptoms = extract_symptoms("Suffering from severe headache since morning")
    assert "severe headache" in symptoms
    # Contained shorter phrase is removed by overlap handling
    assert "headache" not in symptoms


def test_negation_removes_symptom():
    symptoms = extract_symptoms("I have fever but no cough")
    assert "fever" in symptoms
    assert "cough" not in symptoms


def test_negated_symptoms_are_reported():
    details = extract_symptom_details("fever but no cough")
    assert "cough" in details["negated_symptoms"]
    assert "cough" not in details["symptoms"]


def test_alias_mapping():
    symptoms = extract_symptoms("My stomach hurts and I keep throwing up")
    assert "stomach pain" in symptoms
    assert "vomiting" in symptoms


def test_empty_and_garbage_input():
    assert extract_symptoms("") == []
    assert extract_symptoms("asdf qwer tyui") == []


def test_duplicates_removed():
    symptoms = extract_symptoms("fever, fever, high fever")
    assert len(symptoms) == len(set(symptoms))


# ----------------------------------------------------------------------
# Agent workflow
# ----------------------------------------------------------------------


def _run_graph(text: str, **kwargs):
    from agents import AgentGraph, AssessmentState

    graph = AgentGraph()
    state = AssessmentState(user_message=text, **kwargs)
    graph.run(state)
    return graph, state


def test_full_workflow_happy_path():
    graph, state = _run_graph("I have fever, severe headache and nausea for two days.")

    assert state.executed_agents == [
        "interaction_agent",
        "symptom_agent",
        "preprocessing_agent",
        "diagnosis_agent",
        "recommendation_agent",
    ]
    assert "fever" in state.extracted_symptoms
    assert state.predicted_condition
    assert state.duration == "for two days"
    assert state.completed is True
    # Recommendation Agent always attaches the disclaimer
    assert any("not a medical diagnosis" in rec for rec in state.recommendations)


def test_workflow_preparation_only_for_empty_text():
    _, state = _run_graph("")
    assert not state.extracted_symptoms
    assert not state.predicted_condition
    assert state.errors  # user is told to provide input


def test_unknown_symptom_text_produces_error_message():
    _, state = _run_graph("blorptastic frobnication everywhere")
    assert not state.extracted_symptoms
    assert any("knowledge base" in error for error in state.errors)


def test_emergency_detection():
    _, state = _run_graph("I have chest pain and shortness of breath")
    assert state.emergency_warning is not None
    assert "emergency" in state.emergency_warning.lower()


def test_structured_selection_merges_with_text():
    graph, state = _run_graph(
        "I have fever",
        selected_symptoms=["joint pain", "fatigue"],
    )
    assert "fever" in state.extracted_symptoms
    assert "joint pain" in state.extracted_symptoms
    assert "fatigue" in state.extracted_symptoms


def test_cooccurrence_suggestions_are_dataset_symptoms():
    from agents import AgentGraph
    from nlp.symptom_extractor import load_symptom_vocabulary

    graph = AgentGraph(load_model=False)
    suggestions = graph.symptom_agent.suggest_related(["fever"])
    assert len(suggestions) > 0
    vocabulary = set(load_symptom_vocabulary())
    assert set(suggestions).issubset(vocabulary)


def test_preprocessing_agent_drops_unknown_symptoms():
    from agents import AgentGraph, AssessmentState

    graph = AgentGraph(load_model=False)
    state = AssessmentState(user_message="")
    state.extracted_symptoms = ["fever", "made-up-symptom-xyz"]
    graph.preprocessing_agent.run(state)

    assert "fever" in state.extracted_symptoms
    assert "made-up-symptom-xyz" not in state.extracted_symptoms
    assert state.model_input == "fever"


def test_recommendation_agent_no_prediction_is_safe():
    from agents.recommendation_agent import RecommendationAgent
    from agents.state import AssessmentState

    state = AssessmentState(user_message="hello")
    RecommendationAgent().run(state)
    assert "not a medical diagnosis" in " ".join(state.recommendations)
    assert state.precautions == []
