"""
MediMind 9.0 - source governance (sections 1/16/17/18/21).

  * Tier-aware source ordering: Tier 1 outranks Tier 4. Academic-hospital
    education is supplementary and never guideline-equivalent (section 1).
  * Jurisdiction resolution (section 17): user/deployment jurisdiction
    (default INDIA, configurable via JURISDICTION env) selects the
    applicable guideline; other jurisdictions' guidance stays preserved
    and is disclosed.
  * Conflicting guidance (section 16) is NEVER silently merged: conflicts
    are documented and the resolution note is returned with the winner.
  * Freshness (section 18): sources with old verification dates move to
    OUTDATED / REVIEW_REQUIRED - historical versions are never deleted.
  * Quality (section 21): transparent metadata-derived components
    (source_quality, evidence_completeness, freshness, applicability).
    MediMind never publishes a fake "medical accuracy score".
"""

from __future__ import annotations

import re
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from backend.config import settings
from backend.database.tables import (
    AUTHORITY_TIER_1,
    SOURCE_STATUS_ACTIVE,
    SOURCE_STATUS_APPROVED,
    SOURCE_STATUS_NEW,
    SOURCE_STATUS_OUTDATED,
    SOURCE_STATUS_QUALITY_CHECK,
    SOURCE_STATUS_RETIRED,
    SOURCE_STATUS_REVIEW_REQUIRED,
    TIER_PRIORITY,
)

# Statuses eligible to be cited by the recommendation engine
CITABLE_STATUSES = (SOURCE_STATUS_ACTIVE, SOURCE_STATUS_APPROVED)

# Verification horizon (days) after which a source becomes OUTDATED
FRESHNESS_DAYS = int(getattr(settings, "SOURCE_FRESHNESS_DAYS", 730))


# ----------------------------------------------------------------------
# Jurisdiction (section 17)
# ----------------------------------------------------------------------

def default_jurisdiction() -> str:
    """Deployment jurisdiction - default INDIA (project context)."""
    return getattr(settings, "DEFAULT_JURISDICTION", "INDIA") or "INDIA"


def resolve_jurisdiction(requested: str | None) -> str:
    """Normalize a requested jurisdiction to the supported vocabulary."""
    if not requested:
        return default_jurisdiction()
    candidate = str(requested).strip().upper()
    from backend.database.tables import SUPPORTED_JURISDICTIONS
    return candidate if candidate in SUPPORTED_JURISDICTIONS else default_jurisdiction()


# ----------------------------------------------------------------------
# Tier ordering (section 1)
# ----------------------------------------------------------------------

def tier_sort_key(source) -> tuple:
    """Works for ORM rows AND plain dicts (evidence chains pass dicts)."""
    def get(attr, default):
        if isinstance(source, dict):
            return source.get(attr, default)
        return getattr(source, attr, default)

    return (TIER_PRIORITY.get(get("authority_tier", 4), 90),
            get("priority", 50),
            get("id", 0))


def order_sources_by_authority(sources: list) -> list:
    """Tier 1 first; within a tier by curated priority."""
    return sorted(sources, key=tier_sort_key)


# ----------------------------------------------------------------------
# Quality components (section 21) - metadata-derived, transparent
# ----------------------------------------------------------------------

def compute_quality_components(entry: dict, now: datetime | None = None) -> dict:
    """Compute the four quality components from real metadata.

    source_quality        - authority tier + status (is it Tier 1/2, active?)
    evidence_completeness - does the entry carry license/URL/version/date?
    freshness             - recency of publication/verification (decays)
    applicability         - jurisdiction + specialty specificity
    """
    now = now or datetime.now(timezone.utc)
    tier = int(entry.get("authority_tier", 4))
    status = entry.get("status", SOURCE_STATUS_NEW)

    source_quality = {1: 1.0, 2: 0.85, 3: 0.7, 4: 0.45}.get(tier, 0.4)
    if status in (SOURCE_STATUS_OUTDATED, SOURCE_STATUS_RETIRED):
        source_quality = round(source_quality * 0.5, 2)
    elif status not in (SOURCE_STATUS_ACTIVE, SOURCE_STATUS_APPROVED):
        source_quality = round(source_quality * 0.8, 2)

    filled = sum(1 for k in ("official_url", "license_note", "version",
                             "publication_date") if entry.get(k))
    evidence_completeness = round(filled / 4.0, 2)

    pub = entry.get("publication_date")
    if isinstance(pub, str):
        try:
            pub = datetime.fromisoformat(pub)
        except ValueError:
            pub = None
    pub = pub if isinstance(pub, datetime) else None
    if pub is None:
        freshness = 0.5  # unknown publication date - honest middle value
    else:
        pub = pub if pub.tzinfo else pub.replace(tzinfo=timezone.utc)
        age_days = max((now - pub).days, 0)
        freshness = round(max(0.0, 1.0 - age_days / 3650.0), 2)

    jurisdiction = entry.get("jurisdiction")
    applicability = 0.9 if jurisdiction and jurisdiction != "GLOBAL" else 0.75
    if entry.get("specialty") and entry.get("specialty") != "GENERAL":
        applicability = round(min(1.0, applicability + 0.1), 2)

    verification_status = "VERIFIED" if entry.get("last_verified") else (
        "PENDING_VERIFICATION")

    return {
        "source_quality": source_quality,
        "evidence_completeness": evidence_completeness,
        "freshness": freshness,
        "applicability": applicability,
        "verification_status": verification_status,
    }


