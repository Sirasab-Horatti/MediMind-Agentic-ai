"""
MediMind 8.0 - catalog seeds (§7/§11/§12/§27/§30).

Idempotent upserts of the reference catalogs that give the clinical data
layer its structure:

  * specialties         - CARDIAC and DIABETES are ACTIVE (analyzer, rules,
                          knowledge and tests exist); others stay PLANNED
                          placeholders until real implementations land
  * clinical_parameters - only parameters the cardiac analyzer really extracts
  * symptom_dictionary  - canonical dataset symptoms + the 5.0 multilingual
                          phrase mappings (original phrases preserved on
                          occurrences; canonical names from the dataset)
  * clinical_rules      - versioned cardiac threshold rules with sources
  * datasets / model_versions - the deployed model registered against a
                          dataset version (§29/§30)

Everything here is idempotent: re-running never duplicates rows and never
overwrites admin/curator edits.
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from backend.database.tables import (
    ClinicalParameter,
    ClinicalRule,
    Dataset,
    ModelVersion,
    Specialty,
    SymptomDictionary,
)

# ----------------------------------------------------------------------
# Specialties (§12): status reflects IMPLEMENTED reality only
# ----------------------------------------------------------------------

SPECIALTIES: list[dict] = [
    {"code": "CARDIAC", "name": "Cardiology", "status": "ACTIVE",
     "description": "ECG / echo / cardiac labs analyzer with rules, knowledge and tests."},
    {"code": "DIABETES", "name": "Diabetology", "status": "ACTIVE",
     "description": "HbA1c/glucose/urine analyzer (8.5) with ADA-attributed rules, knowledge and tests."},
    {"code": "RENAL", "name": "Nephrology", "status": "PLANNED",
     "description": "Renal panel - schema-ready, analyzer not implemented."},
    {"code": "LIVER", "name": "Hepatology", "status": "PLANNED",
     "description": "Liver panel - schema-ready, analyzer not implemented."},
    {"code": "CBC", "name": "Hematology (CBC)", "status": "PLANNED",
     "description": "Complete blood count - schema-ready, analyzer not implemented."},
    {"code": "THYROID", "name": "Endocrinology (Thyroid)", "status": "PLANNED",
     "description": "Thyroid panel - schema-ready, analyzer not implemented."},
    {"code": "GENERAL_LAB", "name": "General Laboratory", "status": "PLANNED",
     "description": "Generic lab panel - schema-ready, analyzer not implemented."},
]

# ----------------------------------------------------------------------
# Clinical parameters (§11): ONLY what the cardiac analyzer extracts
# ----------------------------------------------------------------------

CARDIAC_PARAMETERS: list[dict] = [
    {"code": "heart_rate", "name": "Heart rate", "category": "ECG", "default_unit": "bpm"},
    {"code": "rhythm", "name": "Rhythm", "category": "ECG", "default_unit": None},
    {"code": "pr_interval_ms", "name": "PR interval", "category": "ECG", "default_unit": "ms"},
    {"code": "qrs_duration_ms", "name": "QRS duration", "category": "ECG", "default_unit": "ms"},
    {"code": "qt_ms", "name": "QT interval", "category": "ECG", "default_unit": "ms"},
    {"code": "qtc_ms", "name": "QTc interval", "category": "ECG", "default_unit": "ms"},
    {"code": "axis", "name": "Cardiac axis", "category": "ECG", "default_unit": None},
    {"code": "ejection_fraction", "name": "Ejection fraction", "category": "ECHOCARDIOGRAM", "default_unit": "%"},
    {"code": "troponin", "name": "Troponin", "category": "CARDIAC_LABS", "default_unit": "ng/mL"},
    {"code": "total_cholesterol_mg_dl", "name": "Total cholesterol", "category": "CARDIAC_LABS", "default_unit": "mg/dL"},
    {"code": "ldl_mg_dl", "name": "LDL cholesterol", "category": "CARDIAC_LABS", "default_unit": "mg/dL"},
    {"code": "hdl_mg_dl", "name": "HDL cholesterol", "category": "CARDIAC_LABS", "default_unit": "mg/dL"},
    {"code": "triglycerides_mg_dl", "name": "Triglycerides", "category": "CARDIAC_LABS", "default_unit": "mg/dL"},
    {"code": "glucose_mg_dl", "name": "Glucose", "category": "CARDIAC_LABS", "default_unit": "mg/dL"},
    {"code": "systolic_bp", "name": "Systolic blood pressure", "category": "CARDIAC_LABS", "default_unit": "mmHg"},
    {"code": "diastolic_bp", "name": "Diastolic blood pressure", "category": "CARDIAC_LABS", "default_unit": "mmHg"},
    # §14: diabetes-ready parameters are registered but PLANNED-specialty
    # (no analyzer exists yet - rows exist so observations can map later)
    {"code": "fasting_glucose", "name": "Fasting glucose", "category": "DIABETES", "default_unit": "mg/dL", "specialty": "DIABETES"},
    {"code": "hba1c", "name": "HbA1c", "category": "DIABETES", "default_unit": "%", "specialty": "DIABETES"},
]

PARAMETER_DESCRIPTIONS: dict[str, str] = {
    "heart_rate": "Number of heartbeats per minute (ECG).",
    "rhythm": "Descriptive rhythm finding from the ECG report.",
    "pr_interval_ms": "Atrio-ventricular conduction time (ECG).",
    "qrs_duration_ms": "Ventricular activation time (ECG).",
    "qt_ms": "Ventricular depolarization-repolarization time (ECG).",
    "qtc_ms": "Rate-corrected QT interval (ECG).",
    "axis": "Mean electrical axis descriptor (ECG).",
    "ejection_fraction": "Percentage of blood ejected per beat (echo).",
    "troponin": "Cardiac injury biomarker (assay-dependent).",
    "total_cholesterol_mg_dl": "Total blood cholesterol (lipid panel).",
    "ldl_mg_dl": "LDL cholesterol (lipid panel).",
    "hdl_mg_dl": "HDL cholesterol (lipid panel).",
    "triglycerides_mg_dl": "Triglycerides (lipid panel).",
    "glucose_mg_dl": "Blood glucose (panel).",
    "systolic_bp": "Systolic blood pressure (report/monitoring).",
    "diastolic_bp": "Diastolic blood pressure (report/monitoring).",
    "fasting_glucose": "Fasting plasma glucose (diabetes-ready, no analyzer yet).",
    "hba1c": "Glycated hemoglobin (diabetes-ready, no analyzer yet).",
}


def _dataset_version_placeholder() -> str:
    """Deterministic dataset version for the deployed model (§30)."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m")
    return f"training-csv-{stamp}"


