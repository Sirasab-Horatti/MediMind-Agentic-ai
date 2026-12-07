"""
MediMind 5.0 backend - voice routes.

    GET  /voice/languages          - supported UI languages + locales
    GET  /voice/capabilities       - server-side voice feature inventory
    GET  /voice/settings           - current user's voice preferences
    PUT  /voice/settings           - update voice preferences (audited)
    POST /voice/normalize          - canonicalize text for the given language
    POST /voice/search             - multilingual symptom search
    POST /voice/messages           - store an opt-in voice chat message (owner-only)
    GET  /voice/messages           - list the user's stored voice messages
    DELETE /voice/messages/{id}    - delete own stored voice message
    GET  /voice/messages/{id}/audio - stream own audio (authorized, no public URLs)

Privacy rules enforced here:
  * Raw audio is accepted ONLY when the user's save_voice_messages pref is ON.
  * Voice messages are owner-scoped on every endpoint (admins do NOT get
    automatic access to patient audio).
  * File validation: size limit, allowed audio MIME types, base64 decode check.
  * No secrets ever reach these endpoints' logs.
"""

from __future__ import annotations

import base64
import json
import re

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.database.connection import get_db
from backend.database.tables import User, VoiceMessage
from backend.models.user import UserOut
from backend.utils.audit import record_audit
from backend.utils.authentication import get_optional_user, require_user

router = APIRouter(prefix="/voice", tags=["Voice"])


@router.get("/languages")
def voice_languages():
    """Languages MediMind can process locally (no network, no paid API)."""
    from nlp.language_service import get_voice_languages

    return {"languages": get_voice_languages()}


@router.get("/capabilities")
def voice_capabilities():
    """Server-side voice inventory (browser caps are detected client-side)."""
    from nlp.language_service import SUPPORTED_LANGUAGES, _SORTED_PHRASES

    return {
        "server_processing_languages": sorted(_SORTED_PHRASES.keys()),
        "total_ui_languages": len(SUPPORTED_LANGUAGES),
        "stt_engine": "browser Web Speech API (client-side)",
        "tts_engine": "browser SpeechSynthesis (client-side)",
        "audio_storage": "opt-in per user (save_voice_messages)",
    }


# ------------------------------------------------------------------
# Voice settings
# ------------------------------------------------------------------


class VoiceSettingsUpdate(BaseModel):
    voice_enabled: bool | None = None
    auto_speak: bool | None = None
    save_voice_messages: bool | None = None
    speech_rate: float | None = Field(default=None, ge=0.5, le=2.0)
    preferred_language: str | None = Field(default=None, max_length=8)


@router.get("/settings", response_model=UserOut)
def get_voice_settings(current_user: User = Depends(require_user)):
    """Voice preferences live on the user row (single source of truth)."""
    return UserOut.model_validate(current_user)


@router.put("/settings", response_model=UserOut)
def update_voice_settings(
    payload: VoiceSettingsUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_user),
):
    """Update voice preferences. Every change is audit-logged (no values)."""
    from nlp.language_service import SUPPORTED_LANGUAGES

    changed: list[str] = []
    if payload.voice_enabled is not None:
        current_user.voice_enabled = payload.voice_enabled
        changed.append("voice_enabled")
    if payload.auto_speak is not None:
        current_user.auto_speak = payload.auto_speak
        changed.append("auto_speak")
    if payload.save_voice_messages is not None:
        current_user.save_voice_messages = payload.save_voice_messages
        changed.append("save_voice_messages")
    if payload.speech_rate is not None:
        current_user.speech_rate = payload.speech_rate
        changed.append("speech_rate")
    if payload.preferred_language is not None:
        if payload.preferred_language not in SUPPORTED_LANGUAGES:
            raise HTTPException(status_code=422, detail="Unsupported language code.")
        current_user.preferred_language = payload.preferred_language
        changed.append("preferred_language")

    db.commit()
    db.refresh(current_user)
    if changed:
        record_audit(
            db,
            user=current_user,
            action="voice_settings_update",
            resource_type="user",
            resource_id=str(current_user.id),
            metadata={"fields": changed},
        )
        db.commit()
    return UserOut.model_validate(current_user)


# ------------------------------------------------------------------
# Multilingual normalization + search
# ------------------------------------------------------------------


