"""
MediMind 11.0 - separate ML evaluation with leakage and calibration checks.

The production artifact (ml/models/disease_model.pkl) is NOT modified,
retrained or promoted by this script. It is measured, diagnosed and compared
against a candidate trained on a group-held-out split.

Why a group split
-----------------
The dataset contains repeated symptom strings: the same text can appear with
different labels, and many rows differ only by age/severity. A random row
split therefore lets near-duplicate templates sit in both train and test,
which inflates accuracy. Here the split is grouped by the normalised symptom
string so no symptom pattern is shared between train and test.

Outputs:
    ml/models/ml_evaluation_110.json
    ml/models/disease_model_candidate_11.pkl   (candidate only - NOT active)
    docs/ml-evaluation-11.0.md

These are measurements on a synthetic dataset. They are not clinical
accuracy, sensitivity or specificity for real patients.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
)
from sklearn.model_selection import GroupShuffleSplit
from sklearn.preprocessing import LabelEncoder

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from ml.preprocessing import (  # noqa: E402
    DATASET_PATH,
    MODELS_DIR,
    MODEL_PATH,
    build_vectorizer,
    get_splits,
    load_dataset,
)
from ml.train import build_candidates  # noqa: E402

RANDOM_STATE = 42
TEST_SIZE = 0.2
JSON_PATH = MODELS_DIR / "ml_evaluation_110.json"
CANDIDATE_PATH = MODELS_DIR / "disease_model_candidate_11.pkl"
DOC_PATH = _ROOT / "docs" / "ml-evaluation-11.0.md"

OVERLAP_PAIRS = [
    ("Malaria", "Dengue"),
    ("Malaria", "Typhoid"),
    ("Dengue", "Typhoid"),
    ("Common Cold", "COVID-19"),
    ("Common Cold", "Influenza"),
    ("Bronchitis", "Pneumonia"),
    ("Asthma", "Bronchitis"),
    ("Anxiety Disorder", "Depression"),
]


def dataset_audit() -> dict:
    raw = pd.read_csv(DATASET_PATH)
    clean = load_dataset()
    raw_keys = raw["symptoms"].astype(str).str.lower().str.strip()
    clean_keys = clean["symptoms"].astype(str).str.lower().str.strip()
    label_conflicts = (
        clean.assign(key=clean_keys)
        .groupby("key")["disease"].nunique()
    )
    counts = clean["disease"].value_counts()
    return {
        "raw_records": int(len(raw)),
        "records_after_exact_dedupe": int(len(clean)),
        "disease_classes": int(clean["disease"].nunique()),
        "unique_symptom_strings": int(clean_keys.nunique()),
        "duplicate_symptom_strings": int(clean_keys.duplicated().sum()),
        "symptom_strings_with_multiple_labels": int((label_conflicts > 1).sum()),
        "missing_values": int(clean[["symptoms", "disease"]].isna().sum().sum()),
        "min_class_samples": int(counts.min()),
        "max_class_samples": int(counts.max()),
        "mean_class_samples": round(float(counts.mean()), 2),
        "imbalance_ratio": round(float(counts.max() / max(1, counts.min())), 3),
        "patient_id_present": "patient_id" in raw.columns,
        "unique_patient_ids": int(raw["patient_id"].nunique())
        if "patient_id" in raw.columns else None,
        "patients_with_multiple_rows": int(
            (raw.groupby("patient_id").size() > 1).sum())
        if "patient_id" in raw.columns else None,
        "note": (
            "patient_id is unique per row, so no patient-level train/test leakage "
            "is possible in this file. Duplicate symptom strings and "
            "symptom strings carrying more than one label remain the dominant "
            "source of optimistic metrics."
        ),
    }


def _metrics(y_true, y_pred) -> dict:
    return {
        "accuracy": float(accuracy_score(y_true, y_pred)),
        "precision_macro": float(precision_score(
            y_true, y_pred, average="macro", zero_division=0)),
        "recall_macro": float(recall_score(
            y_true, y_pred, average="macro", zero_division=0)),
        "f1_macro": float(f1_score(
            y_true, y_pred, average="macro", zero_division=0)),
        "f1_weighted": float(f1_score(
            y_true, y_pred, average="weighted", zero_division=0)),
    }


def _calibration(proba: np.ndarray, y_true: np.ndarray, classes: np.ndarray) -> dict:
    """Top-1 confidence calibration: Brier score and 10-bin ECE."""
    top_index = proba.argmax(axis=1)
    confidence = proba.max(axis=1)
    predicted = classes[top_index]
    correct = (predicted == y_true).astype(float)
    brier = float(np.mean((confidence - correct) ** 2))
    bins = np.linspace(0.0, 1.0, 11)
    ece = 0.0
    rows = []
    for low, high in zip(bins[:-1], bins[1:]):
        mask = (confidence > low) & (confidence <= high)
        if not mask.any():
            continue
        bin_confidence = float(confidence[mask].mean())
        bin_accuracy = float(correct[mask].mean())
        weight = float(mask.mean())
        ece += weight * abs(bin_accuracy - bin_confidence)
        rows.append({
            "bin": f"{low:.1f}-{high:.1f}",
            "count": int(mask.sum()),
            "mean_confidence": round(bin_confidence, 4),
            "accuracy": round(bin_accuracy, 4),
        })
    return {
        "brier_score": round(brier, 5),
        "expected_calibration_error": round(ece, 5),
        "bins": rows,
        "note": "Top-1 confidence calibration on the group-held-out split.",
    }


def _top_confusions(y_true, y_pred, limit: int = 15) -> list[list]:
    labels = sorted(set(y_true) | set(y_pred))
    cm = confusion_matrix(y_true, y_pred, labels=labels)
    rows = []
    for i, true_label in enumerate(labels):
        for j, predicted_label in enumerate(labels):
            if i != j and cm[i, j] > 0:
                rows.append([true_label, predicted_label, int(cm[i, j])])
    rows.sort(key=lambda row: row[2], reverse=True)
    return rows[:limit]


def _overlap_analysis(y_true, y_pred) -> list[dict]:
    output = []
    for left, right in OVERLAP_PAIRS:
        mask = np.isin(y_true, [left, right])
        if not mask.any():
            continue
        actual = np.asarray(y_true)[mask]
        predicted = np.asarray(y_pred)[mask]
        output.append({
            "pair": [left, right],
            "rows": int(mask.sum()),
            f"{left}_predicted_as_{right}": int(
                ((actual == left) & (predicted == right)).sum()),
            f"{right}_predicted_as_{left}": int(
                ((actual == right) & (predicted == left)).sum()),
            "combined_accuracy": round(float((actual == predicted).mean()), 4),
        })
    return output


def evaluate() -> dict:
    audit = dataset_audit()
    clean = load_dataset()
    clean = clean.assign(key=clean["symptoms"].astype(str).str.lower().str.strip())

    # The official split, kept only to reproduce the stored metric.
    _, X_test_official, _, y_test_official = get_splits(clean.drop(columns=["key"]))
    official_overlap = int(
        X_test_official.isin(set(get_splits(clean.drop(columns=["key"]))[0])).sum())

    splitter = GroupShuffleSplit(
        n_splits=1, test_size=TEST_SIZE, random_state=RANDOM_STATE)
    train_index, test_index = next(
        splitter.split(clean, groups=clean["key"]))
    train = clean.iloc[train_index]
    test = clean.iloc[test_index]

    artifact = joblib.load(MODEL_PATH)
    baseline = artifact["model"]
    label_encoder = artifact["label_encoder"]
    classes = label_encoder.classes_

    baseline_pred = baseline.predict(test["symptoms"])
    baseline_pred_labels = label_encoder.inverse_transform(baseline_pred)
    baseline_metrics = _metrics(test["disease"], baseline_pred_labels)
    baseline_report = classification_report(
        test["disease"], baseline_pred_labels, labels=classes,
        zero_division=0, output_dict=True)

    baseline_calibration = None
    if hasattr(baseline.named_steps["classifier"], "predict_proba"):
        proba = baseline.predict_proba(test["symptoms"])
        baseline_calibration = _calibration(proba, test["disease"].to_numpy(), classes)

    # Candidate: same algorithm family as the active artifact, trained only on
    # the group-held-out training partition. It is saved separately and is
    # NEVER promoted by this script.
    candidate_name = artifact.get("model_name", "logistic_regression")
    candidates = build_candidates()
    if candidate_name not in candidates:
        candidate_name = "logistic_regression"
    candidate = candidates[candidate_name]
    candidate_encoder = LabelEncoder()
    y_train = candidate_encoder.fit_transform(train["disease"])
    candidate.fit(train["symptoms"], y_train)
    candidate_pred = candidate.predict(test["symptoms"])
    candidate_pred_labels = candidate_encoder.inverse_transform(candidate_pred)
    candidate_metrics = _metrics(test["disease"], candidate_pred_labels)
    candidate_report = classification_report(
        test["disease"], candidate_pred_labels,
        labels=candidate_encoder.classes_, zero_division=0, output_dict=True)

    candidate_calibration = None
    if hasattr(candidate.named_steps["classifier"], "predict_proba"):
        proba = candidate.predict_proba(test["symptoms"])
        candidate_calibration = _calibration(
            proba, test["disease"].to_numpy(), candidate_encoder.classes_)

    improvement = (
        candidate_metrics["f1_macro"] - baseline_metrics["f1_macro"])

    # Promotion is deliberately blocked: a synthetic dataset and a different
    # split cannot establish real-world superiority, and the baseline's score
    # on this split is optimistic because it saw the same data in training.
    promote = False
    decision = (
        "Candidate NOT promoted. The active artifact is unchanged and remains "
        "available for rollback by definition. A synthetic dataset with repeated "
        "symptom templates cannot establish real-world superiority, and the "
        "baseline's group-split score is optimistic because the active model was "
        "trained on all rows. Promotion would require de-identified clinical data "
        "with a patient-level split and prospective validation."
    )

    joblib.dump({
        "model": candidate,
        "label_encoder": candidate_encoder,
        "model_name": candidate_name,
        "classes": candidate_encoder.classes_.tolist(),
        "metrics": candidate_metrics,
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "dataset": audit,
        "split": "group-held-out by symptom string",
        "status": "CANDIDATE_NOT_ACTIVE",
    }, CANDIDATE_PATH)

    result = {
        "version": "11.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "active_artifact": {
            "path": str(MODEL_PATH),
            "model_name": artifact.get("model_name"),
            "trained_at": artifact.get("trained_at"),
            "stored_metrics": artifact.get("metrics", {}),
            "status": "ACTIVE_UNCHANGED",
        },
        "dataset": audit,
        "splits": {
            "official_random_split": {
                "test_rows": int(len(y_test_official)),
                "note": (
                    "Rows whose symptom string also appears in the training "
                    "partition: "
                    f"{official_overlap}. Random row splitting permits this."
                ),
            },
            "group_held_out_split": {
                "train_rows": int(len(train)),
                "test_rows": int(len(test)),
                "shared_symptom_strings": int(
                    len(set(train["key"]) & set(test["key"]))),
                "note": (
                    "Grouped by normalised symptom string, so no symptom pattern "
                    "is shared between train and test."
                ),
            },
        },
        "baseline_on_group_split": {
            "metrics": baseline_metrics,
            "per_class": baseline_report,
            "calibration": baseline_calibration,
            "top_confusions": _top_confusions(
                test["disease"], baseline_pred_labels),
            "overlap_analysis": _overlap_analysis(
                test["disease"].to_numpy(), baseline_pred_labels),
        },
        "candidate_on_group_split": {
            "model_name": candidate_name,
            "artifact_path": str(CANDIDATE_PATH),
            "metrics": candidate_metrics,
            "per_class": candidate_report,
            "calibration": candidate_calibration,
            "top_confusions": _top_confusions(
                test["disease"], candidate_pred_labels),
            "overlap_analysis": _overlap_analysis(
                test["disease"].to_numpy(), candidate_pred_labels),
        },
        "comparison": {
            "macro_f1_delta_candidate_minus_baseline": round(improvement, 5),
            "promoted": promote,
            "decision": decision,
        },
        "limitations": [
            "Synthetic dataset; no real patient records.",
            "Repeated symptom templates and 69 symptom strings carrying more "
            "than one label remain in the data.",
            "No prospective or retrospective clinical validation.",
            "No patient-level identifiers that would allow a patient-level split; "
            "the split here is by symptom pattern instead.",
            "Metrics describe behaviour on this dataset, not clinical accuracy, "
            "sensitivity or specificity.",
        ],
    }

    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    JSON_PATH.write_text(json.dumps(result, indent=2), encoding="utf-8")
    DOC_PATH.parent.mkdir(parents=True, exist_ok=True)
    DOC_PATH.write_text(to_markdown(result), encoding="utf-8")
    print(f"Wrote {JSON_PATH} and {DOC_PATH}")
    print(json.dumps({
        "baseline_f1_macro": round(baseline_metrics["f1_macro"], 4),
        "candidate_f1_macro": round(candidate_metrics["f1_macro"], 4),
        "delta": round(improvement, 4),
        "promoted": promote,
    }, indent=2))
    return result


def to_markdown(result: dict) -> str:
    audit = result["dataset"]
    base = result["baseline_on_group_split"]
    cand = result["candidate_on_group_split"]
    lines = [
        "# MediMind 11.0 — separate ML evaluation",
        "",
        "The production artifact is unchanged. Nothing in this report is a",
        "clinical accuracy claim: the dataset is synthetic and contains repeated",
        "symptom templates.",
        "",
        "## Dataset audit",
        "",
        "| Metric | Value |",
        "| --- | --- |",
    ]
    for key, value in audit.items():
        if key == "note":
            continue
        lines.append(f"| {key.replace('_', ' ')} | {value} |")
    lines += [
        "",
        f"> {audit['note']}",
        "",
        "## Splits",
        "",
        f"- Group-held-out train/test: **{result['splits']['group_held_out_split']['train_rows']} / "
        f"{result['splits']['group_held_out_split']['test_rows']}** rows; shared symptom "
        f"strings: **{result['splits']['group_held_out_split']['shared_symptom_strings']}**.",
        f"- The official random split permits rows with the same symptom string in "
        f"train and test; {result['splits']['official_random_split']['note']}",
        "",
        "## Active artifact vs candidate (same group-held-out test set)",
        "",
        "| Metric | Active artifact | Candidate |",
        "| --- | --- | --- |",
    ]
    for key in ("accuracy", "precision_macro", "recall_macro", "f1_macro", "f1_weighted"):
        lines.append(
            f"| {key} | {base['metrics'][key]:.4f} | {cand['metrics'][key]:.4f} |")
    lines += [
        "",
        f"- Macro-F1 delta (candidate − active): "
        f"**{result['comparison']['macro_f1_delta_candidate_minus_baseline']:+.4f}**",
        f"- Promoted: **{result['comparison']['promoted']}**",
        f"- Decision: {result['comparison']['decision']}",
        "",
        "## Calibration (top-1 confidence)",
        "",
    ]
    for label, block in (("Active artifact", base), ("Candidate", cand)):
        calibration = block.get("calibration")
        if calibration:
            lines.append(
                f"- {label}: Brier **{calibration['brier_score']:.4f}**, "
                f"ECE **{calibration['expected_calibration_error']:.4f}**")
        else:
            lines.append(f"- {label}: probabilities unavailable (model has no predict_proba)")
    lines += [
        "",
        "## Most frequent confusions (active artifact)",
        "",
        "| True | Predicted | Count |",
        "| --- | --- | --- |",
    ]
    for true_label, predicted_label, count in base["top_confusions"]:
        lines.append(f"| {true_label} | {predicted_label} | {count} |")
    lines += [
        "",
        "## Overlapping-disease behaviour (active artifact)",
        "",
        "| Pair | Rows | A→B | B→A | Combined accuracy |",
        "| --- | --- | --- | --- | --- |",
    ]
    for row in base["overlap_analysis"]:
        left, right = row["pair"]
        lines.append(
            f"| {left} / {right} | {row['rows']} | "
            f"{row.get(f'{left}_predicted_as_{right}', 0)} | "
            f"{row.get(f'{right}_predicted_as_{left}', 0)} | "
            f"{row['combined_accuracy']:.4f} |")
    lines += ["", "## Limitations", ""]
    lines += [f"- {item}" for item in result["limitations"]]
    lines += ["", "## Reproduction", "", "```bash",
              "venv/Scripts/python.exe ml/evaluate_110.py", "```", ""]
    return "\n".join(lines)


if __name__ == "__main__":
    evaluate()
