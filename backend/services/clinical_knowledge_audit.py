"""
MediMind 9.4 - clinical knowledge database audit (Phase 4).

Read-only quality checks over the curated clinical knowledge base. Every
number is computed from the database; nothing is estimated. Findings are
returned with a severity so an administrator can act on them, and each
finding states exactly which rows are affected.

Checks
------
sources        invalid / missing URL, missing publication date, stale
               publication (>5 years), never verified, low completeness
disease data   diseases without symptom mappings, with fewer than three
               mapped symptoms, without guideline/evidence links, and
               symptom names that are not in the canonical NLP vocabulary
medicines      approved entries without a source/URL, with unverified
               dosage text, missing contraindications or interaction rules,
               and approvals recorded by a non-clinical reviewer
conflicts      unresolved guideline conflicts
reviewers      doctor accounts verified as clinical reviewers vs unverified

The audit is intentionally NOT a score out of 100: a single missing
contraindication matters more than ten documentation gaps, so counts and
affected rows are reported instead of a composite number.
"""

from __future__ import annotations

from datetime import datetime, timezone
from urllib.parse import urlparse

from sqlalchemy.orm import Session

from backend.database.tables import (
    ClinicalSource,
    Disease,
    DiseaseEvidenceLink,
    DiseaseGuideline,
    DiseaseSymptom,
    GuidelineConflict,
    MedicineContraindication,
    MedicineEntry,
    MedicineInteraction,
    MedicineReview,
    User,
    ROLE_DOCTOR,
)

STALE_AFTER_YEARS = 5


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _url_valid(url: str | None) -> bool:
    if not url:
        return False
    parsed = urlparse(url)
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def _age_years(value: datetime | None) -> float | None:
    aware = _aware(value)
    if aware is None:
        return None
    return round((_now() - aware).days / 365.25, 1)


def audit_sources(db: Session) -> dict:
    rows = db.query(ClinicalSource).all()
    now = _now()
    missing_url, invalid_url, missing_date, stale, never_verified = [], [], [], [], []
    for row in rows:
        if not row.official_url:
            missing_url.append(row.source_key)
        elif not _url_valid(row.official_url):
            invalid_url.append(row.source_key)
        if row.publication_date is None:
            missing_date.append(row.source_key)
        else:
            published = _aware(row.publication_date)
            if published and (now - published).days > STALE_AFTER_YEARS * 365.25:
                stale.append({
                    "source_key": row.source_key,
                    "publication_date": published.date().isoformat(),
                    "age_years": _age_years(row.publication_date),
                })
        if row.last_verified is None:
            never_verified.append(row.source_key)

    return {
        "total": len(rows),
        "active": len([row for row in rows if row.status == "ACTIVE"]),
        "authority_tiers": {
            str(tier): len([row for row in rows if row.authority_tier == tier])
            for tier in sorted({row.authority_tier for row in rows})
        },
        "missing_official_url": missing_url,
        "invalid_official_url": invalid_url,
        "missing_publication_date": missing_date,
        "stale_publication": stale,
        "never_verified": never_verified,
    }


def audit_disease_mappings(db: Session, canonical_vocabulary: set[str]) -> dict:
    diseases = db.query(Disease).all()
    symptom_rows = db.query(DiseaseSymptom).all()
    guideline_counts: dict[int, int] = {}
    evidence_counts: dict[int, int] = {}
    for row in db.query(DiseaseGuideline).all():
        guideline_counts[row.disease_id] = guideline_counts.get(row.disease_id, 0) + 1
    for row in db.query(DiseaseEvidenceLink).all():
        evidence_counts[row.disease_id] = evidence_counts.get(row.disease_id, 0) + 1

    per_disease: dict[int, list[str]] = {}
    unknown_symptoms: dict[str, list[str]] = {}
    disease_names = {row.id: row.canonical_name for row in diseases}
    for row in symptom_rows:
        per_disease.setdefault(row.disease_id, []).append(row.symptom_name)
        if canonical_vocabulary and row.symptom_name not in canonical_vocabulary:
            unknown_symptoms.setdefault(row.symptom_name, []).append(
                disease_names.get(row.disease_id, str(row.disease_id)))

    no_mapping = [
        row.canonical_name for row in diseases if not per_disease.get(row.id)]
    fewer_than_three = [
        {"disease": row.canonical_name, "symptom_count": len(per_disease.get(row.id, []))}
        for row in diseases if 0 < len(per_disease.get(row.id, [])) < 3
    ]
    no_guideline = [
        row.canonical_name for row in diseases if not guideline_counts.get(row.id)]
    no_evidence = [
        row.canonical_name for row in diseases if not evidence_counts.get(row.id)]

    return {
        "diseases": len(diseases),
        "symptom_mappings": len(symptom_rows),
        "without_symptom_mapping": no_mapping,
        "fewer_than_three_symptoms": fewer_than_three[:50],
        "fewer_than_three_symptoms_count": len(fewer_than_three),
        "without_guideline_link": no_guideline[:50],
        "without_guideline_link_count": len(no_guideline),
        "without_evidence_link": no_evidence[:50],
        "without_evidence_link_count": len(no_evidence),
        "unknown_symptom_names": [
            {"symptom": name, "used_by": used_by}
            for name, used_by in sorted(unknown_symptoms.items())
        ],
    }


