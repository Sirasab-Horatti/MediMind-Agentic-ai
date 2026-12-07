"""
MediMind 13.1 - clinical dataset audit.

Read-only analysis of the knowledge base, plus derived profile metadata:

    * which of the fifteen required profile elements are actually present
    * which priority conditions are weakest
    * which sources are unlinked, unverified, undated, invalid or stale
    * duplicate conditions and contradictory rules
    * rules awaiting review, ordered by clinical and safety priority
    * investigations whose interpretation is incomplete

The audit never approves anything and never invents clinical facts. Missing
information is reported as missing. Priority is a review-order statistic, not
a clinical judgement.
"""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from urllib.parse import urlparse

from sqlalchemy.orm import Session

from backend.database.tables import (
    ClinicalSource,
    Disease,
    DiseaseComplication,
    DiseaseDifferential,
    DiseaseDiscriminator,
    DiseaseEvidenceLink,
    DiseaseFinding,
    DiseaseGuideline,
    DiseaseRiskFactor,
    DiseaseSymptom,
    DiseaseTest,
    ClinicalRedFlag,
    REL_COMMON,
    REL_RED_FLAG,
    RULE_REVIEW_APPROVED,
    RULE_REVIEW_NEEDS_REVISION,
    RULE_REVIEW_PENDING,
    RULE_REVIEW_REJECTED,
    RULE_REVIEW_RETIRED,
)
from backend.services import relationship_model

STALE_AFTER_YEARS = 5
_VERIFIED_SOURCE_STATES = ("URL_VERIFIED", "VERIFIED", "APPROVED")

# The fifteen elements a complete profile should carry (Phase 1 of 13.1).
PROFILE_ELEMENTS = (
    ("name", "Medical condition name"),
    ("icd11", "Verified ICD-11 code"),
    ("common_symptoms", "Common symptoms"),
    ("characteristic_symptoms", "Characteristic symptoms"),
    ("distinguishing_features", "Findings that distinguish it"),
    ("risk_factors", "Risk factors"),
    ("exposure", "Exposure information"),
    ("duration_progression", "Typical duration and progression"),
    ("clinical_findings", "Important clinical findings"),
    ("investigations", "Relevant investigations"),
    ("test_interpretation", "Positive and negative result interpretation"),
    ("complications", "Important complications"),
    ("emergency_signs", "Emergency warning signs"),
    ("similar_conditions", "Conditions with similar presentation"),
    ("sources", "Official supporting evidence sources"),
)

_PRIORITY_CATEGORY_WEIGHTS = {
    "Infectious": 3.0,
    "Respiratory": 3.0,
    "Gastrointestinal": 3.0,
    "Neurological": 2.5,
    "Cardiovascular": 3.0,
    "Metabolic": 2.5,
    "Dermatological": 2.0,
}

_PRIORITY_KEYWORDS = {
    "fever", "malaria", "dengue", "typhoid", "tuberculosis", "pneumonia",
    "influenza", "covid", "gastroenteritis", "diarrhoea", "diarrhea",
    "dehydration", "meningitis", "stroke", "sepsis", "asthma", "copd",
    "myocardial", "chest pain", "diabetes", "hypoglycaemia", "hypoglycemia",
    "anaphylaxis", "appendicitis", "jaundice", "hepatitis", "urinary",
}


def _aware(value):
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _url_valid(url: str | None) -> bool:
    if not url:
        return False
    parsed = urlparse(url)
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def _norm(value: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (value or "").lower()).strip()


