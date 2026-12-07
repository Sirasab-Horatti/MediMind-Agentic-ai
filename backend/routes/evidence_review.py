"""
MediMind 13.0 - clinical review of evidence rules and disease profiles.

The reasoning engine refuses to let an unreviewed rule support a leading
consideration. These endpoints are how a rule becomes approved, and they
enforce the same qualification gate as clinical medicine approval:

    DOCTOR role + administrator-verified professional credential.

An ADMIN account may read the review workspace and may reject or retire
content as a safety action, but is never treated as a clinical reviewer
(9.4 policy) and can never approve.

Every decision writes an audit entry that keeps the reviewer, timestamp,
previous/new status and the reviewer's note, so the review history of a rule
is reconstructable. Rows are never deleted.

13.0 review workspace:

    GET  /review-queue                     counts by state
    GET  /review-dashboard                 knowledge-quality dashboard
    GET  /rules?status=...                 filtered review list
    GET  /rules/{id}                       full rule detail for a reviewer
    GET  /rules/{id}/history               approval/rejection history
    POST /rules/{id}/review                decision (audited)
    GET  /discriminators                   legacy list (kept for clients)
    POST /discriminators/{id}/review       decision (audited)
    POST /profiles/{id}/review             disease profile decision (audited)
"""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.database.connection import get_db
from backend.database.tables import (
    ClinicalSource,
    Disease,
    DiseaseDiscriminator,
    DiseaseTest,
    RULE_REVIEW_APPROVED,
    RULE_REVIEW_NEEDS_REVISION,
    RULE_REVIEW_PENDING,
    RULE_REVIEW_REJECTED,
    RULE_REVIEW_RETIRED,
    User,
)
from backend.services import clinical_review
from backend.utils import audit
from backend.utils.authentication import require_user

router = APIRouter(
    prefix="/admin/clinical-knowledge",
    tags=["Clinical Knowledge / Evidence Review (13.0)"],
)

_DECISIONS = {
    "APPROVE": RULE_REVIEW_APPROVED,
    "REJECT": RULE_REVIEW_REJECTED,
    "RETIRE": RULE_REVIEW_RETIRED,
    "NEEDS_REVISION": RULE_REVIEW_NEEDS_REVISION,
    "PENDING_REVIEW": RULE_REVIEW_PENDING,
}

_STATUS_ALIASES = {
    "pending": RULE_REVIEW_PENDING,
    "pending_review": RULE_REVIEW_PENDING,
    "approved": RULE_REVIEW_APPROVED,
    "rejected": RULE_REVIEW_REJECTED,
    "retired": RULE_REVIEW_RETIRED,
    "needs_revision": RULE_REVIEW_NEEDS_REVISION,
    "needs-revision": RULE_REVIEW_NEEDS_REVISION,
    "all": None,
}


class ReviewDecision(BaseModel):
    decision: str = Field(
        pattern="^(APPROVE|REJECT|RETIRE|NEEDS_REVISION|PENDING_REVIEW)$")
    note: str | None = Field(default=None, max_length=1000)


def _require_staff(user: User = Depends(require_user)) -> User:
    """Clinical knowledge metadata is for staff accounts only."""
    if user.role not in ("ADMIN", "DOCTOR"):
        raise HTTPException(status_code=403, detail="Staff access required.")
    return user


def _assert_clinical_reviewer(user: User) -> None:
    if user.role != "DOCTOR":
        raise HTTPException(
            status_code=403,
            detail=(
                "Approving clinical evidence requires a verified clinical reviewer "
                "account. Administrator permissions do not grant clinical review "
                "authority."
            ),
        )
    if not user.clinical_reviewer_verified:
        raise HTTPException(
            status_code=403,
            detail=(
                "This doctor account has not been verified as a clinical reviewer. "
                "Ask an administrator to verify your professional credential."
            ),
        )


def _source_brief(source: ClinicalSource | None) -> dict | None:
    if source is None:
        return None
    return {
        "source_key": source.source_key,
        "name": source.name,
        "organization": source.organization,
        "authority_tier": source.authority_tier,
        "jurisdiction": source.jurisdiction,
        "url": source.official_url,
    }