class NormalizeRequest(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    language: str = Field(default="auto", max_length=8)


@router.post("/normalize")
def normalize_text(payload: NormalizeRequest, current_user: User | None = Depends(get_optional_user)):
    """Canonicalize native-language input into pipeline-ready English.

    Used by the frontend for transcript preview ("You said ...") and to
    show what the NLP layer will actually receive before submission.
    """
    from nlp.language_service import canonicalize
    from nlp.symptom_extractor import extract_symptom_details

    result = canonicalize(payload.text, payload.language)
    details = extract_symptom_details(result.translated_text) if result.translated_text else {
        "symptoms": [], "negated_symptoms": [], "duration": None, "severity": None,
    }
    return {
        "original_text": payload.text,
        "canonical_text": result.translated_text,
        "language": result.source_language,
        "was_translated": result.was_translated,
        "extracted_symptoms": details["symptoms"],
        "negated_symptoms": details["negated_symptoms"],
        "duration": details["duration"],
        "severity": details["severity"],
    }


class VoiceSearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=300)
    language: str = Field(default="auto", max_length=8)
    limit: int = Field(default=8, ge=1, le=20)


@router.post("/search")
def voice_search(payload: VoiceSearchRequest, current_user: User | None = Depends(get_optional_user)):
    """Multilingual symptom search (voice or typed) over the dataset vocabulary.

    Native-language queries are canonicalized first, then matched against
    the real dataset-derived vocabulary. Never invents symptoms.
    """
    from nlp.language_service import canonicalize, detect_language
    from nlp.symptom_extractor import load_symptom_vocabulary

    result = canonicalize(payload.query, payload.language)
    query = result.translated_text.lower().strip(" ?.,!")
    if not query:
        # Nothing usable survived normalization (e.g. punctuation-only or
        # unrecognizable input) - return no matches rather than everything.
        return {
            "query": payload.query,
            "language": result.source_language,
            "was_translated": result.was_translated,
            "canonical_query": result.translated_text,
            "matches": [],
        }

    vocabulary = list(load_symptom_vocabulary())
    starts: list[str] = []
    contains: list[str] = []
    for symptom in vocabulary:
        if symptom.startswith(query):
            starts.append(symptom)
        elif query in symptom:
            contains.append(symptom)

    # When the canonical text itself matches nothing, surface the dataset
    # symptoms that the canonicalization explicitly produced (e.g. a full
    # sentence maps to "fever headache" - both are the right answers).
    fallback: list[str] = []
    if not starts and not contains:
        from nlp.symptom_extractor import extract_symptoms

        fallback = extract_symptoms(result.translated_text)

    matches = (starts + contains)[: payload.limit] or fallback[: payload.limit]
    return {
        "query": payload.query,
        "language": result.source_language,
        "was_translated": result.was_translated,
        "canonical_query": result.translated_text,
        "matches": matches,
    }


# ------------------------------------------------------------------
# Voice messages (opt-in storage)
# ------------------------------------------------------------------

MAX_AUDIO_BYTES = 5 * 1024 * 1024  # 5 MB cap
ALLOWED_AUDIO_FORMATS = {"audio/webm", "audio/ogg", "audio/wav", "audio/mp4", "audio/mpeg"}


class VoiceMessageCreate(BaseModel):
    transcript: str = Field(min_length=1, max_length=2000)
    language: str = Field(default="en", max_length=8)
    duration_seconds: float | None = Field(default=None, ge=0, le=600)
    # ~5.6 MB decoded ceiling; the 5 MB byte-cap check below still applies
    audio_base64: str | None = Field(default=None, max_length=7_500_000)
    audio_format: str | None = Field(default=None, max_length=20)