def condition_priorities(db: Session) -> dict[int, dict]:
    """Review priority for each condition: commonness + safety, not diagnosis."""
    diseases = db.query(Disease).all()
    rules = db.query(DiseaseDiscriminator).all()
    red_flags = db.query(ClinicalRedFlag).filter(
        ClinicalRedFlag.active.is_(True)).all()
    tests = db.query(DiseaseTest).all()

    rules_by_disease = Counter(rule.disease_id for rule in rules)
    pending_by_disease = Counter(
        rule.disease_id for rule in rules
        if rule.review_status == RULE_REVIEW_PENDING)
    red_flag_diseases = set()
    for disease in diseases:
        tokens = {_norm(disease.canonical_name), _norm(disease.common_name)}
        for flag in red_flags:
            context = _norm(flag.condition_context)
            if context and any(token and token in context for token in tokens):
                red_flag_diseases.add(disease.id)

    priority: dict[int, dict] = {}
    for disease in diseases:
        score = 0.0
        reasons: list[str] = []
        weight = _PRIORITY_CATEGORY_WEIGHTS.get(disease.category)
        if weight:
            score += weight
            reasons.append(f"{disease.category.lower()} condition")
        name = f"{disease.canonical_name} {disease.common_name}".lower()
        if any(keyword in name for keyword in _PRIORITY_KEYWORDS):
            score += 2.0
            reasons.append("commonly encountered or safety-critical")
        if disease.id in red_flag_diseases or (disease.red_flags_json or "").strip():
            score += 2.0
            reasons.append("has emergency warning signs")
        if rules_by_disease[disease.id]:
            score += min(rules_by_disease[disease.id], 8) * 0.25
            reasons.append(f"{rules_by_disease[disease.id]} evidence rules")
        if pending_by_disease[disease.id]:
            score += 0.5
            reasons.append(f"{pending_by_disease[disease.id]} awaiting review")
        if any(test.disease_id == disease.id for test in tests):
            score += 0.5
        if (disease.profile_completeness or 0) < 0.6:
            score += 1.0
            reasons.append("incomplete profile")
        score = round(min(score, 12.0), 2)
        band = "high" if score >= 6 else "medium" if score >= 3.5 else "routine"
        priority[disease.id] = {
            "score": score,
            "band": band,
            "reasons": reasons,
        }
    return priority


def _profile_elements(db: Session, disease: Disease) -> dict:
    symptoms = db.query(DiseaseSymptom).filter(
        DiseaseSymptom.disease_id == disease.id).all()
    risk_factors = db.query(DiseaseRiskFactor).filter(
        DiseaseRiskFactor.disease_id == disease.id).all()
    findings = db.query(DiseaseFinding).filter(
        DiseaseFinding.disease_id == disease.id).count()
    tests = db.query(DiseaseTest).filter(
        DiseaseTest.disease_id == disease.id).all()
    differentials = db.query(DiseaseDifferential).filter(
        DiseaseDifferential.disease_id == disease.id).count()
    complications = db.query(DiseaseComplication).filter(
        DiseaseComplication.disease_id == disease.id).count()
    rules = db.query(DiseaseDiscriminator).filter(
        DiseaseDiscriminator.disease_id == disease.id).all()
    guidelines = db.query(DiseaseGuideline).filter(
        DiseaseGuideline.disease_id == disease.id).count()
    evidence = db.query(DiseaseEvidenceLink).filter(
        DiseaseEvidenceLink.disease_id == disease.id).count()

    red_flag_symptoms = [
        row for row in symptoms if row.relationship_type == REL_RED_FLAG]
    characteristic = [
        row for row in symptoms
        if row.relationship_type in (REL_COMMON, REL_RED_FLAG)]
    exposures = [
        row for row in risk_factors
        if (row.category or "").lower() in ("exposure", "environmental")]
    interpreted_tests = [
        row for row in tests
        if (row.positive_interpretation or "").strip()
        and (row.negative_limitation or row.negative_interpretation or "").strip()
    ]
    source_ids = {
        row.source_id for row in symptoms if row.source_id
    } | {
        row.source_id for row in risk_factors if row.source_id
    } | {
        row.source_id for row in tests if row.source_id
    } | {
        row.source_id for row in rules if row.source_id
    }
    source_ids |= {
        row.source_id for row in db.query(DiseaseDifferential).filter(
            DiseaseDifferential.disease_id == disease.id).all()
        if row.source_id
    }
    has_sources = bool(source_ids or guidelines or evidence or disease.source_id)

    checks = {
        "name": bool((disease.canonical_name or "").strip()),
        # A code being present is not the same as it being verified. 13.1 has
        # no independent verification record, so this element stays open and
        # is reported honestly instead of being assumed correct.
        "icd11": False,
        "common_symptoms": len(symptoms) >= 2,
        "characteristic_symptoms": bool(characteristic),
        "distinguishing_features": bool(differentials) or any(
            rule.direction in ("SUPPORTS", "WEAKENS", "EXCLUDES")
            for rule in rules),
        "risk_factors": bool(risk_factors),
        "exposure": bool(exposures)
        or any(rule.finding_key.startswith("exposure:") for rule in rules),
        # There is no stored duration/progression field in 13.0; rules may
        # carry duration bands, which is partial evidence at best.
        "duration_progression": any(
            rule.finding_key.startswith("duration:") for rule in rules),
        "clinical_findings": findings > 0,
        "investigations": bool(tests),
        "test_interpretation": bool(tests) and len(interpreted_tests) == len(tests),
        "complications": complications > 0,
        "emergency_signs": bool(red_flag_symptoms) or bool(
            (disease.red_flags_json or "").strip()),
        "similar_conditions": bool(differentials),
        "sources": has_sources,
    }
    missing = [
        {"key": key, "label": label}
        for key, label in PROFILE_ELEMENTS
        if not checks.get(key)
    ]
    filled = len(PROFILE_ELEMENTS) - len(missing)
    return {
        "checks": checks,
        "filled": filled,
        "completeness": round(filled / len(PROFILE_ELEMENTS), 3),
        "missing": missing,
        "counts": {
            "symptoms": len(symptoms),
            "characteristic_symptoms": len(characteristic),
            "risk_factors": len(risk_factors),
            "findings": findings,
            "tests": len(tests),
            "tests_interpreted": len(interpreted_tests),
            "differentials": differentials,
            "complications": complications,
            "rules": len(rules),
            "guidelines": guidelines,
            "evidence_notes": evidence,
            "sources_linked": len(source_ids),
            "icd11_recorded": bool((disease.icd11_code or "").strip()),
        },
    }


