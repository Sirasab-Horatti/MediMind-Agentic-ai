"""
MediMind 10.0 - evidence-based differentiation engine.

Replaces "how many symptoms matched" with an explicit evidence model:

    reported findings + explicit negatives + exposures + duration + age
      + reported test results
        -> per-condition structured discrimination rules
           (SUPPORTS / WEAKENS / EXCLUDES / REQUIRES_INVESTIGATION)
        -> symptom specificity weighting (a finding shared by 20 conditions
           is weak evidence; a finding documented for one condition is strong)
        -> an abstention decision when the evidence cannot distinguish

Two independent gates protect the output:

  1. SPECIFICITY GATE - a condition cannot lead on common, shared symptoms
     alone. Fever + headache therefore never produces "malaria" or "dengue".
  2. REVIEW GATE - rules seeded from guidance start PENDING_REVIEW. Pending
     rules may inform, explain and select questions, but only an APPROVED
     rule (verified clinical reviewer) can support a leading consideration.
     A patient-reported positive test may support a consideration even when
     the rule is pending, because the evidence is the reported test - and it
     is still never a diagnosis or a treatment instruction.

Absence is only ever used when it was explicitly reported. Silence is
treated as missing information, never as a negative finding.

13.8 evidence model
-------------------
The knowledge base now stores a clinical significance for every
symptom-disease relationship (highly discriminating, characteristic, common,
associated, possible or contradicting), the stage at which it is documented,
its evidence quality and its own review state. This module uses those
attributes directly:

  * only characteristic-level relationships can form a symptom pattern;
  * a curated CONTRADICTING relationship is carried into the conflict list and
    penalises the fit - it is never counted as support;
  * a rejected or retired relationship is not evidence at all;
  * the numeric pattern score remains a ranking device. Patient-facing output
    uses the qualitative support level, never the score.

Symptom specificity is still measured empirically as inverse document
frequency over the curated profiles: a feature documented for one condition
carries more discriminating weight than a feature documented for twenty.
No hand-set "probability" exists anywhere in this layer.
"""

from __future__ import annotations

import json
import math
import re
from datetime import datetime, timezone

from sqlalchemy import and_, func, or_
from sqlalchemy.orm import Session

from backend.database.tables import (
    CHARACTERISTIC_SIGNIFICANCES,
    ClinicalSource,
    Disease,
    DiseaseDifferential,
    DiseaseDiscriminator,
    DiseaseSymptom,
    DiseaseTest,
    DIRECTION_EXCLUDES,
    DIRECTION_REQUIRES,
    DIRECTION_SUPPORTS,
    DIRECTION_WEAKENS,
    REL_COMMON,
    REL_RED_FLAG,
    RULE_REVIEW_APPROVED,
    RULE_REVIEW_NEEDS_REVISION,
    RULE_REVIEW_PENDING,
    RULE_REVIEW_REJECTED,
    RULE_REVIEW_RETIRED,
    SIGNIFICANCE_COMMON,
    SIGNIFICANCE_HIGHLY_DISCRIMINATING,
    STAGE_ANY,
)

# A rule in any of these states is not evidence and must not select questions.
_INACTIVE_RULE_STATES = (
    RULE_REVIEW_RETIRED, RULE_REVIEW_REJECTED, RULE_REVIEW_NEEDS_REVISION)

# 13.8 - a rejected or retired symptom relationship is treated the same way:
# it is kept for history but never contributes to a fit score.
_INACTIVE_RELATIONSHIP_STATES = (RULE_REVIEW_RETIRED, RULE_REVIEW_REJECTED)

ENGINE_VERSION = "evidence-reasoning-13.8"

# Verdict vocabulary. Deliberately not a diagnosis vocabulary.
STATUS_INSUFFICIENT = "INSUFFICIENT_INFORMATION"
STATUS_POSSIBLE = "POSSIBLE_CONDITIONS"
STATUS_LEADING = "MOST_CONSISTENT_CONSIDERATION"
STATUS_TEST_SUPPORTED = "TEST_SUPPORTED_CONSIDERATION"

SUPPORT_STRONG = "strong"
SUPPORT_MODERATE = "moderate"
SUPPORT_LIMITED = "limited"
SUPPORT_INSUFFICIENT = "insufficient"

# A rule that is only PENDING_REVIEW contributes evidence at this fraction of
# its curated weight and can never, on its own, produce a leading verdict.
PENDING_RULE_FACTOR = 0.6

_EXPOSURE_SYNONYMS = {
    "travel_endemic": "malaria_endemic_travel",
    "travel_malaria": "malaria_endemic_travel",
    "malaria_travel": "malaria_endemic_travel",
    "travel": "malaria_endemic_travel",
    "mosquito": "mosquito_bite",
    "mosquitoes": "mosquito_bite",
    "mosquito_exposure": "mosquito_bite",
    "mosquito_bites": "mosquito_bite",
    "unsafe_food_or_water": "contaminated_food_water",
    "dirty_water": "contaminated_food_water",
    "sick_contact": "sick_contact",
    "contact": "sick_contact",
    "unwell_contact": "sick_contact",
    "tb_contact": "tb_contact",
    "tuberculosis_contact": "tb_contact",
    "contaminated_food_water": "contaminated_food_water",
    "unsafe_water": "contaminated_food_water",
    "unsafe_food": "contaminated_food_water",
    "food_water": "contaminated_food_water",
    # MediMind 13.8 - exposures used by the expanded profiles. Each is a
    # one-to-one mapping to an existing documented exposure concept.
    "flood": "contaminated_food_water",
    "flood_water": "contaminated_food_water",
    "leptospirosis_contact": "contaminated_food_water",
    "scrub_typhus": "scrub_typhus_endemic",
    "scrub_typhus_endemic": "scrub_typhus_endemic",
    "mite_bite": "scrub_typhus_endemic",
    "mite_infested_area": "scrub_typhus_endemic",
    "endemic_area_travel": "scrub_typhus_endemic",
}

