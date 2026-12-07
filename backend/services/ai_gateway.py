"""
MediMind 6.5 - AI Gateway: availability, fallback, reliability.

Every AI-assistant feature (chat, report Q&A, voice Q&A, health summary,
medical explanation) communicates through this gateway instead of calling
an external AI provider directly. The gateway:

  * works with NO external provider configured (default: deterministic
    local engines - NLP + ML + controlled report Q&A);
  * wraps an OPTIONAL primary provider (env-configured, e.g. an
    OpenAI-compatible endpoint). It is never mandatory;
  * classifies every failure into a bounded error vocabulary and maps it
    to a safe, user-facing message - never a stack trace or key error;
  * retries transient failures a LIMITED number of times with short
    exponential backoff and a hard request timeout;
  * opens a circuit breaker after repeated primary failures so requests
    fail fast to the fallback instead of hanging users;
  * half-opens periodically to auto-recover the primary provider without
    an application restart;
  * records ONLY operational telemetry (kind, outcome, latency, error
    category) - never message content, keys, or tokens.

Medical safety: fallback answers come from stored, authorized data and
controlled templates. They never fabricate diagnoses or medication advice.
"""

from __future__ import annotations

import abc
import json
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from backend.config import settings

# ----------------------------------------------------------------------
# Error classification (section 21) - bounded vocabulary, safe mapping
# ----------------------------------------------------------------------

AUTHENTICATION_ERROR = "AUTHENTICATION_ERROR"
RATE_LIMIT = "RATE_LIMIT"
TIMEOUT = "TIMEOUT"
NETWORK_ERROR = "NETWORK_ERROR"
PROVIDER_ERROR = "PROVIDER_ERROR"
INVALID_RESPONSE = "INVALID_RESPONSE"
SERVICE_UNAVAILABLE = "SERVICE_UNAVAILABLE"
UNKNOWN_ERROR = "UNKNOWN_ERROR"

# Safe, user-facing wording per category (never leaks internals)
USER_MESSAGES: dict[str, str] = {
    AUTHENTICATION_ERROR: "The AI assistant is temporarily unavailable. Please try again shortly.",
    RATE_LIMIT: "The AI assistant is very busy right now. Please try again in a moment.",
    TIMEOUT: "The AI assistant is taking longer than expected. MediMind's structured health tools are still available.",
    NETWORK_ERROR: "The AI assistant is temporarily unreachable. Please try again shortly.",
    PROVIDER_ERROR: "The AI assistant is temporarily unavailable. Please try again shortly.",
    INVALID_RESPONSE: "The AI assistant returned an unclear response. Please try again shortly.",
    SERVICE_UNAVAILABLE: "The AI assistant is temporarily unavailable. Please try again shortly.",
    UNKNOWN_ERROR: "The AI assistant is temporarily unavailable. Please try again shortly.",
}

ALL_ERROR_CATEGORIES = tuple(USER_MESSAGES.keys())

# Failure-simulation vocabulary (dev/test ONLY - see config.py)
SIMULATION_MODES = ("down", "timeout", "rate_limit", "invalid_response", "network_error")

_TRANSIENT = {TIMEOUT, NETWORK_ERROR, RATE_LIMIT, SERVICE_UNAVAILABLE, PROVIDER_ERROR}


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# ----------------------------------------------------------------------
# Provider abstraction (section 3)
# ----------------------------------------------------------------------

class AIProvider(abc.ABC):
    """Interface every AI provider implements.

    ``generate_response``/``answer_question`` return plain dicts;
    ``is_available`` reflects ACTUAL health (never faked).
    """

    name: str = "abstract"

    @abc.abstractmethod
    def is_available(self) -> bool: ...

    @abc.abstractmethod
    def generate_response(self, prompt: str, *, context: dict[str, Any] | None = None) -> str: ...

    @abc.abstractmethod
    def answer_question(self, question: str, *, context: dict[str, Any] | None = None) -> dict: ...

    @abc.abstractmethod
    def summarize(self, text: str, *, context: dict[str, Any] | None = None) -> str: ...

    @abc.abstractmethod
    def explain(self, subject: str, *, context: dict[str, Any] | None = None) -> str: ...


