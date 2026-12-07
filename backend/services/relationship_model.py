"""
MediMind 11.0 - symptom-disease relationship quality model.

The knowledge base stores *relationships* (a symptom, a disease, a
relationship type and a source). A relationship is only useful if the
reasoning layer can explain why it exists and how much it discriminates.
This module derives that explanation from stored data - it never invents
clinical facts:

    specificity   inverse document frequency across curated profiles.
                  A finding documented for 30 conditions carries little
                  information; one documented for a single condition
                  carries a lot. This is a documentation statistic, not a
                  probability.
    role          common / characteristic / associated / possible /
                  red-flag (the stored relationship type).
    explanation   a sentence assembled from the relationship type, the
                  documented prevalence across profiles and the source.

It also detects relationship defects that must not be silently accepted:

    * a symptom linked to the same disease twice under different types;
    * a contradiction where one rule supports a finding and another
      weakens or excludes the same finding for the same disease;
    * a rule whose finding key can never match a recognised input;
    * a relationship, rule or test with no registered source;
    * a profile with no rules, no interpreted investigation or no
      differential.
"""

from __future__ import annotations

import math
import re

from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.database.tables import (
    ClinicalSource,
    Disease,
    DiseaseDifferential,
    DiseaseDiscriminator,
    DiseaseSymptom,
    DiseaseTest,
    DIRECTION_EXCLUDES,
    DIRECTION_SUPPORTS,
    DIRECTION_WEAKENS,
    REL_COMMON,
    REL_RED_FLAG,
    RULE_REVIEW_REJECTED,
    RULE_REVIEW_RETIRED,
)

SPECIFICITY_BANDS = (
    (0.00, 0.25, "very_shared", "shared by many conditions - almost no discriminating value"),
    (0.25, 0.60, "shared", "shared by several conditions - limited discriminating value"),
    (0.60, 1.00, "discriminative", "documented for relatively few conditions"),
    (1.00, 9.99, "characteristic", "documented for very few conditions - strong for this condition"),
)

_TEST_KEY = re.compile(r"^test:[a-z0-9_]+:(positive|negative)$")
_DURATION_KEY = re.compile(r"^duration:(<=2d|3-7d|8-14d|>14d)$")
_AGE_KEY = re.compile(r"^age:(<\d+|>\d+|adult)$")

# Negative findings can describe an exposure ("no mosquito exposure"), so the
# resolver accepts the small, explicit exposure vocabulary as well.
_EXPOSURE_TOKENS = {
    "mosquito_bite", "malaria_endemic_travel", "sick_contact", "tb_contact",
    "contaminated_food_water",
}


def _norm(value: str | None) -> str:
    return (value or "").strip().lower()


def specificity_table(db: Session) -> dict:
    """Per-symptom documentation statistics across ACTIVE profiles."""
    rows = (
        db.query(
            func.lower(DiseaseSymptom.symptom_name),
            func.count(func.distinct(DiseaseSymptom.disease_id)),
            func.count(DiseaseSymptom.id),
        )
        .join(Disease, DiseaseSymptom.disease_id == Disease.id)
        .filter(Disease.status == "ACTIVE",
                DiseaseSymptom.relationship_type.in_([REL_COMMON, REL_RED_FLAG]))
        .group_by(func.lower(DiseaseSymptom.symptom_name))
        .all()
    )
    total = db.query(func.count(Disease.id)).filter(
        Disease.status == "ACTIVE").scalar() or 1
    denominator = math.log(total + 1) or 1.0

    table: dict[str, dict] = {}
    for symptom, disease_count, link_count in rows:
        score = round(math.log((total + 1) / (disease_count + 1)) / denominator, 4)
        band, meaning = "very_shared", SPECIFICITY_BANDS[0][3]
        for low, high, name, text in SPECIFICITY_BANDS:
            if low <= score < high:
                band, meaning = name, text
                break
        table[symptom] = {
            "symptom": symptom,
            "disease_count": int(disease_count),
            "link_count": int(link_count),
            "specificity": score,
            "band": band,
            "meaning": meaning,
        }
    return {"active_diseases": int(total), "symptoms": table}