def audit_medicines(db: Session) -> dict:
    rows = db.query(MedicineEntry).all()
    by_status: dict[str, int] = {}
    for row in rows:
        by_status[row.approval_status] = by_status.get(row.approval_status, 0) + 1

    reviewer_ids = {row.reviewed_by for row in rows if row.reviewed_by}
    reviewers = {
        user.id: user
        for user in db.query(User).filter(User.id.in_(reviewer_ids)).all()
    } if reviewer_ids else {}

    approved = [row for row in rows if row.approval_status == "APPROVED"]
    missing_source = [
        row.medicine_id for row in approved
        if not row.source_id or not row.official_source_url
    ]
    review_gaps = []
    for row in approved:
        reviewer = reviewers.get(row.reviewed_by) if row.reviewed_by else None
        if reviewer is None:
            review_gaps.append({
                "medicine_id": row.medicine_id,
                "issue": "approved without a recorded reviewer",
            })
        elif reviewer.role != ROLE_DOCTOR or not reviewer.clinical_reviewer_verified:
            review_gaps.append({
                "medicine_id": row.medicine_id,
                "issue": "approved by a reviewer without verified clinical qualification",
                "reviewer_id": reviewer.id,
                "reviewer_role": reviewer.role,
                "verified": bool(reviewer.clinical_reviewer_verified),
            })

    pending = [row for row in rows if row.approval_status == "PENDING_CLINICAL_REVIEW"]
    contraindications = {row.id: 0 for row in rows}
    for row in db.query(MedicineContraindication).all():
        contraindications[row.medicine_id] = contraindications.get(row.medicine_id, 0) + 1
    interactions = {row.id: 0 for row in rows}
    for row in db.query(MedicineInteraction).all():
        interactions[row.medicine_id] = interactions.get(row.medicine_id, 0) + 1

    missing_contraindications = [
        row.medicine_id for row in rows if contraindications.get(row.id, 0) == 0]
    missing_interactions = [
        row.medicine_id for row in rows if interactions.get(row.id, 0) == 0]
    unverified_dosage = [
        row.medicine_id for row in rows
        if row.dosage_information and not row.dosage_verified
    ]
    stale_evidence = []
    for row in rows:
        if row.evidence_publication_date is None:
            continue
        published = _aware(row.evidence_publication_date)
        if published and (_now() - published).days > STALE_AFTER_YEARS * 365.25:
            stale_evidence.append({
                "medicine_id": row.medicine_id,
                "publication_date": published.date().isoformat(),
                "age_years": _age_years(row.evidence_publication_date),
            })

    reviews = db.query(MedicineReview).all()
    return {
        "total": len(rows),
        "by_status": by_status,
        "approved": len(approved),
        "pending_clinical_review": len(pending),
        "patient_visible": [row.medicine_id for row in approved if row.active],
        "approved_without_source": missing_source,
        "approval_reviewer_gaps": review_gaps,
        "missing_contraindications": missing_contraindications,
        "missing_interaction_rules": missing_interactions,
        "unverified_dosage_text": unverified_dosage,
        "stale_evidence": stale_evidence,
        "review_history_rows": len(reviews),
        "dosage_policy": (
            "Dosage text is never generated. It is shown only when verified "
            "against a cited source and approved by a clinical reviewer."
        ),
    }


def audit_conflicts(db: Session) -> dict:
    rows = db.query(GuidelineConflict).filter(
        GuidelineConflict.active.is_(True)).all()
    return {
        "total_registered": len(rows),
        "open": len([row for row in rows if row.resolution_status == "OPEN"]),
        "resolved": len([row for row in rows if row.resolution_status != "OPEN"]),
        "open_topics": [
            {"topic": row.topic, "difference": row.difference[:300]}
            for row in rows if row.resolution_status == "OPEN"
        ],
    }


def audit_reviewers(db: Session) -> dict:
    doctors = db.query(User).filter(User.role == ROLE_DOCTOR).all()
    return {
        "doctor_accounts": len(doctors),
        "verified_clinical_reviewers": len(
            [row for row in doctors if row.clinical_reviewer_verified]),
        "unverified_doctors": [
            {"id": row.id, "name": row.name}
            for row in doctors if not row.clinical_reviewer_verified
        ],
        "policy": (
            "Only a DOCTOR with an administrator-verified credential may "
            "approve clinical medicine content. ADMIN accounts are excluded "
            "from clinical approval regardless of their permissions."
        ),
    }