class PrimaryAIProvider(AIProvider):
    """OPTIONAL external provider (OpenAI-compatible chat endpoint).

    Configured via AI_PROVIDER / AI_PROVIDER_BASE_URL / AI_PROVIDER_API_KEY
    / AI_MODEL. When unconfigured or disabled, ``is_available`` is False and
    the gateway routes everything to the deterministic local engines.
    The HTTPX dependency is imported lazily: the platform runs fine without
    any external AI SDK installed.
    """

    name = "primary"

    def __init__(self) -> None:
        self.enabled = (
            settings.AI_PROVIDER not in ("", "none")
            and bool(settings.AI_PROVIDER_BASE_URL)
            and bool(settings.AI_PROVIDER_API_KEY)
            and bool(settings.AI_MODEL)
        )
        self.last_success: str | None = None
        self.last_failure: str | None = None

    def _endpoint(self) -> str:
        base = settings.AI_PROVIDER_BASE_URL.rstrip("/")
        if base.endswith("/chat/completions"):
            return base
        return f"{base}/chat/completions"

    def is_available(self) -> bool:
        return self.enabled

    # -- low-level call -------------------------------------------------

    def _call(self, messages: list[dict], *, timeout: float) -> str:
        import httpx  # lazy: optional dependency

        headers = {
            "Authorization": f"Bearer {settings.AI_PROVIDER_API_KEY}",
            "Content-Type": "application/json",
        }
        payload = {"model": settings.AI_MODEL, "messages": messages, "temperature": 0.2}
        with httpx.Client(timeout=timeout) as client:
            response = client.post(self._endpoint(), headers=headers, json=payload)
        if response.status_code == 401:
            raise GatewayError(AUTHENTICATION_ERROR, "primary provider rejected credentials")
        if response.status_code == 429:
            raise GatewayError(RATE_LIMIT, "primary provider rate limited the request")
        if response.status_code >= 500:
            raise GatewayError(SERVICE_UNAVAILABLE, f"primary provider returned {response.status_code}")
        if response.status_code >= 400:
            raise GatewayError(PROVIDER_ERROR, f"primary provider returned {response.status_code}")
        try:
            body = response.json()
            content = body["choices"][0]["message"]["content"]
        except GatewayError:
            raise
        except Exception as exc:  # malformed body / missing keys
            raise GatewayError(INVALID_RESPONSE, f"unparseable provider response: {exc}") from exc
        if not isinstance(content, str) or not content.strip():
            raise GatewayError(INVALID_RESPONSE, "provider returned empty content")
        return content.strip()

    # -- AIProvider API ---------------------------------------------------

    def generate_response(self, prompt: str, *, context: dict[str, Any] | None = None) -> str:
        return self._call([{"role": "user", "content": prompt}], timeout=settings.AI_TIMEOUT_SECONDS)

    def answer_question(self, question: str, *, context: dict[str, Any] | None = None) -> dict:
        answer = self._call([{"role": "user", "content": question}], timeout=settings.AI_TIMEOUT_SECONDS)
        return {"answer": answer, "source": "ai_assistant"}

    def summarize(self, text: str, *, context: dict[str, Any] | None = None) -> str:
        return self.generate_response(f"Summarize concisely:\n{text}")

    def explain(self, subject: str, *, context: dict[str, Any] | None = None) -> str:
        return self.generate_response(f"Explain in plain language:\n{subject}")

    def note_success(self) -> None:
        self.last_success = _utcnow_iso()

    def note_failure(self) -> None:
        self.last_failure = _utcnow_iso()


class LocalFallbackProvider(AIProvider):
    """Deterministic local engines - ALWAYS available.

    Wraps the existing MediMind pipelines (agent graph + NLP + controlled
    report Q&A + evidence library). It never pretends to be a generative
    LLM: answers come from stored authorized data and safe templates.
    """

    name = "fallback"

    def is_available(self) -> bool:
        return True

    def generate_response(self, prompt: str, *, context: dict[str, Any] | None = None) -> str:
        result = local_chat(prompt, (context or {}).get("collected_symptoms"), language=(context or {}).get("language", "en"))
        return result["reply"]

    def answer_question(self, question: str, *, context: dict[str, Any] | None = None) -> dict:
        ctx = context or {}
        if ctx.get("kind") == "report_qa" and ctx.get("db") is not None:
            from backend.services.report_qa import answer_report_question

            return answer_report_question(ctx["db"], ctx.get("user"), question, ctx.get("report_id"), ctx.get("language", "en"))
        result = local_chat(question, ctx.get("collected_symptoms"), language=ctx.get("language", "en"))
        return {
            "intent": result["intent"],
            "answer": result["reply"],
            "citations": [],
            "disclaimer": "This is a structured MediMind assistant response, not a medical diagnosis.",
            "language": ctx.get("language", "en"),
            "report_id": None,
        }

    def summarize(self, text: str, *, context: dict[str, Any] | None = None) -> str:
        return self.generate_response(text, context=context)

    def explain(self, subject: str, *, context: dict[str, Any] | None = None) -> str:
        return self.generate_response(subject, context=context)


