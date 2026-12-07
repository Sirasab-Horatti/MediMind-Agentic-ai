"""
MediMind tests - ML pipeline and prediction interface.

Verifies the real trained artifact: vocabulary, model loading,
prediction behaviour and probability handling. Metrics are never
hard-coded - we assert structural properties of the evaluation.
"""

from __future__ import annotations

import joblib
import pytest

from ml.preprocessing import (
    MODEL_PATH,
    build_vectorizer,
    get_splits,
    load_dataset,
)


@pytest.fixture(scope="module")
def artifact():
    return joblib.load(MODEL_PATH)


# ----------------------------------------------------------------------
# Dataset
# ----------------------------------------------------------------------


def test_dataset_loads_with_expected_columns():
    df = load_dataset()
    assert len(df) > 0
    assert {"symptoms", "disease"}.issubset(df.columns)
    assert df["symptoms"].notna().all()
    assert df["disease"].notna().all()


def test_dataset_has_multiple_classes():
    df = load_dataset()
    assert df["disease"].nunique() > 10


def test_train_test_split_is_stratified_and_disjoint():
    X_train, X_test, y_train, y_test = get_splits()
    assert len(X_train) > len(X_test)
    assert set(X_train.index).isdisjoint(set(X_test.index))
    # Every test label appeared in training (stratified multiclass split)
    assert set(y_test).issubset(set(y_train))


def test_vectorizer_produces_features():
    vectorizer = build_vectorizer()
    docs = ["fever, severe headache", "cough, sore throat"]
    matrix = vectorizer.fit_transform(docs)
    assert matrix.shape[0] == 2
    assert matrix.shape[1] > 0


# ----------------------------------------------------------------------
# Trained artifact
# ----------------------------------------------------------------------


def test_model_artifact_structure(artifact):
    assert "model" in artifact
    assert "label_encoder" in artifact
    assert "model_name" in artifact
    assert artifact["model_name"]


def test_model_metrics_are_realistic(artifact):
    """Metrics must exist and be in the valid range (no fabricated values)."""
    metrics = artifact["metrics"]
    for name in ("accuracy", "precision", "recall", "f1"):
        assert name in metrics
        assert 0.0 <= metrics[name] <= 1.0


def test_model_comparison_covers_candidates(artifact):
    names = {row["model"] for row in artifact["comparison"]}
    assert {"decision_tree", "random_forest", "svm", "naive_bayes"}.issubset(names)


def test_prediction_on_typical_symptoms(artifact):
    pipeline = artifact["model"]
    encoder = artifact["label_encoder"]
    pred = pipeline.predict(["fever, severe headache, nausea, body ache"])[0]
    assert pred in encoder.transform(encoder.classes_)
    assert encoder.inverse_transform([pred])[0]


def test_predict_proba_sums_to_one(artifact):
    pipeline = artifact["model"]
    if not hasattr(pipeline, "predict_proba"):
        pytest.skip("Selected model does not support probabilities")
    probabilities = pipeline.predict_proba(["fever, chills, sweating"])[0]
    assert abs(probabilities.sum() - 1.0) < 1e-6
    assert (probabilities >= 0).all()


def test_diagnosis_agent_end_to_end():
    from agents.diagnosis_agent import DiagnosisAgent
    from agents.state import AssessmentState

    agent = DiagnosisAgent()
    state = AssessmentState()
    state.model_input = "fever, severe headache, nausea"
    agent.run(state)

    assert state.predicted_condition
    assert state.completed is True
    if state.confidence is not None:
        assert 0.0 <= state.confidence <= 1.0
