"""
MediMind 11.0 - clinical review & knowledge-quality dashboard.

One read-only view for a clinical reviewer or administrator:

    * profiles awaiting review, with measured completeness
    * rules awaiting review, grouped by condition
    * sources that are outdated or unverified
    * investigations with incomplete interpretation
    * contradictory rules and open guideline conflicts
    * profiles missing a symptom link, rule, investigation or differential

Nothing here approves anything. Approval remains a separate, audited action
that requires a DOCTOR whose professional credential an administrator has
verified.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from urllib.parse import urlparse

from sqlalchemy.orm import Session

from backend.database.tables import (
    ClinicalSource,
    Disease,
    DiseaseDiscriminator,
    DiseaseTest,
    GuidelineConflict,
    RULE_REVIEW_APPROVED,
    RULE_REVIEW_PENDING,
    RULE_REVIEW_REJECTED,
    RULE_REVIEW_RETIRED,
)
from backend.services import relationship_model

STALE_AFTER_YEARS = 5


def _aware(value):
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _url_valid(url: str | None) -> bool:
    if not url:
        return False
    parsed = urlparse(url)
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def build(db: Session) -> dict:
    now = datetime.now(timezone.utc)
    diseases = db.query(Disease).all()
    disease_names = {d.id: d.canonical_name for d in diseases}
    rules = db.query(DiseaseDiscriminator).all()
    tests = db.query(DiseaseTest).all()
    sources = db.query(ClinicalSource).all()

    profile_status = Counter(
        (d.profile_status or RULE_REVIEW_PENDING) for d in diseases)
    rule_status = Counter(r.review_status for r in rules)

    pending_profiles = [
        {
            "disease_id": d.id,
            "canonical_name": d.canonical_name,
            "completeness": d.profile_completeness,
            "gaps": (d.profile_gaps_json or "").strip(),
        }
        for d in diseases
        if (d.profile_status or RULE_REVIEW_PENDING) == RULE_REVIEW_PENDING
    ]
    pending_profiles.sort(key=lambda row: (
        row["completeness"] if row["completeness"] is not None else 1.0,
        row["canonical_name"]))

    pending_rules_by_disease = Counter(
        disease_names.get(r.disease_id, "unknown")
        for r in rules if r.review_status == RULE_REVIEW_PENDING)
    approved_rules_by_disease = Counter(
        disease_names.get(r.disease_id, "unknown")
        for r in rules if r.review_status == RULE_REVIEW_APPROVED)

    incomplete_tests = [
        {
            "test_id": t.id,
            "disease": disease_names.get(t.disease_id),
            "test_name": t.test_name,
            "missing": [
                field for field, value in (
                    ("timing", t.timing_window),
                    ("positive_interpretation", t.positive_interpretation),
                    ("negative_limitation", t.negative_limitation),
                    ("negative_interpretation", t.negative_interpretation),
                    ("factors_affecting", t.factors_affecting),
                ) if not value
            ],
        }
        for t in tests
        if not (t.timing_window and t.positive_interpretation
                and t.negative_limitation and t.negative_interpretation
                and t.factors_affecting)
    ]

    outdated_sources = []
    unverified_sources = []
    for source in sources:
        published = _aware(source.publication_date)
        if published is not None:
            age = (now - published).days / 365.25
            if age > STALE_AFTER_YEARS:
                outdated_sources.append({
                    "source_key": source.source_key,
                    "name": source.name,
                    "publication_date": published.date().isoformat(),
                    "age_years": round(age, 1),
                })
        if (source.verification_status or "").upper() not in (
                "URL_VERIFIED", "VERIFIED", "APPROVED"):
            unverified_sources.append({
                "source_key": source.source_key,
                "name": source.name,
                "verification_status": source.verification_status,
                "url_valid": _url_valid(source.official_url),
            })

    try:
        relations = relationship_model.find_contradictions(db)
        gaps = relationship_model.profile_relationship_gaps(db)
    except Exception as exc:  # noqa: BLE001 - dashboard must not crash
        relations = {"counts": {}, "note": f"relationship audit unavailable: {exc}"}
        gaps = []

    open_conflicts = db.query(GuidelineConflict).filter(
        GuidelineConflict.active.is_(True),
        GuidelineConflict.resolution_status == "OPEN",
    ).count()

    return {
        "generated_at": now.isoformat(),
        "profiles": {
            "total": len(diseases),
            "by_status": dict(profile_status),
            "pending_review": pending_profiles[:50],
        },
        "rules": {
            "total": len(rules),
            "by_status": dict(rule_status),
            "pending_by_disease": dict(pending_rules_by_disease.most_common()),
            "approved_by_disease": dict(approved_rules_by_disease.most_common()),
        },
        "tests": {
            "total": len(tests),
            "fully_interpreted": len(tests) - len(incomplete_tests),
            "incomplete": incomplete_tests[:50],
        },
        "sources": {
            "total": len(sources),
            "outdated": outdated_sources,
            "unverified": unverified_sources[:50],
            "invalid_urls": [
                {"source_key": s.source_key, "url": s.official_url}
                for s in sources
                if s.official_url and not _url_valid(s.official_url)
            ],
        },
        "conflicts": {
            "open_guideline_conflicts": open_conflicts,
            "relationship_integrity": relations.get("counts", {}),
            "contradictory_rules": relations.get("contradictory_rules", [])[:50],
        },
        "missing_relationships": gaps,
        "summary": {
            "profiles_pending_review": len(pending_profiles),
            "rules_pending_review": rule_status.get(RULE_REVIEW_PENDING, 0),
            "rules_approved": rule_status.get(RULE_REVIEW_APPROVED, 0),
            "rules_rejected": rule_status.get(RULE_REVIEW_REJECTED, 0),
            "rules_retired": rule_status.get(RULE_REVIEW_RETIRED, 0),
            "tests_incomplete": len(incomplete_tests),
            "sources_outdated": len(outdated_sources),
            "sources_unverified": len(unverified_sources),
            "profiles_with_relationship_gaps": len(gaps),
            "open_guideline_conflicts": open_conflicts,
            "contradictory_rules": relations.get("counts", {}).get(
                "contradictory_rules", 0),
            "unresolvable_rule_keys": relations.get("counts", {}).get(
                "unresolvable_rule_keys", 0),
        },
        "policy": (
            "Only a DOCTOR whose professional credential an administrator has "
            "verified may approve a clinical rule or profile. Unreviewed content "
            "can inform questions and explanations but cannot support a leading "
            "consideration."
        ),
    }


__all__ = ["build"]