# ----------------------------------------------------------------------
# Gateway exceptions
# ----------------------------------------------------------------------

class GatewayError(Exception):
    """A classified provider failure."""

    def __init__(self, category: str, detail: str = "") -> None:
        super().__init__(detail or category)
        self.category = category


# ----------------------------------------------------------------------
# Circuit breaker (section 11): CLOSED -> OPEN -> HALF_OPEN -> CLOSED
# ----------------------------------------------------------------------

class CircuitBreaker:
    """Thread-safe breaker around the primary provider."""

    def __init__(self, failure_threshold: int, reset_seconds: int) -> None:
        self.failure_threshold = max(1, failure_threshold)
        # 0 is legitimate for tests (immediate half-open probes)
        self.reset_seconds = max(0, reset_seconds)
        self._lock = threading.Lock()
        self.state = "CLOSED"
        self.failures = 0
        self.opened_at: float | None = None
        self.last_error_category: str | None = None

    def allows_request(self) -> bool:
        with self._lock:
            if self.state == "CLOSED":
                return True
            if self.state == "OPEN":
                if self.opened_at is not None and (time.monotonic() - self.opened_at) >= self.reset_seconds:
                    self.state = "HALF_OPEN"
                    return True
                return False
            return True  # HALF_OPEN: one probe allowed

    def record_success(self) -> None:
        with self._lock:
            self.state = "CLOSED"
            self.failures = 0
            self.opened_at = None

    def record_failure(self, category: str | None) -> None:
        with self._lock:
            self.failures += 1
            self.last_error_category = category
            if self.state == "HALF_OPEN" or self.failures >= self.failure_threshold:
                self.state = "OPEN"
                self.opened_at = time.monotonic()

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "state": self.state,
                "failures": self.failures,
                "failure_threshold": self.failure_threshold,
                "reset_seconds": self.reset_seconds,
                "last_error_category": self.last_error_category,
            }


# ----------------------------------------------------------------------
# The gateway
# ----------------------------------------------------------------------

