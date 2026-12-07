"""MediMind 9.4 - prediction audit tests (Phase 1).

The audit itself is a script (ml/prediction_audit.py) whose report is a build
artifact. These tests cover the split/leakage logic on synthetic data and
validate the generated report's structure and internal consistency when the
report is present.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest
from sklearn.model_selection import GroupShuffleSplit

from ml.prediction_audit import grouped_three_way_split, symptom_signature

PROJECT_ROOT = Path(__file__).resolve().parent.parent
REPORT_PATH = PROJECT_ROOT / "ml" / "models" / "prediction_audit_94.json"


def test_symptom_signature_is_order_independent():
    assert symptom_signature("fever, cough") == symptom_signature("cough,fever")
    assert symptom_signature("fever, cough") != symptom_signature("fever, rash")


def _synthetic_frame() -> pd.DataFrame:
    rows = []
    diseases = ["Cold", "Flu", "Allergy"]
    for index in range(60):
        disease = diseases[index % 3]
        symptoms = ", ".join([
            f"symptom-{index}",
            f"shared-{index % 7}",
        ])
        rows.append({"symptoms": symptoms, "disease": disease})
    return pd.DataFrame(rows)


def test_grouped_split_keeps_a_symptom_set_in_one_split():
    frame = _synthetic_frame()
    train, validation, test = grouped_three_way_split(frame)

    def signatures(part):
        return {symptom_signature(text) for text in part["symptoms"]}

    assert signatures(train).isdisjoint(signatures(test))
    assert signatures(train).isdisjoint(signatures(validation))
    assert signatures(validation).isdisjoint(signatures(test))
    assert len(train) + len(validation) + len(test) == len(frame)
    # 60/20/20 target (group splitting is approximate)
    assert 0.55 <= len(train) / len(frame) <= 0.65


def test_group_shuffle_is_deterministic():
    frame = _synthetic_frame()
    first = grouped_three_way_split(frame)
    second = grouped_three_way_split(frame)
    for left, right in zip(first, second):
        assert list(left["symptoms"]) == list(right["symptoms"])


@pytest.mark.skipif(not REPORT_PATH.exists(), reason="prediction audit not generated")
def test_generated_report_is_internally_consistent():
    report = json.loads(REPORT_PATH.read_text(encoding="utf-8"))
    assert report["audit_version"] == "prediction-audit-9.4"

    results = report["test_results"]
    for key in ("accuracy", "precision_macro", "recall_macro", "f1_macro",
                "top3_accuracy"):
        assert 0.0 <= results[key] <= 1.0, key
    assert results["top3_accuracy"] >= results["accuracy"]

    matrix = results["confusion_matrix"]
    assert len(matrix["matrix"]) == len(matrix["labels"])
    assert all(len(row) == len(matrix["labels"]) for row in matrix["matrix"])
    assert sum(sum(row) for row in matrix["matrix"]) == results["rows"]

    assert len(results["per_disease"]) == len(matrix["labels"])
    assert all(row["support"] >= 0 for row in results["per_disease"])

    leakage = report["leakage"]
    assert leakage["group_integrity_ok"] is True
    assert leakage["exact_text_overlap_train_test"] == 0
    assert leakage["symptom_set_overlap_train_test"] == 0

    assert report["splits"]["primary"]["train_rows"] > 0
    assert report["splits"]["primary"]["validation_rows"] > 0
    assert report["splits"]["primary"]["test_rows"] > 0
    assert report["deployed_artifact"]["scored"] is False
    assert report["recommendation"]["change_deployed_algorithm"] is False
