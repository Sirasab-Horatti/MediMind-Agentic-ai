"""
MediMind 9.1 - independent model evaluation suite (Phase 6).

Purpose
-------
Compare the DEPLOYED model family against candidate improvements under
IDENTICAL evaluation conditions, and record the evidence. Nothing is
promoted: ``promotion`` is always left as ``"none"``. A replacement only
happens through a deliberate, reviewed change.

What is measured
----------------
  * accuracy, macro/weighted precision/recall/F1
  * top-3 accuracy
  * expected calibration error (ECE) + multiclass Brier score
  * per-class F1 and the worst classes
  * the most frequent confusion pairs
  * leakage/duplicate checks between train and test
  * coverage of dataset labels in the curated disease knowledge base

Identical conditions
--------------------
Every model is fitted on the SAME stratified train split (sklearn
``train_test_split``, random_state=42, test_size=0.2 - the project's shared
``get_splits``) and evaluated ONLY on the held-out test split. The
deployed artifact is additionally scored as-is for reference.

Usage (project root):
    venv/Scripts/python.exe ml/evaluation_suite.py
Writes:
    ml/models/evaluation_suite.json
"""

from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from sklearn.calibration import CalibratedClassifierCV
from sklearn.linear_model import LogisticRegression, SGDClassifier
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    top_k_accuracy_score,
)
from sklearn.naive_bayes import ComplementNB
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import LabelEncoder
from sklearn.svm import LinearSVC