def explain_link(link: DiseaseSymptom, specificity: dict | None,
                 source: ClinicalSource | None) -> str:
    """Why this symptom is associated with this disease, from stored data."""
    name = _norm(link.symptom_name)
    stats = (specificity or {}).get(name) or {}
    role = {
        REL_COMMON: "a commonly documented feature",
        REL_RED_FLAG: "a documented warning feature",
        "ASSOCIATED": "a documented associated feature",
        "POSSIBLE": "a documented possible feature",
    }.get(link.relationship_type, "a documented feature")
    if stats:
        reason = (
            f"Documented as {role} in {stats['disease_count']} curated "
            f"condition profile(s); {stats['meaning']}."
        )
    else:
        reason = f"Documented as {role}."
    if source is not None:
        reason += f" Source: {source.organization} - {source.name}."
    else:
        reason += " No registered source is linked to this relationship."
    return reason


def _known_symptom_names(db: Session) -> set[str]:
    names = {
        _norm(name)
        for (name,) in db.query(DiseaseSymptom.symptom_name).distinct().all()
    }
    try:
        from backend.database.tables import SymptomDictionary

        names |= {
            _norm(name)
            for (name,) in db.query(SymptomDictionary.canonical_name).distinct().all()
        }
    except Exception:
        pass
    return {name for name in names if name}


def _known_test_keys(db: Session) -> set[str]:
    return {
        _norm(key)
        for (key,) in db.query(DiseaseTest.test_key).filter(
            DiseaseTest.test_key.isnot(None)).distinct().all()
        if key
    }


def key_is_resolvable(key: str, symptoms: set[str], test_keys: set[str]) -> bool:
    """Whether a rule's finding key can ever match a structured input."""
    value = _norm(key)
    if not value:
        return False
    if value.startswith("absent:"):
        token = value[len("absent:"):]
        return token in symptoms or token in _EXPOSURE_TOKENS
    if value.startswith("exposure:"):
        return len(value) > len("exposure:")
    if value.startswith("history:"):
        return len(value) > len("history:")
    if value.startswith("medication:"):
        return len(value) > len("medication:")
    if value.startswith("severity:"):
        return len(value) > len("severity:")
    if value in ("pregnancy", "test:pending"):
        return True
    if _DURATION_KEY.match(value) or _AGE_KEY.match(value):
        return True
    if _TEST_KEY.match(value):
        return value.split(":")[1] in test_keys
    return value in symptoms


