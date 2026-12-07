"""
MediMind ML - model training and persistence.

Trains four candidate classifiers on the symptoms-disease dataset:
    Decision Tree, Random Forest, SVM (linear), Naive Bayes

All models share the same TF-IDF text featurisation so their metrics are
directly comparable. The best model (by macro-F1) is selected automatically
and persisted together with its label encoder and evaluation metadata:

    ml/models/disease_model.pkl   ->  {
        "model":            fitted sklearn Pipeline,
        "label_encoder":    fitted LabelEncoder,
        "model_name":       str,
        "classes":          [disease names],
        "metrics":          {accuracy, precision, recall, f1},
        "comparison":       [{model, accuracy, precision, recall, f1}, ...],
        "trained_at":       ISO timestamp,
        "dataset":          inspection stats,
        "sklearn_version":  str,
    }

Usage (from project root):   python ml/train.py
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone

import joblib
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score, precision_score, recall_score
from sklearn.naive_bayes import MultinomialNB
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import LabelEncoder
from sklearn.svm import LinearSVC
from sklearn.tree import DecisionTreeClassifier

try:  # works both as a script inside ml/ and as a package module
    from preprocessing import (
        COMPARISON_PATH,
        EVALUATION_PATH,
        MODELS_DIR,
        MODEL_PATH,
        build_vectorizer,
        get_splits,
        inspect_dataset,
        load_dataset,
    )
except ImportError:  # pragma: no cover
    from ml.preprocessing import (  # type: ignore
        COMPARISON_PATH,
        EVALUATION_PATH,
        MODELS_DIR,
        MODEL_PATH,
        build_vectorizer,
        get_splits,
        inspect_dataset,
        load_dataset,
    )

# ------------------------------------------------------------------
# Candidate models
# ------------------------------------------------------------------


def build_candidates() -> dict[str, Pipeline]:
    """Build the candidate model pipelines sharing one TF-IDF scheme."""
    return {
        "decision_tree": Pipeline([
            ("tfidf", build_vectorizer()),
            ("classifier", DecisionTreeClassifier(
                random_state=42,
                max_depth=None,
                min_samples_leaf=2,
            )),
        ]),
        "random_forest": Pipeline([
            ("tfidf", build_vectorizer()),
            ("classifier", RandomForestClassifier(
                random_state=42,
                n_estimators=200,
                n_jobs=-1,
            )),
        ]),
        "svm": Pipeline([
            ("tfidf", build_vectorizer()),
            ("classifier", LinearSVC(random_state=42, C=1.0)),
        ]),
        "naive_bayes": Pipeline([
            ("tfidf", build_vectorizer()),
            ("classifier", MultinomialNB()),
        ]),
        # Logistic Regression is included as a well-calibrated probability
        # baseline; it is also the default fallback when no probability
        # capable model is the overall winner.
        "logistic_regression": Pipeline([
            ("tfidf", build_vectorizer()),
            ("classifier", LogisticRegression(max_iter=2000, C=1.0)),
        ]),
    }


def supports_predict_proba(model: Pipeline) -> bool:
    """True if the final estimator exposes predict_proba."""
    return hasattr(model.named_steps["classifier"], "predict_proba")


# ------------------------------------------------------------------
# Evaluation helper shared by train/evaluate
# ------------------------------------------------------------------


def evaluate_classifier(pipeline: Pipeline, X_test, y_test, labels) -> dict:
    """Compute accuracy / precision / recall / F1 (macro-averaged)."""
    y_pred = pipeline.predict(X_test)
    return {
        "accuracy": float(accuracy_score(y_test, y_pred)),
        "precision": float(precision_score(y_test, y_pred, average="macro", zero_division=0)),
        "recall": float(recall_score(y_test, y_pred, average="macro", zero_division=0)),
        "f1": float(f1_score(y_test, y_pred, average="macro", zero_division=0)),
    }


# ------------------------------------------------------------------
# Main training routine
# ------------------------------------------------------------------


def train() -> dict:
    """Train all candidates, select the best, and persist the artifact."""
    df = load_dataset()
    dataset_stats = inspect_dataset(df)
    X_train, X_test, y_train, y_test = get_splits(df)

    # Encode target labels once and reuse the fitted encoder everywhere
    label_encoder = LabelEncoder()
    y_train_enc = label_encoder.fit_transform(y_train)
    y_test_enc = label_encoder.transform(y_test)
    ordered_labels = label_encoder.classes_

    comparison = []
    results = {}

    for name, pipeline in build_candidates().items():
        start = time.perf_counter()
        pipeline.fit(X_train, y_train_enc)
        elapsed = time.perf_counter() - start

        metrics = evaluate_classifier(pipeline, X_test, y_test_enc, ordered_labels)
        comparison.append({"model": name, "train_seconds": round(elapsed, 2), **metrics})
        results[name] = pipeline
        print(f"{name:<22} acc={metrics['accuracy']:.4f}  f1={metrics['f1']:.4f}  ({elapsed:.1f}s)")

    comparison.sort(key=lambda r: r["f1"], reverse=True)
    best_name = comparison[0]["model"]
    best_pipeline = results[best_name]

    artifact = {
        "model": best_pipeline,
        "label_encoder": label_encoder,
        "model_name": best_name,
        "classes": ordered_labels.tolist(),
        "metrics": {k: v for k, v in comparison[0].items() if k not in ("model", "train_seconds")},
        "comparison": comparison,
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "dataset": dataset_stats,
        "sklearn_version": __import__("sklearn").__version__,
    }

    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    joblib.dump(artifact, MODEL_PATH)

    with open(COMPARISON_PATH, "w", encoding="utf-8") as fh:
        json.dump(comparison, fh, indent=2)

    print(f"\nBest model: {best_name}")
    print(f"Saved artifact to {MODEL_PATH}")
    return artifact


if __name__ == "__main__":
    train()