class AIGateway:
    """Single entry point for assistant capabilities.

    Flow per call: simulate(dev-only)? -> breaker open? -> primary attempt
    (bounded retries, backoff) -> fallback engines -> safe op-log.
    """

    def __init__(self) -> None:
        self.primary = PrimaryAIProvider()
        self.fallback = LocalFallbackProvider()
        self.breaker = CircuitBreaker(
            settings.AI_BREAKER_FAILURE_THRESHOLD, settings.AI_BREAKER_RESET_SECONDS
        )
        self.stats_lock = threading.Lock()
        self.stats = {
            "total_requests": 0,
            "successful": 0,
            "failed": 0,
            "fallback_used": 0,
            "timeouts": 0,
            "last_success": None,   # iso or None
            "last_failure": None,
            "avg_response_ms": None,
            "_latency_sum": 0,
        }
        # Result of the most recent half-open probe
        self.last_probe: dict | None = None

    # -- health (section 4) ------------------------------------------------

    def health(self) -> dict:
        """Availability snapshot. NEVER exposes keys or configuration secrets."""
        with self.stats_lock:
            stats = {k: v for k, v in self.stats.items() if not k.startswith("_")}
        breaker = self.breaker.snapshot()
        primary_up = self.primary.is_available()

        if not primary_up:
            status = "AVAILABLE"  # deterministic local engines serve everything
            provider = "local"
        elif breaker["state"] == "OPEN":
            status = "FALLBACK"
            provider = "local (primary cooling down)"
        elif breaker["state"] == "HALF_OPEN":
            status = "DEGRADED"
            provider = "primary (probing)"
        elif stats["last_failure"] and stats["last_success"] and stats["last_failure"] > stats["last_success"]:
            status = "DEGRADED"
            provider = "primary"
        else:
            status = "AVAILABLE"
            provider = "primary" if primary_up else "local"

        return {
            "status": status,
            "provider": provider,
            "primary_configured": primary_up,
            "breaker_state": breaker["state"],
            "fallback_available": True,
            "response_time_ms": stats["avg_response_ms"],
            "last_success": stats["last_success"],
            "last_failure": stats["last_failure"],
            "stats": stats,
        }

    # -- request execution ---------------------------------------------------

    def _classify(self, exc: Exception) -> str:
        if isinstance(exc, GatewayError):
            return exc.category
        name = type(exc).__name__.lower()
        message = str(exc).lower()
        if "timeout" in name or "timed out" in message or "timeout" in message:
            return TIMEOUT
        if "connect" in name or "connection" in message or "unreachable" in message:
            return NETWORK_ERROR
        return UNKNOWN_ERROR

    def _is_transient(self, category: str) -> bool:
        return category in _TRANSIENT

    def _maybe_simulate(self, kind: str) -> None:
        """Dev/test-only failure injection. Double env-gated; inert in prod."""
        if not settings.AI_ALLOW_FAILURE_SIMULATION:
            return
        mode = settings.AI_FAILURE_SIMULATION
        if not mode or mode not in SIMULATION_MODES:
            return
        if kind == "health_check":
            return  # health stays truthful even under simulation
        if mode == "down":
            raise GatewayError(SERVICE_UNAVAILABLE, "simulated provider outage (dev mode)")
        if mode == "timeout":
            raise GatewayError(TIMEOUT, "simulated provider timeout (dev mode)")
        if mode == "rate_limit":
            raise GatewayError(RATE_LIMIT, "simulated provider rate limit (dev mode)")
        if mode == "network_error":
            raise GatewayError(NETWORK_ERROR, "simulated network failure (dev mode)")
        if mode == "invalid_response":
            raise GatewayError(INVALID_RESPONSE, "simulated invalid provider response (dev mode)")

    def _attempt_primary(self, fn, *, timeout: float) -> Any:
        """Run a primary call with bounded retries + exponential backoff."""
        last_error: GatewayError | None = None
        for attempt in range(settings.AI_MAX_RETRIES + 1):
            try:
                self._maybe_simulate("request")
                started = time.perf_counter()
                result = fn()
                elapsed_ms = int((time.perf_counter() - started) * 1000)
                self.primary.note_success()
                return result, elapsed_ms
            except Exception as exc:  # noqa: BLE001 - classified below
                category = self._classify(exc)
                self.primary.note_failure()
                if category == TIMEOUT:
                    with self.stats_lock:
                        self.stats["timeouts"] += 1
                last_error = GatewayError(category, str(exc) or type(exc).__name__)
                if attempt < settings.AI_MAX_RETRIES and self._is_transient(category):
                    time.sleep((settings.AI_RETRY_BASE_DELAY_MS / 1000.0) * (2 ** attempt))
                    continue
                break
        raise last_error or GatewayError(UNKNOWN_ERROR, "primary provider failed")

    def _record(self, *, kind: str, provider: str, status: str, latency_ms: int,
                error_category: str | None, fallback_used: bool, user=None) -> None:
        """Update in-memory stats + safe operational log (no content)."""
        with self.stats_lock:
            self.stats["total_requests"] += 1
            if status == "SUCCESS":
                self.stats["successful"] += 1
                self.stats["last_success"] = _utcnow_iso()
            elif status == "FALLBACK":
                self.stats["fallback_used"] += 1
                self.stats["successful"] += 1
                self.stats["last_success"] = _utcnow_iso()
            else:
                self.stats["failed"] += 1
                self.stats["last_failure"] = _utcnow_iso()
            self.stats["_latency_sum"] += latency_ms
            total_ok = self.stats["successful"]
            self.stats["avg_response_ms"] = (
                round(self.stats["_latency_sum"] / max(1, self.stats["successful"])) if total_ok else None
            )
        try:
            from backend.database.connection import SessionLocal
            from backend.database.tables import AiOperationLog

            with SessionLocal() as db:
                db.add(AiOperationLog(
                    user_id=getattr(user, "id", None),
                    request_kind=str(kind)[:30],
                    provider=str(provider)[:40],
                    status=str(status)[:20],
                    error_category=str(error_category)[:40] if error_category else None,
                    latency_ms=int(latency_ms),
                    fallback_used=bool(fallback_used),
                    primary_configured=bool(self.primary.is_available()),
                ))
                db.commit()
        except Exception:  # noqa: BLE001 - logging must never break requests
            pass

    # -- public capabilities -------------------------------------------------

    def generate_response(self, prompt: str, *, kind: str = "chat", user=None,
                          context: dict[str, Any] | None = None,
                          local_result: dict | None = None) -> dict:
        """Conversational turn with full gateway treatment.

        ``local_result`` lets a caller that already computed the
        deterministic turn (e.g. /ai/chat for symptom bookkeeping) pass it
        in so the local pipeline is not executed twice.
        """
        started = time.perf_counter()
        if not self.primary.is_available():
            reply = local_result["reply"] if local_result else self.fallback.generate_response(prompt, context=context)
            latency = int((time.perf_counter() - started) * 1000)
            self._record(kind=kind, provider="fallback", status="FALLBACK",
                         latency_ms=latency, error_category=None, fallback_used=True, user=user)
            return {"reply": reply, "source": "structured_assistant",
                    "provider": "fallback", "error_category": None, "user_message": None}

        if not self.breaker.allows_request():
            reply = local_result["reply"] if local_result else self.fallback.generate_response(prompt, context=context)
            latency = int((time.perf_counter() - started) * 1000)
            self._record(kind=kind, provider="fallback", status="FALLBACK",
                         latency_ms=latency, error_category=self.breaker.last_error_category,
                         fallback_used=True, user=user)
            return {"reply": reply, "source": "structured_assistant",
                    "provider": "fallback", "error_category": self.breaker.last_error_category,
                    "user_message": USER_MESSAGES.get(self.breaker.last_error_category or "")}

        try:
            result, elapsed = self._attempt_primary(
                lambda: self.primary.generate_response(prompt, context=context),
                timeout=settings.AI_TIMEOUT_SECONDS,
            )
            self.breaker.record_success()
            self.last_probe = {"outcome": "success", "at": _utcnow_iso()}
            latency = elapsed
            self._record(kind=kind, provider="primary", status="SUCCESS",
                         latency_ms=latency, error_category=None, fallback_used=False, user=user)
            return {"reply": result, "source": "ai_assistant",
                    "provider": "primary", "error_category": None, "user_message": None}
        except GatewayError as exc:
            self.breaker.record_failure(exc.category)
            reply = local_result["reply"] if local_result else self.fallback.generate_response(prompt, context=context)
            latency = int((time.perf_counter() - started) * 1000)
            self._record(kind=kind, provider="fallback", status="FALLBACK",
                         latency_ms=latency, error_category=exc.category, fallback_used=True, user=user)
            return {"reply": reply, "source": "structured_assistant",
                    "provider": "fallback", "error_category": exc.category,
                    "user_message": USER_MESSAGES.get(exc.category, USER_MESSAGES[UNKNOWN_ERROR])}

    def answer_question(self, question: str, *, kind: str = "report_qa", user=None,
                        context: dict[str, Any] | None = None) -> dict:
        """Report Q&A / controlled question path.

        NOTE: report-QA correctness and authorization live in
        ``report_qa.answer_report_question``; when no external provider is
        configured (the default) the question is answered DIRECTLY by the
        controlled service - the primary provider is never consulted for
        patient-specific questions (data-leave-prevention).
        """
        started = time.perf_counter()
        ctx = dict(context or {})
        ctx["kind"] = kind

        if not self.primary.is_available():
            answer = self.fallback.answer_question(question, context=ctx)
            latency = int((time.perf_counter() - started) * 1000)
            self._record(kind=kind, provider="fallback", status="FALLBACK",
                         latency_ms=latency, error_category=None, fallback_used=True, user=user)
            answer.setdefault("source", "evidence_based_explanation")
            answer["provider"] = "fallback"
            return answer

        # Primary configured: use it for GENERAL questions, but keep
        # patient-specific report questions on the controlled path.
        if ctx.get("patient_specific"):
            answer = self.fallback.answer_question(question, context=ctx)
            latency = int((time.perf_counter() - started) * 1000)
            self._record(kind=kind, provider="fallback", status="FALLBACK",
                         latency_ms=latency, error_category=None, fallback_used=True, user=user)
            answer.setdefault("source", "evidence_based_explanation")
            answer["provider"] = "fallback"
            return answer

        if not self.breaker.allows_request():
            answer = self.fallback.answer_question(question, context=ctx)
            latency = int((time.perf_counter() - started) * 1000)
            self._record(kind=kind, provider="fallback", status="FALLBACK",
                         latency_ms=latency, error_category=self.breaker.last_error_category,
                         fallback_used=True, user=user)
            answer.setdefault("source", "evidence_based_explanation")
            answer["provider"] = "fallback"
            return answer

        try:
            result, elapsed = self._attempt_primary(
                lambda: self.primary.answer_question(question, context=ctx),
                timeout=settings.AI_TIMEOUT_SECONDS,
            )
            self.breaker.record_success()
            self._record(kind=kind, provider="primary", status="SUCCESS",
                         latency_ms=elapsed, error_category=None, fallback_used=False, user=user)
            result.setdefault("source", "ai_assistant")
            result["provider"] = "primary"
            return result
        except GatewayError as exc:
            self.breaker.record_failure(exc.category)
            answer = self.fallback.answer_question(question, context=ctx)
            latency = int((time.perf_counter() - started) * 1000)
            self._record(kind=kind, provider="fallback", status="FALLBACK",
                         latency_ms=latency, error_category=exc.category, fallback_used=True, user=user)
            answer.setdefault("source", "evidence_based_explanation")
            answer["provider"] = "fallback"
            return answer

    def summarize(self, text: str, *, kind: str = "summarize", user=None,
                  context: dict[str, Any] | None = None) -> dict:
        return self.generate_response(text, kind=kind, user=user, context=context)

    def explain(self, subject: str, *, kind: str = "explain", user=None,
                context: dict[str, Any] | None = None) -> dict:
        return self.generate_response(subject, kind=kind, user=user, context=context)

    def is_available(self) -> bool:
        """True when SOME layer can answer (primary OR deterministic fallback)."""
        return True  # fallback engines are always present

    def admin_metrics(self) -> dict:
        """Aggregate operational metrics for /admin/ai-health (no content)."""
        summary = {
            "availability": self.health(),
            "by_kind": {},
            "recent_errors": [],
        }
        try:
            from backend.database.connection import SessionLocal
            from sqlalchemy import func, case
            from backend.database.tables import AiOperationLog

            with SessionLocal() as db:
                rows = (
                    db.query(
                        AiOperationLog.request_kind,
                        func.count(AiOperationLog.id).label("total"),
                        func.sum(case((AiOperationLog.status == "SUCCESS", 1), else_=0)).label("success"),
                        func.sum(case((AiOperationLog.status == "FALLBACK", 1), else_=0)).label("fallback"),
                        func.sum(case((AiOperationLog.status == "FAILED", 1), else_=0)).label("failed"),
                        func.avg(AiOperationLog.latency_ms).label("avg_ms"),
                    )
                    .group_by(AiOperationLog.request_kind)
                    .all()
                )
                for row in rows:
                    summary["by_kind"][row.request_kind] = {
                        "total": int(row.total or 0),
                        "success": int(row.success or 0),
                        "fallback": int(row.fallback or 0),
                        "failed": int(row.failed or 0),
                        "avg_latency_ms": round(float(row.avg_ms)) if row.avg_ms is not None else None,
                    }
                recent = (
                    db.query(AiOperationLog)
                    .filter(AiOperationLog.error_category.isnot(None))
                    .order_by(AiOperationLog.created_at.desc())
                    .limit(10)
                    .all()
                )
                for entry in recent:
                    summary["recent_errors"].append({
                        "at": entry.created_at.isoformat() if entry.created_at else None,
                        "kind": entry.request_kind,
                        "provider": entry.provider,
                        "error_category": entry.error_category,
                        "latency_ms": entry.latency_ms,
                    })
        except Exception:  # noqa: BLE001 - dashboard must not crash requests
            pass
        return summary


# ----------------------------------------------------------------------
# Module-level singleton + local chat passthrough
# ----------------------------------------------------------------------

gateway = AIGateway()


def local_chat(message: str, collected_symptoms: list[str] | None = None,
               start_assessment: bool = False, language: str = "en") -> dict:
    """Deterministic local assistant turn (shared with /chat/message)."""
    from backend.services.local_assistant import local_chat_reply

    return local_chat_reply(message, collected_symptoms, start_assessment, language)
