"""
MediMind backend - audit logging utility.

Writes security-relevant actions to the ``audit_logs`` table. This helper
is the ONLY sanctioned way to create audit entries so we can guarantee:

  * passwords / tokens / secrets are never recorded
  * metadata is a small, non-sensitive JSON document
  * a logging failure never breaks the user's request
"""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy.orm import Session

from backend.database.tables import AuditLog

# Actions emitted across the platform (kept in one place for consistency)
ACTION_LOGIN = "login"
ACTION_LOGOUT = "logout"
ACTION_REGISTER = "register"
ACTION_LOGIN_FAILED = "login_failed"
ACTION_PROFILE_UPDATE = "profile_update"
ACTION_ROLE_CHANGE = "role_change"
ACTION_ASSIGNMENT_CHANGE = "doctor_assignment_change"
ACTION_PATIENT_ACCESS = "doctor_patient_access"
ACTION_NOTE_CREATE = "doctor_note_create"
ACTION_REVIEW_UPDATE = "doctor_review_update"
ACTION_FEEDBACK_SUBMIT = "feedback_submit"
ACTION_ADMIN_ACTION = "admin_action"
ACTION_ALERT_ACK = "alert_acknowledge"
ACTION_ALERT_RESOLVE = "alert_resolve"
ACTION_MONITORING_CREATE = "monitoring_record_create"

# MediMind 6.0 - medical report document access trail (every access audited)
ACTION_MEDICAL_REPORT_UPLOAD = "medical_report_upload"
ACTION_MEDICAL_REPORT_VIEW = "medical_report_view"
ACTION_MEDICAL_REPORT_DOWNLOAD = "medical_report_download"
ACTION_MEDICAL_REPORT_DELETE = "medical_report_delete"
ACTION_MEDICAL_REPORT_REVIEW = "medical_report_review"
ACTION_MEDICAL_REPORT_ANALYZE = "medical_report_analyze"
ACTION_MEDICAL_REPORT_QUESTION = "medical_report_question"
ACTION_MEDICAL_REPORT_FUSION = "medical_report_fusion"
ACTION_MEDICAL_REPORT_ACCESS = "medical_report_access"  # doctor/admin viewing a patient report

# MediMind 6.5 - AI gateway operation trail (metadata only, NEVER content/keys)
ACTION_AI_CHAT = "ai_chat"
ACTION_AI_HEALTH_CHECK = "ai_health_check"
ACTION_AI_ADMIN_VIEW = "ai_admin_view"

# MediMind 7.0 - evidence-grounded knowledge trail (metadata only)
ACTION_KNOWLEDGE_SOURCE_ACCESSED = "knowledge_source_accessed"
ACTION_MEDICAL_EVIDENCE_USED = "medical_evidence_used"
ACTION_REPORT_QUESTION_ANSWERED = "report_question_answered"
ACTION_KNOWLEDGE_SOURCE_UPDATED = "knowledge_source_updated"

# MediMind 9.0 - clinical knowledge / decision-support trail (§37):
# recommendation + evidence provenance, without sensitive content
ACTION_RECOMMENDATION_GENERATED = "recommendation_generated"
ACTION_EVIDENCE_USED = "evidence_used"
ACTION_GUIDELINE_USED = "guideline_used"
ACTION_CLINICAL_RULE_USED = "clinical_rule_used"
ACTION_DISEASE_RETRIEVED = "disease_retrieved"
ACTION_PATIENT_CONTEXT_USED = "patient_context_used"
ACTION_DOCTOR_REVIEWED = "doctor_reviewed"
ACTION_POPULATION_STATS_VIEWED = "population_stats_viewed"

# MediMind 12.0 - guided assessment trail (metadata only, never answers)
ACTION_ASSESSMENT_STARTED = "assessment_started"
ACTION_ASSESSMENT_STAGE_COMPLETED = "assessment_stage_completed"
ACTION_ASSESSMENT_HISTORY_SAVED = "assessment_history_saved"
ACTION_ASSESSMENT_REPORT_LINKED = "assessment_report_linked"
ACTION_ASSESSMENT_REPORT_CONFIRMED = "assessment_report_confirmed"
ACTION_ASSESSMENT_FINALIZED = "assessment_finalized"

# MediMind 9.1 - differential assessment / report-knowledge linkage
ACTION_DIFFERENTIAL_ASSESSED = "differential_assessed"
ACTION_REPORT_KNOWLEDGE_LINKED = "report_knowledge_linked"

# MediMind 9.2 - safe medicine & healthcare guidance
ACTION_HEALTH_GUIDANCE_GENERATED = "health_guidance_generated"
ACTION_MEDICINE_INFO_VIEWED = "medicine_info_viewed"
ACTION_MEDICINE_DRAFT_CREATED = "medicine_draft_created"
ACTION_MEDICINE_UPDATED = "medicine_updated"
ACTION_MEDICINE_SUBMITTED = "medicine_submitted_for_review"
ACTION_MEDICINE_REVIEWED = "medicine_reviewed"

# MediMind 9.4 - clinical reviewer qualification (operational, not clinical)
ACTION_CLINICAL_REVIEWER_VERIFIED = "clinical_reviewer_verified"
ACTION_CLINICAL_REVIEWER_REVOKED = "clinical_reviewer_revoked"

# MediMind 10.0 - evidence rule / disease profile review decisions
ACTION_CLINICAL_RULE_REVIEWED = "clinical_rule_reviewed"
ACTION_DISEASE_PROFILE_REVIEWED = "disease_profile_reviewed"

# Blocklist: metadata keys that must never be persisted in an audit log
_FORBIDDEN_KEYS = {"password", "token", "access_token", "secret", "authorization", "jwt"}


def _sanitize(metadata: dict[str, Any] | None) -> str | None:
    """Strip any sensitive keys and serialize the remaining metadata."""
    if not metadata:
        return None
    clean = {
        k: v for k, v in metadata.items()
        if str(k).lower() not in _FORBIDDEN_KEYS
    }
    if not clean:
        return None
    try:
        return json.dumps(clean, default=str)
    except (TypeError, ValueError):
        return None


def record_audit(
    db: Session,
    *,
    action: str,
    user=None,
    resource_type: str | None = None,
    resource_id: str | int | None = None,
    ip_address: str | None = None,
    metadata: dict[str, Any] | None = None,
    commit: bool = True,
) -> None:
    """Append an audit entry. Never raises into the caller's request path.

    ``user`` is the acting ORM User (or None for anonymous/failed logins).
    The caller commits the session (``commit=False``) when the entry should
    share the request's transaction.
    """
    try:
        entry = AuditLog(
            user_id=getattr(user, "id", None),
            user_email=getattr(user, "email", None),
            user_role=getattr(user, "role", None),
            action=action,
            resource_type=resource_type,
            resource_id=str(resource_id) if resource_id is not None else None,
            ip_address=ip_address,
            event_metadata=_sanitize(metadata),
        )
        db.add(entry)
        if commit:
            db.commit()
    except Exception:  # noqa: BLE001 - audit must never break requests
        try:
            db.rollback()
        except Exception:  # pragma: no cover
            pass


def client_ip(request) -> str | None:
    """Best-effort client IP for audit records (proxy-aware, unvalidated)."""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()[:64]
    if request.client and request.client.host:
        return request.client.host[:64]
    return None
