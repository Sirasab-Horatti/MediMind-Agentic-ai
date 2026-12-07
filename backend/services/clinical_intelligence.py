"""
MediMind 9.1 - context-aware differential assessment (Phases 6/7/12).

This service composes the EXISTING pieces instead of replacing them:

    5.0 multilingual NLP  ->  9.1 symptom normalizer (variants/typos)
      -> provenanced disease knowledge (disease_symptoms)
      -> patient context (age/sex/history/labs) when explicitly provided
      -> existing ML artifact (top-k probabilities, optional)
      -> independent red-flag engine (never ML-dependent)
      -> existing recommendation engine (safe categories + evidence)

Output is a RANKED list of possible considerations with:
  * supporting symptoms, missing information and distinguishing features
  * matched risk factors and documented lab findings
  * model confidence shown SEPARATELY from knowledge relevance
  * an explicit "why it appeared" explanation and source references

Derived ranking scores are NOT clinical probabilities. The function never
assumes missing data: absent age/sex/duration/history stays absent and is
reported as a gap.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from backend.database.tables import (
    CHARACTERISTIC_SIGNIFICANCES,
    ClinicalReferenceRange,
    ClinicalSource,
    Disease,
    DiseaseDifferential,
    DiseaseFinding,
    DiseaseProfileSection,
    DiseaseRiskFactor,
    DiseaseSymptom,
    DiseaseTest,
    REL_ASSOCIATED,
    REL_COMMON,
    REL_POSSIBLE,
    REL_RED_FLAG,
    SIGNIFICANCE_ASSOCIATED,
    SIGNIFICANCE_CHARACTERISTIC,
    SIGNIFICANCE_COMMON,
    SIGNIFICANCE_CONTRADICTING,
    SIGNIFICANCE_HIGHLY_DISCRIMINATING,
    SIGNIFICANCE_POSSIBLE,
)
from backend.services import clinical_recommendation_engine as recommendation_engine
from backend.services import evidence_reasoning
from backend.services import followup_engine
from backend.services import red_flag_engine
from backend.services.source_governance import resolve_jurisdiction
from nlp.symptom_normalizer import normalize_symptoms
from nlp.symptom_extractor import extract_symptoms

ENGINE_VERSION = "clinical-intelligence-13.8"

# Dataset label -> canonical disease name. Only mappings that are truly the
# same concept are listed; anything else is resolved through aliases or left
# unresolved rather than guessed.
DATASET_LABEL_MAP = {
    "hypertension": "Essential hypertension",
    "diabetes": "Type 2 diabetes mellitus",
    "heart attack": "Ischaemic heart disease",
    "heart failure": "Heart failure",
    "chronic kidney disease": "Chronic kidney disease",
    "anemia": "Iron deficiency anaemia",
    "tuberculosis": "Pulmonary tuberculosis",
    "urinary infection": "Urinary tract infection",
    "urinary tract infection": "Urinary tract infection",
    "arthritis": "Osteoarthritis",
    "acne": "Acne vulgaris",
    "depression": "Depressive disorder",
    "anxiety disorder": "Generalised anxiety disorder",
    "typhoid": "Typhoid fever",
    "hepatitis": "Viral hepatitis",
    "parkinson's disease": "Parkinson's disease",
    "allergic rhinitis": "Allergic rhinitis",
    "kidney stones": "Kidney stones",
    "peptic ulcer": "Peptic ulcer disease",
    "irritable bowel syndrome": "Irritable bowel syndrome",
    "copd": "Chronic obstructive pulmonary disease",
    "gerd": "Gastro-oesophageal reflux disease",
    # 11.0 profiles whose ML label is a shorter form of the canonical name.
    "appendicitis": "Acute appendicitis",
    "sinusitis": "Acute sinusitis",
    "tonsillitis": "Acute tonsillitis",
    "insomnia": "Insomnia disorder",
    "vertigo": "Benign paroxysmal positional vertigo",
}

# Ordinal contribution of a documented relationship to knowledge relevance.
# This is NOT a probability: it expresses how characteristic the feature is for
# the condition in the curated profile. It follows the clinical-significance
# vocabulary (highly discriminating > characteristic > common > associated >
# possible), which is reviewed row by row. The 13.8 relationship metadata is
# preferred when present; the legacy relationship type is the fallback.
_RELATION_WEIGHT = {
    REL_RED_FLAG: 1.0,
    REL_COMMON: 0.9,
    REL_ASSOCIATED: 0.55,
    REL_POSSIBLE: 0.3,
}

_SIGNIFICANCE_WEIGHT = {
    SIGNIFICANCE_HIGHLY_DISCRIMINATING: 1.0,
    SIGNIFICANCE_CHARACTERISTIC: 0.9,
    SIGNIFICANCE_COMMON: 0.8,
    SIGNIFICANCE_ASSOCIATED: 0.55,
    SIGNIFICANCE_POSSIBLE: 0.3,
    SIGNIFICANCE_CONTRADICTING: 0.0,
}

_STOPWORDS = {
    "history", "family", "with", "without", "from", "have", "having", "been",
    "over", "under", "year", "years", "disease", "condition", "problem",
    "medical", "past", "current", "known", "the", "and", "for", "since",
    "about", "your", "their", "this", "that", "when", "were", "was", "are",
    "patient", "reports", "reported",
}

_MODEL_CACHE: dict | None = None
_MODEL_META: dict | None = None


# ----------------------------------------------------------------------
# Small helpers
# ----------------------------------------------------------------------

def _lower(value) -> str:
    return (value or "").strip().lower()


def _as_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, (list, tuple, set)):
        return " ; ".join(str(item) for item in value)
    if isinstance(value, dict):
        return " ; ".join(f"{k} {v}" for k, v in value.items())
    return str(value)


def _terms(text: str) -> set[str]:
    return {
        token for token in re.findall(r"[a-z0-9]+", _lower(text))
        if len(token) >= 4 and token not in _STOPWORDS
    }


def _source_brief(source: ClinicalSource | None) -> dict | None:
    if source is None:
        return None
    return {
        "source_key": source.source_key,
        "name": source.name,
        "organization": source.organization,
        "authority_tier": source.authority_tier,
        "version": source.version,
        "jurisdiction": source.jurisdiction,
        "url": source.official_url,
    }


def _parse_age_rule(factor: str) -> tuple[str, int] | None:
    match = re.search(r"age\s+(over|under|above|below)\s+(\d+)", _lower(factor))
    if not match:
        return None
    direction = "over" if match.group(1) in ("over", "above") else "under"
    return direction, int(match.group(2))


# ----------------------------------------------------------------------
# ML artifact (optional - the assessment works without it)
# ----------------------------------------------------------------------

def _load_model() -> dict | None:
    global _MODEL_CACHE, _MODEL_META
    if _MODEL_CACHE is not None:
        return _MODEL_CACHE
    try:
        import joblib

        from ml.preprocessing import MODEL_PATH

        if not MODEL_PATH.exists():
            return None
        artifact = joblib.load(MODEL_PATH)
        _MODEL_CACHE = {
            "model": artifact["model"],
            "encoder": artifact["label_encoder"],
            "name": artifact.get("model_name", "unknown"),
            "metrics": artifact.get("metrics", {}),
            "trained_at": artifact.get("trained_at"),
            "dataset": artifact.get("dataset", {}),
        }
        _MODEL_META = {
            "model_name": _MODEL_CACHE["name"],
            "trained_at": _MODEL_CACHE["trained_at"],
            "metrics": _MODEL_CACHE["metrics"],
            "dataset": _MODEL_CACHE["dataset"],
        }
        return _MODEL_CACHE
    except Exception:
        return None


def model_info() -> dict:
    """Artifact metadata for transparency (no fabricated metrics)."""
    bundle = _load_model()
    if bundle is None:
        return {
            "available": False,
            "note": "The ML artifact is unavailable; knowledge-only ranking was used.",
        }
    return {
        "available": True,
        "model_name": bundle["name"],
        "trained_at": bundle.get("trained_at"),
        "metrics": bundle.get("metrics") or {},
        "dataset": bundle.get("dataset") or {},
        "note": "Metrics are held-out validation results from the stored artifact.",
    }


def _model_predict(symptoms: list[str], top_k: int = 5) -> dict | None:
    bundle = _load_model()
    if bundle is None or not symptoms:
        return None
    model_input = ", ".join(symptoms)
    try:
        model = bundle["model"]
        encoded = model.predict([model_input])[0]
        label = bundle["encoder"].inverse_transform([int(encoded)])[0]
        result = {"condition": str(label), "confidence": None, "top": []}
        if hasattr(model, "predict_proba"):
            probabilities = model.predict_proba([model_input])[0]
            order = probabilities.argsort()[::-1]
            result["confidence"] = round(float(probabilities[order[0]]), 4)
            result["top"] = [
                {
                    "condition": str(bundle["encoder"].inverse_transform([int(idx)])[0]),
                    "confidence": round(float(probabilities[idx]), 4),
                }
                for idx in order[:top_k]
            ]
        return result
    except Exception:
        return None


def _resolve_disease(db: Session, label: str) -> Disease | None:
    name = _lower(label)
    if not name:
        return None
    target = _lower(DATASET_LABEL_MAP.get(name, ""))
    rows = db.query(Disease).filter(Disease.status == "ACTIVE").all()
    for row in rows:
        if target and _lower(row.canonical_name) == target:
            return row
        if name in (_lower(row.canonical_name), _lower(row.common_name)):
            return row
    for row in rows:
        try:
            aliases = json.loads(row.aliases_json or "{}")
        except (TypeError, ValueError):
            aliases = {}
        for values in aliases.values():
            if any(_lower(value) == name for value in values or []):
                return row
    return None


# ----------------------------------------------------------------------
# Context matching (only explicitly provided information is used)
# ----------------------------------------------------------------------

def _risk_matches(db: Session, disease: Disease, context_text: str,
                  age: int | None, sex: str | None) -> list[dict]:
    context_terms = _terms(context_text)
    sex_l = _lower(sex)
    matches: list[dict] = []
    rows = db.query(DiseaseRiskFactor).filter(
        DiseaseRiskFactor.disease_id == disease.id).all()
    for row in rows:
        factor = row.factor or ""
        factor_l = _lower(factor)
        reason = None
        if row.category == "demographic":
            rule = _parse_age_rule(factor)
            if rule is not None and age is not None:
                direction, threshold = rule
                if (direction == "over" and age > threshold) or (
                        direction == "under" and age < threshold):
                    reason = f"Age {age} meets the documented '{factor}' context."
            if reason is None and "female" in factor_l and sex_l in ("female", "f", "woman"):
                reason = "Reported sex matches a documented demographic factor."
            if reason is None and "male" in factor_l and sex_l in ("male", "m", "man"):
                reason = "Reported sex matches a documented demographic factor."
        else:
            overlap = _terms(factor) & context_terms
            if overlap:
                reason = "Reported history mentions: " + ", ".join(sorted(overlap))
        if reason:
            matches.append({"factor": factor, "category": row.category, "reason": reason})
    return matches


def _reference_status(db: Session, parameter_code: str, value: float,
                      unit: str | None, age: int | None, sex: str | None) -> dict:
    from backend.database.tables import ClinicalParameter

    param = db.query(ClinicalParameter).filter(
        ClinicalParameter.code == parameter_code).first()
    if param is None:
        return {"status": "no_parameter_definition", "note": "Parameter is not in the catalog."}
    rows = db.query(ClinicalReferenceRange).filter(
        ClinicalReferenceRange.parameter_id == param.id).all()
    if not rows:
        return {
            "status": "context_specific",
            "note": "No universal range is stored; the reporting laboratory's range applies.",
        }
    applicable = []
    for row in rows:
        if age is not None:
            if row.age_min is not None and age < row.age_min:
                continue
            if row.age_max is not None and age > row.age_max:
                continue
        if sex and row.sex not in ("ANY", str(sex).upper()):
            continue
        if unit and row.unit and _lower(unit) != _lower(row.unit):
            continue  # never convert implicitly
        applicable.append(row)
    if not applicable:
        return {
            "status": "context_specific",
            "note": "Stored ranges did not match this age/sex/unit context.",
        }
    row = applicable[0]
    status = "within_stored_band"
    if row.low is not None and value < row.low:
        status = "below_stored_band"
    if row.high is not None and value > row.high:
        status = "above_stored_band"
    return {
        "status": status,
        "unit": row.unit,
        "low": row.low,
        "high": row.high,
        "population": row.population,
        "source_version": row.source_version,
        "note": "Comparison uses a cited context-specific band; it is not a diagnosis.",
    }


def _lab_matches(db: Session, disease: Disease, lab_values: dict,
                 age: int | None, sex: str | None) -> list[dict]:
    matches: list[dict] = []
    rows = db.query(DiseaseFinding).filter(
        DiseaseFinding.disease_id == disease.id,
        DiseaseFinding.parameter_code.isnot(None),
    ).all()
    for row in rows:
        code = row.parameter_code
        if code not in lab_values:
            continue
        entry = lab_values[code]
        explicit = None
        if isinstance(entry, dict):
            value = entry.get("value")
            unit = entry.get("unit")
            explicit = entry.get("abnormal")
            if explicit is None and str(entry.get("flag") or "").strip():
                flag = str(entry.get("flag")).strip().lower()
                explicit = flag in ("h", "high", "abnormal", "positive", "critical")
        else:
            value, unit = entry, None
        match = {
            "finding": row.finding,
            "parameter_code": code,
            "value": value,
            "unit": unit,
            "abnormal": None,
        }
        try:
            numeric = float(value)
        except (TypeError, ValueError):
            numeric = None
        if numeric is not None:
            reference = _reference_status(db, code, numeric, unit, age, sex)
            match["reference"] = reference
            status = reference.get("status")
            if status == "above_stored_band":
                match["abnormal"] = True
            elif status == "below_stored_band":
                match["abnormal"] = True
            elif status == "within_stored_band":
                match["abnormal"] = False
        if explicit is not None:
            match["abnormal"] = bool(explicit)
        matches.append(match)
    return matches


def _normalize_labs(lab_values) -> dict:
    """Accept {code: number}, {code: {value, unit}} or a list of dicts."""
    if not lab_values:
        return {}
    if isinstance(lab_values, dict):
        return dict(lab_values)
    normalized = {}
    if isinstance(lab_values, (list, tuple)):
        for item in lab_values:
            if isinstance(item, dict) and item.get("parameter_code"):
                normalized[item["parameter_code"]] = {
                    "value": item.get("value"),
                    "unit": item.get("unit"),
                    "abnormal": item.get("abnormal"),
                    "flag": item.get("flag"),
                }
    return normalized


# ----------------------------------------------------------------------
# Knowledge ranking
# ----------------------------------------------------------------------

def _knowledge_candidates(db: Session, symptoms: list[str]) -> dict[int, dict]:
    wanted = {_lower(s) for s in symptoms if s}
    if not wanted:
        return {}
    rows = (
        db.query(DiseaseSymptom, Disease, ClinicalSource)
        .join(Disease, DiseaseSymptom.disease_id == Disease.id)
        .outerjoin(ClinicalSource, DiseaseSymptom.source_id == ClinicalSource.id)
        .filter(Disease.status == "ACTIVE",
                DiseaseSymptom.symptom_name.in_(sorted(wanted)))
        .all()
    )
    candidates: dict[int, dict] = {}
    for link, disease, source in rows:
        entry = candidates.setdefault(disease.id, {
            "disease": disease,
            "matched": [],
            "sources": {},
            "weight_sum": 0.0,
        })
        entry["matched"].append({
            "symptom": link.symptom_name,
            "relationship_type": link.relationship_type,
            "evidence_level": link.evidence_level,
            "clinical_significance": link.clinical_significance,
            "stage": link.stage,
            "review_status": link.review_status,
        })
        significance = (link.clinical_significance or "").upper()
        if (link.direction or "").upper() == "WEAKENS":
            continue  # curated contradiction, never counted as support
        entry["weight_sum"] += (
            _SIGNIFICANCE_WEIGHT.get(significance)
            or _RELATION_WEIGHT.get(link.relationship_type, 0.25))
        if source is not None:
            entry["sources"].setdefault(source.source_key, _source_brief(source))

    for disease_id, entry in candidates.items():
        if not entry["matched"]:
            continue
        total = db.query(DiseaseSymptom).filter(
            DiseaseSymptom.disease_id == disease_id).count() or 1
        coverage = entry["weight_sum"] / total
        breadth = min(1.0, len(entry["matched"]) / 3.0)
        entry["knowledge_relevance"] = round(
            min(0.95, 0.75 * coverage + 0.25 * breadth), 3)
    return candidates


def _disease_brief(disease: Disease) -> dict:
    return {
        "disease_id": disease.id,
        "canonical_name": disease.canonical_name,
        "common_name": disease.common_name,
        "icd11_code": disease.icd11_code,
        "category": disease.category,
        "specialty_code": disease.specialty_code,
        "description": disease.description,
    }


def _missing_common_symptoms(db: Session, disease: Disease,
                             reported: set[str], limit: int = 4) -> list[str]:
    rows = db.query(DiseaseSymptom).filter(
        DiseaseSymptom.disease_id == disease.id).all()
    missing = [
        row.symptom_name for row in rows
        if row.symptom_name not in reported
        and (row.direction or "").upper() != "WEAKENS"
        and (
            row.relationship_type in (REL_COMMON, REL_RED_FLAG)
            or (row.clinical_significance or "").upper()
            in CHARACTERISTIC_SIGNIFICANCES
        )
    ]
    return missing[:limit]


def _profile_sections(db: Session, disease: Disease) -> dict:
    """The curated narrative sections for one condition (read-only).

    Only sections that exist are returned; a missing section is a documented
    gap in the profile, not an empty claim.
    """
    rows = db.query(DiseaseProfileSection).filter(
        DiseaseProfileSection.disease_id == disease.id).all()
    output = {}
    for row in rows:
        if (row.review_status or "").upper() in ("REJECTED", "RETIRED"):
            continue
        try:
            output[row.section_key] = json.loads(row.content_json or "{}")
        except (TypeError, ValueError):
            continue
    return output


def _tests_for(db: Session, disease: Disease, limit: int = 4) -> list[dict]:
    rows = db.query(DiseaseTest).filter(
        DiseaseTest.disease_id == disease.id).limit(limit).all()
    return [{"test_name": row.test_name, "purpose": row.purpose} for row in rows]


def _differentials_for(db: Session, disease: Disease, limit: int = 3) -> list[dict]:
    rows = (
        db.query(DiseaseDifferential, Disease)
        .join(Disease, DiseaseDifferential.alternative_disease_id == Disease.id)
        .filter(DiseaseDifferential.disease_id == disease.id)
        .limit(limit)
        .all()
    )
    return [
        {
            "alternative_disease": alt.canonical_name,
            "supporting_features": diff.supporting_features,
            "distinguishing_features": diff.distinguishing_features,
        }
        for diff, alt in rows
    ]


# ----------------------------------------------------------------------
# Public assessment
# ----------------------------------------------------------------------

def assess(
    db: Session,
    *,
    text: str | None = None,
    language: str = "en",
    canonical_symptoms: list[str] | None = None,
    age: int | None = None,
    sex: str | None = None,
    duration: str | None = None,
    severity: str | None = None,
    medical_history=None,
    family_history=None,
    existing_conditions=None,
    measurements: dict | None = None,
    lab_values=None,
    jurisdiction: str | None = None,
    negative_findings=None,
    exposures=None,
    duration_days: int | None = None,
    test_results: dict | None = None,
    conditions=None,
    medications=None,
    pregnancy: bool | None = None,
    answers=None,
    extra_context: dict | None = None,
) -> dict:
    """Run the full context-aware differential assessment.

    MediMind 10.0 adds structured evidence (explicit negatives, exposures,
    duration, reported test results and follow-up answers) on top of the
    existing ranking. When the evidence cannot distinguish between
    conditions, the result says so instead of naming one.
    """
    jurisdiction = resolve_jurisdiction(jurisdiction)

    # 0. Structured follow-up answers become structured findings.
    answered_ids: list[str] = []
    answer_inputs = None
    if answers:
        answer_inputs = followup_engine.apply_answers(answers)
        answered_ids = list(answer_inputs["applied"])
        canonical_symptoms = list(canonical_symptoms or []) + answer_inputs["symptoms"]
        negative_findings = list(negative_findings or []) + answer_inputs["negative_findings"]
        exposures = list(exposures or []) + answer_inputs["exposures"]
        conditions = list(conditions or []) + answer_inputs.get("conditions", [])
        medications = list(medications or []) + answer_inputs.get("medications", [])
        test_results = {**(test_results or {}), **answer_inputs["test_results"]}
        if duration_days is None:
            duration_days = answer_inputs["duration_days"]

    if duration_days is None:
        duration_days = evidence_reasoning.parse_duration_days(duration)

    # 1. Recognition (original text preserved; variants/typos/multilingual)
    recognition = normalize_symptoms(text or "", language)
    symptoms = list(dict.fromkeys(
        [evidence_reasoning.canonical_symptom(s) for s in (canonical_symptoms or []) if s]
        + recognition["recognized"]
        + extract_symptoms(recognition["canonicalized_text"] or "")
    ))
    symptoms = [s for s in symptoms if s]

    reported = set(symptoms)
    context_text = " ; ".join([
        _as_text(medical_history),
        _as_text(family_history),
        _as_text(existing_conditions),
        _as_text(conditions),
        _as_text(exposures),
    ])
    labs = _normalize_labs(lab_values)

    # 2. ML ranking (optional, shown separately from knowledge relevance)
    ml = _model_predict(symptoms) if symptoms else None
    ml_by_disease: dict[int, float] = {}
    ml_unmatched: list[dict] = []
    if ml:
        for item in (ml.get("top") or [{"condition": ml["condition"],
                                         "confidence": ml.get("confidence")}]):
            disease = _resolve_disease(db, item["condition"])
            if disease is not None:
                ml_by_disease[disease.id] = max(
                    ml_by_disease.get(disease.id, 0.0), float(item.get("confidence") or 0.0))
            else:
                ml_unmatched.append({
                    "model_label": item["condition"],
                    "model_confidence": item.get("confidence"),
                    "note": "The model label has no linked knowledge entry; it is not expanded.",
                })

    # 3. Knowledge candidates + context
    candidates = _knowledge_candidates(db, symptoms)
    condition_rows: list[dict] = []

    for entry in candidates.values():
        disease = entry["disease"]
        risk = _risk_matches(db, disease, context_text, age, sex)
        labs_matched = _lab_matches(db, disease, labs, age, sex)
        context_support = min(0.25, 0.06 * len(risk) + 0.05 * len(labs_matched))
        base = entry["knowledge_relevance"]
        ml_confidence = ml_by_disease.get(disease.id)
        if ml_confidence is not None:
            combined = 0.55 * base + 0.20 * context_support + 0.25 * ml_confidence
        else:
            combined = 0.75 * base + 0.25 * context_support
        supporting = [item["symptom"] for item in entry["matched"]]
        relation_types = sorted({item["relationship_type"] for item in entry["matched"]})
        significance = sorted({
            item["clinical_significance"] for item in entry["matched"]
            if item.get("clinical_significance")
        })
        stages = sorted({
            item["stage"] for item in entry["matched"] if item.get("stage")
        })
        sections = _profile_sections(db, disease)
        condition_rows.append({
            **_disease_brief(disease),
            "supporting_symptoms": supporting,
            "relationship_types": relation_types,
            "relationship_significance": significance,
            "documented_stages": stages,
            "profile_sections": sections,
            "knowledge_relevance": base,
            "context_support": round(context_support, 3),
            "model_confidence": ml_confidence,
            "ranking_score": round(min(0.99, combined), 3),
            "matched_risk_factors": risk,
            "documented_lab_findings": labs_matched,
            "missing_information": _missing_common_symptoms(db, disease, reported),
            "distinguishing_features": _differentials_for(db, disease),
            "investigations_to_discuss": _tests_for(db, disease),
            "why_it_appeared": (
                "Reported symptoms match documented "
                + "/".join(relation_types).lower()
                + " features: " + ", ".join(supporting) + "."
                + (" Highest documented significance: "
                   + ", ".join(significance[:2]).lower() + "."
                   if significance else "")
                + (" Patient context adds documented risk-factor or laboratory support."
                   if context_support else "")
                + (" The ML model also ranked this condition highly."
                   if ml_confidence is not None else "")
            ),
            "evidence_sources": list(entry["sources"].values()),
        })

    # 3b. Model-only conditions (a ranked consideration, never knowledge-backed)
    known_ids = {row["disease_id"] for row in condition_rows}
    for disease_id, confidence in ml_by_disease.items():
        if disease_id in known_ids:
            continue
        disease = db.query(Disease).filter(Disease.id == disease_id).first()
        if disease is None:
            continue
        condition_rows.append({
            **_disease_brief(disease),
            "supporting_symptoms": [],
            "relationship_types": [],
            "knowledge_relevance": 0.0,
            "context_support": 0.0,
            "model_confidence": confidence,
            "ranking_score": round(0.25 * confidence, 3),
            "matched_risk_factors": [],
            "documented_lab_findings": [],
            "missing_information": _missing_common_symptoms(db, disease, reported),
            "distinguishing_features": _differentials_for(db, disease),
            "investigations_to_discuss": _tests_for(db, disease),
            "why_it_appeared": (
                "The ML model ranked this condition, but the current knowledge base has "
                "no provenanced symptom links matching the reported terms. Treat it as a "
                "model-only prompt for professional discussion."
            ),
            "evidence_sources": [],
        })

    condition_rows.sort(
        key=lambda row: (-row["ranking_score"], -row["knowledge_relevance"],
                         row["canonical_name"]))
    condition_rows = condition_rows[:8]

    # 4. Red flags: DB knowledge (via the 9.0 engine) + independent rules
    recommendation_result = recommendation_engine.assess(
        db,
        canonical_symptoms=symptoms,
        patient_age=age,
        patient_sex=sex,
        jurisdiction=jurisdiction,
    )
    assessment_block = recommendation_result["assessment"]
    red_flags = list(assessment_block.get("red_flags") or [])
    combo_flags = red_flag_engine.evaluate(symptoms, text, severity)
    if answer_inputs and answer_inputs.get("escalate"):
        combo_flags = list(combo_flags) + [{
            "rule_code": "RF.FOLLOWUP.ESCALATION",
            "symptom": answer_inputs["symptoms"][-1]
            if answer_inputs["symptoms"] else "reported warning sign",
            "severity": "critical",
            "action": "EMERGENCY_CARE",
            "message": (
                "A follow-up answer describes a warning sign. Do not wait - seek "
                "urgent or emergency professional care now (India: 108)."
            ),
            "source": "follow-up safety screen",
        }]
    existing_actions = {(f.get("symptom"), f.get("action")) for f in red_flags}
    for flag in combo_flags:
        if (flag.get("symptom"), flag.get("action")) in existing_actions:
            continue
        red_flags.append(flag)
    red_flags.sort(key=lambda f: {"critical": 0, "high": 1, "medium": 2}.get(
        f.get("severity"), 9))
    urgent = any(f.get("action") in ("EMERGENCY_CARE", "URGENT_REVIEW")
                 for f in red_flags)

    # 5. Missing information + questions (never assumed)
    missing: list[str] = []
    questions: list[dict] = []
    if age is None:
        missing.append("Age was not provided.")
        questions.append({"field": "age", "question": "How old are you?",
                          "why": "Age changes the relevance of documented risk factors."})
    if not sex:
        missing.append("Sex was not provided.")
        questions.append({"field": "sex", "question": "What sex were you assigned at birth?",
                          "why": "Some documented risk factors and reference contexts are sex-specific."})
    if not duration:
        missing.append("Symptom duration was not provided.")
        questions.append({"field": "duration", "question": "How long have you had these symptoms?",
                          "why": "Acute and chronic patterns point to different considerations."})
    if not severity:
        missing.append("Symptom severity was not provided.")
        questions.append({"field": "severity",
                          "question": "How severe are the symptoms - mild, moderate or severe?",
                          "why": "Severity is required before escalating breathing or chest symptoms."})
    if not context_text.strip():
        missing.append("Medical and family history were not provided.")
        questions.append({"field": "medical_history",
                          "question": "Do you have any ongoing conditions or a relevant family history?",
                          "why": "Documented risk factors can raise or lower a consideration's relevance."})
    for row in condition_rows[:3]:
        for symptom in row["missing_information"][:2]:
            questions.append({
                "field": "symptom",
                "question": f"Have you also had {symptom}?",
                "why": f"Not reported, but documented as a common feature of {row['canonical_name']}.",
            })
    if not symptoms:
        missing.append("No canonical symptom was recognized.")
        questions.append({
            "field": "symptoms",
            "question": "Can you describe your symptoms in another way?",
            "why": "No recognized concept means the knowledge ranking is empty, not reassuring.",
        })

    # 5b. MediMind 10.0 - structured evidence reasoning + abstention.
    # 13.7: documented laboratory values that match a disease finding are
    # passed as explicit evidence. An abnormal value can corroborate; a value
    # inside the stored band becomes a contradiction, never support.
    lab_evidence: dict[int, list[dict]] = {}
    for row in condition_rows:
        findings = row.get("documented_lab_findings") or []
        if findings:
            lab_evidence[row["disease_id"]] = findings

    evidence_assessment = evidence_reasoning.reason(
        db,
        symptoms=symptoms,
        lab_evidence=lab_evidence,
        negative_findings=negative_findings,
        age=age,
        sex=sex,
        duration_days=duration_days,
        severity=severity,
        exposures=exposures,
        test_results=test_results,
        conditions=list(conditions or []) + (
            list(existing_conditions)
            if isinstance(existing_conditions, (list, tuple)) else []
        ),
        medications=medications,
        pregnancy=pregnancy,
    )
    evidence_internal = evidence_assessment.pop("_internal", {})
    follow_up = followup_engine.select_questions(
        db,
        symptoms=symptoms,
        text=text,
        severity=severity,
        candidates=evidence_internal.get("candidates") or [],
        answered=answered_ids,
        age=age,
        sex=sex,
        duration_known=duration_days is not None,
    )

    # 13.0 - workflow context (allergies, previous diagnoses, prior reports,
    # report usage) is attached to the evidence context so the gate can show
    # exactly what was used. It never adds clinical evidence by itself.
    if extra_context:
        evidence_assessment.setdefault("context_used", {}).update(extra_context)

    # Merge the 9.1 context ranking's documented risk-factor matches into the
    # evidence candidates. This is stored knowledge, not an inference.
    risk_by_disease = {
        row["disease_id"]: row.get("matched_risk_factors") or []
        for row in condition_rows
    }
    for candidate in evidence_assessment.get("possible_conditions", []):
        candidate["matched_risk_factors"] = risk_by_disease.get(
            candidate["disease_id"], [])
        candidate["exposure_history"] = list(exposures or [])

    # 6. Recommendations/evidence from the existing safe-category engine
    recommendations = assessment_block.get("recommendations") or []
    evidence = assessment_block.get("evidence") or {}
    differential_note = assessment_block.get("differential_considerations") or []

    limitations = [
        "Ranking scores combine curated symptom relevance, supplied context and "
        "(when available) model output; they are NOT clinical probabilities.",
        "Model confidence is a statistical output on a held-out split - not the "
        "chance that a person has the condition.",
        "The knowledge base is a controlled, limited set; absence of a condition "
        "is not reassurance.",
        "Missing information was not estimated or imputed.",
        "Emergency rules are screening aids; they do not replace professional triage.",
        "No external prospective validation has been performed for this layer.",
    ]

    return {
        "recognized_symptoms": {
            "canonical": symptoms,
            "variants_found": recognition["variants_found"],
            "negated": recognition["negated"],
            "raw_text_preserved": recognition["raw_text"],
            "source_language": recognition["source_language"],
            "canonicalized_text": recognition["canonicalized_text"],
            "recognition_notes": recognition["unmatched_notes"],
        },
        "possible_conditions": condition_rows,
        "ranked_conditions": condition_rows,
        "missing_information": missing,
        "questions_to_ask": questions,
        "red_flags": red_flags,
        "urgent_warning": urgent,
        "recommendations": recommendations,
        "evidence": evidence,
        "differential_notes": differential_note,
        "context_used": {
            "age": age,
            "sex": sex,
            "duration": duration,
            "duration_days": duration_days,
            "severity": severity,
            "exposures": list(exposures or []),
            "explicit_negative_findings": list(negative_findings or []),
            "test_results_reported": sorted((test_results or {}).keys()),
            "medical_history_provided": bool(_as_text(medical_history)),
            "family_history_provided": bool(_as_text(family_history)),
            "existing_conditions_provided": bool(_as_text(existing_conditions)),
            "measurements_provided": bool(measurements),
            "conditions_reported": list(conditions or []),
            "medications_reported": list(medications or []),
            "pregnancy_provided": pregnancy is not None,
            "lab_values_provided": sorted(labs.keys()),
            "note": "Only explicitly supplied context is used; nothing is imputed.",
        },
        "assessment_status": evidence_assessment["status"],
        "interface_status": (
            "URGENT_MEDICAL_ATTENTION" if urgent else evidence_assessment["status"]
        ),
        "evidence_assessment": evidence_assessment,
        "follow_up": follow_up,
        "follow_up_answers_applied": answered_ids,
        "model": {
            "top_match_used_for_verdict": False,
            "top_match_note": (
                "The model's highest-ranked class is retained for evaluation and is "
                "never converted into a named condition. The verdict above comes "
                "from structured evidence only."
            ),
            "available": bool(ml),
            "model_name": (_load_model() or {}).get("name"),
            "trained_at": (_load_model() or {}).get("trained_at"),
            "metrics": (_load_model() or {}).get("metrics") or {},
            "top_predictions": (ml or {}).get("top") or [],
            "unmatched_model_labels": ml_unmatched,
            "confidence_vs_probability": (
                "Model confidence is shown separately from knowledge relevance. "
                "Neither is a clinical probability."
            ),
        },
        "jurisdiction": jurisdiction,
        "not_a_diagnosis": True,
        "disclaimer": (
            "These are possible considerations based on the information provided - "
            "not a medical diagnosis and not a substitute for professional care. "
            "Seek emergency care immediately for severe or worsening symptoms."
        ) if not urgent else (
            "This preliminary check suggests a possibly urgent situation. Do not "
            "wait - seek urgent or emergency professional care now (India: 108)."
        ),
        "limitations": limitations,
        "engine_version": ENGINE_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


def disease_knowledge_detail(db: Session, disease_id: int) -> dict | None:
    """Full Phase-2 knowledge model for one disease (read-only)."""
    disease = db.query(Disease).filter(Disease.id == disease_id).first()
    if disease is None:
        return None
    sources = {s.id: s for s in db.query(ClinicalSource).all()}
    symptom_rows = db.query(DiseaseSymptom).filter(
        DiseaseSymptom.disease_id == disease_id).all()
    risk_rows = db.query(DiseaseRiskFactor).filter(
        DiseaseRiskFactor.disease_id == disease_id).all()
    finding_rows = db.query(DiseaseFinding).filter(
        DiseaseFinding.disease_id == disease_id).all()
    test_rows = db.query(DiseaseTest).filter(
        DiseaseTest.disease_id == disease_id).all()
    try:
        aliases = json.loads(disease.aliases_json or "{}")
    except (TypeError, ValueError):
        aliases = {}
    return {
        **_disease_brief(disease),
        "common_name": disease.common_name,
        "aliases": aliases,
        "description": disease.description,
        "causes": json.loads(disease.causes_json or "[]"),
        "prevention": json.loads(disease.prevention_json or "[]"),
        "monitoring": json.loads(disease.monitoring_json or "[]"),
        "red_flag_summaries": json.loads(disease.red_flags_json or "[]"),
        "symptoms": [
            {
                "symptom": row.symptom_name,
                "relationship_type": row.relationship_type,
                "evidence_level": row.evidence_level,
                "population_context": row.population_context,
                "age_context": row.age_context,
                "sex_context": row.sex_context,
                "notes": row.notes,
                "source": _source_brief(sources.get(row.source_id)),
            }
            for row in symptom_rows
        ],
        "risk_factors": [
            {"factor": row.factor, "category": row.category,
             "source": _source_brief(sources.get(row.source_id))}
            for row in risk_rows
        ],
        "clinical_findings": [
            {"finding": row.finding, "parameter_code": row.parameter_code,
             "source": _source_brief(sources.get(row.source_id))}
            for row in finding_rows
        ],
        "diagnostic_investigations": [
            {"test_name": row.test_name, "parameter_code": row.parameter_code,
             "purpose": row.purpose, "source": _source_brief(sources.get(row.source_id))}
            for row in test_rows
        ],
        "differentials": _differentials_for(db, disease, limit=10),
        "note": "Structured reference knowledge - never a diagnosis or treatment plan.",
    }


__all__ = [
    "assess",
    "disease_knowledge_detail",
    "model_info",
    "DATASET_LABEL_MAP",
    "ENGINE_VERSION",
]
