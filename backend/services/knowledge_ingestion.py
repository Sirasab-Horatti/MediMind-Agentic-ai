"""
MediMind 9.0 - knowledge ingestion pipeline (sections 19/20).

Stages (each a small, honest function):

    source_fetcher    - download a permitted/public URL (stdlib, bounded)
    document_parser   - extract bounded plain text
    metadata_extractor- title/version/dates from the document metadata
    deduplicator      - sha256 content checksum (never filename alone)
    version_manager   - register a SourceVersion row when re-verified
    quality_checker   - transparent metadata checks -> quality_json
    indexer           - (delegated) the 7.0 knowledge index rebuild

APPROVAL FLOW (section 20) - new guidance NEVER activates directly:

    NEW -> QUALITY_CHECK -> REVIEW_REQUIRED -> APPROVED -> ACTIVE
                                  |
                                  +-> REJECTED / RETIRED

Admin actions move the status; nobody silently edits source documents.
Copyright (section 48): only metadata + checksums + short bounded text
previews are stored; full copyrighted documents are NOT persisted.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from backend.database.tables import (
    ClinicalSource,
    IngestionDocument,
    SOURCE_STATUS_ACTIVE,
    SOURCE_STATUS_APPROVED,
    SOURCE_STATUS_NEW,
    SOURCE_STATUS_QUALITY_CHECK,
    SOURCE_STATUS_REVIEW_REQUIRED,
    SOURCE_STATUS_RETIRED,
)
from backend.services.source_governance import compute_quality_components

MAX_PREVIEW_CHARS = 4000  # section 48: metadata + short excerpt only
USER_AGENT = "MediMind-Knowledge-Ingestion/9.0 (educational decision support)"


# ----------------------------------------------------------------------
# source_fetcher
# ----------------------------------------------------------------------

def fetch_document(url: str, *, timeout: float = 10.0) -> dict:
    """Download a public document over https. Returns text or an honest
    error status; NEVER raises for network problems."""
    if not url.lower().startswith(("http://", "https://")):
        return {"status": "invalid_url", "message": "Only http(s) URLs are supported."}
    try:
        import urllib.request

        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
            content_type = response.headers.get("Content-Type", "")
            raw = response.read(2_000_000)  # 2 MB cap: these are documents, not site scrapes
        if "html" in content_type or raw[:1] == b"<":
            text = _strip_html(raw.decode("utf-8", errors="replace"))
            doc_type = "web_page"
        elif "pdf" in content_type or raw[:4] == b"%PDF":
            text = _pdf_text(raw)
            doc_type = "pdf"
        else:
            text = raw.decode("utf-8", errors="replace")
            doc_type = "text"
        return {"status": "ok", "text": text, "content_type": content_type,
                "document_type": doc_type}
    except Exception as exc:
        return {"status": "fetch_error", "message": f"{type(exc).__name__}: {exc}"}


def _strip_html(html: str) -> str:
    html = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", html)
    html = re.sub(r"(?s)<[^>]+>", " ", html)
    html = re.sub(r"&nbsp;?", " ", html)
    html = re.sub(r"\s+", " ", html)
    return html.strip()


def _pdf_text(raw: bytes) -> str:
    """PDF text via pypdf (already a project dependency since 6.0)."""
    try:
        import io

        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(raw))
        pages = [page.extract_text() or "" for page in reader.pages[:40]]
        return "\n".join(pages)
    except Exception:
        return ""


# ----------------------------------------------------------------------
# metadata_extractor
# ----------------------------------------------------------------------

DATE_PATTERNS = (
    re.compile(r"\b(20\d{2})-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])\b"),
    re.compile(r"\b(0?[1-9]|[12]\d|3[01])/(0?[1-9]|1[0-2])/(20\d{2})\b"),
)


def extract_metadata(text: str, title_hint: str | None = None) -> dict:
    """Best-effort metadata: title hint, publication year, version string."""
    meta: dict = {"title": (title_hint or "").strip() or None}
    year_match = re.search(r"\b(20[0-2]\d)\b", text[:6000] if text else "")
    if year_match:
        meta["publication_year"] = int(year_match.group(1))
    version_match = re.search(
        r"\bversion[:\s]+([0-9]+(?:\.[0-9]+){1,2})\b", text[:6000] if text else "", re.I)
    if version_match:
        meta["version"] = version_match.group(1)
    return meta


# ----------------------------------------------------------------------
# deduplicator + quality_checker
# ----------------------------------------------------------------------

def content_checksum(data: bytes | str) -> str:
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()[:64]


def quality_check(document: dict) -> dict:
    """Transparent metadata-derived checks (section 21). Produces the
    quality_json stored on the IngestionDocument."""
    checks = {
        "has_title": bool(document.get("title")),
        "has_url": bool(document.get("url")),
        "has_text": bool((document.get("text") or "").strip()),
        "text_length_ok": len((document.get("text") or "").strip()) >= 200,
        "has_source_link": bool(document.get("source_id")),
        "version_or_date_present": bool(document.get("version") or document.get("publication_year")),
    }
    passed = sum(1 for ok in checks.values() if ok)
    score = round(passed / len(checks), 2)
    return {"checks": checks, "score": score, "note": (
        "Metadata completeness score - NOT a medical accuracy measure.")}


# ----------------------------------------------------------------------
# Ingest an item (does NOT activate anything)
# ----------------------------------------------------------------------

def ingest_document(db: Session, *, url: str, title: str | None,
                    source_id: int | None, document_type: str = "guideline",
                    submitted_by: int | None = None) -> dict:
    """Run the pipeline on one document. The row is created with status
    NEW and waits for admin approval - never auto-active (section 20)."""
    outcome = {"stages": {}}

    # 1. fetch
    fetched = fetch_document(url)
    outcome["stages"]["fetch"] = fetched.get("status")
    if fetched.get("status") != "ok":
        outcome["status"] = "failed"
        outcome["message"] = fetched.get("message")
        return outcome

    text = fetched.get("text") or ""
    # 2. parse (already done inside fetch; bounded preview kept)
    preview = text[:MAX_PREVIEW_CHARS]
    outcome["stages"]["parse"] = "ok" if text.strip() else "empty"

    # 3. metadata
    meta = extract_metadata(text, title)
    outcome["stages"]["metadata"] = meta

    # 4. dedupe by checksum
    checksum = content_checksum(text)
    outcome["stages"]["checksum"] = checksum
    duplicate = (
        db.query(IngestionDocument)
        .filter(IngestionDocument.checksum == checksum)
        .first()
    )
    if duplicate is not None:
        outcome["status"] = "duplicate"
        outcome["existing_id"] = duplicate.id
        return outcome

    # 5-6. version manager (deferred to approval) + quality check
    quality = quality_check({
        "title": title or meta.get("title"),
        "url": url,
        "text": preview,
        "source_id": source_id,
        "version": meta.get("version"),
        "publication_year": meta.get("publication_year"),
    })
    outcome["stages"]["quality"] = quality

    document = IngestionDocument(
        source_id=source_id,
        title=(title or meta.get("title") or url)[:300],
        url=url,
        document_type=document_type,
        status=SOURCE_STATUS_NEW,
        checksum=checksum,
        quality_json=json.dumps(quality),
        version=meta.get("version"),
        submitted_by=submitted_by,
    )
    db.add(document)
    db.commit()
    outcome["status"] = "created"
    outcome["document_id"] = document.id
    return outcome


# ----------------------------------------------------------------------
# Approval transitions (admin-only; routes enforce RBAC)
# ----------------------------------------------------------------------

_VALID_TRANSITIONS = {
    SOURCE_STATUS_NEW: (SOURCE_STATUS_QUALITY_CHECK,),
    SOURCE_STATUS_QUALITY_CHECK: (SOURCE_STATUS_REVIEW_REQUIRED,),
    SOURCE_STATUS_REVIEW_REQUIRED: (SOURCE_STATUS_APPROVED,),
    SOURCE_STATUS_APPROVED: (SOURCE_STATUS_ACTIVE, SOURCE_STATUS_RETIRED),
    SOURCE_STATUS_ACTIVE: (SOURCE_STATUS_RETIRED,),
}


def transition_document(db: Session, document_id: int, *, action: str,
                        reviewer_id: int, note: str | None = None) -> dict:
    """Apply one approval-flow transition. ``action`` in
    advance | approve | activate | reject | retire."""
    document = db.query(IngestionDocument).filter(
        IngestionDocument.id == document_id).first()
    if document is None:
        return {"status": "not_found"}

    now = datetime.now(timezone.utc)
    if action == "advance":
        allowed = _VALID_TRANSITIONS.get(document.status, ())
        if not allowed:
            return {"status": "invalid_transition", "from": document.status}
        document.status = allowed[0]
    elif action == "approve":
        if document.status != SOURCE_STATUS_REVIEW_REQUIRED:
            return {"status": "invalid_transition", "from": document.status}
        document.status = SOURCE_STATUS_APPROVED
        document.approved_at = now
        _register_version(db, document)
    elif action == "activate":
        if document.status != SOURCE_STATUS_APPROVED:
            return {"status": "invalid_transition", "from": document.status}
        document.status = SOURCE_STATUS_ACTIVE
        _register_version(db, document)
    elif action == "reject":
        document.status = "REJECTED"
    elif action == "retire":
        if document.status not in (SOURCE_STATUS_APPROVED, SOURCE_STATUS_ACTIVE):
            return {"status": "invalid_transition", "from": document.status}
        document.status = SOURCE_STATUS_RETIRED
    else:
        return {"status": "unknown_action"}

    document.reviewed_by = reviewer_id
    document.reviewed_at = now
    if note:
        document.review_note = note[:2000]
    db.commit()
    return {"status": "ok", "new_status": document.status}


def _register_version(db: Session, document: IngestionDocument) -> None:
    """Version manager: when a document under an existing source is
    approved, append a SourceVersion row (history never deleted)."""
    if not document.source_id or not document.version:
        return
    from backend.services.source_governance import register_source_version

    source = db.query(ClinicalSource).filter(
        ClinicalSource.id == document.source_id).first()
    if source is not None:
        register_source_version(db, source, version=document.version,
                                change_note=document.review_note,
                                url=document.url)


def pending_reviews(db: Session) -> list[dict]:
    """Documents awaiting admin/clinical review."""
    rows = (
        db.query(IngestionDocument)
        .filter(IngestionDocument.status.in_(
            (SOURCE_STATUS_NEW, SOURCE_STATUS_QUALITY_CHECK,
             SOURCE_STATUS_REVIEW_REQUIRED)))
        .order_by(IngestionDocument.created_at.desc())
        .limit(200)
        .all()
    )
    return [
        {
            "id": row.id,
            "title": row.title,
            "url": row.url,
            "document_type": row.document_type,
            "status": row.status,
            "version": row.version,
            "quality_json": row.quality_json,
            "created_at": row.created_at.isoformat() if row.created_at else None,
        }
        for row in rows
    ]