def find_contradictions(db: Session) -> dict:
    """Relationship defects, each with a concrete row reference."""
    symptoms = _known_symptom_names(db)
    test_keys = _known_test_keys(db)

    # Duplicate symptom concepts per disease under different relationship types.
    duplicate_links = []
    rows = (
        db.query(DiseaseSymptom, Disease)
        .join(Disease, DiseaseSymptom.disease_id == Disease.id)
        .all()
    )
    grouped: dict[tuple[int, str], list[DiseaseSymptom]] = {}
    for link, disease in rows:
        grouped.setdefault((disease.id, _norm(link.symptom_name)), []).append(link)
    for (disease_id, symptom), links in grouped.items():
        if len(links) > 1:
            duplicate_links.append({
                "disease_id": disease_id,
                "disease": links[0] and next(
                    d.canonical_name for l, d in rows if l.id == links[0].id),
                "symptom": symptom,
                "relationship_types": sorted({l.relationship_type for l in links}),
                "link_ids": [l.id for l in links],
            })

    contradictions = []
    # Retired rows are kept for history but are inert; they are excluded from
    # the defect counts so a corrected rule does not look like a live problem.
    rules = db.query(DiseaseDiscriminator, Disease).join(
        Disease, DiseaseDiscriminator.disease_id == Disease.id).filter(
            DiseaseDiscriminator.review_status.notin_(
                (RULE_REVIEW_RETIRED, RULE_REVIEW_REJECTED))).all()
    by_key: dict[tuple[int, str], list[DiseaseDiscriminator]] = {}
    for rule, disease in rules:
        by_key.setdefault((disease.id, _norm(rule.finding_key)), []).append(rule)
    for (disease_id, key), items in by_key.items():
        supports = [r for r in items if r.direction == DIRECTION_SUPPORTS]
        against = [r for r in items
                   if r.direction in (DIRECTION_WEAKENS, DIRECTION_EXCLUDES)]
        if supports and against:
            contradictions.append({
                "type": "opposing_rule_directions",
                "disease_id": disease_id,
                "disease": next(d.canonical_name for r, d in rules if r.id == supports[0].id),
                "finding_key": key,
                "rule_ids": [r.id for r in items],
            })

    unresolvable = [
        {
            "rule_id": rule.id,
            "disease_id": disease.id,
            "disease": disease.canonical_name,
            "finding_key": rule.finding_key,
        }
        for rule, disease in rules
        if not key_is_resolvable(rule.finding_key, symptoms, test_keys)
    ]

    unsourced_links = [
        {"link_id": link.id, "disease_id": link.disease_id,
         "symptom": link.symptom_name}
        for link, _ in rows if link.source_id is None
    ]
    unsourced_rules = [
        {"rule_id": rule.id, "disease_id": disease.id,
         "finding_key": rule.finding_key}
        for rule, disease in rules
        if rule.source_id is None and rule.review_status not in (
                RULE_REVIEW_RETIRED, RULE_REVIEW_REJECTED)
    ]
    unsourced_tests = [
        {"test_id": test.id, "disease_id": test.disease_id,
         "test_name": test.test_name}
        for test in db.query(DiseaseTest).filter(
            DiseaseTest.source_id.is_(None)).all()
    ]

    return {
        "duplicate_relationships": duplicate_links,
        "contradictory_rules": contradictions,
        "unresolvable_rule_keys": unresolvable,
        "unsourced_relationships": unsourced_links,
        "unsourced_rules": unsourced_rules,
        "unsourced_tests": unsourced_tests,
        "counts": {
            "duplicate_relationships": len(duplicate_links),
            "contradictory_rules": len(contradictions),
            "unresolvable_rule_keys": len(unresolvable),
            "unsourced_relationships": len(unsourced_links),
            "unsourced_rules": len(unsourced_rules),
            "unsourced_tests": len(unsourced_tests),
        },
    }


def profile_relationship_gaps(db: Session) -> list[dict]:
    """Per-profile relationship coverage, measured from stored rows."""
    diseases = db.query(Disease).filter(Disease.status == "ACTIVE").all()
    gaps: list[dict] = []
    for disease in diseases:
        rules = db.query(func.count(DiseaseDiscriminator.id)).filter(
            DiseaseDiscriminator.disease_id == disease.id,
            DiseaseDiscriminator.review_status.notin_(
                (RULE_REVIEW_RETIRED, RULE_REVIEW_REJECTED)),
        ).scalar() or 0
        links = db.query(func.count(DiseaseSymptom.id)).filter(
            DiseaseSymptom.disease_id == disease.id).scalar() or 0
        interpreted = db.query(func.count(DiseaseTest.id)).filter(
            DiseaseTest.disease_id == disease.id,
            DiseaseTest.positive_interpretation.isnot(None),
            DiseaseTest.negative_limitation.isnot(None),
        ).scalar() or 0
        differentials = db.query(func.count(DiseaseDifferential.id)).filter(
            DiseaseDifferential.disease_id == disease.id).scalar() or 0
        missing = []
        if links == 0:
            missing.append("symptom_relationships")
        if rules == 0:
            missing.append("discrimination_rules")
        if interpreted == 0:
            missing.append("interpreted_investigation")
        if differentials == 0:
            missing.append("differentials")
        if missing:
            gaps.append({
                "disease_id": disease.id,
                "canonical_name": disease.canonical_name,
                "profile_status": disease.profile_status or "PENDING_REVIEW",
                "symptom_links": links,
                "rules": rules,
                "interpreted_tests": interpreted,
                "differentials": differentials,
                "missing": missing,
            })
    return gaps


__all__ = [
    "specificity_table",
    "explain_link",
    "find_contradictions",
    "profile_relationship_gaps",
    "key_is_resolvable",
    "SPECIFICITY_BANDS",
]