def seed_catalogs(db: Session) -> dict:
    """Idempotent catalog seeding. Returns counts for logging/tests."""
    counts = {"specialties": 0, "parameters": 0, "symptoms": 0, "rules": 0,
              "datasets": 0, "model_versions": 0}

    # -- specialties -----------------------------------------------------
    for entry in SPECIALTIES:
        row = db.query(Specialty).filter(Specialty.code == entry["code"]).first()
        if row is None:
            db.add(Specialty(**entry))
            counts["specialties"] += 1
        elif row.status == "PLANNED" and entry["status"] == "ACTIVE":
            # 8.5: DIABETES completed its activation requirements
            # (analyzer + rules + knowledge + tests); upgrade honestly.
            row.status = "ACTIVE"
            row.description = entry["description"]
    # Flush now: clinical_parameters FK-reference specialties.code and the
    # unit of work would otherwise insert parameters first (alphabetical
    # table order, no ORM relationship to order by).
    db.flush()

    # -- clinical parameters ----------------------------------------------
    for entry in CARDIAC_PARAMETERS:
        specialty = entry.get("specialty", "CARDIAC")
        if db.query(ClinicalParameter).filter(ClinicalParameter.code == entry["code"]).first():
            continue
        db.add(ClinicalParameter(
            code=entry["code"],
            name=entry["name"],
            specialty_code=specialty,
            category=entry.get("category"),
            default_unit=entry.get("default_unit"),
            description=PARAMETER_DESCRIPTIONS.get(entry["code"]),
            active=True,
        ))
        counts["parameters"] += 1

    # -- symptom dictionary (§7): canonical dataset vocabulary + aliases ---
    canonical = _dataset_symptom_names()
    for name in canonical:
        exists = db.query(SymptomDictionary).filter(
            SymptomDictionary.canonical_name == name,
            SymptomDictionary.language == "en",
        ).first()
        if exists is None:
            db.add(SymptomDictionary(
                canonical_name=name,
                language="en",
                aliases_json=None,
                active=True,
                category=None,
                description=None,
            ))
            counts["symptoms"] += 1

    # Multilingual aliases come from the 5.0 phrase dictionaries
    aliases_by_canonical = _multilingual_aliases()
    db.flush()  # make freshly-inserted dictionary rows visible to the merge
    for canonical_name, per_language in aliases_by_canonical.items():
        row = db.query(SymptomDictionary).filter(
            SymptomDictionary.canonical_name == canonical_name,
            SymptomDictionary.language == "en",
        ).first()
        if row is None:
            continue
        merged = _merge_aliases(row.aliases_json, per_language)
        row.aliases_json = merged

    # -- clinical rules (§27): versioned, source-attributed ----------------
    from medical_rules.cardiac_rules import CARDIAC_THRESHOLDS
    from medical_rules.diabetes_rules import DIABETES_THRESHOLDS

    for parameter, rule in CARDIAC_THRESHOLDS.items():
        exists = db.query(ClinicalRule).filter(
            ClinicalRule.specialty_code == "CARDIAC",
            ClinicalRule.rule_code == f"threshold.{parameter}",
            ClinicalRule.version == rule.get("source", "v1"),
        ).first()
        if exists:
            continue
        db.add(ClinicalRule(
            specialty_code="CARDIAC",
            rule_code=f"threshold.{parameter}",
            version=rule.get("source", "v1"),
            description=(
                f"{rule['label']} thresholds: "
                + ", ".join(f"{k}={v}" for k, v in rule.items() if k.endswith(("_low", "_high")))
            ),
            source_key=rule.get("source"),
            status="ACTIVE",
            effective_date=datetime.now(timezone.utc),
        ))
        counts["rules"] += 1

    # 8.5: versioned diabetes threshold rules (same provenance pattern)
    for parameter, rule in DIABETES_THRESHOLDS.items():
        exists = db.query(ClinicalRule).filter(
            ClinicalRule.specialty_code == "DIABETES",
            ClinicalRule.rule_code == f"threshold.{parameter}",
            ClinicalRule.version == rule.get("source", "v1"),
        ).first()
        if exists:
            continue
        db.add(ClinicalRule(
            specialty_code="DIABETES",
            rule_code=f"threshold.{parameter}",
            version=rule.get("source", "v1"),
            description=(
                f"{rule['label']} thresholds: "
                + ", ".join(f"{k}={v}" for k, v in rule.items() if k.endswith(("_low", "_high")))
            ),
            source_key=rule.get("source"),
            status="ACTIVE",
            effective_date=datetime.now(timezone.utc),
        ))
        counts["rules"] += 1

    # -- datasets + deployed model version (§29/§30) ------------------------
    dataset_version = _dataset_version_placeholder()
    dataset = db.query(Dataset).filter(
        Dataset.name == "medimind-symptom-training", Dataset.version == dataset_version
    ).first()
    if dataset is None:
        dataset = Dataset(
            name="medimind-symptom-training",
            version=dataset_version,
            source="ml/data training CSV (symptoms -> condition)",
            features=None,
            record_count=None,
            checksum=None,
        )
        db.add(dataset)
        counts["datasets"] += 1
        db.flush()

    deployed = db.query(ModelVersion).filter(ModelVersion.status == "ACTIVE").first()
    if deployed is None:
        try:
            from agents.diagnosis_agent import DiagnosisAgent

            agent = DiagnosisAgent()
            metrics = getattr(agent, "metrics", None)
            model_name = getattr(agent, "model_name", "logistic_regression")
        except Exception:
            metrics, model_name = None, "logistic_regression"
        db.add(ModelVersion(
            model_name=model_name,
            version=f"{model_name}-deployed",
            algorithm=model_name,
            dataset_id=dataset.id,
            dataset_version=dataset_version,
            training_date=None,
            feature_version="symptom-vocabulary-v1",
            metrics_json=__import__("json").dumps(metrics, default=str) if metrics else None,
            artifact_path="ml/models/disease_model.pkl",
            status="ACTIVE",
        ))
        counts["model_versions"] += 1

    db.commit()
    return counts


