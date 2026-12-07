"""
MediMind 6.5 - AI availability & reliability routes.

    GET  /ai/health      - availability snapshot (no keys, no secrets)
    POST /ai/chat        - assistant turn through the AI gateway
    GET  /admin/ai-health - aggregate reliability metrics (admin only)

Design rules:
  * the assistant works with NO external AI provider configured;
  * status reflects ACTUAL health - never a fake "AI online";
  * every operation logs ONLY metadata (kind/provider/latency/error) -
    never message content, keys, or tokens.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.database.tables import User
from backend.database.connection import get_db
from backend.services.ai_gateway import (
    ALL_ERROR_CATEGORIES,
    USER_MESSAGES,
    gateway,
)
from backend.utils import audit
from backend.utils.authentication import get_current_user, require_admin

router = APIRouter(prefix="/ai", tags=["AI Gateway"])
admin_router = APIRouter(prefix="/admin/ai", tags=["AI Gateway / Admin"])


# ----------------------------------------------------------------------
# Health (public shape; authentication optional so the shell can show
# status before login too - the payload contains no secrets)
# ----------------------------------------------------------------------

@router.get("/health")
def ai_health():
    """Availability snapshot of the AI gateway.

    status: AVAILABLE | DEGRADED | FALLBACK | UNAVAILABLE
    Response contains NO API keys, model names of external providers, or
    internal configuration.
    """
    snapshot = gateway.health()
    # Anonymous-safe: no audit record is written here (no user context, and
    # unauthenticated calls must not create database writes). Authenticated
    # AI operations are audited in /ai/chat and /admin/ai/health instead.
    return snapshot


@router.post("/status")
def ai_status_probe(payload: dict | None = None):
    """Lightweight probe used by the frontend AIStatusContext retry.

    Same shape as /ai/health; exists so the UI can force a fresh check
    without re-fetching the whole health document.
    """
    return gateway.health()


# ----------------------------------------------------------------------
# Gateway-wrapped assistant
# ----------------------------------------------------------------------

class AIChatRequest(BaseModel):
    message: str
    collected_symptoms: list[str] = []
    language: str = "en"


class AIChatResponse(BaseModel):
    reply: str
    source: str                      # ai_assistant | structured_assistant
    provider: str                    # primary | fallback | local
    error_category: str | None = None
    user_message: str | None = None  # safe wording for the error category
    # Deterministic turn state (always computed by the local engine so the
    # running symptom list stays consistent regardless of reply source)
    extracted_symptoms: list[str] = []
    collected_symptoms: list[str] = []
    negated_symptoms: list[str] = []
    suggested_symptoms: list[str] = []


@router.post("/chat", response_model=AIChatResponse)
def ai_chat(
    payload: AIChatRequest,
    db: Session = Depends(get_db),
    current_user: User | None = Depends(get_current_user),
):
    """Conversational turn via the gateway (primary when configured,
    deterministic local engines otherwise or on failure).

    The reply TEXT may come from the primary provider, but the symptom
    bookkeeping (extracted/collected/negated/suggested) is ALWAYS computed
    by the local deterministic engine - UI state must never depend on an
    external provider's output.
    """
    from backend.services.local_assistant import local_chat_reply

    turn = local_chat_reply(payload.message, payload.collected_symptoms, False, payload.language)
    result = gateway.generate_response(
        payload.message,
        kind="chat",
        user=current_user,
        context={
            "collected_symptoms": payload.collected_symptoms,
            "language": payload.language,
        },
        local_result=turn,
    )
    audit.record_audit(
        db,
        action=audit.ACTION_AI_CHAT,
        user=current_user,
        metadata={
            "provider": result.get("provider"),
            "error_category": result.get("error_category"),
        },
    )
    return {
        **result,
        "extracted_symptoms": turn["extracted_symptoms"],
        "collected_symptoms": turn["collected_symptoms"],
        "negated_symptoms": turn["negated_symptoms"],
        "suggested_symptoms": turn["suggested_symptoms"],
    }


# ----------------------------------------------------------------------
# Admin reliability dashboard (aggregate metrics - no content, no keys)
# ----------------------------------------------------------------------

@admin_router.get("/health")
def admin_ai_health(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Aggregate AI availability metrics (admin only).

    Contains NO message content, NO patient data, NO provider keys -
    only counts, latencies, error categories and timestamps.
    """
    from backend.config import settings as app_settings

    metrics = gateway.admin_metrics()
    metrics["error_taxonomy"] = {
        category: USER_MESSAGES[category] for category in ALL_ERROR_CATEGORIES
    }
    metrics["failure_simulation"] = {
        # Never leaks the active mode - only whether the dev-only switch exists
        "enabled_in_this_environment": bool(
            app_settings.AI_ALLOW_FAILURE_SIMULATION
            and app_settings.AI_FAILURE_SIMULATION
        )
    }
    audit.record_audit(
        db,
        action=audit.ACTION_AI_ADMIN_VIEW,
        user=current_user,
    )
    return metrics
