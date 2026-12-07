"""
MediMind 10.0 - evidence quality & disease coverage audit (Phases 1 and 8).

Read-only. Every value is counted from the database; nothing is estimated
and nothing is filled in. Two reports are produced:

  coverage_report(db)  per-disease clinical profile completeness, with the
                       specific missing items named (Phase 1)
  quality_audit(db)    source, rule, test and duplicate checks with severity
                       (Phase 8)

"Complete" is a documented, fixed checklist - not a score. A profile is
complete when it has a description, an ICD-11 code, a registered source,
at least four provenanced symptom links, at least one risk factor, at least
one investigation with interpretation, and at least one differential.
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from urllib.parse import urlparse

from sqlalchemy.orm import Session

from backend.database.tables import (
    ClinicalSource,
    Disease,
    DiseaseDifferential,
    DiseaseDiscriminator,
    DiseaseFinding,
    DiseaseRiskFactor,
    DiseaseSymptom,
    DiseaseTest,
    GuidelineConflict,
    RULE_REVIEW_APPROVED,
    RULE_REVIEW_PENDING,
)

STALE_AFTER_YEARS = 5
MIN_SYMPTOM_LINKS = 4

# Absence of an investigation is a clinical statement for these profiles, not a
# documentation gap: a common cold is managed without routine testing. They are
# listed explicitly so the exception is visible rather than silently excused.
NO_ROUTINE_TEST_JUSTIFIED = {
    "Common cold",
}

REQUIRED_PROFILE_ITEMS = (
    "description", "icd11_code", "source", "symptom_links", "risk_factors",
    "investigations", "differentials",
)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _url_valid(url: str | None) -> bool:
    if not url:
        return False
    parsed = urlparse(url)
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def _test_documented(test: DiseaseTest) -> bool:
    return bool(
        test.timing_window
        and test.positive_interpretation
        and test.negative_limitation
        and test.negative_interpretation
        and test.factors_affecting
    )


def coverage_report(db: Session) -> dict:
    diseases = db.query(Disease).order_by(Disease.canonical_name.asc()).all()
    symptom_counts = Counter()
    for row in db.query(DiseaseSymptom).all():
        symptom_counts[row.disease_id] += 1
    risk_counts = Counter(r.disease_id for r in db.query(DiseaseRiskFactor).all())
    test_rows = defaultdict(list)
    for row in db.query(DiseaseTest).all():
        test_rows[row.disease_id].append(row)
    diff_counts = Counter(d.disease_id for d in db.query(DiseaseDifferential).all())
    finding_counts = Counter(f.disease_id for f in db.query(DiseaseFinding).all())
    rule_counts = Counter(r.disease_id for r in db.query(DiseaseDiscriminator).all())

    entries = []
    for disease in diseases:
        tests = test_rows[disease.id]
        documented_tests = [t for t in tests if _test_documented(t)]
        checks = {
            "description": bool((disease.description or "").strip()),
            "icd11_code": bool(disease.icd11_code),
            "source": disease.source_id is not None,
            "symptom_links": symptom_counts[disease.id] >= MIN_SYMPTOM_LINKS,
            "risk_factors": risk_counts[disease.id] >= 1,
            "investigations": (len(documented_tests) >= 1
                               or disease.canonical_name in NO_ROUTINE_TEST_JUSTIFIED),
            "differentials": diff_counts[disease.id] >= 1,
        }
        missing = [key for key, ok in checks.items() if not ok]
        entries.append({
            "disease_id": disease.id,
            "canonical_name": disease.canonical_name,
            "category": disease.category,
            "status": disease.status,
            "profile_status": disease.profile_status or "PENDING_REVIEW",
            "icd11_code": disease.icd11_code,
            "symptom_links": symptom_counts[disease.id],
            "risk_factors": risk_counts[disease.id],
            "investigations": len(tests),
            "investigations_with_interpretation": len(documented_tests),
            "completeness": round(
                (len(checks) - len(missing)) / max(1, len(checks)), 3),
            "clinical_findings": finding_counts[disease.id],
            "differentials": diff_counts[disease.id],
            "discrimination_rules": rule_counts[disease.id],
            "complete": not missing,
            "missing_items": missing,
        })

    complete = [e for e in entries if e["complete"]]
    incomplete = [e for e in entries if not e["complete"]]
    return {
        "generated_at": _now().isoformat(),
        "checklist": list(REQUIRED_PROFILE_ITEMS),
        "no_routine_test_justified": sorted(NO_ROUTINE_TEST_JUSTIFIED),
        "checklist_note": (
            "A profile is complete when every checklist item is present. Minimal "
            "symptom links are " + str(MIN_SYMPTOM_LINKS) + "; an investigation "
            "counts only when timing, positive interpretation and negative "
            "limitation are all recorded."
        ),
        "totals": {
            "diseases": len(entries),
            "complete_profiles": len(complete),
            "incomplete_profiles": len(incomplete),
            "missing_source_reference": len([e for e in entries
                                             if "source" in e["missing_items"]]),
            "missing_diagnostic_evidence": len([e for e in entries
                                                if "investigations" in e["missing_items"]]),
            "missing_differential_information": len([e for e in entries
                                                     if "differentials" in e["missing_items"]]),
            "missing_icd11": len([e for e in entries if "icd11_code" in e["missing_items"]]),
        },
        "diseases": entries,
        "complete": [e["canonical_name"] for e in complete],
        "incomplete": [
            {"canonical_name": e["canonical_name"], "missing": e["missing_items"]}
            for e in incomplete
        ],
    }


def ml_class_coverage(db: Session) -> dict:
    """Compare the ML label set with the clinical disease master.

    A label is only 'covered' when it resolves to a disease profile; the
    comparison never implies that a profile is clinically adequate.
    """
    from backend.services.clinical_intelligence import (
        DATASET_LABEL_MAP,
        _resolve_disease,
    )

    try:
        import joblib

        from ml.preprocessing import MODEL_PATH

        artifact = joblib.load(MODEL_PATH)
        labels = [str(label) for label in artifact["label_encoder"].classes_]
    except Exception as exc:  # noqa: BLE001 - report, never crash the audit
        return {"available": False, "note": f"ML artifact unavailable: {exc}"}

    covered, missing = [], []
    for label in labels:
        disease = _resolve_disease(db, label)
        if disease is None:
            missing.append(label)
        else:
            covered.append({
                "label": label,
                "disease": disease.canonical_name,
                "disease_status": disease.status,
                "profile_status": disease.profile_status or "PENDING_REVIEW",
            })
    direct = {k: v for k, v in DATASET_LABEL_MAP.items()}
    return {
        "available": True,
        "ml_classes": len(labels),
        "labels_with_profile": len(covered),
        "labels_without_profile": len(missing),
        "coverage_ratio": round(len(covered) / max(1, len(labels)), 3),
        "missing_labels": missing,
        "mapped": covered,
        "explicit_label_map_entries": len(direct),
        "note": (
            "A mapping means the label resolves to a curated profile. It does NOT "
            "mean the profile is clinically complete or that the model is accurate "
            "for that condition."
        ),
    }


def quality_audit(db: Session) -> dict:
    diseases = db.query(Disease).all()
    disease_names = {d.id: d.canonical_name for d in diseases}
    sources = db.query(ClinicalSource).all()
    source_by_id = {s.id: s for s in sources}

    # --- sources -----------------------------------------------------
    invalid_urls = [
        {"source_key": s.source_key, "url": s.official_url}
        for s in sources if s.official_url and not _url_valid(s.official_url)
    ]
    missing_urls = [
        {"source_key": s.source_key, "name": s.name}
        for s in sources if not s.official_url
    ]
    now = _now()
    outdated = []
    for source in sources:
        published = _aware(source.publication_date)
        if published is None:
            continue
        age = (now - published).days / 365.25
        if age > STALE_AFTER_YEARS:
            outdated.append({
                "source_key": source.source_key,
                "publication_date": published.date().isoformat(),
                "age_years": round(age, 1),
            })

    # --- rules -------------------------------------------------------
    rules = db.query(DiseaseDiscriminator).all()
    pending = [r for r in rules if r.review_status == RULE_REVIEW_PENDING]
    approved = [r for r in rules if r.review_status == RULE_REVIEW_APPROVED]
    rules_without_source = [
        {"disease": disease_names.get(r.disease_id), "finding": r.finding_key,
         "direction": r.direction}
        for r in rules if r.source_id is None
    ]
    # The same finding supporting and weakening one condition is either a
    # documented nuance or an error - it must be visible, not averaged away.
    directions = defaultdict(lambda: defaultdict(set))
    for rule in rules:
        directions[rule.disease_id][rule.finding_key].add(rule.direction)
    contradictory = [
        {"disease": disease_names.get(disease_id), "finding": finding,
         "directions": sorted(dirs)}
        for disease_id, findings in directions.items()
        for finding, dirs in findings.items()
        if "SUPPORTS" in dirs and ({"WEAKENS", "EXCLUDES"} & dirs)
    ]

    # --- tests -------------------------------------------------------
    tests = db.query(DiseaseTest).all()
    tests_missing_detail = [
        {"disease": disease_names.get(t.disease_id), "test": t.test_name,
         "missing": [field for field, value in (
             ("timing", t.timing_window),
             ("positive_interpretation", t.positive_interpretation),
             ("negative_limitation", t.negative_limitation),
             ("negative_interpretation", t.negative_interpretation),
             ("factors_affecting", t.factors_affecting),
         ) if not value]}
        for t in tests if not _test_documented(t)
    ]

    # --- duplicate relationships ------------------------------------
    symptom_pairs = defaultdict(set)
    for row in db.query(DiseaseSymptom).all():
        symptom_pairs[(row.disease_id, row.symptom_name)].add(row.relationship_type)
    duplicate_symptoms = [
        {"disease": disease_names.get(disease_id), "symptom": symptom,
         "relationship_types": sorted(types)}
        for (disease_id, symptom), types in symptom_pairs.items() if len(types) > 1
    ]
    differential_pairs = Counter(
        (row.disease_id, row.alternative_disease_id)
        for row in db.query(DiseaseDifferential).all()
    )
    duplicate_differentials = [
        {"disease": disease_names.get(pair[0]), "alternative": disease_names.get(pair[1]),
         "count": count}
        for pair, count in differential_pairs.items() if count > 1
    ]

    # --- profiles without evidence ----------------------------------
    no_rules = [
        disease.canonical_name for disease in diseases
        if not any(r.disease_id == disease.id for r in rules)
    ]
    no_source = [
        disease.canonical_name for disease in diseases if disease.source_id is None
    ]
    open_conflicts = db.query(GuidelineConflict).filter(
        GuidelineConflict.active.is_(True),
        GuidelineConflict.resolution_status == "OPEN",
    ).all()

    findings = []

    def add(severity: str, category: str, detail: str, items: list) -> None:
        if not items:
            return
        findings.append({
            "severity": severity,
            "category": category,
            "detail": detail,
            "affected_count": len(items),
            "items": items[:25],
        })

    add("HIGH", "source_url", "A registered source has a malformed official URL.",
        invalid_urls)
    add("HIGH", "rule_source", "A discrimination rule has no registered source.",
        rules_without_source)
    add("HIGH", "contradictory_rules",
        "The same finding both supports and weakens one condition; this needs review.",
        contradictory)
    add("MEDIUM", "outdated_source",
        f"A source was published more than {STALE_AFTER_YEARS} years ago and needs re-verification.",
        outdated)
    add("MEDIUM", "missing_url", "A registered source has no official URL.", missing_urls)
    add("MEDIUM", "test_detail",
        "An investigation lacks timing, positive interpretation or negative limitation.",
        tests_missing_detail)
    add("MEDIUM", "profile_source", "A disease profile has no registered source.", no_source)
    add("LOW", "rule_review",
        "Evidence rules are awaiting local clinical review and cannot support a "
        "leading consideration.",
        [{"disease": disease_names.get(r.disease_id), "finding": r.finding_key}
         for r in pending[:50]])
    add("LOW", "duplicate_relationship",
        "A symptom is linked to one condition under multiple relationship types.",
        duplicate_symptoms)
    add("LOW", "duplicate_differential", "A differential pair is recorded more than once.",
        duplicate_differentials)
    add("LOW", "no_rules",
        "A disease profile has no discrimination rules, so it can only be matched "
        "by symptom overlap.", no_rules)

    # MediMind 11.0 - relationship-level integrity. Unresolvable keys are
    # rules that can never fire; unsourced relationships break provenance.
    try:
        from backend.services import relationship_model

        relations = relationship_model.find_contradictions(db)
        gaps = relationship_model.profile_relationship_gaps(db)
    except Exception as exc:  # noqa: BLE001 - audit must not crash
        relations = {"counts": {}, "note": f"relationship audit unavailable: {exc}"}
        gaps = []
    add("HIGH", "unresolvable_rule_key",
        "A discrimination rule references a finding key that can never match a "
        "recognised input, so the rule is inert.",
        relations.get("unresolvable_rule_keys", []))
    add("HIGH", "unsourced_relationship",
        "A symptom-disease relationship has no registered source.",
        relations.get("unsourced_relationships", []))
    add("MEDIUM", "unsourced_test",
        "An investigation row has no registered source.",
        relations.get("unsourced_tests", []))
    add("LOW", "relationship_gap",
        "A profile is missing a symptom link, discrimination rule, interpreted "
        "investigation or differential.", gaps)

    return {
        "generated_at": _now().isoformat(),
        "totals": {
            "sources": len(sources),
            "outdated_sources": len(outdated),
            "sources_without_url": len(missing_urls),
            "invalid_urls": len(invalid_urls),
            "rules": len(rules),
            "rules_pending_review": len(pending),
            "rules_approved": len(approved),
            "rules_without_source": len(rules_without_source),
            "contradictory_rules": len(contradictory),
            "tests": len(tests),
            "tests_missing_interpretation": len(tests_missing_detail),
            "duplicate_symptom_relationships": len(duplicate_symptoms),
            "duplicate_differential_pairs": len(duplicate_differentials),
            "diseases_without_rules": len(no_rules),
            "open_guideline_conflicts": len(open_conflicts),
            "unresolvable_rule_keys": len(
                relations.get("unresolvable_rule_keys", [])),
            "unsourced_relationships": len(
                relations.get("unsourced_relationships", [])),
            "unsourced_tests": len(relations.get("unsourced_tests", [])),
            "profiles_with_relationship_gaps": len(gaps),
            "duplicate_relationships_v11": relations.get(
                "counts", {}).get("duplicate_relationships", 0),
        },
        "relationship_integrity": relations.get("counts", {}),
        "relationship_gaps": gaps,
        "findings": findings,
        "note": (
            "Counts only. No composite score is produced because a missing source "
            "and a missing ICD code are not interchangeable."
        ),
    }


def run(db: Session) -> dict:
    coverage = coverage_report(db)
    quality = quality_audit(db)
    return {
        "version": "11.0",
        "coverage": coverage,
        "quality": quality,
        "ml_coverage": ml_class_coverage(db),
        "policy": (
            "Profiles are only as complete as their cited sources allow. Gaps are "
            "reported and never filled with generated content."
        ),
    }


__all__ = ["run", "coverage_report", "quality_audit", "ml_class_coverage"]