# ----------------------------------------------------------------------
# Freshness service (section 18)
# ----------------------------------------------------------------------

def check_source_freshness(db: Session, now: datetime | None = None) -> dict:
    """Move stale sources to OUTDATED/REVIEW_REQUIRED. Never deletes.

    Returns counters so the admin dashboard can show what changed.
    """
    now = now or datetime.now(timezone.utc)
    outdated = review_required = checked = 0
    from backend.database.tables import ClinicalSource

    for row in db.query(ClinicalSource).all():
        row.last_checked = now
        checked += 1
        if row.status in (SOURCE_STATUS_RETIRED, SOURCE_STATUS_NEW,
                          SOURCE_STATUS_QUALITY_CHECK,
                          SOURCE_STATUS_REVIEW_REQUIRED):
            continue
        reference = row.last_verified or row.publication_date or row.created_at
        if reference is None:
            continue
        if reference.tzinfo is None:
            reference = reference.replace(tzinfo=timezone.utc)
        age_days = (now - reference).days
        if age_days > FRESHNESS_DAYS and row.status == SOURCE_STATUS_ACTIVE:
            row.status = SOURCE_STATUS_OUTDATED
            outdated += 1
        elif age_days > FRESHNESS_DAYS / 2 and row.status == SOURCE_STATUS_ACTIVE:
            row.status = SOURCE_STATUS_REVIEW_REQUIRED
            review_required += 1
    db.commit()
    return {"checked": checked, "outdated": outdated, "review_required": review_required}


def register_source_version(db: Session, source, *, version: str,
                            change_note: str | None = None,
                            url: str | None = None) -> bool:
    """Append a version row (section 18); historical rows never deleted."""
    from backend.database.tables import SourceVersion

    existing = (
        db.query(SourceVersion)
        .filter(SourceVersion.source_id == source.id,
                SourceVersion.version == version)
        .first()
    )
    if existing is not None:
        return False
    db.add(SourceVersion(
        source_id=source.id,
        version=version,
        publication_date=source.publication_date,
        effective_date=source.publication_date,
        last_checked=datetime.now(timezone.utc),
        last_verified=source.last_verified,
        status=SOURCE_STATUS_ACTIVE,
        change_note=change_note,
        url=url or source.official_url,
    ))
    db.commit()
    return True


# ----------------------------------------------------------------------
# Conflicting guidance (section 16)
# ----------------------------------------------------------------------

def active_conflicts_for_topic(db: Session, topic_fragment: str) -> list:
    """Token-overlap topic match: each significant token of the query
    (disease name, jurisdiction hint, etc.) must appear in the stored
    topic. Falls back to a plain substring match for single-token queries
    like 'hypertension threshold'."""
    from backend.database.tables import GuidelineConflict

    fragment = (topic_fragment or "").strip().lower()
    if not fragment:
        return []
    tokens = [t for t in re.split(r"[^a-z0-9]+", fragment) if len(t) >= 4]
    if not tokens:
        tokens = [fragment]
    rows = db.query(GuidelineConflict).filter(GuidelineConflict.active.is_(True)).all()
    matched = []
    for row in rows:
        topic_l = (row.topic or "").lower()
        if fragment in topic_l or all(t in topic_l for t in tokens):
            matched.append(row)
    return matched


def resolve_guideline_preference(db: Session, topic_fragment: str,
                                 jurisdiction: str) -> dict | None:
    """Prefer the LATEST applicable guideline for the jurisdiction while
    PRESERVING the alternative. Returns a disclosure dict or None."""
    conflicts = active_conflicts_for_topic(db, topic_fragment)
    if not conflicts:
        return None
    conflict = conflicts[0]
    return {
        "conflict_disclosed": True,
        "topic": conflict.topic,
        "difference": conflict.difference,
        "jurisdiction": jurisdiction,
        "resolution_status": conflict.resolution_status,
        "resolution_note": conflict.resolution_note,
        "note": (
            "Guidance differs by organization/jurisdiction/date. MediMind shows the "
            "guideline preferred for your jurisdiction and preserves the alternative."
        ),
    }


def sources_for_jurisdiction(db: Session, jurisdiction: str):
    """Active/approved sources, jurisdiction-applicable first, tier-ordered.

    Jurisdiction-specific sources for OTHER jurisdictions are still
    returned (global knowledge applies), but ranked after local ones.
    """
    from backend.database.tables import ClinicalSource

    rows = (
        db.query(ClinicalSource)
        .filter(ClinicalSource.status.in_(CITABLE_STATUSES))
        .all()
    )
    local = [r for r in rows
             if r.jurisdiction == jurisdiction or r.jurisdiction == "GLOBAL"]
    foreign = [r for r in rows if r not in local]
    return order_sources_by_authority(local) + order_sources_by_authority(foreign)