def build(db: Session) -> dict:
    now = datetime.now(timezone.utc)
    diseases = db.query(Disease).all()
    disease_by_id = {disease.id: disease for disease in diseases}
    priorities = condition_priorities(db)

    profiles = []
    for disease in diseases:
        elements = _profile_elements(db, disease)
        profiles.append({
            "disease_id": disease.id,
            "canonical_name": disease.canonical_name,
            "common_name": disease.common_name,
            "category": disease.category,
            "icd11_code": disease.icd11_code,
            "profile_status": disease.profile_status or RULE_REVIEW_PENDING,
            "completeness": elements["completeness"],
            "missing": elements["missing"],
            "missing_count": len(elements["missing"]),
            "counts": elements["counts"],
            "priority": priorities[disease.id],
        })
    profiles.sort(key=lambda row: (
        -row["priority"]["score"], row["completeness"],
        row["canonical_name"]))

    # Duplicate / colliding condition names.
    by_name: dict[str, list[dict]] = defaultdict(list)
    for disease in diseases:
        for value in (disease.canonical_name, disease.common_name):
            normalized = _norm(value)
            if normalized:
                by_name[normalized].append({
                    "disease_id": disease.id,
                    "canonical_name": disease.canonical_name,
                    "field": ("canonical_name"
                             if value == disease.canonical_name else "common_name"),
                })
    duplicates = []
    seen_pairs = set()
    for normalized, rows in by_name.items():
        ids = sorted({row["disease_id"] for row in rows})
        if len(ids) > 1:
            key = tuple(ids)
            if key not in seen_pairs:
                seen_pairs.add(key)
                duplicates.append({
                    "normalized_name": normalized,
                    "conditions": [disease_by_id[i].canonical_name for i in ids],
                })

    # Source quality.
    sources = db.query(ClinicalSource).all()
    linked_source_ids = set()
    for model in (DiseaseSymptom, DiseaseRiskFactor, DiseaseTest,
                  DiseaseDifferential, DiseaseComplication,
                  DiseaseDiscriminator):
        for (source_id,) in db.query(model.source_id).filter(
                model.source_id.isnot(None)).distinct().all():
            linked_source_ids.add(source_id)
    for (source_id,) in db.query(Disease.source_id).filter(
            Disease.source_id.isnot(None)).distinct().all():
        linked_source_ids.add(source_id)
    for (source_id,) in db.query(DiseaseGuideline.source_id).filter(
            DiseaseGuideline.source_id.isnot(None)).distinct().all():
        linked_source_ids.add(source_id)
    for (source_id,) in db.query(DiseaseEvidenceLink.source_id).filter(
            DiseaseEvidenceLink.source_id.isnot(None)).distinct().all():
        linked_source_ids.add(source_id)

    source_rows = []
    for source in sources:
        published = _aware(source.publication_date)
        age = round((now - published).days / 365.25, 1) if published else None
        problems = []
        if not _url_valid(source.official_url):
            problems.append("official URL missing or invalid")
        if published is None:
            problems.append("publication date not recorded")
        elif age > STALE_AFTER_YEARS:
            problems.append(f"published {age} years ago")
        if (source.verification_status or "").upper() not in _VERIFIED_SOURCE_STATES:
            problems.append("verification status not confirmed")
        if source.id not in linked_source_ids:
            problems.append("not linked to any knowledge record")
        source_rows.append({
            "source_key": source.source_key,
            "name": source.name,
            "organization": source.organization,
            "authority_tier": source.authority_tier,
            "jurisdiction": source.jurisdiction,
            "specialty": source.specialty,
            "url": source.official_url,
            "publication_date": published.date().isoformat() if published else None,
            "age_years": age,
            "verification_status": source.verification_status,
            "problems": problems,
            "linked": source.id in linked_source_ids,
        })
    source_problem_count = Counter()
    for row in source_rows:
        for problem in row["problems"]:
            source_problem_count[problem.split(" ")[0]] += 1

    try:
        relations = relationship_model.find_contradictions(db)
    except Exception as exc:  # noqa: BLE001 - audit must not fail the request
        relations = {"counts": {}, "contradictory_rules": [],
                     "note": f"relationship audit unavailable: {exc}"}

    tests = db.query(DiseaseTest).all()
    incomplete_tests = [
        test for test in tests
        if not (test.timing_window and test.positive_interpretation
                and test.negative_limitation and test.negative_interpretation
                and test.factors_affecting)
    ]

    rules = db.query(DiseaseDiscriminator).all()
    rule_counts = Counter(rule.review_status for rule in rules)
    pending_rows = []
    for rule in rules:
        if rule.review_status != RULE_REVIEW_PENDING:
            continue
        condition = disease_by_id.get(rule.disease_id)
        priority = priorities.get(rule.disease_id, {"score": 0, "band": "routine"})
        source_missing = rule.source_id is None
        rationale_missing = not (rule.rationale or "").strip()
        pending_rows.append({
            "rule_id": rule.id,
            "disease_id": rule.disease_id,
            "condition": condition.canonical_name if condition else None,
            "finding_key": rule.finding_key,
            "finding_label": rule.finding_label,
            "direction": rule.direction,
            "priority_score": priority["score"],
            "priority_band": priority["band"],
            "missing_source": source_missing,
            "missing_rationale": rationale_missing,
        })
    pending_rows.sort(key=lambda row: (
        -row["priority_score"], row["missing_source"], row["condition"] or ""))

    gap_counter = Counter()
    for profile in profiles:
        for item in profile["missing"]:
            gap_counter[item["key"]] += 1

    incomplete_profiles = [
        {
            "disease_id": row["disease_id"],
            "canonical_name": row["canonical_name"],
            "completeness": row["completeness"],
            "missing": [item["label"] for item in row["missing"]],
            "priority_band": row["priority"]["band"],
        }
        for row in profiles if row["missing_count"]
    ]

    return {
        "generated_at": now.isoformat(),
        "engine_version": "dataset-audit-13.1",
        "summary": {
            "conditions": len(diseases),
            "conditions_complete": len(diseases) - len(incomplete_profiles),
            "conditions_incomplete": len(incomplete_profiles),
            "average_completeness": round(
                sum(row["completeness"] for row in profiles) / len(profiles), 3
            ) if profiles else 0.0,
            "priority_conditions": len([
                row for row in profiles
                if row["priority"]["band"] != "routine"]),
            "rules_total": len(rules),
            "rules_pending_review": rule_counts.get(RULE_REVIEW_PENDING, 0),
            "rules_approved": rule_counts.get(RULE_REVIEW_APPROVED, 0),
            "rules_rejected": rule_counts.get(RULE_REVIEW_REJECTED, 0),
            "rules_retired": rule_counts.get(RULE_REVIEW_RETIRED, 0),
            "rules_needs_revision": rule_counts.get(
                RULE_REVIEW_NEEDS_REVISION, 0),
            "profiles_approved": len([
                disease for disease in diseases
                if disease.profile_status == RULE_REVIEW_APPROVED]),
            "icd11_codes_recorded": sum(
                1 for disease in diseases if (disease.icd11_code or "").strip()),
            "icd11_codes_independently_verified": 0,
            "sources": len(sources),
            "sources_with_problems": len([
                row for row in source_rows if row["problems"]]),
            "sources_unlinked": len([
                row for row in source_rows if not row["linked"]]),
            "sources_outdated": len([
                row for row in source_rows
                if row["age_years"] is not None
                and row["age_years"] > STALE_AFTER_YEARS]),
            "sources_unverified": len([
                row for row in source_rows
                if (row["verification_status"] or "").upper()
                not in _VERIFIED_SOURCE_STATES]),
            "tests": len(tests),
            "tests_incomplete": len(incomplete_tests),
            "duplicate_name_groups": len(duplicates),
            "contradictory_rules": relations.get("counts", {}).get(
                "contradictory_rules", 0),
        },
        "profile_elements": [
            {"key": key, "label": label} for key, label in PROFILE_ELEMENTS],
        "gap_frequency": [
            {"key": key, "label": dict(PROFILE_ELEMENTS)[key], "conditions": count}
            for key, count in gap_counter.most_common()
        ],
        "profiles": profiles,
        "incomplete_profiles": incomplete_profiles,
        "sources": source_rows,
        "duplicates": duplicates,
        "contradictions": {
            "counts": relations.get("counts", {}),
            "rules": relations.get("contradictory_rules", []),
        },
        "tests_incomplete": [
            {
                "test_id": test.id,
                "disease": disease_by_id[test.disease_id].canonical_name
                if test.disease_id in disease_by_id else None,
                "test_name": test.test_name,
                "missing": [
                    field for field, value in (
                        ("timing", test.timing_window),
                        ("positive_interpretation", test.positive_interpretation),
                        ("negative_limitation", test.negative_limitation),
                        ("negative_interpretation", test.negative_interpretation),
                        ("factors_affecting", test.factors_affecting),
                    ) if not value
                ],
            }
            for test in incomplete_tests
        ],
        "review_queue": {
            "counts": {
                "total": len(rules),
                "pending_review": rule_counts.get(RULE_REVIEW_PENDING, 0),
                "approved": rule_counts.get(RULE_REVIEW_APPROVED, 0),
                "rejected": rule_counts.get(RULE_REVIEW_REJECTED, 0),
                "retired": rule_counts.get(RULE_REVIEW_RETIRED, 0),
                "needs_revision": rule_counts.get(
                    RULE_REVIEW_NEEDS_REVISION, 0),
            },
            "priority_pending": pending_rows[:100],
        },
        "policy": (
            "This audit is derived metadata. It does not approve a rule, verify "
            "an ICD-11 code, or establish that a cited source supports a "
            "relationship; those require a qualified clinical reviewer."
        ),
    }


