"""
MediMind 7.0 - evidence-grounded knowledge routes.

    POST /knowledge/ask            - evidence-grounded Q&A (auth optional;
                                     patient-specific only when authorized)
    GET  /knowledge/topics         - patient-education topic catalog
    GET  /knowledge/topics/{id}    - full education content for one topic
    GET  /admin/knowledge/sources  - registry listing (admin only)
    POST /admin/knowledge/sources  - register a source (admin only)
    PUT  /admin/knowledge/sources/{key}/status - activate/deactivate
    GET  /admin/knowledge/stats    - index statistics (admin only)

Safety/privacy:
  * only ACTIVE registered sources are citable; no web ingestion
  * patient-specific answering requires a stored, owned report
  * audits record that knowledge was used - never question content
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.database.connection import get_db
from backend.database.tables import User
from backend.services import knowledge_bridge
from backend.utils import audit
from backend.utils.authentication import get_current_user, get_optional_user, require_admin

router = APIRouter(prefix="/knowledge", tags=["Medical Knowledge (7.0)"])
admin_router = APIRouter(prefix="/admin/knowledge", tags=["Medical Knowledge / Admin"])


# ----------------------------------------------------------------------
# Ask (evidence-grounded Q&A)
# ----------------------------------------------------------------------

class KnowledgeQuestion(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    report_id: int | None = None
    language: str = Field(default="en", max_length=8)


@router.post("/ask")
def knowledge_ask(
    payload: KnowledgeQuestion,
    db: Session = Depends(get_db),
    current_user: User | None = Depends(get_optional_user),
):
    """One evidence-grounded answer.

    General education questions work for anyone; patient-specific answers
    are composed ONLY from the caller's own authorized reports (or a
    doctor's assigned patient via report_id ownership rules).
    """
    result = knowledge_bridge.answer_question(
        db,
        user=current_user,
        question=payload.question,
        report_id=payload.report_id,
        language=payload.language,
    )
    audit.record_audit(
        db,
        action=audit.ACTION_REPORT_QUESTION_ANSWERED,
        user=current_user,
        resource_type="knowledge_answer",
        resource_id=result.get("report_id"),
        metadata={
            "intent": result.get("intent"),
            "source_label": result.get("source_label"),
            "evidence_count": len(result.get("sources") or []),
            "language": payload.language,
        },
    )
    return result


# ----------------------------------------------------------------------
# Education topics (public to authenticated users; harmless read-only)
# ----------------------------------------------------------------------

@router.get("/topics")
def knowledge_topics(specialty: str | None = None):
    return {"topics": knowledge_bridge.list_topics(specialty)}


@router.get("/topics/{topic_id}")
def knowledge_topic(topic_id: str):
    detail = knowledge_bridge.topic_detail(topic_id)
    if detail is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unknown topic.")
    return detail


# ----------------------------------------------------------------------
# Admin: source registry management (RBAC enforced server-side)
# ----------------------------------------------------------------------

class KnowledgeSourcePayload(BaseModel):
    source_key: str = Field(min_length=3, max_length=60)
    source_name: str = Field(min_length=3, max_length=200)
    organization: str = Field(min_length=3, max_length=200)
    title: str = Field(min_length=3, max_length=300)
    version: str | None = Field(default=None, max_length=60)
    specialty: str = Field(default="CARDIAC", max_length=30)
    url: str | None = Field(default=None, max_length=500)
    content: str | None = Field(default=None, max_length=8000)


@router.get("/sources/status")
def knowledge_public_status():
    """Lightweight status for the transparency page (no admin needed)."""
    return knowledge_bridge.status()


@admin_router.get("/sources")
def admin_list_sources(
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    sources = knowledge_bridge.list_sources(db)
    audit.record_audit(
        db, action=audit.ACTION_KNOWLEDGE_SOURCE_ACCESSED, user=admin,
        resource_type="knowledge_sources", metadata={"count": len(sources)},
    )
    return {"sources": sources}


@admin_router.post("/sources", status_code=201)
def admin_add_source(
    payload: KnowledgeSourcePayload,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    created = knowledge_bridge.add_source(db, payload.model_dump())
    audit.record_audit(
        db, action=audit.ACTION_KNOWLEDGE_SOURCE_UPDATED, user=admin,
        resource_type="knowledge_source", resource_id=payload.source_key,
        metadata={"action": "create"},
    )
    knowledge_bridge.rebuild_index(db)
    return created


@admin_router.put("/sources/{source_key}/status")
def admin_set_source_status(
    source_key: str,
    new_status: str,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    if new_status not in ("ACTIVE", "INACTIVE"):
        raise HTTPException(status_code=422, detail="Status must be ACTIVE or INACTIVE.")
    updated = knowledge_bridge.set_source_status(db, source_key, new_status)
    if updated is None:
        raise HTTPException(status_code=404, detail="Unknown knowledge source.")
    audit.record_audit(
        db, action=audit.ACTION_KNOWLEDGE_SOURCE_UPDATED, user=admin,
        resource_type="knowledge_source", resource_id=source_key,
        metadata={"action": "status", "to": new_status},
    )
    knowledge_bridge.rebuild_index(db)
    return updated


@admin_router.get("/stats")
def admin_knowledge_stats(
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    return knowledge_bridge.status()