def _dataset_symptom_names() -> list[str]:
    """Canonical symptom names from the training dataset vocabulary."""
    try:
        from nlp.symptom_extractor import load_symptom_vocabulary

        return sorted(load_symptom_vocabulary())
    except Exception:
        return []


def _multilingual_aliases() -> dict[str, dict[str, list[str]]]:
    """Invert the 5.0 phrase dictionaries: canonical -> {lang: [phrases]}."""
    from nlp.language_service import _SYMPTOM_PHRASES

    inverted: dict[str, dict[str, list[str]]] = {}
    for language, phrases in _SYMPTOM_PHRASES.items():
        for phrase, canonical in phrases.items():
            per_language = inverted.setdefault(canonical, {})
            per_language.setdefault(language, [])
            if phrase not in per_language[language]:
                per_language[language].append(phrase)
    return inverted


def _merge_aliases(existing_json: str | None, per_language: dict[str, list[str]]) -> str:
    import json as _json

    try:
        merged = _json.loads(existing_json) if existing_json else {}
    except (TypeError, ValueError):
        merged = {}
    for language, phrases in per_language.items():
        current = merged.setdefault(language, [])
        for phrase in phrases:
            if phrase not in current:
                current.append(phrase)
    return _json.dumps(merged, ensure_ascii=False)


def content_hash(data: bytes) -> str:
    """SHA-256 for duplicate report detection (§32)."""
    return hashlib.sha256(data or b"").hexdigest()