@router.get("/review-queue")
def review_queue(
    db: Session = Depends(get_db),
    user: User = Depends(_require_staff),
):
    """Counts by review state - read-only, no patient data."""
    rules = db.query(DiseaseDiscriminator).all()
    pending = [row for row in rules if row.review_status == RULE_REVIEW_PENDING]
    approved = [row for row in rules if row.review_status == RULE_REVIEW_APPROVED]
    rejected = [row for row in rules if row.review_status == RULE_REVIEW_REJECTED]
    retired = [row for row in rules if row.review_status == RULE_REVIEW_RETIRED]
    needs_revision = [
        row for row in rules
        if row.review_status == RULE_REVIEW_NEEDS_REVISION]
    tests = db.query(DiseaseTest).all()
    profiles = db.query(Disease).all()
    return {
        "rules": {
            "total": len(rules),
            "pending_review": len(pending),
            "approved": len(approved),
            "rejected": len(rejected),
            "retired": len(retired),
            "needs_revision": len(needs_revision),
        },
        "tests": {
            "total": len(tests),
            "pending_review": len([r for r in tests
                                   if r.review_status == RULE_REVIEW_PENDING]),
            "approved": len([r for r in tests
                             if r.review_status == RULE_REVIEW_APPROVED]),
        },
        "profiles": {
            "total": len(profiles),
            "pending_review": len([p for p in profiles
                                   if (p.profile_status or RULE_REVIEW_PENDING)
                                   == RULE_REVIEW_PENDING]),
            "approved": len([p for p in profiles
                             if p.profile_status == RULE_REVIEW_APPROVED]),
            "needs_revision": len([p for p in profiles
                                   if p.profile_status
                                   == RULE_REVIEW_NEEDS_REVISION]),
        },
        "policy": (
            "Only a DOCTOR whose professional credential an administrator has "
            "verified may approve an evidence rule or disease profile. Unapproved "
            "rules can inform and prioritise questions but cannot support a "
            "leading consideration."
        ),
    }


@router.get("/review-dashboard")
def review_dashboard(
    db: Session = Depends(get_db),
    user: User = Depends(_require_staff),
):
    """Clinical review and knowledge-quality dashboard (11.0).

    Read-only counts and lists: pending profiles and rules, outdated or
    unverified sources, incomplete investigations, contradictory evidence and
    missing clinical relationships. No patient data is included.
    """
    from backend.services import review_dashboard as dashboard_service

    return dashboard_service.build(db)


@router.get("/dataset-audit")
def dataset_audit_report(
    db: Session = Depends(get_db),
    user: User = Depends(_require_staff),
):
    """Derived audit of profile completeness, sources and review priority.

    Read-only; it approves nothing and verifies no ICD-11 code or source.
    """
    from backend.services import dataset_audit

    report = dataset_audit.build(db)
    report["profiles"] = report["profiles"][:100]
    report["sources"] = report["sources"][:200]
    return report


@router.get("/review-packages")
def review_packages(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    user: User = Depends(_require_staff),
):
    """Clinician review worklist, ordered by condition review priority.

    Read-only. Each entry links to the full package; nothing is approved here.
    """
    body = clinical_review.list_review_packages(db, limit=limit, offset=offset)
    body["can_approve"] = bool(
        user.role == "DOCTOR" and user.clinical_reviewer_verified)
    body["policy"] = (
        "Reviewing is read-only. Approval requires a verified DOCTOR account, "
        "a written review note, and an approved sourced rule before a profile "
        "can be approved."
    )
    return body


@router.get("/profiles/{disease_id}/review-package")
def profile_review_package(
    disease_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(_require_staff),
):
    """The complete clinical review package for one disease profile."""
    disease = db.query(Disease).filter(Disease.id == disease_id).first()
    if disease is None:
        raise HTTPException(status_code=404, detail="Disease not found.")
    body = clinical_review.profile_review_package(db, disease)
    body["permissions"] = {
        "can_approve": bool(
            user.role == "DOCTOR" and user.clinical_reviewer_verified),
        "role": user.role,
        "clinical_reviewer_verified": bool(user.clinical_reviewer_verified),
    }
    return body


@router.get("/rules")
def list_rules(
    status: str = Query(default="pending", max_length=20),
    q: str | None = Query(default=None, max_length=120),
    disease_id: int | None = Query(default=None, ge=1),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    user: User = Depends(_require_staff),
):
    """Filtered review list, ordered by condition priority.

    ``status`` accepts pending, approved, rejected, retired, needs_revision or
    all. Priority is a review-order statistic, not a clinical judgement.
    """
    key = status.strip().lower()
    if key not in _STATUS_ALIASES:
        raise HTTPException(
            status_code=422,
            detail=("status must be one of pending, approved, rejected, "
                    "retired, needs_revision, all."),
        )
    body = clinical_review.list_rules(
        db,
        status=_STATUS_ALIASES[key],
        query=q,
        disease_id=disease_id,
        limit=limit,
        offset=offset,
    )
    body["status_filter"] = key
    body["can_approve"] = bool(
        user.role == "DOCTOR" and user.clinical_reviewer_verified)
    body["reviewer"] = {
        "id": user.id,
        "role": user.role,
        "clinical_reviewer_verified": bool(user.clinical_reviewer_verified),
    }
    body["policy"] = (
        "Approval requires a DOCTOR whose professional credential an "
        "administrator has verified. Administrators may read, reject or retire "
        "content as a safety action, but never approve it."
    )
    return body


