"""
MediMind 13.0 - clinical review workspace (read-only data assembly).

A qualified reviewer needs more than a rule id and a status. This module
assembles, for one discrimination rule:

    * the rule itself (finding, direction, weight, rationale);
    * the condition it belongs to and that condition's review state;
    * the registered clinical source and its official reference;
    * the other conditions the same finding is documented for;
    * the characteristic symptoms stored for the condition;
    * rules that point the other way for the same finding;
    * the stored differential considerations;
    * the complete review history from the audit log;
    * a pre-flight checklist of what would block approval.

Nothing here changes state. Approval stays an explicit, audited action in
``routes/evidence_review.py``, limited to a verified clinical reviewer.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from urllib.parse import urlparse

from sqlalchemy.orm import Session

from backend.database.tables import (
    AuditLog,
    ClinicalSource,
    Disease,
    DiseaseComplication,
    DiseaseDifferential,
    DiseaseEvidenceLink,
    DiseaseFinding,
    DiseaseGuideline,
    DiseaseRiskFactor,
    DiseaseDiscriminator,
    DiseaseSymptom,
    DiseaseTest,
    DIRECTION_EXCLUDES,
    DIRECTION_REQUIRES,
    DIRECTION_SUPPORTS,
    DIRECTION_WEAKENS,
    DISCRIMINATOR_DIRECTIONS,
    REL_COMMON,
    REL_RED_FLAG,
    RULE_REVIEW_APPROVED,
    RULE_REVIEW_NEEDS_REVISION,
    RULE_REVIEW_PENDING,
    RULE_REVIEW_REJECTED,
    RULE_REVIEW_RETIRED,
)
from backend.utils import audit

STATUS_FILTERS = {
    "pending": RULE_REVIEW_PENDING,
    "approved": RULE_REVIEW_APPROVED,
    "rejected": RULE_REVIEW_REJECTED,
    "retired": RULE_REVIEW_RETIRED,
    "needs_revision": RULE_REVIEW_NEEDS_REVISION,
}
MAX_HISTORY = 25


def _aware(value):
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _loads(raw):
    try:
        value = json.loads(raw) if raw else {}
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _source_block(source: ClinicalSource | None) -> dict | None:
    if source is None:
        return None
    parsed = urlparse(source.official_url or "")
    return {
        "source_key": source.source_key,
        "name": source.name,
        "organization": source.organization,
        "authority_tier": source.authority_tier,
        "jurisdiction": source.jurisdiction,
        "version": source.version,
        "publication_date": (
            source.publication_date.date().isoformat()
            if source.publication_date else None
        ),
        "url": source.official_url,
        "url_valid": parsed.scheme in ("http", "https") and bool(parsed.netloc),
        "verification_status": source.verification_status,
        "status": source.status,
    }


def _history(db: Session, resource_type: str, resource_id: str) -> list[dict]:
    rows = (
        db.query(AuditLog)
        .filter(
            AuditLog.resource_type == resource_type,
            AuditLog.resource_id == str(resource_id),
            AuditLog.action.in_([
                audit.ACTION_CLINICAL_RULE_REVIEWED,
                audit.ACTION_DISEASE_PROFILE_REVIEWED,
            ]),
        )
        .order_by(AuditLog.timestamp.desc())
        .limit(MAX_HISTORY)
        .all()
    )
    output = []
    for row in rows:
        metadata = _loads(row.event_metadata)
        output.append({
            "timestamp": _aware(row.timestamp).isoformat() if row.timestamp else None,
            "action": row.action,
            "reviewer_email": row.user_email,
            "reviewer_role": row.user_role,
            "previous_status": metadata.get("previous_status"),
            "new_status": metadata.get("new_status"),
            "note": metadata.get("note"),
            "note_provided": metadata.get("note_provided"),
            "clinical_reviewer_verified": metadata.get(
                "clinical_reviewer_verified"),
        })
    return output


def _characteristic_symptoms(db: Session, disease_id: int) -> list[dict]:
    rows = (
        db.query(DiseaseSymptom)
        .filter(
            DiseaseSymptom.disease_id == disease_id,
            DiseaseSymptom.relationship_type.in_([REL_COMMON, REL_RED_FLAG]),
        )
        .order_by(DiseaseSymptom.symptom_name.asc())
        .limit(20)
        .all()
    )
    return [
        {
            "symptom": row.symptom_name,
            "relationship": row.relationship_type,
            "evidence_level": row.evidence_level,
            "notes": row.notes,
        }
        for row in rows
    ]


def _differential(db: Session, disease_id: int) -> list[dict]:
    rows = (
        db.query(DiseaseDifferential, Disease)
        .join(Disease, DiseaseDifferential.alternative_disease_id == Disease.id)
        .filter(DiseaseDifferential.disease_id == disease_id)
        .limit(6)
        .all()
    )
    return [
        {
            "condition": alt.canonical_name,
            "supporting_features": row.supporting_features,
            "distinguishing_features": row.distinguishing_features,
        }
        for row, alt in rows
    ]


def _same_finding_rules(db: Session, rule: DiseaseDiscriminator) -> list[dict]:
    rows = (
        db.query(DiseaseDiscriminator, Disease)
        .join(Disease, DiseaseDiscriminator.disease_id == Disease.id)
        .filter(DiseaseDiscriminator.finding_key == rule.finding_key)
        .order_by(Disease.canonical_name.asc())
        .limit(60)
        .all()
    )
    return [
        {
            "rule_id": other.id,
            "disease_id": disease.id,
            "disease": disease.canonical_name,
            "direction": other.direction,
            "weight": other.weight,
            "review_status": other.review_status,
            "same_condition": other.disease_id == rule.disease_id,
        }
        for other, disease in rows
    ]


def rule_summary(db: Session, rule: DiseaseDiscriminator) -> dict:
    disease = db.query(Disease).filter(Disease.id == rule.disease_id).first()
    source = (
        db.query(ClinicalSource)
        .filter(ClinicalSource.id == rule.source_id).first()
        if rule.source_id else None
    )
    return {
        "id": rule.id,
        "disease_id": rule.disease_id,
        "disease": disease.canonical_name if disease else "Unknown condition",
        "profile_status": (
            (disease.profile_status or RULE_REVIEW_PENDING) if disease else None
        ),
        "finding_key": rule.finding_key,
        "finding_label": rule.finding_label,
        "direction": rule.direction,
        "weight": rule.weight,
        "rationale": rule.rationale,
        "review_status": rule.review_status,
        "reviewed_by": rule.reviewed_by,
        "reviewed_at": (
            _aware(rule.reviewed_at).isoformat() if rule.reviewed_at else None
        ),
        "has_source": source is not None,
        "source_key": source.source_key if source else None,
        "source_name": source.name if source else None,
    }


def _risk_factors(db: Session, disease_id: int) -> list[dict]:
    rows = (
        db.query(DiseaseRiskFactor)
        .filter(DiseaseRiskFactor.disease_id == disease_id)
        .order_by(DiseaseRiskFactor.factor.asc())
        .limit(20)
        .all()
    )
    return [
        {"factor": row.factor, "category": row.category, "notes": row.notes}
        for row in rows
    ]


def _supporting_evidence(db: Session, rule: DiseaseDiscriminator) -> list[dict]:
    """Evidence records and guidelines registered for this condition."""
    rows = (
        db.query(DiseaseEvidenceLink, ClinicalSource)
        .outerjoin(ClinicalSource,
                   DiseaseEvidenceLink.source_id == ClinicalSource.id)
        .filter(DiseaseEvidenceLink.disease_id == rule.disease_id)
        .limit(10)
        .all()
    )
    guidelines = (
        db.query(DiseaseGuideline, ClinicalSource)
        .outerjoin(ClinicalSource, DiseaseGuideline.source_id == ClinicalSource.id)
        .filter(DiseaseGuideline.disease_id == rule.disease_id)
        .limit(10)
        .all()
    )
    output = [
        {
            "type": "evidence_note",
            "topic": row.topic,
            "note": row.note,
            "source": source.name if source else None,
            "source_key": source.source_key if source else None,
            "url": source.official_url if source else None,
        }
        for row, source in rows
    ]
    output += [
        {
            "type": "guideline",
            "title": guideline.title,
            "version": guideline.version,
            "jurisdiction": guideline.jurisdiction,
            "publication_date": (
                guideline.publication_date.isoformat()
                if guideline.publication_date else None
            ),
            "summary": guideline.summary,
            "url": guideline.url or (source.official_url if source else None),
            "status": guideline.status,
        }
        for guideline, source in guidelines
    ]
    return output


def rule_detail(db: Session, rule: DiseaseDiscriminator) -> dict:
    disease = db.query(Disease).filter(Disease.id == rule.disease_id).first()
    source = (
        db.query(ClinicalSource)
        .filter(ClinicalSource.id == rule.source_id).first()
        if rule.source_id else None
    )
    same_finding = _same_finding_rules(db, rule)
    contradictory = [
        item for item in same_finding
        if item["same_condition"]
        and item["direction"] != rule.direction
        and item["direction"] in (
            DIRECTION_WEAKENS, DIRECTION_EXCLUDES, DIRECTION_SUPPORTS,
        )
    ]
    profile_status = (
        (disease.profile_status or RULE_REVIEW_PENDING) if disease else None
    )
    blockers = []
    if source is None:
        blockers.append("No registered clinical source is linked to this rule.")
    if not (rule.rationale or "").strip():
        blockers.append("No clinical rationale is recorded for this rule.")
    if rule.direction not in DISCRIMINATOR_DIRECTIONS:
        blockers.append("The rule direction is not one of the defined values.")
    if not isinstance(rule.weight, (int, float)) or not (0 < rule.weight <= 2):
        blockers.append("The rule weight is outside the documented range.")

    history = _history(db, "disease_discriminator", rule.id)
    latest_note = next(
        (item["note"] for item in history if item.get("note")), None)

    from backend.services import dataset_audit

    priority = dataset_audit.condition_priorities(db).get(
        rule.disease_id, {"score": 0.0, "band": "routine", "reasons": []})
    supporting_evidence = _supporting_evidence(db, rule)
    risk_factors = _risk_factors(db, rule.disease_id)
    missing_information = []
    if source is None:
        missing_information.append("A registered clinical source for this rule")
    if not (rule.rationale or "").strip():
        missing_information.append("A recorded clinical rationale")
    if not supporting_evidence:
        missing_information.append(
            "A condition-level evidence note or guideline reference")
    if not risk_factors:
        missing_information.append("Documented risk factors for the condition")

    return {
        "id": rule.id,
        "condition": {
            "disease_id": rule.disease_id,
            "canonical_name": disease.canonical_name if disease else None,
            "common_name": disease.common_name if disease else None,
            "icd11_code": disease.icd11_code if disease else None,
            "category": disease.category if disease else None,
            "description": disease.description if disease else None,
            "profile_status": profile_status,
            "profile_reviewed_at": (
                _aware(disease.profile_reviewed_at).isoformat()
                if disease and disease.profile_reviewed_at else None
            ),
            "profile_completeness": (
                disease.profile_completeness if disease else None
            ),
        },
        "finding": {
            "key": rule.finding_key,
            "label": rule.finding_label,
            "direction": rule.direction,
            "direction_meaning": {
                DIRECTION_SUPPORTS: "Counts in favour of this condition.",
                DIRECTION_WEAKENS: "Counts against this condition.",
                DIRECTION_EXCLUDES: "Strongly argues against this condition.",
                DIRECTION_REQUIRES: "Requires an investigation before it can be resolved.",
            }.get(rule.direction),
            "weight": rule.weight,
            "rationale": rule.rationale,
        },
        "review": {
            "status": rule.review_status,
            "reviewed_by": rule.reviewed_by,
            "reviewed_at": (
                _aware(rule.reviewed_at).isoformat() if rule.reviewed_at else None
            ),
            "latest_note": latest_note,
        },
        "source": _source_block(source),
        "affected_conditions": [
            {
                "disease_id": item["disease_id"],
                "condition": item["disease"],
                "direction": item["direction"],
                "review_status": item["review_status"],
            }
            for item in same_finding
        ],
        "priority": priority,
        "supporting_evidence": supporting_evidence,
        "risk_factors": risk_factors,
        "missing_information": missing_information,
        "supporting_symptoms": (
            _characteristic_symptoms(db, rule.disease_id) if disease else []
        ),
        "contradictory_findings": contradictory,
        "differential_considerations": (
            _differential(db, rule.disease_id) if disease else []
        ),
        "checklist": {
            "source_registered": source is not None,
            "source_url_valid": bool(
                source and _source_block(source)["url_valid"]),
            "rationale_recorded": bool((rule.rationale or "").strip()),
            "direction_valid": rule.direction in DISCRIMINATOR_DIRECTIONS,
            "weight_valid": isinstance(rule.weight, (int, float))
            and 0 < rule.weight <= 2,
            "profile_approved": profile_status == RULE_REVIEW_APPROVED,
            "conflicting_rules": len(contradictory),
            "approval_blockers": blockers,
        },
        "review_history": history,
    }


def counts(db: Session) -> dict:
    rules = db.query(DiseaseDiscriminator.review_status).all()
    tally = {state: 0 for state in (
        RULE_REVIEW_PENDING, RULE_REVIEW_APPROVED,
        RULE_REVIEW_REJECTED, RULE_REVIEW_RETIRED,
        RULE_REVIEW_NEEDS_REVISION,
    )}
    total = 0
    for (state,) in rules:
        total += 1
        if state in tally:
            tally[state] += 1
    return {"total": total, **tally}


def list_rules(db: Session, *, status: str | None = None, query: str | None = None,
               disease_id: int | None = None, limit: int = 50,
               offset: int = 0) -> dict:
    db_query = db.query(DiseaseDiscriminator, Disease).join(
        Disease, DiseaseDiscriminator.disease_id == Disease.id)
    if status:
        db_query = db_query.filter(
            DiseaseDiscriminator.review_status == status)
    if disease_id:
        db_query = db_query.filter(
            DiseaseDiscriminator.disease_id == disease_id)
    if query:
        pattern = f"%{query.strip()}%"
        db_query = db_query.filter(
            (Disease.canonical_name.ilike(pattern))
            | (DiseaseDiscriminator.finding_label.ilike(pattern))
            | (DiseaseDiscriminator.finding_key.ilike(pattern))
            | (DiseaseDiscriminator.rationale.ilike(pattern))
        )
    from backend.services import dataset_audit

    priorities = dataset_audit.condition_priorities(db)
    all_rows = db_query.all()
    total = len(all_rows)
    all_rows.sort(key=lambda pair: (
        0 if pair[0].review_status == RULE_REVIEW_PENDING else 1,
        -priorities.get(pair[0].disease_id, {}).get("score", 0.0),
        pair[1].canonical_name,
        pair[0].id,
    ))
    rows = all_rows[offset: offset + limit]
    source_ids = {rule.source_id for rule, _ in rows if rule.source_id}
    sources = {
        row.id: row
        for row in db.query(ClinicalSource).filter(
            ClinicalSource.id.in_(source_ids)).all()
    } if source_ids else {}
    return {
        "total": total,
        "offset": offset,
        "limit": limit,
        "counts": counts(db),
        "rules": [
            {
                "id": rule.id,
                "disease_id": rule.disease_id,
                "disease": disease.canonical_name,
                "profile_status": (
                    disease.profile_status or RULE_REVIEW_PENDING),
                "finding_key": rule.finding_key,
                "finding_label": rule.finding_label,
                "direction": rule.direction,
                "weight": rule.weight,
                "rationale": rule.rationale,
                "review_status": rule.review_status,
                "reviewed_by": rule.reviewed_by,
                "reviewed_at": (
                    _aware(rule.reviewed_at).isoformat()
                    if rule.reviewed_at else None
                ),
                "has_source": rule.source_id is not None,
                "source_name": (
                    sources[rule.source_id].name
                    if rule.source_id in sources else None
                ),
                "priority": priorities.get(
                    rule.disease_id,
                    {"score": 0.0, "band": "routine", "reasons": []}),
            }
            for rule, disease in rows
        ],
    }


def _sections(db: Session, disease_id: int) -> list[dict]:
    from backend.database.tables import DiseaseProfileSection

    rows = (
        db.query(DiseaseProfileSection, ClinicalSource)
        .outerjoin(ClinicalSource,
                   DiseaseProfileSection.source_id == ClinicalSource.id)
        .filter(DiseaseProfileSection.disease_id == disease_id)
        .all()
    )
    output = []
    for row, source in rows:
        try:
            content = json.loads(row.content_json or "{}")
        except (TypeError, ValueError):
            content = {}
        output.append({
            "section": row.section_key,
            "content": content,
            "review_status": row.review_status or RULE_REVIEW_PENDING,
            "evidence_quality": row.evidence_quality,
            "source": _source_block(source),
        })
    return output


def _symptom_relationships(db: Session, disease_id: int) -> list[dict]:
    rows = (
        db.query(DiseaseSymptom, ClinicalSource)
        .outerjoin(ClinicalSource, DiseaseSymptom.source_id == ClinicalSource.id)
        .filter(DiseaseSymptom.disease_id == disease_id)
        .order_by(DiseaseSymptom.symptom_name.asc())
        .all()
    )
    return [
        {
            "symptom": row.symptom_name,
            "relationship_type": row.relationship_type,
            "clinical_significance": row.clinical_significance,
            "direction": row.direction,
            "stage": row.stage,
            "evidence_quality": row.evidence_quality,
            "review_status": row.review_status or RULE_REVIEW_PENDING,
            "source": _source_block(source),
        }
        for row, source in rows
    ]


def _tests(db: Session, disease_id: int) -> list[dict]:
    rows = (
        db.query(DiseaseTest, ClinicalSource)
        .outerjoin(ClinicalSource, DiseaseTest.source_id == ClinicalSource.id)
        .filter(DiseaseTest.disease_id == disease_id)
        .all()
    )
    return [
        {
            "test_name": row.test_name,
            "parameter_code": row.parameter_code,
            "purpose": row.purpose,
            "clinical_context": row.clinical_context,
            "timing": row.timing_window,
            "positive_interpretation": row.positive_interpretation,
            "negative_limitation": row.negative_limitation,
            "review_status": row.review_status or RULE_REVIEW_PENDING,
            "source": _source_block(source),
        }
        for row, source in rows
    ]


def profile_review_package(db: Session, disease: Disease) -> dict:
    """Everything a clinician needs to review one disease profile.

    Read-only. It assembles the profile, every symptom relationship with its
    significance and review state, the discrimination rules, the supporting
    and contradictory findings, the investigations and their interpretation,
    the registered sources, the measured gaps and a proposed review priority.
    It approves nothing.
    """
    from backend.services import dataset_audit

    guidelines = (
        db.query(DiseaseGuideline, ClinicalSource)
        .outerjoin(ClinicalSource, DiseaseGuideline.source_id == ClinicalSource.id)
        .filter(DiseaseGuideline.disease_id == disease.id)
        .all()
    )
    evidence_links = (
        db.query(DiseaseEvidenceLink, ClinicalSource)
        .outerjoin(ClinicalSource,
                   DiseaseEvidenceLink.source_id == ClinicalSource.id)
        .filter(DiseaseEvidenceLink.disease_id == disease.id)
        .all()
    )
    rules = (
        db.query(DiseaseDiscriminator, ClinicalSource)
        .outerjoin(ClinicalSource,
                   DiseaseDiscriminator.source_id == ClinicalSource.id)
        .filter(DiseaseDiscriminator.disease_id == disease.id)
        .all()
    )
    relationships = _symptom_relationships(db, disease.id)
    sections = _sections(db, disease.id)
    tests = _tests(db, disease.id)
    findings = db.query(DiseaseFinding).filter(
        DiseaseFinding.disease_id == disease.id).all()
    complications = db.query(DiseaseComplication).filter(
        DiseaseComplication.disease_id == disease.id).all()
    try:
        gaps = json.loads(disease.profile_gaps_json or "[]")
    except (TypeError, ValueError):
        gaps = []
    try:
        aliases = json.loads(disease.aliases_json or "{}")
    except (TypeError, ValueError):
        aliases = {}

    priority = dataset_audit.condition_priorities(db).get(
        disease.id, {"score": 0.0, "band": "routine", "reasons": []})

    unsourced_relationships = [
        row["symptom"] for row in relationships if not row["source"]]
    unsourced_rules = [
        rule.finding_label for rule, source in rules if source is None]
    rule_states: dict[str, int] = {}
    for rule, _source in rules:
        rule_states[rule.review_status] = rule_states.get(rule.review_status, 0) + 1
    contradiction_section = next(
        (row["content"] for row in sections
         if row["section"] == "CONTRADICTORY_FINDINGS"), {})

    blockers = []
    if disease.source_id is None:
        blockers.append("No profile-level registered source.")
    if unsourced_relationships:
        blockers.append(
            f"{len(unsourced_relationships)} symptom relationship(s) have no source.")
    if unsourced_rules:
        blockers.append(f"{len(unsourced_rules)} discrimination rule(s) have no source.")
    if not any(rule.review_status == RULE_REVIEW_APPROVED for rule, _ in rules):
        blockers.append(
            "No discrimination rule is APPROVED yet, so the profile cannot be "
            "approved through the profile route.")
    if not (disease.icd11_code or "").strip():
        blockers.append(
            "ICD-11 code is not verified; it is listed as a profile gap rather "
            "than guessed.")
    if gaps:
        blockers.append(f"{len(gaps)} of the 20 required fields are incomplete.")

    return {
        "disease_id": disease.id,
        "condition": {
            "canonical_name": disease.canonical_name,
            "common_name": disease.common_name,
            "icd11_code": disease.icd11_code,
            "category": disease.category,
            "specialty_code": disease.specialty_code,
            "description": disease.description,
            "aliases": aliases,
            "profile_status": disease.profile_status or RULE_REVIEW_PENDING,
            "profile_completeness": disease.profile_completeness,
            "profile_reviewed_at": (
                _aware(disease.profile_reviewed_at).isoformat()
                if disease.profile_reviewed_at else None),
            "profile_source": _source_block(
                db.query(ClinicalSource).filter(
                    ClinicalSource.id == disease.source_id).first()
                if disease.source_id else None),
        },
        "profile_gaps": gaps,
        "symptom_relationships": relationships,
        "relationship_counts": {
            "total": len(relationships),
            "pending": len([row for row in relationships
                            if row["review_status"] == RULE_REVIEW_PENDING]),
            "approved": len([row for row in relationships
                             if row["review_status"] == RULE_REVIEW_APPROVED]),
            "highly_discriminating": len([
                row for row in relationships
                if row["clinical_significance"] == "HIGHLY_DISCRIMINATING"]),
        },
        "clinical_discrimination_rules": [
            {"id": rule.id, "finding": rule.finding_label,
             "finding_key": rule.finding_key, "direction": rule.direction,
             "weight": rule.weight, "rationale": rule.rationale,
             "review_status": rule.review_status,
             "source": _source_block(source)}
            for rule, source in rules
        ],
        "rule_states": rule_states,
        "supporting_findings": [
            {"finding": row.finding, "parameter_code": row.parameter_code}
            for row in findings
        ],
        "contradictory_findings": contradiction_section,
        "contradictory_rules": [
            {"finding": rule.finding_label, "direction": rule.direction,
             "rationale": rule.rationale}
            for rule, _source in rules
            if rule.direction in (DIRECTION_WEAKENS, DIRECTION_EXCLUDES)
        ],
        "relevant_tests": tests,
        "complications": [
            {"complication": row.complication} for row in complications
        ],
        "profile_sections": sections,
        "guidelines": [
            {"title": row.title, "version": row.version,
             "jurisdiction": row.jurisdiction, "url": row.url,
             "status": row.status,
             "source": _source_block(source)}
            for row, source in guidelines
        ],
        "evidence_notes": [
            {"topic": row.topic, "note": row.note,
             "source": _source_block(source)}
            for row, source in evidence_links
        ],
        "review_priority": priority,
        "approval_blockers": blockers,
        "checklist": {
            "sourced_relationships": len(relationships) - len(unsourced_relationships),
            "sourced_rules": len(rules) - len(unsourced_rules),
            "rules_pending": rule_states.get(RULE_REVIEW_PENDING, 0),
            "rules_approved": rule_states.get(RULE_REVIEW_APPROVED, 0),
            "has_differentials": bool(
                db.query(DiseaseDifferential).filter(
                    DiseaseDifferential.disease_id == disease.id).count()),
            "has_guideline": bool(guidelines),
            "completeness": disease.profile_completeness,
            "icd11_verified": bool((disease.icd11_code or "").strip()),
        },
        "not_approved": True,
        "policy": (
            "This package is reference material for a qualified reviewer. "
            "Approval requires a DOCTOR account verified by an administrator, "
            "an approval note, and at least one approved sourced rule before "
            "the profile itself can be approved."
        ),
    }


def list_review_packages(db: Session, *, limit: int = 50,
                         offset: int = 0) -> dict:
    """Profiles ordered for review, with the package outstanding counts."""
    from backend.services import dataset_audit

    priorities = dataset_audit.condition_priorities(db)
    diseases = db.query(Disease).filter(Disease.status == "ACTIVE").all()
    diseases.sort(key=lambda row: (
        0 if (row.profile_status or RULE_REVIEW_PENDING) == RULE_REVIEW_PENDING else 1,
        -priorities.get(row.id, {}).get("score", 0.0),
        row.canonical_name,
    ))
    rows = diseases[offset: offset + limit]
    return {
        "total": len(diseases),
        "offset": offset,
        "limit": limit,
        "profiles": [
            {
                "disease_id": row.id,
                "canonical_name": row.canonical_name,
                "common_name": row.common_name,
                "icd11_code": row.icd11_code,
                "category": row.category,
                "profile_status": row.profile_status or RULE_REVIEW_PENDING,
                "profile_completeness": row.profile_completeness,
                "gaps": len(json.loads(row.profile_gaps_json or "[]"))
                if row.profile_gaps_json else None,
                "pending_rules": db.query(DiseaseDiscriminator).filter(
                    DiseaseDiscriminator.disease_id == row.id,
                    DiseaseDiscriminator.review_status == RULE_REVIEW_PENDING,
                ).count(),
                "approved_rules": db.query(DiseaseDiscriminator).filter(
                    DiseaseDiscriminator.disease_id == row.id,
                    DiseaseDiscriminator.review_status == RULE_REVIEW_APPROVED,
                ).count(),
                "priority": priorities.get(
                    row.id, {"score": 0.0, "band": "routine", "reasons": []}),
            }
            for row in rows
        ],
    }


__all__ = [
    "rule_summary",
    "rule_detail",
    "list_rules",
    "counts",
    "profile_review_package",
    "list_review_packages",
    "STATUS_FILTERS",
]
