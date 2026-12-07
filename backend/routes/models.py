"""
MediMind backend - model laboratory routes.

    GET /api  -> n/a; prefixed routes:

    GET /models/catalog       - every candidate model with its REAL stored
                                evaluation metrics (from training artifacts,
                                never fabricated or hardcoded)
    GET /models/dataset-info  - dataset shape used for training
    GET /admin/model-versions - model version registry
    POST /admin/model-versions - register a version (admin; no auto-switching)

Model versioning is metadata only: registering a version never switches the
deployed model. Switching requires a retrain + explicit admin deployment
decision, recorded through this registry.
"""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from agents.diagnosis_agent import DiagnosisAgent
from backend.database.connection import get_db
from backend.database.tables import ModelVersion
from backend.utils import audit
from backend.utils.authentication import require_admin, require_user

router = APIRouter(prefix="/models", tags=["Model Lab"])


# ----------------------------------------------------------------------
# Helpers - real metrics only, read from the persisted artifacts
# ----------------------------------------------------------------------


def _load_comparison() -> list[dict]:
    from ml.preprocessing import COMPARISON_PATH

    if not COMPARISON_PATH.exists():
        return []
    try:
        return json.loads(COMPARISON_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _load_evaluation() -> dict:
    from ml.preprocessing import EVALUATION_PATH

    if not EVALUATION_PATH.exists():
        return {}
    try:
        return json.loads(EVALUATION_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


# ----------------------------------------------------------------------
# Routes
# ----------------------------------------------------------------------


@router.get("/catalog")
def model_catalog(
    db: Session = Depends(get_db),
    _admin=Depends(require_admin),
):
    """All candidate models with their actual stored evaluation metrics."""
    comparison = _load_comparison()
    evaluation = _load_evaluation()

    try:
        agent = DiagnosisAgent()
        deployed_name = agent.model_name
        deployed_metrics = agent.metrics
    except FileNotFoundError:
        agent = None
        deployed_name = None
        deployed_metrics = {}

    dataset_stats = evaluation.get("dataset") or {}

    models = []
    for entry in comparison:
        name = entry.get("model")
        is_deployed = name == deployed_name
        models.append(
            {
                "model": name,
                "status": "ACTIVE" if is_deployed else "CANDIDATE",
                "metrics": {
                    "accuracy": entry.get("accuracy"),
                    "precision": entry.get("precision"),
                    "recall": entry.get("recall"),
                    "f1": entry.get("f1"),
                },
                "train_seconds": entry.get("train_seconds"),
                "deployed": is_deployed,
            }
        )

    # Ensure the deployed model appears even if comparison file is missing
    if deployed_name and not any(m["model"] == deployed_name for m in models):
        models.append(
            {
                "model": deployed_name,
                "status": "ACTIVE",
                "metrics": deployed_metrics,
                "train_seconds": None,
                "deployed": True,
            }
        )

    return {
        "deployed_model": deployed_name,
        "feature_representation": "TF-IDF (word 1-2 grams) over extracted symptom text",
        "models": models,
        "dataset": {
            "total_records": dataset_stats.get("total_records"),
            "disease_classes": dataset_stats.get("disease_classes"),
            "unique_symptoms": dataset_stats.get("unique_symptoms"),
            "min_class_samples": dataset_stats.get("min_class_samples"),
            "max_class_samples": dataset_stats.get("max_class_samples"),
        },
        "evaluation_disclaimer": (
            "Metrics were computed during training on a stratified held-out test split. "
            "They measure symptom-text classification performance, not clinical effectiveness."
        ),
    }


@router.get("/dataset-info")
def dataset_info(_user=Depends(require_user)):
    """Basic dataset facts (from the inspection stored at training time)."""
    evaluation = _load_evaluation()
    stats = evaluation.get("dataset") or {}
    if not stats and not _load_comparison():
        raise HTTPException(404, "Model artifacts not found. Run `python ml/train.py`.")
    return {"dataset": stats}


# ----------------------------------------------------------------------
# Model version registry (admin) - metadata only, never auto-switches
# ----------------------------------------------------------------------


class ModelVersionCreate(BaseModel):
    version: str = Field(min_length=1, max_length=60)
    algorithm: str = Field(min_length=1, max_length=80)
    notes: str | None = Field(default=None, max_length=1000)


@router.get("/versions")
def list_model_versions(
    db: Session = Depends(get_db),
    _admin=Depends(require_admin),
):
    """Registered model versions with their stored evaluation snapshots."""
    rows = db.query(ModelVersion).order_by(ModelVersion.created_at.desc()).limit(50).all()
    return {
        "total": len(rows),
        "versions": [
            {
                "id": v.id,
                "version": v.version,
                "algorithm": v.algorithm,
                "dataset_version": v.dataset_version,
                "metrics": v.metrics_json,
                "status": v.status,
                "created_at": v.created_at,
            }
            for v in rows
        ],
    }


@router.post("/versions", status_code=201)
def register_model_version(
    payload: ModelVersionCreate,
    request: Request,
    db: Session = Depends(get_db),
    admin=Depends(require_admin),
):
    """Record a model version in the registry (metadata only)."""
    from backend.database.tables import ROLE_ADMIN  # noqa: F401

    from backend.config import settings  # noqa: F401  (future env wiring)

    version = ModelVersion(
        version=payload.version.strip(),
        algorithm=payload.algorithm.strip(),
        dataset_version="symptoms_disease.csv (20,000 records)",
        metrics_json=None,
        status="CANDIDATE",
    )
    db.add(version)
    db.commit()
    db.refresh(version)

    audit.record_audit(
        db,
        action=audit.ACTION_ADMIN_ACTION,
        user=admin,
        resource_type="model_version",
        resource_id=version.id,
        ip_address=audit.client_ip(request),
        metadata={"op": "register_version", "version": version.version},
    )
    return {"id": version.id, "message": "Model version registered as CANDIDATE."}