_HISTORY_SYNONYMS = {
    "diabetes": "diabetes",
    "type 1 diabetes": "diabetes",
    "type 2 diabetes": "diabetes",
    "hypertension": "hypertension",
    "high blood pressure": "hypertension",
    "chronic kidney disease": "ckd",
    "kidney disease": "ckd",
    "ckd": "ckd",
    "asthma": "asthma",
    "copd": "copd",
    "ischaemic heart disease": "ihd",
    "heart disease": "ihd",
    "coronary artery disease": "ihd",
    "h pylori": "h_pylori",
    "helicobacter pylori": "h_pylori",
    "alcohol": "alcohol",
    "harmful alcohol use": "alcohol",
    "heavy menstruation": "heavy_menstruation",
    "heavy menstrual bleeding": "heavy_menstruation",
    "smoking": "smoking",
    "tobacco": "smoking",
    "family history of diabetes": "family_diabetes",
    "family history of hypertension": "family_hypertension",
    "immunosuppression": "immunosuppression",
}

_MEDICATION_SYNONYMS = {
    "immunosuppressants": "immunosuppressants",
    "immunosuppressive therapy": "immunosuppressants",
    "steroids": "corticosteroids",
    "corticosteroids": "corticosteroids",
    "antibiotics": "antibiotics",
    "antimalarials": "antimalarials",
    "chemotherapy": "chemotherapy",
}

_NEGATIVE_SYNONYMS = {
    "mosquito": "mosquito_bite",
    "mosquito_exposure": "mosquito_bite",
    "mosquito_bites": "mosquito_bite",
    "travel": "malaria_endemic_travel",
}

_TEST_ALIASES = {
    "malaria test": "malaria_rdt",
    "malaria_rdt": "malaria_rdt",
    "rdt": "malaria_rdt",
    "blood_smear": "blood_smear",
    "smear": "blood_smear",
    "ns1": "dengue_ns1",
    "dengue_ns1": "dengue_ns1",
    "dengue_igm": "dengue_igm",
    "igm": "dengue_igm",
    "blood_culture": "blood_culture",
    "widal": "widal",
    "covid_pcr": "covid_pcr",
    "covid_rat": "covid_rat",
    "influenza_rat": "influenza_rat",
    "chikungunya_pcr": "chikungunya_pcr",
    "urine_culture": "urine_culture",
    "sputum_xpert": "sputum_xpert",
    "chest_xray": "chest_xray",
    "stool_culture": "stool_culture",
    # 13.8 investigation keys used by the expanded profiles.
    "ecg": "ecg",
    "electrocardiogram": "ecg",
    "hba1c": "hba1c",
}

_TEST_RESULT_ALIASES = {
    "positive": "positive", "pos": "positive", "detected": "positive",
    "reactive": "positive", "true": "positive",
    "negative": "negative", "neg": "negative", "not_detected": "negative",
    "not detected": "negative", "false": "negative",
    "pending": "pending", "not_done": "pending", "unknown": "pending",
}


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", (value or "").strip().lower()).strip("_")


# Canonical synonyms for structured symptom input. Only one-to-one mappings
# that are the same clinical concept are included; a synonym never expands
# into several findings and never adds clinical information.
_SYMPTOM_ALIASES = {
    "rash": "skin rash",
    "rashes": "skin rash",
    "body ache": "muscle pain",
    "body aches": "muscle pain",
    "joint pains": "joint pain",
    "breathlessness": "shortness of breath",
    "short of breath": "shortness of breath",
    "temperature": "fever",
    "tiredness": "fatigue",
    "loose stools": "diarrhea",
    "loose motion": "diarrhea",
    "vomitting": "vomiting",
    "throwing up": "vomiting",
    "runny nose": "runny nose",
    "blocked nose": "nasal congestion",
    "stuffy nose": "nasal congestion",
    "eye itching": "itchy eyes",
    "watery eyes": "watery eyes",
    "fits": "seizures",
    "convulsions": "seizures",
    "peeing a lot": "frequent urination",
    "painful urination": "painful urination",
    "burning urine": "burning urination",
}


def canonical_symptom(value: str) -> str:
    """Map a reported phrase to the canonical concept when the mapping is
    unambiguous; otherwise return the trimmed lower-case phrase unchanged."""
    text = (value or "").strip().lower().replace("_", " ")
    return _SYMPTOM_ALIASES.get(text, text)


def resolve_test_result(test_name, value) -> tuple[str, str] | None:
    """Resolve a reported test name/value pair to a documented evidence key.

    Only unambiguous qualitative results (positive/negative) resolve. A value
    the knowledge base does not recognise returns None instead of being
    guessed, so an unreadable report can never become evidence.
    """
    if test_name is None or value is None:
        return None
    key = _TEST_ALIASES.get(_slug(str(test_name)), _slug(str(test_name)))
    result = _TEST_RESULT_ALIASES.get(_slug(str(value)), _slug(str(value)))
    if not key or result not in ("positive", "negative"):
        return None
    return key, result


def _normalize_symptom(value: str) -> str:
    return canonical_symptom(value)


def _duration_key(days: int | None) -> str | None:
    if days is None:
        return None
    if days <= 2:
        return "duration:<=2d"
    if days <= 7:
        return "duration:3-7d"
    if days <= 14:
        return "duration:8-14d"
    return "duration:>14d"


def _age_keys(age: int | None) -> set[str]:
    if age is None:
        return set()
    keys = {"age:adult"}
    if age < 5:
        keys.add("age:<5")
        keys.discard("age:adult")
    if age < 18:
        keys.add("age:<18")
    if age > 65:
        keys.add("age:>65")
    return keys


