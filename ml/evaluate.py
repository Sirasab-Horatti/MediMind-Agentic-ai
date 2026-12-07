"""
MediMind ML - detailed evaluation of the persisted model.

Produces (all metrics computed from real predictions on the held-out test
set - nothing is hard-coded):

    ml/models/evaluation.json  {
        "model_name": ...,
        "metrics":  {accuracy, precision, recall, f1},
        "classification_report": {...}          # per-class precision/recall/f1
        "confusion_matrix": [[...]],            # 66x66 counts
        "top_confusions":  [[true, predicted, count], ...],
        "feature_importance": [[feature, weight], ...],  # top 20 if supported
        "comparison":      model comparison table from training,
    }

Usage (from project root):   python ml/evaluate.py
"""

from __future__ import annotations

import json

import joblib
import numpy as np
from sklearn.metrics import classification_report, confusion_matrix

try:  # works both as a script inside ml/ and as a package module
    from preprocessing import (
        COMPARISON_PATH,
        EVALUATION_PATH,
        MODEL_PATH,
        get_splits,
        load_dataset,
    )
except ImportError:  # pragma: no cover
    from ml.preprocessing import (  # type: ignore
        COMPARISON_PATH,
        EVALUATION_PATH,
        MODEL_PATH,
        get_splits,
        load_dataset,
    )


def _feature_importance(pipeline, vectorizer, top_n: int = 20) -> list[list]:
    """Top features for the model, when the classifier exposes weights.

    Supports linear models (coef_), tree ensembles (feature_importances_)
    and Naive Bayes (feature_log_prob_). Returns [term, weight] pairs.
    """
    classifier = pipeline.named_steps["classifier"]
    feature_names = np.array(vectorizer.get_feature_names_out())

    weights = None
    if hasattr(classifier, "coef_"):
        # Multi-class: aggregate absolute weight across classes
        weights = np.abs(classifier.coef_).sum(axis=0)
    elif hasattr(classifier, "feature_importances_"):
        weights = classifier.feature_importances_
    elif hasattr(classifier, "feature_log_prob_"):
        weights = np.expm1(classifier.feature_log_prob_.sum(axis=0))
        weights = weights / (weights.sum() + 1e-12)

    if weights is None:
        return []

    order = np.argsort(weights)[::-1][:top_n]
    return [[str(feature_names[i]), float(weights[i])] for i in order]


def evaluate(model_path=MODEL_PATH) -> dict:
    """Load the persisted artifact and compute full evaluation metrics."""
    artifact = joblib.load(model_path)
    pipeline = artifact["model"]
    label_encoder = artifact["label_encoder"]

    df = load_dataset()
    _, X_test, _, y_test = get_splits(df)
    y_test_enc = label_encoder.transform(y_test)

    y_pred_enc = pipeline.predict(X_test)
    y_pred = label_encoder.inverse_transform(y_pred_enc)

    report = classification_report(
        y_test, y_pred, labels=label_encoder.classes_,
        zero_division=0, output_dict=True,
    )
    cm = confusion_matrix(y_test_enc, y_pred_enc)

    # Most frequent (true, predicted) confusions for interpretability
    top_confusions = []
    for true_idx, pred_idx in zip(*np.where(cm > 0)):
        if true_idx != pred_idx:
            top_confusions.append(
                [label_encoder.classes_[true_idx], label_encoder.classes_[pred_idx], int(cm[true_idx, pred_idx])]
            )
    top_confusions.sort(key=lambda row: row[2], reverse=True)

    vectorizer = pipeline.named_steps["tfidf"]
    evaluation = {
        "model_name": artifact.get("model_name"),
        "metrics": artifact.get("metrics", {}),
        "classification_report": report,
        "confusion_matrix": cm.tolist(),
        "top_confusions": top_confusions[:15],
        "feature_importance": _feature_importance(pipeline, vectorizer),
        "comparison": artifact.get("comparison", []),
        "trained_at": artifact.get("trained_at"),
        "dataset": artifact.get("dataset", {}),
    }

    with open(EVALUATION_PATH, "w", encoding="utf-8") as fh:
        json.dump(evaluation, fh, indent=2)

    print(f"Model: {evaluation['model_name']}")
    print(f"Accuracy: {evaluation['metrics'].get('accuracy', 0) * 100:.2f}%")
    print(f"Evaluation written to {EVALUATION_PATH}")
    return evaluation


if __name__ == "__main__":
    evaluate()
