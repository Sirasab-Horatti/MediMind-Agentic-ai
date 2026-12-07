"""
MediMind ML – dataset loading and preprocessing utilities.

This module is the single source of truth for:
  * dataset / model artifact paths
  * loading and cleaning the symptoms-disease dataset
  * basic data inspection (shape, missing values, duplicates)
  * feature/target preparation and the stratified train-test split
  * the shared TF-IDF text feature builder

It is intentionally framework-light (pandas + scikit-learn only) so that
both the training scripts and the FastAPI backend can import it safely.

Run from anywhere:
    python ml/preprocessing.py        (from project root)
    python preprocessing.py           (from inside ml/)
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.model_selection import train_test_split

# ------------------------------------------------------------------
# Paths - resolved from this file so scripts work from any cwd
# ------------------------------------------------------------------

ML_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = ML_DIR.parent

DATASET_PATH = ML_DIR / "dataset" / "symptoms_disease.csv"
MODELS_DIR = ML_DIR / "models"
MODEL_PATH = MODELS_DIR / "disease_model.pkl"
COMPARISON_PATH = MODELS_DIR / "model_comparison.json"
EVALUATION_PATH = MODELS_DIR / "evaluation.json"

# Allow `from preprocessing import ...` when running scripts inside ml/
if str(ML_DIR) not in sys.path:
    sys.path.insert(0, str(ML_DIR))

# Reproducibility
RANDOM_STATE = 42
TEST_SIZE = 0.2


def load_dataset() -> pd.DataFrame:
    """Load the dataset and apply basic cleaning.

    Cleaning steps:
      * drop the synthetic patient_id column (not a predictive feature)
      * drop rows with missing disease / symptoms values
      * normalise symptom text (lowercase, trimmed whitespace)
      * drop exact duplicate symptom-disease rows
    """
    if not DATASET_PATH.exists():
        raise FileNotFoundError(
            f"Dataset not found at {DATASET_PATH}. "
            "Expected 'symptoms' and 'disease' columns."
        )

    df = pd.read_csv(DATASET_PATH)

    if "symptoms" not in df.columns or "disease" not in df.columns:
        raise ValueError("Dataset must contain 'symptoms' and 'disease' columns.")

    df = df.drop(columns=["patient_id"], errors="ignore")
    df = df.dropna(subset=["symptoms", "disease"])

    # Normalise the free-text symptom list, e.g. " Fever ,  Headache "
    df["symptoms"] = (
        df["symptoms"]
        .astype(str)
        .str.lower()
        .str.replace(r"\s+", " ", regex=True)
        .str.strip()
    )
    df["disease"] = df["disease"].astype(str).str.strip()

    # Remove exact duplicates (same symptoms AND same disease)
    df = df.drop_duplicates(subset=["symptoms", "disease"]).reset_index(drop=True)
    return df


def get_symptom_vocabulary(df: pd.DataFrame | None = None) -> list[str]:
    """Unique individual symptom names, derived from the dataset itself."""
    if df is None:
        df = load_dataset()
    symptoms: set[str] = set()
    for row in df["symptoms"]:
        for part in str(row).split(","):
            part = part.strip()
            if part:
                symptoms.add(part)
    return sorted(symptoms)


def inspect_dataset(df: pd.DataFrame) -> dict:
    """Compute simple dataset statistics used for inspection/logging."""
    unique_symptoms = {
        s.strip() for row in df["symptoms"] for s in str(row).split(",") if s.strip()
    }
    counts = df["disease"].value_counts()
    return {
        "total_records": int(len(df)),
        "disease_classes": int(df["disease"].nunique()),
        "unique_symptoms": len(unique_symptoms),
        "missing_values": int(df[["symptoms", "disease"]].isna().sum().sum()),
        "min_class_samples": int(counts.min()),
        "max_class_samples": int(counts.max()),
        "mean_class_samples": float(counts.mean()),
    }


def build_vectorizer() -> TfidfVectorizer:
    """Shared TF-IDF feature builder for all candidate models."""
    return TfidfVectorizer(
        lowercase=True,
        ngram_range=(1, 2),   # unigrams + bigrams capture multi-word symptoms
        max_features=10000,
    )


def get_splits(df: pd.DataFrame | None = None):
    """Return stratified train/test splits.

    Features are the raw symptom text; the TF-IDF vectoriser lives inside
    each model pipeline so it is fitted only on training data (no leakage).
    """
    if df is None:
        df = load_dataset()

    X = df["symptoms"]
    y = df["disease"]

    return train_test_split(
        X, y,
        test_size=TEST_SIZE,
        random_state=RANDOM_STATE,
        stratify=y,
    )


if __name__ == "__main__":
    data = load_dataset()
    stats = inspect_dataset(data)
    print("MediMind dataset inspection")
    print("---------------------------")
    for key, value in stats.items():
        print(f"{key}: {value}")

    X_train, X_test, y_train, y_test = get_splits(data)
    print(f"train samples: {len(X_train)} | test samples: {len(X_test)}")