@router.get("/rules/{rule_id}")
def rule_detail(
    rule_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(_require_staff),
):
    rule = db.query(DiseaseDiscriminator).filter(
        DiseaseDiscriminator.id == rule_id).first()
    if rule is None:
        raise HTTPException(status_code=404, detail="Evidence rule not found.")
    detail = clinical_review.rule_detail(db, rule)
    detail["permissions"] = {
        "can_approve": bool(
            user.role == "DOCTOR" and user.clinical_reviewer_verified),
        "can_reject": True,
        "can_retire": True,
        "role": user.role,
        "clinical_reviewer_verified": bool(user.clinical_reviewer_verified),
    }
    return detail


@router.get("/rules/{rule_id}/history")
def rule_history(
    rule_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(_require_staff),
):
    rule = db.query(DiseaseDiscriminator).filter(
        DiseaseDiscriminator.id == rule_id).first()
    if rule is None:
        raise HTTPException(status_code=404, detail="Evidence rule not found.")
    detail = clinical_review.rule_detail(db, rule)
    return {
        "id": rule.id,
        "review_status": rule.review_status,
        "history": detail["review_history"],
    }


@router.get("/discriminators")
def list_discriminators(
    status: str | None = Query(default=None, max_length=20),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    user: User = Depends(_require_staff),
):
    query = db.query(DiseaseDiscriminator, Disease, ClinicalSource).join(
        Disease, DiseaseDiscriminator.disease_id == Disease.id
    ).outerjoin(
        ClinicalSource, DiseaseDiscriminator.source_id == ClinicalSource.id
    )
    if status:
        query = query.filter(DiseaseDiscriminator.review_status == status.upper())
    rows = query.order_by(
        DiseaseDiscriminator.disease_id.asc(),
        DiseaseDiscriminator.id.asc(),
    ).limit(limit).all()
    return {
        "count": len(rows),
        "rules": [
            {
                "id": rule.id,
                "disease": disease.canonical_name,
                "disease_id": disease.id,
                "finding_key": rule.finding_key,
                "finding_label": rule.finding_label,
                "direction": rule.direction,
                "weight": rule.weight,
                "rationale": rule.rationale,
                "review_status": rule.review_status,
                "reviewed_by": rule.reviewed_by,
                "reviewed_at": rule.reviewed_at.isoformat()
                if rule.reviewed_at else None,
                "source": _source_brief(source),
            }
            for rule, disease, source in rows
        ],
    }


def _require_review_note(payload: ReviewDecision) -> str:
    note = (payload.note or "").strip()
    if len(note) < 10:
        raise HTTPException(
            status_code=422,
            detail=(
                "A clinical review note of at least 10 characters is required "
                "for this decision. It is stored in the audit history."
            ),
        )
    return note