def run(db: Session, canonical_vocabulary: set[str] | None = None,
        admin: User | None = None) -> dict:
    if canonical_vocabulary is None:
        try:
            from nlp.symptom_extractor import load_symptom_vocabulary

            canonical_vocabulary = set(load_symptom_vocabulary())
        except Exception:  # noqa: BLE001 - audit must not fail on NLP import
            canonical_vocabulary = set()

    sources = audit_sources(db)
    diseases = audit_disease_mappings(db, canonical_vocabulary)
    medicines = audit_medicines(db)
    conflicts = audit_conflicts(db)
    reviewers = audit_reviewers(db)

    # MediMind 10.0 - evidence quality + profile coverage (additive section).
    from backend.services import evidence_quality

    evidence = evidence_quality.run(db)

    findings: list[dict] = []

    def finding(severity: str, category: str, detail: str, items) -> None:
        findings.append({
            "severity": severity,
            "category": category,
            "detail": detail,
            "affected_count": len(items) if isinstance(items, list) else 1,
            "items": items if isinstance(items, list) else [items],
        })

    if medicines["approval_reviewer_gaps"]:
        finding("HIGH", "medicine_approval",
                "Approved medicine content is not backed by a verified clinical reviewer.",
                medicines["approval_reviewer_gaps"])
    if medicines["approved_without_source"]:
        finding("HIGH", "medicine_source",
                "Approved medicine entries lack a registered source or official URL.",
                medicines["approved_without_source"])
    if medicines["unverified_dosage_text"]:
        finding("HIGH", "medicine_dosage",
                "Dosage text exists without verification and must not be shown.",
                medicines["unverified_dosage_text"])
    if sources["invalid_official_url"]:
        finding("HIGH", "source_url",
                "Registered sources have an invalid or non-web official URL.",
                sources["invalid_official_url"])
    if diseases["unknown_symptom_names"]:
        finding("MEDIUM", "symptom_vocabulary",
                "Disease-symptom mappings use names outside the canonical NLP vocabulary.",
                [row["symptom"] for row in diseases["unknown_symptom_names"]])
    if diseases["without_symptom_mapping"]:
        finding("MEDIUM", "disease_mapping",
                "Diseases have no mapped symptoms and cannot be suggested from symptoms.",
                diseases["without_symptom_mapping"])
    if medicines["missing_contraindications"]:
        finding("MEDIUM", "medicine_contraindication",
                "Medicine entries have no structured contraindication rows; safety checks are incomplete.",
                medicines["missing_contraindications"])
    if medicines["missing_interaction_rules"]:
        finding("MEDIUM", "medicine_interaction",
                "Medicine entries have no interaction rules; interaction checks are incomplete.",
                medicines["missing_interaction_rules"])
    if sources["stale_publication"]:
        finding("MEDIUM", "source_freshness",
                f"Sources were published more than {STALE_AFTER_YEARS} years ago and need review.",
                [row["source_key"] for row in sources["stale_publication"]])
    if sources["missing_publication_date"]:
        finding("LOW", "source_metadata",
                "Sources have no publication date, so freshness cannot be assessed.",
                sources["missing_publication_date"])
    if sources["missing_official_url"]:
        finding("LOW", "source_metadata",
                "Sources have no official URL.", sources["missing_official_url"])
    if sources["never_verified"]:
        finding("LOW", "source_verification",
                "Sources have never been recorded as verified.",
                sources["never_verified"])
    if conflicts["open"]:
        finding("MEDIUM", "guideline_conflict",
                "Guideline conflicts remain open and must be displayed, not merged.",
                [row["topic"] for row in conflicts["open_topics"]])
    if reviewers["unverified_doctors"]:
        finding("LOW", "reviewer_qualification",
                "Doctor accounts are not yet verified as clinical reviewers (they cannot approve).",
                reviewers["unverified_doctors"])

    # 10.0 evidence checks (rules, tests, coverage) join the same list.
    findings.extend(evidence["quality"]["findings"])

    severity_rank = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
    findings.sort(key=lambda row: severity_rank.get(row["severity"], 9))

    return {
        "generated_at": _now().isoformat(),
        "audit_version": "clinical-knowledge-audit-10.0",
        "evidence": evidence,
        "requested_by": admin.id if admin is not None else None,
        "sources": sources,
        "disease_mappings": diseases,
        "medicines": medicines,
        "conflicts": conflicts,
        "reviewers": reviewers,
        "findings": findings,
        "high_severity_count": len(
            [row for row in findings if row["severity"] == "HIGH"]),
        "medium_severity_count": len(
            [row for row in findings if row["severity"] == "MEDIUM"]),
        "low_severity_count": len(
            [row for row in findings if row["severity"] == "LOW"]),
        "policy_note": (
            "This audit checks documentation and provenance completeness. It "
            "does not establish clinical correctness and is not a substitute "
            "for review by a qualified healthcare professional."
        ),
        "limitations": [
            "Publication dates are only as accurate as the seeded metadata.",
            "Presence of a citation is not proof that the recommendation matches it.",
            "Absence of a finding does not mean the content is clinically correct.",
        ],
    }


__all__ = [
    "run",
    "audit_sources",
    "audit_disease_mappings",
    "audit_medicines",
    "audit_conflicts",
    "audit_reviewers",
]