@router.post("/messages", status_code=201)
def create_voice_message(
    payload: VoiceMessageCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_user),
):
    """Persist a voice message. Audio is stored ONLY with opt-in consent."""
    if not current_user.save_voice_messages:
        raise HTTPException(
            status_code=403,
            detail="Voice storage is disabled in your settings. Enable 'Save voice messages' first.",
        )

    audio_data = None
    if payload.audio_base64:
        try:
            raw = base64.b64decode(payload.audio_base64, validate=True)
        except Exception:
            raise HTTPException(status_code=422, detail="Audio payload is not valid base64.")
        if len(raw) > MAX_AUDIO_BYTES:
            raise HTTPException(status_code=413, detail="Audio file is too large (limit 5 MB).")
        fmt = (payload.audio_format or "").lower()
        if fmt and fmt not in ALLOWED_AUDIO_FORMATS:
            raise HTTPException(status_code=415, detail="Unsupported audio format.")
        audio_data = payload.audio_base64

    message = VoiceMessage(
        user_id=current_user.id,
        language=payload.language,
        transcript=payload.transcript.strip(),
        duration_seconds=payload.duration_seconds,
        audio_data=audio_data,
        audio_format=payload.audio_format,
    )
    db.add(message)
    db.commit()
    db.refresh(message)

    record_audit(
        db,
        user=current_user,
        action="voice_message_store",
        resource_type="voice_message",
        resource_id=str(message.id),
        metadata={"language": payload.language, "has_audio": audio_data is not None},
    )
    db.commit()
    return {
        "id": message.id,
        "language": message.language,
        "transcript": message.transcript,
        "duration_seconds": message.duration_seconds,
        "has_audio": audio_data is not None,
        "created_at": message.created_at,
    }


@router.get("/messages")
def list_voice_messages(
    limit: int = Query(default=50, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_user),
):
    """The user's own stored voice messages (never anyone else's)."""
    rows = (
        db.query(VoiceMessage)
        .filter(VoiceMessage.user_id == current_user.id)
        .order_by(VoiceMessage.created_at.desc())
        .limit(limit)
        .all()
    )
    return {
        "total": len(rows),
        "messages": [
            {
                "id": m.id,
                "language": m.language,
                "transcript": m.transcript,
                "duration_seconds": m.duration_seconds,
                "has_audio": m.audio_data is not None,
                "created_at": m.created_at,
            }
            for m in rows
        ],
    }


@router.delete("/messages/{message_id}", status_code=200)
def delete_voice_message(
    message_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_user),
):
    """Delete one of the user's OWN voice messages (404 for others' - no leak)."""
    message = db.query(VoiceMessage).filter(VoiceMessage.id == message_id).first()
    if message is None or message.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Voice message not found.")
    db.delete(message)
    db.commit()
    record_audit(
        db,
        user=current_user,
        action="voice_message_delete",
        resource_type="voice_message",
        resource_id=str(message_id),
    )
    db.commit()
    return {"message": "Voice message deleted."}


# ------------------------------------------------------------------
# Admin voice analytics (aggregate only - never raw audio or PII)
# ------------------------------------------------------------------


@router.get("/admin/voice-analytics")
def admin_voice_analytics(
    days: int = Query(default=30, ge=1, le=365),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_user),
):
    """System-level voice feature usage (aggregate counts only).

    No audio, no transcripts, no per-user breakdown - admins see adoption
    metrics, never patient speech content.
    """
    from datetime import datetime, timedelta, timezone

    if current_user.role != "ADMIN":
        raise HTTPException(status_code=403, detail="Admin access required.")

    since = datetime.now(timezone.utc) - timedelta(days=days)
    rows = (
        db.query(VoiceMessage)
        .filter(VoiceMessage.created_at >= since)
        .all()
    )
    by_language: dict[str, int] = {}
    with_audio = 0
    for row in rows:
        by_language[row.language] = by_language.get(row.language, 0) + 1
        if row.audio_data:
            with_audio += 1

    return {
        "period_days": days,
        "total_voice_messages": len(rows),
        "stored_audio_messages": with_audio,
        "language_usage": dict(sorted(by_language.items(), key=lambda kv: kv[1], reverse=True)),
    }


@router.get("/messages/{message_id}/audio")
def get_voice_message_audio(
    message_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_user),
):
    """Stream the user's own audio. Owner-scoped: no public URLs, no admin bypass."""
    message = db.query(VoiceMessage).filter(VoiceMessage.id == message_id).first()
    if message is None or message.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Voice message not found.")
    if not message.audio_data:
        raise HTTPException(status_code=404, detail="No audio was stored for this message.")
    return {
        "audio_base64": message.audio_data,
        "audio_format": message.audio_format or "audio/webm",
        "language": message.language,
        "duration_seconds": message.duration_seconds,
    }