_ML_DIR = Path(__file__).resolve().parent
_PROJECT_ROOT = _ML_DIR.parent
for _path in (str(_ML_DIR), str(_PROJECT_ROOT)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from preprocessing import (  # noqa: E402
    MODELS_DIR,
    MODEL_PATH,
    build_vectorizer,
    get_splits,
    load_dataset,
)

OUTPUT_PATH = MODELS_DIR / "evaluation_suite.json"
N_BINS = 10


# ----------------------------------------------------------------------
# Candidate models (same TF-IDF scheme as training)
# ----------------------------------------------------------------------

def build_candidates() -> dict[str, Pipeline]:
    return {
        # Reproduction of the training baseline family.
        "baseline_logistic_regression": Pipeline([
            ("tfidf", build_vectorizer()),
            ("classifier", LogisticRegression(max_iter=2000, C=1.0)),
        ]),
        # Class-balanced logistic regression: helps under-represented
        # diseases without touching the feature space.
        "balanced_logistic_regression": Pipeline([
            ("tfidf", build_vectorizer()),
            ("classifier", LogisticRegression(
                max_iter=3000, C=1.0, class_weight="balanced")),
        ]),
        # Margin-based SVM with real probability estimates.
        "calibrated_linear_svc": Pipeline([
            ("tfidf", build_vectorizer()),
            ("classifier", CalibratedClassifierCV(LinearSVC(random_state=42, C=1.0), cv=3)),
        ]),
        # Strong sparse-text baseline.
        "complement_naive_bayes": Pipeline([
            ("tfidf", build_vectorizer()),
            ("classifier", ComplementNB()),
        ]),
        # Linear model with a different optimisation objective.
        "sgd_log_loss": Pipeline([
            ("tfidf", build_vectorizer()),
            ("classifier", SGDClassifier(
                loss="log_loss", random_state=42, max_iter=3000)),
        ]),
    }


# ----------------------------------------------------------------------
# Metrics
# ----------------------------------------------------------------------

def _probabilities(pipeline: Pipeline, X) -> np.ndarray | None:
    if hasattr(pipeline, "predict_proba"):
        try:
            return np.asarray(pipeline.predict_proba(X))
        except Exception:
            return None
    return None


def _decision_scores(pipeline: Pipeline, X) -> np.ndarray | None:
    if hasattr(pipeline, "decision_function"):
        try:
            scores = np.asarray(pipeline.decision_function(X))
            return scores
        except Exception:
            return None
    return None


def _softmax(scores: np.ndarray) -> np.ndarray:
    if scores.ndim == 1:
        scores = np.vstack([-scores, scores]).T
    shifted = scores - scores.max(axis=1, keepdims=True)
    exp = np.exp(shifted)
    return exp / exp.sum(axis=1, keepdims=True)


def _ece(confidences: np.ndarray, correct: np.ndarray) -> float | None:
    if len(confidences) == 0:
        return None
    bins = np.linspace(0.0, 1.0, N_BINS + 1)
    total = 0.0
    for low, high in zip(bins[:-1], bins[1:]):
        mask = (confidences > low) & (confidences <= high)
        if not mask.any():
            continue
        gap = abs(correct[mask].mean() - confidences[mask].mean())
        total += gap * mask.mean()
    return round(float(total), 4)


def _brier(probs: np.ndarray, y_true_idx: np.ndarray, n_classes: int) -> float | None:
    if probs is None:
        return None
    onehot = np.zeros((len(y_true_idx), n_classes))
    onehot[np.arange(len(y_true_idx)), y_true_idx] = 1.0
    return round(float(((probs - onehot) ** 2).sum(axis=1).mean()), 4)


def _top_k(probs: np.ndarray | None, scores: np.ndarray | None,
           y_true_idx: np.ndarray, k: int) -> float | None:
    try:
        if probs is not None:
            return round(float(top_k_accuracy_score(
                y_true_idx, probs, k=k, labels=list(range(probs.shape[1])))), 4)
        if scores is not None:
            return round(float(top_k_accuracy_score(
                y_true_idx, scores, k=k, labels=list(range(scores.shape[1])))), 4)
    except Exception:
        return None
    return None


def evaluate(pipeline: Pipeline, X_test, y_test_idx: np.ndarray, labels: list[str]) -> dict:
    started = time.time()
    y_pred_idx = pipeline.predict(X_test)
    y_pred = np.asarray(labels)[y_pred_idx]

    probs = _probabilities(pipeline, X_test)
    scores = None if probs is not None else _decision_scores(pipeline, X_test)
    if probs is None and scores is not None:
        probs_for_metrics = _softmax(scores)
    else:
        probs_for_metrics = probs

    correct = (y_pred_idx == y_test_idx).astype(float)
    confidences = None
    if probs is not None:
        confidences = probs.max(axis=1)

    per_class_f1 = f1_score(
        y_test_idx, y_pred_idx, labels=list(range(len(labels))),
        average=None, zero_division=0,
    )
    per_class = sorted(
        (
            {"label": labels[i], "f1": round(float(per_class_f1[i]), 4),
             "support": int((y_test_idx == i).sum())}
            for i in range(len(labels))
        ),
        key=lambda row: row["f1"],
    )

    matrix = confusion_matrix(y_test_idx, y_pred_idx, labels=list(range(len(labels))))
    confusions = []
    for true_idx in range(len(labels)):
        for pred_idx in range(len(labels)):
            if true_idx == pred_idx:
                continue
            count = int(matrix[true_idx, pred_idx])
            if count:
                confusions.append({
                    "true": labels[true_idx],
                    "predicted": labels[pred_idx],
                    "count": count,
                })
    confusions.sort(key=lambda row: -row["count"])

    return {
        "model_name": type(pipeline.named_steps["classifier"]).__name__,
        "accuracy": round(float(accuracy_score(y_test_idx, y_pred_idx)), 4),
        "precision_macro": round(float(precision_score(
            y_test_idx, y_pred_idx, average="macro", zero_division=0)), 4),
        "recall_macro": round(float(recall_score(
            y_test_idx, y_pred_idx, average="macro", zero_division=0)), 4),
        "f1_macro": round(float(f1_score(
            y_test_idx, y_pred_idx, average="macro", zero_division=0)), 4),
        "precision_weighted": round(float(precision_score(
            y_test_idx, y_pred_idx, average="weighted", zero_division=0)), 4),
        "recall_weighted": round(float(recall_score(
            y_test_idx, y_pred_idx, average="weighted", zero_division=0)), 4),
        "f1_weighted": round(float(f1_score(
            y_test_idx, y_pred_idx, average="weighted", zero_division=0)), 4),
        "top3_accuracy": _top_k(probs, scores, y_test_idx, 3),
        "ece_top1": _ece(confidences, correct) if confidences is not None else None,
        "brier_multiclass": _brier(probs_for_metrics, y_test_idx, len(labels)),
        "calibration_note": (
            "Probabilities are the model's own; ECE/Brier measure calibration "
            "on this held-out split only - they are NOT clinical probabilities."
        ),
        "per_class_worst": per_class[:10],
        "per_class_best": per_class[-5:],
        "top_confusions": confusions[:10],
        "train_seconds": round(time.time() - started, 2),
    }


# ----------------------------------------------------------------------
# Leakage / duplicate checks
# ----------------------------------------------------------------------

def leakage_report(X_train, X_test, y_train, y_test) -> dict:
    train_text = set(X_train)
    overlapping_rows = int(sum(1 for text in X_test if text in train_text))
    duplicated_test = int(X_test.duplicated().sum())
    return {
        "exact_text_overlap_train_test": overlapping_rows,
        "test_rows_with_text_seen_in_train": overlapping_rows,
        "internal_duplicate_test_rows": duplicated_test,
        "verdict": (
            "WARNING: identical symptom strings appear in both splits; "
            "reported metrics may be optimistic."
            if overlapping_rows > 0 else
            "No exact symptom text overlap between train and test."
        ),
    }


def knowledge_label_coverage(labels: list[str]) -> dict:
    """How many dataset labels resolve to a curated disease (honest count)."""
    try:
        from backend.database.connection import SessionLocal
        from backend.services.clinical_intelligence import DATASET_LABEL_MAP
        from backend.database.tables import Disease

        with SessionLocal() as db:
            names = {row.canonical_name.lower() for row in db.query(Disease).all()}
        mapped, unmapped = [], []
        for label in labels:
            target = DATASET_LABEL_MAP.get(label.lower())
            if target and target.lower() in names:
                mapped.append(label)
            elif label.lower() in names:
                mapped.append(label)
            else:
                unmapped.append(label)
        return {
            "dataset_labels": len(labels),
            "resolved_to_curated_disease": len(mapped),
            "unresolved": len(unmapped),
            "unresolved_labels": unmapped,
            "note": (
                "Only explicit mappings/aliases count as resolved; labels are "
                "never forced onto a disease to inflate coverage."
            ),
        }
    except Exception as exc:  # knowledge coverage is optional metadata
        return {"available": False, "error": str(exc)}


# ----------------------------------------------------------------------
# Main
# ----------------------------------------------------------------------

def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    df = load_dataset()
    X_train, X_test, y_train, y_test = get_splits(df)

    label_encoder = LabelEncoder()
    y_train_idx = label_encoder.fit_transform(y_train)
    y_test_idx = label_encoder.transform(y_test)
    labels = list(label_encoder.classes_)

    print(f"train={len(X_train)} test={len(X_test)} classes={len(labels)}")
    leakage = leakage_report(X_train, X_test, y_train, y_test)
    print("leakage:", leakage["verdict"])

    results: dict[str, dict] = {}
    for name, pipeline in build_candidates().items():
        print(f"fitting {name} ...", flush=True)
        pipeline.fit(X_train, y_train_idx)
        metrics = evaluate(pipeline, X_test, y_test_idx, labels)
        metrics["model_key"] = name
        results[name] = metrics
        print(f"  accuracy={metrics['accuracy']} f1_macro={metrics['f1_macro']} "
              f"top3={metrics['top3_accuracy']} ece={metrics['ece_top1']}")

    # Deployed artifact scored under the same test split (reference only).
    deployed = None
    if MODEL_PATH.exists():
        try:
            import joblib

            artifact = joblib.load(MODEL_PATH)
            deployed_model = artifact["model"]
            deployed_encoder = artifact["label_encoder"]
            y_pred_idx = deployed_model.predict(X_test)
            y_pred = np.asarray(deployed_encoder.classes_)[y_pred_idx]
            deployed = {
                "model_name": artifact.get("model_name"),
                "trained_at": artifact.get("trained_at"),
                "artifact_metrics": artifact.get("metrics"),
                "test_accuracy": round(float(accuracy_score(y_test, y_pred)), 4),
                "test_f1_macro": round(float(f1_score(
                    y_test, y_pred, average="macro", zero_division=0)), 4),
                "note": (
                    "The artifact was trained on the 80% split used here, so it "
                    "had the same training data as the candidates; it is NOT "
                    "refitted and is reported for reference only."
                ),
            }
        except Exception as exc:
            deployed = {"available": False, "error": str(exc)}

    ranked = sorted(results.values(), key=lambda row: -row["f1_macro"])
    best = ranked[0]

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "suite_version": "evaluation-suite-9.1",
        "dataset": {
            "rows": int(len(df)),
            "classes": len(labels),
            "train_rows": int(len(X_train)),
            "test_rows": int(len(X_test)),
            "split": "train_test_split(test_size=0.2, random_state=42, stratify=y)",
        },
        "identical_conditions": (
            "All candidate pipelines are fitted on the same stratified train "
            "split and scored on the same held-out test split, using the same "
            "TF-IDF settings as the training script."
        ),
        "leakage": leakage,
        "models": results,
        "ranking_by_f1_macro": [
            {"model_key": row["model_key"], "f1_macro": row["f1_macro"],
             "accuracy": row["accuracy"], "top3_accuracy": row["top3_accuracy"]}
            for row in ranked
        ],
        "deployed_artifact": deployed,
        "best_candidate": best["model_key"],
        "promotion": {
            "promoted": False,
            "decision": "none",
            "reason": (
                "No model is promoted automatically. Any replacement requires "
                "review of this report plus prospective validation; metrics here "
                "come from a single held-out split."
            ),
        },
        "knowledge_label_coverage": knowledge_label_coverage(labels),
        "limitations": [
            "One synthetic, likely augmented dataset; results do not establish clinical validity.",
            "A single random split - no cross-validation or external validation here.",
            "Dataset labels include near-duplicates that the curated knowledge base may model once.",
            "Calibration metrics are measured on this split only.",
        ],
    }

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(OUTPUT_PATH, "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)
    print(f"\nwrote {OUTPUT_PATH}")
    print("best candidate:", report["best_candidate"], "-> not promoted")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