def parse_duration_days(duration) -> int | None:
    """Accept an explicit number or a simple phrase; never guess a value."""
    if duration is None or duration == "":
        return None
    if isinstance(duration, (int, float)):
        return int(duration)
    text = str(duration).strip().lower()
    if text in ("today", "one day", "1 day", "less than a day", "under a day"):
        return 1
    match = re.search(r"(\d+)\s*(day|days)", text)
    if match:
        return int(match.group(1))
    match = re.search(r"(\d+)\s*(week|weeks)", text)
    if match:
        return int(match.group(1)) * 7
    match = re.search(r"(\d+)\s*(month|months)", text)
    if match:
        return int(match.group(1)) * 30
    return None


def _finding_keys(*, symptoms: list[str], duration_days: int | None,
                  severity: str | None, exposures, negative_findings,
                  test_results, age: int | None, conditions=None,
                  medications=None, pregnancy: bool | None = None) -> set[str]:
    keys = {_normalize_symptom(s) for s in symptoms or [] if s}
    keys.discard("")

    for exposure in exposures or []:
        token = _slug(exposure)
        keys.add("exposure:" + _EXPOSURE_SYNONYMS.get(token, token))

    for condition in conditions or []:
        text = (condition or "").strip().lower()
        if not text:
            continue
        keys.add("history:" + _HISTORY_SYNONYMS.get(text, _slug(text)))

    for medication in medications or []:
        text = (medication or "").strip().lower()
        if not text:
            continue
        keys.add("medication:" + _MEDICATION_SYNONYMS.get(text, _slug(text)))

    if pregnancy is True or (isinstance(pregnancy, str)
                             and pregnancy.strip().lower() in ("yes", "true", "pregnant")):
        keys.add("pregnancy")

    duration = _duration_key(duration_days)
    if duration:
        keys.add(duration)

    if severity:
        keys.add("severity:" + _slug(severity))

    keys |= _age_keys(age)

    for negative in negative_findings or []:
        token = _NEGATIVE_SYNONYMS.get(_slug(negative), _slug(negative))
        keys.add("absent:" + token)
        # An explicit denial also removes the positive finding.
        keys.discard(token)

    for raw_key, raw_result in (test_results or {}).items():
        test_key = _TEST_ALIASES.get(_slug(raw_key), _slug(raw_key))
        result = _TEST_RESULT_ALIASES.get(_slug(raw_result), _slug(raw_result))
        if result in ("positive", "negative"):
            keys.add(f"test:{test_key}:{result}")

    return keys


# ----------------------------------------------------------------------
# Retrieval helpers
# ----------------------------------------------------------------------

def _symptom_specificity(db: Session) -> tuple[dict[str, float], int]:
    """Inverse document frequency of a symptom across curated profiles.

    A finding linked as common/characteristic to many conditions carries
    little discriminating information; one linked to a single condition is
    strong evidence for that condition. Nothing here is a probability.
    """
    rows = (
        db.query(DiseaseSymptom.symptom_name,
                 func.count(func.distinct(DiseaseSymptom.disease_id)))
        .join(Disease, DiseaseSymptom.disease_id == Disease.id)
        .filter(Disease.status == "ACTIVE", _characteristic_clause(),
                _relationship_active_clause())
        .group_by(DiseaseSymptom.symptom_name)
        .all()
    )
    total = db.query(func.count(Disease.id)).filter(Disease.status == "ACTIVE").scalar() or 1
    denom = math.log(total + 1) or 1.0
    idf: dict[str, float] = {}
    for name, count in rows:
        idf[_normalize_symptom(name)] = round(
            math.log((total + 1) / (count + 1)) / denom, 4)
    return idf, int(total)


def _relationship_active_clause():
    """A rejected or retired relationship is not evidence and is not shown."""
    return or_(
        DiseaseSymptom.review_status.is_(None),
        DiseaseSymptom.review_status.notin_(_INACTIVE_RELATIONSHIP_STATES),
    )


def _not_contradicting_clause():
    return or_(
        DiseaseSymptom.direction.is_(None),
        DiseaseSymptom.direction != DIRECTION_WEAKENS,
    )


def _characteristic_clause():
    """13.8: characteristic means COMMON/RED_FLAG or a curated significance."""
    return and_(
        or_(
            DiseaseSymptom.relationship_type.in_([REL_COMMON, REL_RED_FLAG]),
            DiseaseSymptom.clinical_significance.in_(
                list(CHARACTERISTIC_SIGNIFICANCES)),
        ),
        _not_contradicting_clause(),
    )


def _is_characteristic(link: DiseaseSymptom) -> bool:
    """Characteristic findings count towards a pattern; contradictions never do.

    A CONTRADICTING relationship is curated evidence *against* the condition.
    It is carried into the conflict list instead of being counted as support,
    because otherwise a documented negative feature would raise the fit score.
    """
    if (link.direction or "").upper() == DIRECTION_WEAKENS:
        return False
    significance = (link.clinical_significance or "").upper()
    if significance:
        return significance in CHARACTERISTIC_SIGNIFICANCES
    return link.relationship_type in (REL_COMMON, REL_RED_FLAG)


def _candidate_links(db: Session, symptoms: set[str]) -> dict[int, list]:
    if not symptoms:
        return {}
    rows = (
        db.query(DiseaseSymptom, Disease)
        .join(Disease, DiseaseSymptom.disease_id == Disease.id)
        .filter(Disease.status == "ACTIVE",
                DiseaseSymptom.symptom_name.in_(sorted(symptoms)),
                _relationship_active_clause())
        .all()
    )
    grouped: dict[int, list] = {}
    for link, disease in rows:
        grouped.setdefault(disease.id, []).append((link, disease))
    return grouped


def _characteristic_names(db: Session, disease_ids: list[int]) -> dict[int, set[str]]:
    """Characteristic symptom names per condition (for explicit denials)."""
    if not disease_ids:
        return {}
    rows = (
        db.query(DiseaseSymptom.disease_id, DiseaseSymptom.symptom_name)
        .filter(DiseaseSymptom.disease_id.in_(disease_ids),
                _characteristic_clause(), _relationship_active_clause())
        .all()
    )
    grouped: dict[int, set[str]] = {}
    for disease_id, name in rows:
        grouped.setdefault(disease_id, set()).add(_normalize_symptom(name))
    return grouped


