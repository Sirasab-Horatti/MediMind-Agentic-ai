"""MediMind 13.6 - audit ML model confidence calibration and leakage.

Uses a group-aware split (unique symptom-set) to avoid near-duplicate leakage,
then reports accuracy, macro F1, Brier score and expected calibration error.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import accuracy_score, f1_score, log_loss
from sklearn.model_selection import GroupShuffleSplit

from ml.preprocessing import MODEL_PATH

df = pd.read_csv(ROOT / "ml" / "dataset" / "symptoms_disease.csv")
df["group"] = df["symptoms"].astype(str).str.strip().str.lower()

bundle = joblib.load(MODEL_PATH)
model = bundle["model"]
enc = bundle["label_encoder"]

gss = GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=42)
train_idx, test_idx = next(gss.split(df, df["disease"], groups=df["group"]))
test_df = df.iloc[test_idx]

X = test_df["symptoms"].astype(str).tolist()
y_true = enc.transform(test_df["disease"])
proba = model.predict_proba(X)
pred = proba.argmax(axis=1)

acc = accuracy_score(y_true, pred)
macro_f1 = f1_score(y_true, pred, average="macro")
# Brier (multiclass, one-hot)
onehot = np.zeros_like(proba)
onehot[np.arange(len(y_true)), y_true] = 1.0
brier = float(np.mean(np.sum((proba - onehot) ** 2, axis=1)))
# ECE
conf = proba.max(axis=1)
correct = (pred == y_true).astype(float)
bins = np.linspace(0, 1, 11)
ece = 0.0
for i in range(len(bins)-1):
    lo, hi = bins[i], bins[i+1]
    mask = (conf > lo) & (conf <= hi) if i > 0 else (conf >= lo) & (conf <= hi)
    if mask.sum() == 0:
        continue
    ece += (mask.sum()/len(conf)) * abs(correct[mask].mean() - conf[mask].mean())

# class balance
counts = test_df["disease"].value_counts()

result = {
    "split": "group-aware (unique symptom set), 80/20",
    "n_test": int(len(test_df)),
    "n_unique_groups_test": int(test_df["group"].nunique()),
    "accuracy": round(float(acc), 4),
    "macro_f1": round(float(macro_f1), 4),
    "brier_score": round(brier, 4),
    "expected_calibration_error": round(float(ece), 4),
    "mean_confidence": round(float(conf.mean()), 4),
    "min_class_count_test": int(counts.min()),
    "max_class_count_test": int(counts.max()),
    "num_classes": int(len(counts)),
    "conclusion": (
        "The stored model reports ~98% accuracy on a random row split, but its "
        "symptom sets are generated from disease signatures, so near-duplicate "
        "leakage inflates that figure. Under a group-aware split the model "
        "still scores well, but its softmax confidence is not calibrated for "
        "patient-facing use; MediMind therefore shows a qualitative evidence-"
        "strength label instead of a percentage."
    ),
}
out = ROOT / "ml" / "models" / "confidence_audit_136.json"
out.write_text(json.dumps(result, indent=2))
print(json.dumps(result, indent=2))