def _apply_rule_decision(db: Session, rule: DiseaseDiscriminator,
                         payload: ReviewDecision, user: User) -> dict:
    if user.role not in ("ADMIN", "DOCTOR"):
        raise HTTPException(status_code=403, detail="Staff access required.")

    new_status = _DECISIONS[payload.decision]
    note = None
    if payload.decision == "APPROVE":
        _assert_clinical_reviewer(user)
        note = _require_review_note(payload)
        if rule.source_id is None:
            raise HTTPException(
                status_code=422,
                detail="Approval requires a registered clinical source for the rule.",
            )
        if not (rule.rationale or "").strip():
            raise HTTPException(
                status_code=422,
                detail="Approval requires a recorded clinical rationale for the rule.",
            )
    elif payload.decision in ("REJECT", "RETIRE", "NEEDS_REVISION"):
        note = _require_review_note(payload)

    previous = rule.review_status
    now = datetime.now(timezone.utc)
    rule.review_status = new_status
    rule.reviewed_by = user.id
    rule.reviewed_at = now

    # A profile approved on the strength of this rule must be re-confirmed when
    # the rule is rejected, retired or sent back for revision. Otherwise the
    # profile would keep authorizing a condition its own evidence no longer
    # supports.
    profile_downgraded = None
    if payload.decision in ("REJECT", "RETIRE", "NEEDS_REVISION"):
        disease = db.query(Disease).filter(Disease.id == rule.disease_id).first()
        if disease is not None and disease.profile_status == RULE_REVIEW_APPROVED:
            disease.profile_status = (
                RULE_REVIEW_NEEDS_REVISION
                if payload.decision in ("REJECT", "NEEDS_REVISION")
                else RULE_REVIEW_PENDING
            )
            disease.profile_reviewed_by = user.id
            disease.profile_reviewed_at = now
            profile_downgraded = disease.profile_status

    audit.record_audit(
        db, action=audit.ACTION_CLINICAL_RULE_REVIEWED, user=user,
        resource_type="disease_discriminator", resource_id=rule.id,
        metadata={
            "disease_id": rule.disease_id,
            "finding_key": rule.finding_key,
            "direction": rule.direction,
            "previous_status": previous,
            "new_status": new_status,
            "note": note[:1000] if note else None,
            "note_provided": bool(note),
            "clinical_reviewer_verified": bool(user.clinical_reviewer_verified),
            "profile_downgraded_to": profile_downgraded,
        },
        commit=False,
    )
    db.commit()
    return {
        "id": rule.id,
        "previous_status": previous,
        "review_status": new_status,
        "profile_downgraded_to": profile_downgraded,
        "reviewed_by": user.id,
        "reviewed_at": now.isoformat(),
        "note_recorded": bool(note),
        "reviewer_verified": bool(user.clinical_reviewer_verified),
    }


@router.post("/rules/{rule_id}/review")
def review_rule(
    rule_id: int,
    payload: ReviewDecision,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    rule = db.query(DiseaseDiscriminator).filter(
        DiseaseDiscriminator.id == rule_id).first()
    if rule is None:
        raise HTTPException(status_code=404, detail="Evidence rule not found.")
    return _apply_rule_decision(db, rule, payload, user)


@router.post("/discriminators/{rule_id}/review")
def review_discriminator(
    rule_id: int,
    payload: ReviewDecision,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    rule = db.query(DiseaseDiscriminator).filter(
        DiseaseDiscriminator.id == rule_id).first()
    if rule is None:
        raise HTTPException(status_code=404, detail="Evidence rule not found.")
    return _apply_rule_decision(db, rule, payload, user)


@router.post("/profiles/{disease_id}/review")
def review_profile(
    disease_id: int,
    payload: ReviewDecision,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    disease = db.query(Disease).filter(Disease.id == disease_id).first()
    if disease is None:
        raise HTTPException(status_code=404, detail="Disease not found.")

    new_status = _DECISIONS[payload.decision]
    note = None
    if payload.decision == "APPROVE":
        _assert_clinical_reviewer(user)
        note = _require_review_note(payload)
        sourced = db.query(DiseaseDiscriminator).filter(
            DiseaseDiscriminator.disease_id == disease.id,
            DiseaseDiscriminator.source_id.isnot(None),
            DiseaseDiscriminator.review_status == RULE_REVIEW_APPROVED,
        ).count()
        if sourced == 0:
            raise HTTPException(
                status_code=422,
                detail=(
                    "Profile approval requires at least one APPROVED, sourced "
                    "evidence rule for this condition. Approve the rule first."
                ),
            )
    elif payload.decision in ("REJECT", "RETIRE", "NEEDS_REVISION"):
        note = _require_review_note(payload)

    previous = disease.profile_status or RULE_REVIEW_PENDING
    now = datetime.now(timezone.utc)
    disease.profile_status = new_status
    disease.profile_reviewed_by = user.id
    disease.profile_reviewed_at = now
    audit.record_audit(
        db, action=audit.ACTION_DISEASE_PROFILE_REVIEWED, user=user,
        resource_type="disease_profile", resource_id=disease.id,
        metadata={
            "canonical_name": disease.canonical_name,
            "previous_status": previous,
            "new_status": new_status,
            "note": note[:1000] if note else None,
            "note_provided": bool(note),
            "clinical_reviewer_verified": bool(user.clinical_reviewer_verified),
        },
        commit=False,
    )
    db.commit()
    return {
        "disease_id": disease.id,
        "canonical_name": disease.canonical_name,
        "previous_status": previous,
        "profile_status": new_status,
        "reviewed_by": user.id,
        "reviewed_at": now.isoformat(),
        "note_recorded": bool(note),
    }


__all__ = ["router"]