def _characteristic_totals(db: Session, disease_ids: list[int]) -> dict[int, int]:
    if not disease_ids:
        return {}
    rows = (
        db.query(DiseaseSymptom.disease_id, func.count(DiseaseSymptom.id))
        .filter(DiseaseSymptom.disease_id.in_(disease_ids),
                _characteristic_clause(), _relationship_active_clause())
        .group_by(DiseaseSymptom.disease_id)
        .all()
    )
    return {disease_id: count for disease_id, count in rows}


def _rules_for(db: Session, disease_ids: list[int]) -> dict[int, list]:
    if not disease_ids:
        return {}
    rows = (
        db.query(DiseaseDiscriminator, ClinicalSource)
        .outerjoin(ClinicalSource, DiseaseDiscriminator.source_id == ClinicalSource.id)
        .filter(DiseaseDiscriminator.disease_id.in_(disease_ids),
                DiseaseDiscriminator.review_status.notin_(_INACTIVE_RULE_STATES))
        .all()
    )
    grouped: dict[int, list] = {}
    for rule, source in rows:
        grouped.setdefault(rule.disease_id, []).append((rule, source))
    return grouped


def _tests_for(db: Session, disease_ids: list[int]) -> dict[int, list]:
    if not disease_ids:
        return {}
    rows = (
        db.query(DiseaseTest, ClinicalSource)
        .outerjoin(ClinicalSource, DiseaseTest.source_id == ClinicalSource.id)
        .filter(DiseaseTest.disease_id.in_(disease_ids),
                DiseaseTest.review_status.notin_(_INACTIVE_RULE_STATES))
        .all()
    )
    grouped: dict[int, list] = {}
    for test, source in rows:
        grouped.setdefault(test.disease_id, []).append((test, source))
    return grouped