def apply_profile_metadata(db: Session, audit: dict | None = None) -> dict:
    """Store measured completeness and gaps on each profile.

    Only derived metadata is written. Clinical content, codes, sources and
    review status are untouched.
    """
    report = audit or build(db)
    updated = 0
    for row in report["profiles"]:
        disease = db.query(Disease).filter(Disease.id == row["disease_id"]).first()
        if disease is None:
            continue
        disease.profile_completeness = row["completeness"]
        disease.profile_gaps_json = json.dumps(
            [item["label"] for item in row["missing"]], ensure_ascii=False)
        updated += 1
    db.commit()
    return {"updated": updated, "average_completeness": report["summary"][
        "average_completeness"]}


def write_markdown(report: dict, path: str) -> str:
    """Render the audit as a reviewer-facing Markdown document."""
    summary = report["summary"]
    lines = [
        "# MediMind 13.1 - Clinical dataset audit",
        "",
        f"Generated: {report['generated_at']}",
        "",
        "This audit is derived from the stored knowledge base. It does not "
        "approve clinical content and does not constitute clinical validation.",
        "",
        "## Summary",
        "",
        "| Measure | Value |",
        "| --- | --- |",
        f"| Conditions | {summary['conditions']} |",
        f"| Complete profiles | {summary['conditions_complete']} |",
        f"| Incomplete profiles | {summary['conditions_incomplete']} |",
        f"| Average completeness | {summary['average_completeness']:.0%} |",
        f"| Priority conditions | {summary['priority_conditions']} |",
        f"| Evidence rules | {summary['rules_total']} |",
        f"| Rules pending review | {summary['rules_pending_review']} |",
        f"| Rules approved | {summary['rules_approved']} |",
        f"| Rules rejected / retired / needs revision | "
        f"{summary['rules_rejected']} / {summary['rules_retired']} / "
        f"{summary['rules_needs_revision']} |",
        f"| Approved profiles | {summary['profiles_approved']} |",
        f"| ICD-11 codes recorded | {summary['icd11_codes_recorded']} |",
        "| ICD-11 codes independently verified in 13.1 | 0 |",
        f"| Sources | {summary['sources']} |",
        f"| Sources with problems | {summary['sources_with_problems']} |",
        f"| Investigations with incomplete interpretation | "
        f"{summary['tests_incomplete']} |",
        f"| Duplicate name groups | {summary['duplicate_name_groups']} |",
        f"| Contradictory rules | {summary['contradictory_rules']} |",
        "",
        "## Missing information across profiles",
        "",
        "| Element | Conditions missing it |",
        "| --- | --- |",
    ]
    for row in report["gap_frequency"]:
        lines.append(f"| {row['label']} | {row['conditions']} |")
    lines += [
        "",
        "## Priority conditions (review order, not clinical judgement)",
        "",
        "| Condition | Category | Completeness | Priority | Missing |",
        "| --- | --- | --- | --- | --- |",
    ]
    for row in report["profiles"][:30]:
        lines.append(
            "| {name} | {category} | {completeness:.0%} | {band} ({score}) | "
            "{missing} |".format(
                name=row["canonical_name"],
                category=row["category"],
                completeness=row["completeness"],
                band=row["priority"]["band"],
                score=row["priority"]["score"],
                missing=", ".join(item["label"] for item in row["missing"]) or "-",
            ))
    lines += ["", "## Investigations requiring interpretation", ""]
    if report["tests_incomplete"]:
        for row in report["tests_incomplete"][:30]:
            lines.append(
                f"- **{row['test_name']}** ({row['disease']}): missing "
                f"{', '.join(row['missing'])}")
    else:
        lines.append("None: every investigation records timing, positive and "
                     "negative interpretation, and factors affecting it.")
    lines += ["", "## Source quality", ""]
    problem_rows = [row for row in report["sources"] if row["problems"]]
    if problem_rows:
        lines += [
            "| Source | Organisation | Problems |",
            "| --- | --- | --- |",
        ]
        for row in problem_rows:
            lines.append(
                f"| {row['name']} | {row['organization']} | "
                f"{'; '.join(row['problems'])} |")
    else:
        lines.append("No source problems detected.")
    lines += [
        "",
        "## Duplicate or colliding condition names",
        "",
    ]
    if report["duplicates"]:
        for row in report["duplicates"]:
            lines.append(
                f"- `{row['normalized_name']}`: {', '.join(row['conditions'])}")
    else:
        lines.append("None detected.")
    lines += ["", "## Review policy", "", report["policy"], ""]
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines))
    return path


__all__ = [
    "PROFILE_ELEMENTS",
    "build",
    "apply_profile_metadata",
    "condition_priorities",
    "write_markdown",
]
