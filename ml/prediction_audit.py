"""
MediMind 9.4 - disease prediction audit (Phase 1).

Purpose
-------
Measure the DEPLOYED prediction approach honestly on separate training,
validation and test data, and quantify how much a naive random split
overstates performance through duplicate-symptom leakage.

What is measured
----------------
  * accuracy, macro/weighted precision/recall/F1
  * per-disease precision, recall, F1, support, FP and FN counts
  * the full confusion matrix plus the most frequent confusions
  * top-3 accuracy
  * class imbalance (label distribution and near-duplicate labels)
  * false-positive / false-negative examples
  * leakage checks (exact text overlap and identical symptom sets)

Splits
------
PRIMARY (leakage-controlled) 60/20/20:
    rows sharing the same normalized symptom string are kept in ONE split,
    so an identical symptom list can never appear in both train and test.

REFERENCE (project baseline, not leakage-controlled) 80/20 stratified:
    the split used by ``ml/preprocessing.get_splits``; reported only to show
    how much the duplicate text inflates the numbers.

Nothing is promoted. The deployed artifact is NOT scored here, because it was
trained on the random split and therefore saw many of these test rows.

Usage (project root):
    venv/Scripts/python.exe ml/prediction_audit.py
Writes:
    ml/models/prediction_audit_94.json
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    top_k_accuracy_score,
)
from sklearn.model_selection import GroupShuffleSplit, train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import LabelEncoder

_ML_DIR = Path(__file__).resolve().parent
_PROJECT_ROOT = _ML_DIR.parent
for _path in (str(_ML_DIR), str(_PROJECT_ROOT)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from preprocessing import MODELS_DIR, build_vectorizer, load_dataset  # noqa: E402

OUTPUT_PATH = MODELS_DIR / "prediction_audit_94.json"
RANDOM_STATE = 42
EXAMPLES_PER_KIND = 8


def build_model(class_weight=None) -> Pipeline:
    """The deployed model family (TF-IDF + logistic regression)."""
    return Pipeline([
        ("tfidf", build_vectorizer()),
        ("classifier", LogisticRegression(
            max_iter=3000, C=1.0, class_weight=class_weight,
        )),
    ])


def symptom_signature(text: str) -> str:
    """Order-independent identity of a symptom list."""
    return " ".join(sorted({
        token.strip() for token in str(text).split(",") if token.strip()
    }))


def grouped_three_way_split(df: pd.DataFrame):
    """60/20/20 split that never puts one symptom SET in two splits.

    Grouping uses the order-independent symptom signature, so a reordered
    duplicate of the same clinical content cannot cross the split boundary.
    """
    groups = df["symptoms"].map(symptom_signature)
    outer = GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=RANDOM_STATE)
    train_val_idx, test_idx = next(outer.split(df, df["disease"], groups))
    train_val = df.iloc[train_val_idx]
    test = df.iloc[test_idx]

    inner = GroupShuffleSplit(n_splits=1, test_size=0.25, random_state=RANDOM_STATE)
    train_idx, val_idx = next(inner.split(
        train_val, train_val["disease"],
        train_val["symptoms"].map(symptom_signature)))
    return (
        train_val.iloc[train_idx], train_val.iloc[val_idx], test,
    )


def per_disease_report(y_true, y_pred, labels: list[str]) -> list[dict]:
    precision = precision_score(
        y_true, y_pred, labels=labels, average=None, zero_division=0)
    recall = recall_score(
        y_true, y_pred, labels=labels, average=None, zero_division=0)
    f1 = f1_score(y_true, y_pred, labels=labels, average=None, zero_division=0)
    matrix = confusion_matrix(y_true, y_pred, labels=labels)
    rows = []
    for index, label in enumerate(labels):
        support = int(matrix[index, :].sum())
        predicted = int(matrix[:, index].sum())
        true_positives = int(matrix[index, index])
        rows.append({
            "disease": label,
            "support": support,
            "predicted_count": predicted,
            "true_positives": true_positives,
            "false_negatives": support - true_positives,
            "false_positives": predicted - true_positives,
            "precision": round(float(precision[index]), 4),
            "recall": round(float(recall[index]), 4),
            "f1": round(float(f1[index]), 4),
        })
    rows.sort(key=lambda row: (row["f1"], row["support"]))
    return rows


def error_examples(X_test, y_true, y_pred, predicted_proba, labels: list[str]) -> dict:
    false_negatives = []
    false_positives = []
    low_confidence = []
    for text, truth, guess, probs in zip(X_test, y_true, y_pred, predicted_proba):
        confidence = float(np.max(probs))
        if truth != guess:
            row = {
                "symptoms": str(text)[:200],
                "actual": str(truth),
                "predicted": str(guess),
                "confidence": round(confidence, 4),
            }
            if len(false_negatives) < EXAMPLES_PER_KIND:
                false_negatives.append({**row, "kind": "false_negative"})
            if len(false_positives) < EXAMPLES_PER_KIND:
                false_positives.append({**row, "kind": "false_positive"})
        elif confidence < 0.5 and len(low_confidence) < EXAMPLES_PER_KIND:
            low_confidence.append({
                "symptoms": str(text)[:200],
                "actual": str(truth),
                "predicted": str(guess),
                "confidence": round(confidence, 4),
                "kind": "correct_but_low_confidence",
            })
    return {
        "false_negatives": false_negatives,
        "false_positives": false_positives,
        "low_confidence_correct": low_confidence,
    }


def evaluate_split(model: Pipeline, X_test, y_test, labels: list[str],
                   label_encoder: LabelEncoder) -> dict:
    y_true_idx = label_encoder.transform(y_test)
    y_pred_idx = model.predict(X_test)
    y_pred = label_encoder.inverse_transform(y_pred_idx)
    probabilities = model.predict_proba(X_test)

    matrix = confusion_matrix(y_true_idx, y_pred_idx, labels=list(range(len(labels))))
    confusions = []
    for true_idx in range(len(labels)):
        for pred_idx in range(len(labels)):
            if true_idx == pred_idx:
                continue
            count = int(matrix[true_idx, pred_idx])
            if count:
                confusions.append({
                    "actual": labels[true_idx],
                    "predicted": labels[pred_idx],
                    "count": count,
                })
    confusions.sort(key=lambda row: -row["count"])

    return {
        "rows": int(len(y_test)),
        "accuracy": round(float(accuracy_score(y_true_idx, y_pred_idx)), 4),
        "precision_macro": round(float(precision_score(
            y_true_idx, y_pred_idx, average="macro", zero_division=0)), 4),
        "recall_macro": round(float(recall_score(
            y_true_idx, y_pred_idx, average="macro", zero_division=0)), 4),
        "f1_macro": round(float(f1_score(
            y_true_idx, y_pred_idx, average="macro", zero_division=0)), 4),
        "precision_weighted": round(float(precision_score(
            y_true_idx, y_pred_idx, average="weighted", zero_division=0)), 4),
        "recall_weighted": round(float(recall_score(
            y_true_idx, y_pred_idx, average="weighted", zero_division=0)), 4),
        "f1_weighted": round(float(f1_score(
            y_true_idx, y_pred_idx, average="weighted", zero_division=0)), 4),
        "top3_accuracy": round(float(top_k_accuracy_score(
            y_true_idx, probabilities, k=3, labels=list(range(len(labels))))), 4),
        "total_errors": int((y_true_idx != y_pred_idx).sum()),
        "false_negative_rate": round(float(
            (y_true_idx != y_pred_idx).sum() / max(1, len(y_true_idx))), 4),
        "per_disease": per_disease_report(
            y_test, y_pred, labels),
        "confusion_matrix": {
            "labels": labels,
            "matrix": matrix.tolist(),
        },
        "top_confusions": confusions[:15],
        "examples": error_examples(
            X_test, y_test.values, y_pred, probabilities, labels),
    }


def leakage_checks(df: pd.DataFrame, splits: tuple) -> dict:
    train, val, test = splits

    def signatures(frame: pd.DataFrame) -> set[str]:
        return {symptom_signature(text) for text in frame["symptoms"]}

    train_text, val_text, test_text = (
        set(train["symptoms"]), set(val["symptoms"]), set(test["symptoms"]))
    train_sig, val_sig, test_sig = (
        signatures(train), signatures(val), signatures(test))

    return {
        "split_strategy": (
            "GroupShuffleSplit on the normalized symptom string: every "
            "identical symptom list belongs to exactly one split."
        ),
        "exact_text_overlap_train_test": len(train_text & test_text),
        "exact_text_overlap_train_val": len(train_text & val_text),
        "exact_text_overlap_val_test": len(val_text & test_text),
        "symptom_set_overlap_train_test": len(train_sig & test_sig),
        "duplicate_label_note": (
            "The dataset contains near-duplicate disease labels (for example "
            "'Urinary Infection' and 'Urinary Tract Infection'); these are "
            "distinct classes to the model, so some errors are label-taxonomy "
            "errors rather than true clinical mistakes."
        ),
        "group_integrity_ok": (
            len(train_text & test_text) == 0
            and len(train_text & val_text) == 0
            and len(val_text & test_text) == 0
        ),
    }


def class_balance(df: pd.DataFrame) -> dict:
    counts = df["disease"].value_counts()
    return {
        "classes": int(counts.size),
        "rows": int(len(df)),
        "min_class_rows": int(counts.min()),
        "max_class_rows": int(counts.max()),
        "mean_class_rows": round(float(counts.mean()), 2),
        "imbalance_ratio_max_min": round(float(counts.max() / counts.min()), 2),
        "note": (
            "This dataset is close to class-balanced by construction. The "
            "more important imbalance is label granularity: several labels "
            "describe the same clinical picture, so a model can be 'wrong' "
            "only at the label level."
        ),
    }


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    df = load_dataset().reset_index(drop=True)
    print(f"dataset rows={len(df)} classes={df['disease'].nunique()}")

    train, val, test = grouped_three_way_split(df)
    train = train.reset_index(drop=True)
    val = val.reset_index(drop=True)
    test = test.reset_index(drop=True)
    print(f"grouped split train={len(train)} val={len(val)} test={len(test)}")

    label_encoder = LabelEncoder().fit(df["disease"])
    labels = list(label_encoder.classes_)

    candidates = {
        "logistic_regression": build_model(),
        "balanced_logistic_regression": build_model(class_weight="balanced"),
    }
    validation = {}
    for name, model in candidates.items():
        print(f"fitting {name} on train ...", flush=True)
        model.fit(train["symptoms"], label_encoder.transform(train["disease"]))
        y_val_pred = model.predict(val["symptoms"])
        validation[name] = {
            "f1_macro": round(float(f1_score(
                label_encoder.transform(val["disease"]), y_val_pred,
                average="macro", zero_division=0)), 4),
            "accuracy": round(float(accuracy_score(
                label_encoder.transform(val["disease"]), y_val_pred)), 4),
        }
        print(f"  validation {validation[name]}")

    selected = max(validation, key=lambda key: validation[key]["f1_macro"])
    model = candidates[selected]
    print(f"selected on validation macro-F1: {selected}")

    test_metrics = evaluate_split(
        model, test["symptoms"], test["disease"], labels, label_encoder)

    # Reference: the project's original random split, same model family.
    X_train, X_test, y_train, y_test = train_test_split(
        df["symptoms"], df["disease"], test_size=0.2,
        random_state=RANDOM_STATE, stratify=df["disease"])
    reference = build_model()
    reference.fit(X_train, label_encoder.transform(y_train))
    reference_metrics = evaluate_split(
        reference, X_test, y_test, labels, label_encoder)

    weak = [
        {key: row[key] for key in
         ("disease", "f1", "precision", "recall", "support", "false_negatives")}
        for row in test_metrics["per_disease"] if row["f1"] < 0.8
    ]
    strong = [
        {key: row[key] for key in ("disease", "f1", "precision", "recall", "support")}
        for row in sorted(test_metrics["per_disease"], key=lambda row: -row["f1"])[:10]
    ]
# Labels whose token set contains another label's tokens are likely the
    # same clinical picture at a different granularity (e.g. "Urinary
    # Infection" vs "Urinary Tract Infection"). This is a heuristic, not
    # proof of a duplicate; the pairs are reported for review.
    label_tokens = {label: set(label.lower().split()) for label in labels}
    label_duplicates = []
    for first in labels:
        for second in labels:
            if first >= second:
                continue
            left, right = label_tokens[first], label_tokens[second]
            if left < right or right < left:
                label_duplicates.append([first, second])

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "audit_version": "prediction-audit-9.4",
        "dataset": {
            "path": "ml/dataset/symptoms_disease.csv",
            "rows_after_cleaning": int(len(df)),
            "classes": int(len(labels)),
            "source_note": (
                "Synthetic/augmented symptom-disease table. Metrics describe "
                "performance on this dataset only - they are NOT clinical "
                "diagnostic accuracy."
            ),
        },
        "splits": {
            "primary": {
                "strategy": (
                    "Leakage-controlled grouped 60/20/20: train=%d, "
                    "validation=%d, test=%d" % (len(train), len(val), len(test))
                ),
                "train_rows": int(len(train)),
                "validation_rows": int(len(val)),
                "test_rows": int(len(test)),
            },
            "reference_random_split": {
                "strategy": "train_test_split(test_size=0.2, stratify=y, random_state=42)",
                "train_rows": int(len(X_train)),
                "test_rows": int(len(X_test)),
                "purpose": (
                    "Shows the optimism introduced when identical symptom "
                    "strings appear in both train and test (the deployed "
                    "artifact's training conditions)."
                ),
            },
        },
        "model_selection": {
            "candidates": validation,
            "selected_on_validation": selected,
            "selection_metric": "macro_f1",
            "test_set_used_for_selection": False,
        },
        "leakage": leakage_checks(df, (train, val, test)),
        "class_balance": class_balance(df),
        "label_taxonomy_duplicates": [list(group) for group in label_duplicates],
        "test_results": test_metrics,
        "reference_results": reference_metrics,
        "optimism_from_random_split": {
            "accuracy_difference": round(
                reference_metrics["accuracy"] - test_metrics["accuracy"], 4),
            "f1_macro_difference": round(
                reference_metrics["f1_macro"] - test_metrics["f1_macro"], 4),
            "interpretation": (
                "A positive difference means the random-split score is higher "
                "because identical symptom lists were present during training."
            ),
        },
        "weak_diseases": weak,
        "strong_diseases": strong,
        "false_negative_summary": {
            "total_errors": test_metrics["total_errors"],
            "error_rate": test_metrics["false_negative_rate"],
            "note": (
                "In a multiclass audit every error is simultaneously a false "
                "negative for the true label and a false positive for the "
                "predicted label; per-disease counts are in 'per_disease'."
            ),
        },
        "deployed_artifact": {
            "scored": False,
            "reason": (
                "ml/models/disease_model.pkl was trained on the random split, "
                "so scoring it on this test set would leak training rows. The "
                "audited model is a fresh fit of the same algorithm family on "
                "the leakage-controlled training split."
            ),
        },
        "recommendation": {
            "change_deployed_algorithm": False,
            "reason": (
                "The audit measures the existing approach; no evidence here "
                "justifies replacing it. Any change must be validated "
                "prospectively and reviewed clinically."
            ),
        },
        "limitations": [
            "One synthetic dataset; no external or prospective validation.",
            "No patient-level grouping is possible: the dataset has no patient history, so rows may still describe the same patient.",
            "Disease labels overlap clinically, so some 'errors' are taxonomy artifacts.",
            "Top-3 accuracy on 66 classes is a ranking aid, not diagnostic certainty.",
        ],
    }

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(OUTPUT_PATH, "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)

    print("\n--- results ---")
    print(f"grouped test accuracy={test_metrics['accuracy']} "
          f"f1_macro={test_metrics['f1_macro']} top3={test_metrics['top3_accuracy']}")
    print(f"random-split reference accuracy={reference_metrics['accuracy']} "
          f"f1_macro={reference_metrics['f1_macro']}")
    print(f"weak diseases (<0.80 F1): {len(weak)}")
    print(f"wrote {OUTPUT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