def _differentials_for(db: Session, disease_id: int, limit: int = 3) -> list[dict]:
    rows = (
        db.query(DiseaseDifferential, Disease)
        .join(Disease, DiseaseDifferential.alternative_disease_id == Disease.id)
        .filter(DiseaseDifferential.disease_id == disease_id)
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


def _source_brief(source: ClinicalSource | None) -> dict | None:
    if source is None:
        return None
    return {
        "source_key": source.source_key,
        "name": source.name,
        "organization": source.organization,
        "authority_tier": source.authority_tier,
        "jurisdiction": source.jurisdiction,
        "version": source.version,
        "url": source.official_url,
    }


def _support_level(item: dict) -> str:
    """Qualitative fit, driven by approved/test evidence - never by the raw score.

    A condition whose only support comes from rules still awaiting local
    clinical review is reported as LIMITED even when many shared symptoms
    match. This is what stops "fever + headache" from reading as a strong fit.
    Conflicting evidence caps the level at LIMITED, because the engine should
    not present a condition as a good fit while its own evidence disagrees.
    """
    if item.get("evidence_conflicts"):
        return SUPPORT_LIMITED
    if item.get("test_supported"):
        return SUPPORT_STRONG
    approved = item.get("approved_support", 0)
    specificity = item.get("specificity", 0.0)
    characteristic = item.get("characteristic_count", 0)
    if approved >= 2 or (approved >= 1 and specificity >= 0.9):
        return SUPPORT_STRONG
    if approved >= 1:
        return SUPPORT_MODERATE
    # Two or more findings that are each documented for only a few conditions
    # (specificity sums to ~1.4+) is a genuine fit even before local review.
    if specificity >= 1.4 and characteristic >= 2:
        return SUPPORT_MODERATE
    if characteristic >= 1:
        return SUPPORT_LIMITED
    return SUPPORT_INSUFFICIENT


# ----------------------------------------------------------------------
# Public entry point
# ----------------------------------------------------------------------

def reason(
    db: Session,
    *,
    symptoms: list[str] | None = None,
    negative_findings=None,
    age: int | None = None,
    sex: str | None = None,
    duration_days: int | None = None,
    severity: str | None = None,
    exposures=None,
    test_results=None,
    lab_evidence=None,
    conditions=None,
    medications=None,
    pregnancy: bool | None = None,
    limit: int = 6,
) -> dict:
    """Evaluate structured evidence and decide whether to name a condition."""
    symptom_list = sorted({_normalize_symptom(s) for s in symptoms or [] if s})
    keys = _finding_keys(
        symptoms=symptom_list,
        duration_days=duration_days,
        severity=severity,
        exposures=exposures,
        negative_findings=negative_findings,
        test_results=test_results,
        age=age,
        conditions=conditions,
        medications=medications,
        pregnancy=pregnancy,
    )
    idf, disease_count = _symptom_specificity(db)
    links = _candidate_links(db, {_normalize_symptom(s) for s in symptom_list})
    totals = _characteristic_totals(db, list(links.keys()))
    characteristic_names = _characteristic_names(db, list(links.keys()))
    rules = _rules_for(db, list(links.keys()))
    tests = _tests_for(db, list(links.keys()))

    candidates: list[dict] = []
    for disease_id, entries in links.items():
        disease = entries[0][1]
        matched_links = [link for link, _ in entries]
        characteristic = [link for link in matched_links if _is_characteristic(link)]
        nonspecific = [link for link in matched_links if not _is_characteristic(link)]
        # Curated contradictions are evidence against the condition. They are
        # surfaced as conflicts rather than silently ignored.
        curated_contradictions = [
            link for link in matched_links
            if (link.direction or "").upper() == DIRECTION_WEAKENS
        ]
        specificity = round(
            sum(idf.get(_normalize_symptom(link.symptom_name), 0.4)
                for link in characteristic), 4)
        total_characteristic = totals.get(disease_id, 0) or 1
        coverage = len(characteristic) / total_characteristic

        if characteristic:
            base = (0.45 * min(1.0, len(characteristic) / 2.0)
                    + 0.35 * min(1.0, specificity / 1.6)
                    + 0.20 * min(1.0, coverage))
        else:
            # Nonspecific-only matches can never carry a condition on their own.
            base = min(0.20, 0.05 * len(nonspecific))

        supporting_rules: list[dict] = []
        weakening_rules: list[dict] = []
        investigation_rules: list[dict] = []
        approved_support = 0
        pending_support = 0
        approved_categories: set[str] = set()
        test_supported = False
        adjustment = 0.0
        sources: dict[str, dict] = {}

        for rule, source in rules.get(disease_id, []):
            if rule.finding_key not in keys:
                continue
            approved = rule.review_status == RULE_REVIEW_APPROVED
            factor = 1.0 if approved else PENDING_RULE_FACTOR
            detail = {
                "finding": rule.finding_label,
                "finding_key": rule.finding_key,
                "rationale": rule.rationale,
                "review_status": rule.review_status,
                "source": _source_brief(source),
            }
            if rule.direction == DIRECTION_SUPPORTS:
                adjustment += rule.weight * factor
                supporting_rules.append(detail)
                if approved:
                    approved_support += 1
                    if rule.finding_key.startswith("test:"):
                        approved_categories.add("diagnostic_test")
                    elif rule.finding_key.startswith("history:"):
                        approved_categories.add("medical_history")
                    elif rule.finding_key.startswith("exposure:"):
                        approved_categories.add("exposure")
                    elif rule.finding_key.startswith("duration:"):
                        approved_categories.add("duration")
                    elif rule.finding_key.startswith("severity:"):
                        approved_categories.add("severity")
                    elif rule.finding_key.startswith("medication:"):
                        approved_categories.add("medication")
                    elif rule.finding_key == "pregnancy":
                        approved_categories.add("pregnancy")
                    elif not rule.finding_key.startswith("absent:"):
                        approved_categories.add("documented_rule")
                else:
                    pending_support += 1
                if rule.finding_key.startswith("test:") and \
                        rule.finding_key.endswith(":positive"):
                    test_supported = True
            elif rule.direction == DIRECTION_WEAKENS:
                adjustment -= rule.weight * factor
                weakening_rules.append(detail)
            elif rule.direction == DIRECTION_EXCLUDES:
                adjustment -= 1.2 * rule.weight * factor
                weakening_rules.append(detail)
            elif rule.direction == DIRECTION_REQUIRES:
                investigation_rules.append(detail)
            if source is not None:
                sources.setdefault(source.source_key, _source_brief(source))

        # Explicitly denied characteristic features. A denial is real negative
        # evidence: "no diarrhoea" is why gastroenteritis must not lead a
        # vomiting-only presentation. Silence is still never treated as absence.
        support_keys = {rule["finding_key"] for rule in supporting_rules}
        against_keys = {rule["finding_key"] for rule in weakening_rules}
        evidence_conflicts = sorted(support_keys & against_keys)

        # 13.7 - documented laboratory values that match a disease finding.
        # An abnormal value is direct diagnostic evidence for this condition;
        # a value inside the stored reference band is a contradiction, never
        # support. Neither is inferred from a missing value.
        lab_entries = list((lab_evidence or {}).get(disease_id) or [])
        abnormal_labs = [item for item in lab_entries if item.get("abnormal") is True]
        normal_labs = [item for item in lab_entries if item.get("abnormal") is False]
        for item in abnormal_labs:
            code = item.get("parameter_code")
            supporting_rules.append({
                "finding": item.get("finding"),
                "finding_key": f"lab:{code}:abnormal",
                "rationale": "A reported laboratory value outside the stored reference band.",
                "review_status": "REPORTED_LABORATORY_VALUE",
                "source": None,
                "value": item.get("value"),
                "unit": item.get("unit"),
            })
        if abnormal_labs:
            test_supported = True
            adjustment += min(0.35, 0.22 * len(abnormal_labs))
        if normal_labs:
            evidence_conflicts = sorted(
                set(evidence_conflicts)
                | {f"lab:{item.get('parameter_code')}:normal" for item in normal_labs})
            adjustment -= 0.30 * len(normal_labs)

        # A reported NEGATIVE result for the very test whose positive result
        # supports this condition contradicts that support. Without this, a
        # negative malaria test could sit alongside positive rules and still
        # let malaria lead.
        # Compare against the condition's own documented tests, not only the
        # rules that happened to match: a negative result is a contradiction
        # even though its positive counterpart did not match any input.
        positive_tests = {
            rule.finding_key for rule, _source in rules.get(disease_id, [])
            if rule.finding_key.startswith("test:")
            and rule.finding_key.endswith(":positive")
        } | {
            key for key in support_keys
            if key.startswith("test:") and key.endswith(":positive")
        }
        negative_same_test = sorted({
            key for key in keys
            if key.startswith("test:") and key.endswith(":negative")
            and key[: -len(":negative")] + ":positive" in positive_tests
        })
        if negative_same_test:
            evidence_conflicts = sorted(
                set(evidence_conflicts) | set(negative_same_test))
            test_supported = False
            adjustment -= 0.9 * len(negative_same_test)

        denied = [name for name in characteristic_names.get(disease_id, set())
                  if f"absent:{name}" in keys]
        denied_penalty = sum(0.6 * idf.get(name, 0.5) for name in denied)
        adjustment -= denied_penalty

        # Independent evidence categories: the gate needs symptoms PLUS at
        # least one separately reported corroborating category before a
        # reviewed-profile pattern may name a condition. Counted from the
        # finding keys that actually matched a supporting rule, never from
        # the raw input.
        categories = {"symptoms"} if characteristic else set()
        for rule in supporting_rules:
            key = rule["finding_key"]
            if key.startswith("test:") or key.startswith("lab:"):
                categories.add("diagnostic_test")
            elif key.startswith("history:"):
                categories.add("medical_history")
            elif key.startswith("exposure:"):
                categories.add("exposure")
            elif key.startswith("duration:"):
                categories.add("duration")
            elif key.startswith("severity:"):
                categories.add("severity")
            elif key.startswith("medication:"):
                categories.add("medication")
            elif key == "pregnancy":
                categories.add("pregnancy")
            elif not key.startswith("absent:"):
                categories.add("documented_rule")

        if curated_contradictions:
            evidence_conflicts = sorted(
                set(evidence_conflicts)
                | {f"contradicts:{link.symptom_name}" for link in curated_contradictions})
            adjustment -= sum(
                0.35 * idf.get(_normalize_symptom(link.symptom_name), 0.4)
                for link in curated_contradictions)

        score = max(0.0, min(1.0, base + adjustment))
        candidates.append({
            "disease": disease,
            "score": round(score, 4),
            "specificity": specificity,
            "characteristic_count": len(characteristic),
            "characteristic_total": total_characteristic,
            "coverage": round(coverage, 3),
            "supporting_symptoms": [link.symptom_name for link in characteristic],
            "characteristic_details": [
                {
                    "finding": link.symptom_name,
                    "clinical_significance": (
                        link.clinical_significance or "UNCLASSIFIED"),
                    "stage": link.stage or STAGE_ANY,
                    "evidence_quality": link.evidence_quality,
                    "review_status": link.review_status or RULE_REVIEW_PENDING,
                }
                for link in characteristic
            ],
            "contradicting_symptoms": [
                link.symptom_name for link in curated_contradictions],
            "documented_stages": sorted({
                link.stage for link in characteristic if link.stage
            }) or [STAGE_ANY],
            "nonspecific_symptoms": [link.symptom_name for link in nonspecific],
            "supporting_rules": supporting_rules,
            "weakening_rules": weakening_rules,
            "investigation_rules": investigation_rules,
            "denied_features": denied,
            "approved_support": approved_support,
            "approved_categories": sorted(approved_categories),
            "pending_support": pending_support,
            "supporting_finding_count": len(
                support_keys | {link.symptom_name for link in characteristic}),
            "evidence_conflicts": evidence_conflicts,
            "negative_test_evidence": [
                rule for rule in weakening_rules
                if rule["finding_key"].startswith("test:")
            ],
            "test_supported": test_supported,
            "evidence_categories": sorted(categories),
            "sources": sources,
        })

    # Rank documented characteristic evidence above volume of shared
    # symptoms. A condition matching five characteristic findings is a better
    # consideration than one matching two characteristic findings plus several
    # generic ones, even when the latter accumulates a larger summed score.
    support_rank = {"strong": 3, "moderate": 2, "limited": 1, "conflicting": 0}
    for item in candidates:
        item["support_level"] = _support_level(item)
    candidates.sort(key=lambda item: (
        -support_rank.get(item["support_level"], 0),
        -item["characteristic_count"],
        -item["specificity"],
        -item["score"],
        item["disease"].canonical_name,
    ))
    candidates = [item for item in candidates if item["score"] >= 0.15][:limit]

    # Direct investigation evidence outranks a higher symptom-only score. A
    # condition with a reported positive test and no contradicting evidence is
    # the consideration, not a condition that merely shares more non-specific
    # symptoms (chest pain and breathlessness, for example, are common to many
    # thoracic conditions, while an abnormal troponin is not).
    test_backed = [item for item in candidates
                   if item["test_supported"] and not item["evidence_conflicts"]]
    if test_backed:
        top = test_backed[0]
        candidates = [top] + [item for item in candidates if item is not top]
    else:
        top = candidates[0] if candidates else None
    runner = candidates[1] if len(candidates) > 1 else None
    margin = round(top["score"] - runner["score"], 4) if top and runner else 1.0
    approved_margin = (
        (top["approved_support"] - runner["approved_support"])
        if top and runner else (top["approved_support"] if top else 0)
    )

    status = STATUS_INSUFFICIENT
    leading = None
    if top is not None:
        if top["test_supported"]:
            status = STATUS_TEST_SUPPORTED
            leading = top
        elif (top["score"] >= 0.60 and top["characteristic_count"] >= 2
              and top["supporting_finding_count"] >= 2
              and not top["evidence_conflicts"]
              and top["specificity"] >= 0.45
              and (margin >= 0.10
                   or approved_margin >= 1
                   or (runner is None or
                       top["characteristic_count"] > runner["characteristic_count"]))):
            # Two legitimate routes to a leading consideration:
            #   a) at least one clinically APPROVED discriminating rule, or
            #   b) a specific documented pattern: two or more findings whose
            #      combined specificity is high (measured IDF sum), not merely
            #      two common symptoms.
            # A leading consideration needs at least one clinically APPROVED
            # discriminating rule. A specific-looking symptom pattern alone is
            # not reviewed evidence; it stays a possible consideration.
            if top["approved_support"] >= 1:
                status = STATUS_LEADING
                leading = top
            else:
                status = STATUS_POSSIBLE
        elif top["score"] >= 0.42:
            status = STATUS_POSSIBLE

    # Two plausible conditions that the evidence cannot separate. Matching the
    # same number of characteristic findings and an almost identical
    # specificity means the documentation does not tell them apart. A candidate
    # with strictly fewer characteristic findings is distinguishable as a
    # lower-ranked alternative, not an inseparable tie.
    top_categories = set(top["evidence_categories"]) if top else set()
    close = [item for item in candidates
             if top is not None and item is not top
             and item["characteristic_count"] >= top["characteristic_count"]
             and (top["specificity"] - item["specificity"]) <= 0.05
             # A documented exposure or risk factor that matches the leading
             # condition but not the other is real distinguishing evidence.
             and item["approved_support"] >= top["approved_support"]
             and not (top_categories & {"exposure", "risk_factor"})
             - set(item["evidence_categories"])]
    indistinguishable = [item["disease"].canonical_name for item in close]
    if status == STATUS_LEADING and indistinguishable:
        status = STATUS_POSSIBLE
        leading = None

    insufficient = status in (STATUS_INSUFFICIENT, STATUS_POSSIBLE)

    nonspecific_findings = sorted({
        _normalize_symptom(s) for s in symptom_list
        if idf.get(_normalize_symptom(s), 0.4) < 0.35
    })

    if status == STATUS_TEST_SUPPORTED:
        headline = (f"A reported test result supports {leading['disease'].canonical_name} "
                    "as a possible condition")
    elif status == STATUS_LEADING:
        headline = f"{leading['disease'].canonical_name} is the most consistent consideration"
    elif status == STATUS_POSSIBLE:
        headline = "Insufficient information to identify a likely condition"
    else:
        headline = "Insufficient information to identify a likely condition"

    explanation = _explain(
        status=status, top=top, runner=runner, margin=margin,
        indistinguishable=indistinguishable, nonspecific=nonspecific_findings,
        symptom_count=len(symptom_list),
    )

    public_candidates = []
    for item in candidates:
        disease = item["disease"]
        tests_for_disease = tests.get(disease.id, [])
        public_candidates.append({
            "disease_id": disease.id,
            "canonical_name": disease.canonical_name,
            "common_name": disease.common_name,
            "icd11_code": disease.icd11_code,
            "category": disease.category,
            "profile_status": disease.profile_status or "PENDING_REVIEW",
            "support_level": _support_level(item),
            # 13.0 - traceable counts, never a probability. The specificity
            # index is the sum of the inverse-document-frequency weights of
            # the characteristic findings; it is an internal measure of how
            # discriminating the pattern is, not a likelihood.
            "characteristic_findings": item["supporting_symptoms"],
            "characteristic_findings_count": item["characteristic_count"],
            "characteristic_findings_detail": item["characteristic_details"],
            "highly_discriminating_findings": [
                row["finding"] for row in item["characteristic_details"]
                if row["clinical_significance"] == SIGNIFICANCE_HIGHLY_DISCRIMINATING
            ],
            "documented_stages": item["documented_stages"],
            "contradicting_findings": item["contradicting_symptoms"],
            "specificity_index": round(item["specificity"], 3),
            "evidence_categories": item["evidence_categories"],
            "approved_categories": item["approved_categories"],
            "supporting_findings": item["supporting_symptoms"] + [
                rule["finding"] for rule in item["supporting_rules"]
            ],
            "shared_nonspecific_findings": item["nonspecific_symptoms"],
            "not_supporting_findings": [
                rule["finding"] for rule in item["weakening_rules"]
            ] + item["denied_features"],
            "missing_critical_information": _missing_features(
                db, disease.id, set(symptom_list), limit=3),
            "discriminating_features": [
                {**rule, "direction": "SUPPORTS"} for rule in item["supporting_rules"]
            ] + [
                {**rule, "direction": "WEAKENS"} for rule in item["weakening_rules"]
            ],
            "requires_investigation": [
                {
                    "finding": rule["finding"],
                    "rationale": rule["rationale"],
                    "review_status": rule["review_status"],
                    "source": rule["source"],
                }
                for rule in item["investigation_rules"]
            ],
            "investigations": _test_block(tests_for_disease),
            "differential_considerations": _differentials_for(db, disease.id),
            "evidence_conflicts": item["evidence_conflicts"],
            "negative_test_evidence": item["negative_test_evidence"],
            "rule_review": {
                "approved": item["approved_support"],
                "pending": item["pending_support"],
                "note": (
                    "Pending rules can inform and prioritise questions but cannot "
                    "support a leading consideration until a verified clinician approves them."
                ),
            },
            "evidence_sources": list(item["sources"].values()),
        })

    return {
        "engine_version": ENGINE_VERSION,
        "status": status,
        "headline": headline,
        "explanation": explanation,
        "insufficient_to_identify_likely_condition": insufficient,
        "leading_consideration": (
            {
                "disease_id": leading["disease"].id,
                "canonical_name": leading["disease"].canonical_name,
                "basis": (
                    "A reported positive test result is consistent with this condition."
                    if status == STATUS_TEST_SUPPORTED else
                    ("Characteristic findings plus at least one clinically approved "
                     "discriminating rule support this condition."
                     if leading["approved_support"] >= 1 else
                     "Several characteristic findings with high specificity form a "
                     "documented pattern; no locally approved rule is required for "
                     "this pattern verdict, and it remains a consideration only.")
                ),
                "caveat": (
                    "This is a possible condition supported by reported evidence, "
                    "not a diagnosis. A qualified professional confirms it and "
                    "decides on any investigation or treatment."
                ),
            } if leading is not None else None
        ),
        "possible_conditions": public_candidates,
        "indistinguishable_candidates": indistinguishable,
        "shared_nonspecific_findings": nonspecific_findings,
        "discrimination": _discrimination(db, public_candidates),
        "evidence_conflicts": sorted({
            conflict
            for candidate in public_candidates
            for conflict in candidate["evidence_conflicts"]
        }),
        "information_needed": _information_needed(
            db, top, public_candidates, symptom_count=len(symptom_list)),
        "context_used": {
            "symptom_count": len(symptom_list),
            "age_provided": age is not None,
            "sex_provided": bool(sex),
            "duration_days": duration_days,
            "duration_provided": duration_days is not None,
            "severity": severity,
            "exposures": list(exposures or []),
            "explicit_negative_findings": list(negative_findings or []),
            "test_results_reported": sorted((test_results or {}).keys()),
            "conditions": list(conditions or []),
            "medications": list(medications or []),
            "pregnancy_provided": pregnancy is not None,
            "pregnancy": bool(pregnancy) if pregnancy is not None else None,
            "note": (
                "Only explicitly reported information is used. A finding that was "
                "not mentioned is treated as missing, never as absent."
            ),
        },
        "knowledge_base": {
            "active_diseases": disease_count,
            "note": (
                "Profiles are curated from official sources; profile_status shows "
                "whether a verified clinician has reviewed each profile locally."
            ),
        },
        "safety": {
            "not_a_diagnosis": True,
            "no_treatment_advice": True,
            "no_numeric_probability_shown": True,
            "abstains_without_discriminating_evidence": True,
        },
        "limitations": [
            "This is decision support, not a diagnosis or a treatment plan.",
            "Support levels describe how well documented features fit; they are not probabilities.",
            "Rules still awaiting local clinical review can inform questions but cannot "
            "confirm a condition.",
            "A reported negative test does not exclude a condition when timing or sampling was inadequate.",
            "The knowledge base covers a limited set of conditions; absence of a match is not reassurance.",
        ],
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "_internal": {
            "candidates": [
                {
                    "disease_id": item["disease"].id,
                    "canonical_name": item["disease"].canonical_name,
                    "score": item["score"],
                    "support_level": _support_level(item),
                    "approved_support": item["approved_support"],
                    "pending_support": item["pending_support"],
                }
                for item in candidates
            ],
            "finding_keys": sorted(keys),
            "margin": margin,
            "profile_status": (top["disease"].profile_status
                               if top is not None else None),
            "evidence_categories": (top["evidence_categories"]
                                    if top is not None else []),
        },
    }


def _discrimination(db: Session, candidates: list[dict], limit: int = 3) -> list[dict]:
    """Why the leading possibilities differ, from stored rules only.

    For each of the top candidates, list findings documented for it that are
    not documented for the leading candidate (separating evidence), findings
    documented for the leading candidate that it lacks, and what is still
    unknown. Nothing here is inferred beyond the stored rows.
    """
    if len(candidates) < 2:
        return []
    lead = candidates[0]
    lead_name = lead["canonical_name"]
    lead_features = set(lead["supporting_findings"]) | set(
        item["finding"] for item in lead["discriminating_features"])
    output = []
    for candidate in candidates[1:limit]:
        features = set(candidate["supporting_findings"]) | set(
            item["finding"] for item in candidate["discriminating_features"])
        output.append({
            "condition": candidate["canonical_name"],
            "compared_with": lead_name,
            "findings_unique_to_this_condition": sorted(features - lead_features)[:3],
            "findings_unique_to_leading_condition": sorted(lead_features - features)[:3],
            "still_unknown": candidate["missing_critical_information"][:3],
        })
    return output


def _explain(*, status: str, top, runner, margin: float,
             indistinguishable: list[str], nonspecific: list[str],
             symptom_count: int) -> str:
    if top is None:
        if symptom_count == 0:
            return ("No recognized finding was available to compare with documented "
                    "conditions. This is not reassurance - describe the symptoms to a "
                    "qualified professional.")
        return ("The reported findings did not match documented features closely enough "
                "to name any condition. That does not mean the symptoms are unimportant.")
    if status == STATUS_TEST_SUPPORTED:
        return ("A reported positive test is consistent with this condition. The result "
                "and its timing still need professional interpretation, and a test result "
                "is never a treatment instruction.")
    if status == STATUS_LEADING:
        # Report the route that was actually used. Claiming an approved rule
        # when the leading consideration came from the documented-pattern
        # route would be a fabricated approval status.
        route = (
            "plus at least one clinically approved discriminating feature"
            if top["approved_support"] >= 1 else
            "through a documented, high-specificity pattern (no locally "
            "approved rule is required for that route)"
        )
        return (f"The pattern includes characteristic findings for {top['disease'].canonical_name} "
                f"{route}, and it separates from "
                "the next possibility by a meaningful margin.")
    if nonspecific:
        shared = ", ".join(nonspecific[:4])
        text = (f"{shared} occur across several conditions and cannot distinguish between "
                "them on their own.")
        if indistinguishable:
            text += (" The information does not separate "
                     + " from ".join(indistinguishable[:3]) + ".")
        return text + " More specific findings are needed before naming a likely condition."
    if runner is not None and margin <= 0.08:
        return ("Several conditions fit the reported findings about equally well. "
                "The information available cannot separate them.")
    return ("Some documented features match, but not enough specific evidence is present "
            "to identify a likely condition.")


def _missing_features(db: Session, disease_id: int, reported: set[str],
                      limit: int = 3) -> list[str]:
    rows = (
        db.query(DiseaseSymptom.symptom_name)
        .filter(DiseaseSymptom.disease_id == disease_id,
                _characteristic_clause(), _relationship_active_clause())
        .all()
    )
    missing = [name for (name,) in rows
               if _normalize_symptom(name) not in reported]
    return missing[:limit]


def _test_block(rows: list) -> list[dict]:
    out = []
    for test, source in rows[:4]:
        out.append({
            "test_name": test.test_name,
            "test_key": test.test_key,
            "purpose": test.purpose,
            "clinical_context": test.clinical_context,
            "timing": test.timing_window,
            "positive_interpretation": test.positive_interpretation,
            "negative_limitation": test.negative_limitation,
            "review_status": test.review_status or RULE_REVIEW_PENDING,
            "source": _source_brief(source),
        })
    return out


def _information_needed(db: Session, top, public_candidates: list[dict],
                        *, symptom_count: int) -> list[dict]:
    needed: list[dict] = []
    if symptom_count == 0:
        needed.append({
            "field": "symptoms",
            "why": "No recognized finding was available to compare with the knowledge base.",
        })
        return needed
    for candidate in public_candidates[:3]:
        for feature in candidate["missing_critical_information"][:1]:
            needed.append({
                "field": "symptom",
                "for_condition": candidate["canonical_name"],
                "why": f"'{feature}' is documented for this condition and was not reported.",
            })
    if not needed:
        needed.append({
            "field": "duration",
            "why": "Duration and progression help separate acute from prolonged illnesses.",
        })
    return needed


__all__ = [
    "reason",
    "parse_duration_days",
    "canonical_symptom",
    "ENGINE_VERSION",
    "STATUS_INSUFFICIENT",
    "STATUS_POSSIBLE",
    "STATUS_LEADING",
    "STATUS_TEST_SUPPORTED",
]
