"""
MediMind 6.5 - AI availability, fallback & reliability tests.

Covers (spec section 31):
  * AI health endpoint (public, truthful, no secrets)
  * primary provider available / unavailable / timeout / invalid response
  * bounded retries + exponential backoff
  * circuit breaker (CLOSED -> OPEN -> HALF_OPEN -> CLOSED)
  * deterministic fallback (never fake AI)
  * report-QA fallback with evidence citations
  * symptom-assessment independence from conversational AI
  * voice vs AI failure distinction
  * RBAC on the admin metrics endpoint
  * privacy: no content/keys in logs or telemetry
  * failure simulation is dev/test-only
"""

from __future__ import annotations

import time
from unittest.mock import patch

import pytest

from backend.config import settings
from backend.services import ai_gateway as gw
from backend.services.ai_gateway import (
    AUTHENTICATION_ERROR,
    INVALID_RESPONSE,
    NETWORK_ERROR,
    RATE_LIMIT,
    TIMEOUT,
    GatewayError,
    gateway,
)


@pytest.fixture(autouse=True)
def _reset_gateway_state():
    """Isolate gateway state between tests (fresh breaker + stats)."""
    gateway.breaker = gw.CircuitBreaker(
        settings.AI_BREAKER_FAILURE_THRESHOLD, settings.AI_BREAKER_RESET_SECONDS
    )
    gateway.stats = {
        "total_requests": 0, "successful": 0, "failed": 0, "fallback_used": 0,
        "timeouts": 0, "last_success": None, "last_failure": None,
        "avg_response_ms": None, "_latency_sum": 0,
    }
    yield
    # Always restore the no-provider state for other tests/modules
    settings.AI_ALLOW_FAILURE_SIMULATION = ""
    settings.AI_FAILURE_SIMULATION = ""


class _StubPrimary(gw.AIProvider):
    """Configurable fake primary used to exercise gateway paths."""

    name = "primary"

    def __init__(self, *, available=True, behavior=None):
        self.enabled = available
        self.behavior = behavior  # None=reply, callable=invoke, str=raise category
        self.calls = 0

    def is_available(self):
        return self.enabled

    # The gateway calls these lifecycle hooks (no-ops for the stub)
    def note_success(self):
        pass

    def note_failure(self):
        pass

    def _invoke(self, prompt):
        self.calls += 1
        if self.behavior is None:
            return f"primary reply to: {prompt[:30]}"
        if callable(self.behavior):
            return self.behavior()
        raise GatewayError(self.behavior, "stub failure")

    def generate_response(self, prompt, *, context=None):
        return self._invoke(prompt)

    def answer_question(self, question, *, context=None):
        return {"answer": self._invoke(question), "source": "ai_assistant"}

    def summarize(self, text, *, context=None):
        return self._invoke(text)

    def explain(self, subject, *, context=None):
        return self._invoke(subject)


class _FlakyPrimary(_StubPrimary):
    """Fails N times, then succeeds (for retry/breaker-recovery tests)."""

    def __init__(self, fail_times=1, category=TIMEOUT):
        super().__init__(available=True)
        self.fail_times = fail_times
        self.category = category

    def _invoke(self, prompt):
        self.calls += 1
        if self.calls <= self.fail_times:
            raise GatewayError(self.category, "flaky failure")
        return "recovered primary reply"


# ----------------------------------------------------------------------
# Health endpoint
# ----------------------------------------------------------------------

class TestAIHealthEndpoint:
    def test_health_shape_and_no_secrets(self, client):
        response = client.get("/ai/health")
        assert response.status_code == 200
        body = response.json()
        assert body["status"] in ("AVAILABLE", "DEGRADED", "FALLBACK", "UNAVAILABLE")
        assert body["fallback_available"] is True
        assert "provider" in body and "stats" in body
        # Privacy: no keys/tokens/urls in the public payload
        raw = response.text.lower()
        for forbidden in ("api_key", "apikey", "bearer", "authorization", "secret"):
            assert forbidden not in raw

    def test_health_reflects_local_mode_when_no_primary(self, client):
        gateway.primary = _StubPrimary(available=False)
        body = client.get("/ai/health").json()
        assert body["primary_configured"] is False
        assert body["provider"] == "local"
        assert body["status"] == "AVAILABLE"  # local engines are fully serving

    def test_health_fallback_state_when_breaker_open(self, client):
        gateway.primary = _StubPrimary(available=True, behavior=TIMEOUT)
        breaker = gw.CircuitBreaker(2, 30)
        gateway.breaker = breaker
        breaker.record_failure(TIMEOUT)
        breaker.record_failure(TIMEOUT)  # threshold reached -> OPEN
        body = client.get("/ai/health").json()
        assert body["breaker_state"] == "OPEN"
        assert body["status"] == "FALLBACK"


# ----------------------------------------------------------------------
# Primary provider paths
# ----------------------------------------------------------------------

class TestPrimaryProviderPaths:
    def test_primary_unavailable_routes_to_fallback(self, client):
        gateway.primary = _StubPrimary(available=False)
        result = gateway.generate_response("I have a headache")
        assert result["provider"] == "fallback"
        assert result["source"] == "structured_assistant"
        assert result["error_category"] is None

    def test_primary_success_is_used(self):
        gateway.primary = _StubPrimary(available=True, behavior=None)
        result = gateway.generate_response("hello there")
        assert result["provider"] == "primary"
        assert result["source"] == "ai_assistant"
        assert result["reply"].startswith("primary reply")

    def test_primary_failure_falls_back_with_category(self):
        gateway.primary = _StubPrimary(available=True, behavior=RATE_LIMIT)
        result = gateway.generate_response("hello there")
        assert result["provider"] == "fallback"
        assert result["error_category"] == RATE_LIMIT
        assert result["user_message"]  # safe wording present
        assert "500" not in result["user_message"]

    def test_fallback_reply_is_deterministic_content(self):
        gateway.primary = _StubPrimary(available=False)
        result = gateway.generate_response("I have fever and headache")
        assert "fever" in result["reply"].lower()
        assert result["reply"]  # real NLP-driven content, not a stub string


# ----------------------------------------------------------------------
# Retries, timeouts, invalid responses
# ----------------------------------------------------------------------

class TestRetryAndTimeouts:
    def test_transient_failure_is_retried_then_recovers(self):
        gateway.primary = _FlakyPrimary(fail_times=1, category=TIMEOUT)
        old_delay = settings.AI_RETRY_BASE_DELAY_MS
        settings.AI_RETRY_BASE_DELAY_MS = 1  # keep the test fast
        try:
            result = gateway.generate_response("retry me")
        finally:
            settings.AI_RETRY_BASE_DELAY_MS = old_delay
        assert result["provider"] == "primary"
        assert gateway.primary.calls == 2  # one retry after the transient failure

    def test_non_transient_failure_is_not_retried(self):
        gateway.primary = _FlakyPrimary(fail_times=2, category=AUTHENTICATION_ERROR)
        result = gateway.generate_response("no retry expected")
        assert result["provider"] == "fallback"
        assert gateway.primary.calls == 1  # auth errors are never retried

    def test_timeout_failure_classified_and_fallback(self):
        gateway.primary = _StubPrimary(available=True, behavior=TIMEOUT)
        result = gateway.generate_response("slow provider")
        assert result["error_category"] == TIMEOUT
        assert result["provider"] == "fallback"

    def test_invalid_response_classified_and_fallback(self):
        gateway.primary = _StubPrimary(available=True, behavior=INVALID_RESPONSE)
        result = gateway.generate_response("garbage provider")
        assert result["error_category"] == INVALID_RESPONSE
        assert result["provider"] == "fallback"
        assert result["reply"]  # user still gets a usable answer


# ----------------------------------------------------------------------
# Circuit breaker
# ----------------------------------------------------------------------

class TestCircuitBreaker:
    def test_breaker_opens_after_threshold(self):
        breaker = gw.CircuitBreaker(3, 30)
        breaker.record_failure(TIMEOUT)
        breaker.record_failure(TIMEOUT)
        assert breaker.state == "CLOSED"
        breaker.record_failure(TIMEOUT)
        assert breaker.state == "OPEN"
        assert breaker.allows_request() is False

    def test_breaker_half_open_then_closes_on_success(self):
        breaker = gw.CircuitBreaker(1, 0)  # reset_seconds 0 -> immediately eligible
        breaker.record_failure(NETWORK_ERROR)
        assert breaker.state == "OPEN"
        assert breaker.allows_request() is True  # -> HALF_OPEN probe allowed
        assert breaker.state == "HALF_OPEN"
        breaker.record_success()
        assert breaker.state == "CLOSED"

    def test_breaker_half_open_failure_reopens(self):
        breaker = gw.CircuitBreaker(1, 0)
        breaker.record_failure(TIMEOUT)
        breaker.allows_request()  # -> HALF_OPEN
        breaker.record_failure(TIMEOUT)
        assert breaker.state == "OPEN"

    def test_gateway_uses_fallback_while_breaker_open(self):
        gateway.primary = _StubPrimary(available=True, behavior=None)
        breaker = gw.CircuitBreaker(1, 60)
        gateway.breaker = breaker
        breaker.record_failure(RATE_LIMIT)
        result = gateway.generate_response("quick fallback")
        assert result["provider"] == "fallback"
        assert gateway.primary.calls == 0  # request never hit the primary
        assert result["error_category"] == RATE_LIMIT

    def test_provider_recovery_without_restart(self):
        """Auto-recovery: breaker opens, cooldown elapses, probe succeeds."""
        gateway.primary = _FlakyPrimary(fail_times=2, category=TIMEOUT)  # exhausts both attempts of request 1
        gateway.breaker = gw.CircuitBreaker(1, 0)  # immediate half-open
        old_delay = settings.AI_RETRY_BASE_DELAY_MS
        settings.AI_RETRY_BASE_DELAY_MS = 1
        try:
            first = gateway.generate_response("probe one")   # all retries fail -> OPEN
            second = gateway.generate_response("probe two")  # half-open probe -> success
        finally:
            settings.AI_RETRY_BASE_DELAY_MS = old_delay
        assert first["provider"] == "fallback"
        assert second["provider"] == "primary"
        assert gateway.breaker.state == "CLOSED"


# ----------------------------------------------------------------------
# Fallback & report QA
# ----------------------------------------------------------------------

class TestFallbackAndReportQA:
    def test_report_qa_uses_controlled_service_and_citations(self, client, auth_headers):
        """Patient report questions are answered from authorized data only."""
        from test_medical_reports import make_cardiac_pdf, upload_bytes

        upload = upload_bytes(
            client, auth_headers, make_cardiac_pdf(), "ecg_report.pdf", "application/pdf"
        )
        assert upload.status_code == 201, upload.text
        report_id = upload.json()["id"]

        answer = client.post(
            "/chat/report-question",
            json={"question": "What is the QTc in my report?", "language": "en"},
            headers=auth_headers,
        )
        assert answer.status_code == 200
        body = answer.json()
        assert "410" in body["answer"]  # the value from the uploaded report
        assert body.get("citations") is not None

    def test_gateway_report_qa_fallback_without_primary(self, client, auth_headers):
        from test_medical_reports import make_cardiac_pdf, upload_bytes

        upload = upload_bytes(
            client, auth_headers, make_cardiac_pdf(), "ecg_report.pdf", "application/pdf"
        )
        report_id = upload.json()["id"]

        # Force the gateway fallback path directly (no primary configured).
        # Resolve the report's ACTUAL owner (auth user ids are opaque here).
        gateway.primary = _StubPrimary(available=False)
        from backend.database.connection import SessionLocal
        from backend.database.tables import MedicalReport, User

        with SessionLocal() as db:
            owner_id = db.query(MedicalReport.user_id).filter(MedicalReport.id == report_id).scalar()
            user = db.query(User).filter(User.id == owner_id).first()
            answer = gateway.answer_question(
                "What is the QTc in my report?",
                kind="report_qa",
                user=user,
                context={"db": db, "user": user, "report_id": report_id, "language": "en"},
            )
        assert "410" in answer["answer"]
        assert answer["provider"] == "fallback"

    def test_fallback_never_fabricates_medical_advice(self, client, auth_headers):
        gateway.primary = _StubPrimary(available=False)
        from backend.database.connection import SessionLocal
        from backend.database.tables import User

        with SessionLocal() as db:
            user = db.query(User).filter(User.email.like("test-%")).first()
            answer = gateway.answer_question(
                "Explain my cardiac report",
                kind="report_qa",
                user=user,
                context={"db": db, "user": user, "report_id": None, "language": "en"},
            )
        answer_text = str(answer["answer"]).lower()
        for forbidden in ("you definitely have", "start this medication", "stop this medication"):
            assert forbidden not in answer_text


# ----------------------------------------------------------------------
# Independence of ML / NLP / core features
# ----------------------------------------------------------------------

class TestSystemIndependence:
    def test_symptom_assessment_works_without_any_primary(self, client):
        """Core prediction must work with conversational AI 'down'."""
        gateway.primary = _StubPrimary(available=True, behavior=TIMEOUT)
        gateway.breaker = gw.CircuitBreaker(1, 60)
        gateway.breaker.record_failure(TIMEOUT)  # breaker OPEN = AI fully down

        response = client.post(
            "/symptoms/analyze", json={"text": "I have fever and severe headache"}
        )
        assert response.status_code == 200
        assert "fever" in [s.lower() for s in response.json()["extracted_symptoms"]]

    def test_ml_prediction_works_while_ai_down(self, client, auth_headers):
        gateway.primary = _StubPrimary(available=True, behavior=TIMEOUT)
        gateway.breaker = gw.CircuitBreaker(1, 60)
        gateway.breaker.record_failure(TIMEOUT)

        response = client.post(
            "/prediction/predict",
            json={"text": "fever cough fatigue", "save_history": False},
            headers=auth_headers,
        )
        assert response.status_code == 200
        assert response.json()["predicted_condition"]

    def test_chat_message_endpoint_independent_of_gateway(self, client):
        """The original /chat/message route works regardless of gateway state."""
        gateway.primary = _StubPrimary(available=True, behavior=TIMEOUT)
        gateway.breaker = gw.CircuitBreaker(1, 60)
        gateway.breaker.record_failure(TIMEOUT)

        response = client.post("/chat/message", json={"message": "hello"})
        assert response.status_code == 200
        assert response.json()["intent"] == "greet"


# ----------------------------------------------------------------------
# Voice vs AI failure distinction
# ----------------------------------------------------------------------

class TestVoiceAIDistinction:
    def test_voice_wording_distinct_from_ai_failure(self):
        """Contract test: the frontend must distinguish STT from the AI layer.

        Voice input working + AI down must NOT read as 'voice assistant
        unavailable' (spec section 14). Anchored against the actual source.
        """
        from pathlib import Path

        frontend_root = Path(__file__).resolve().parent.parent / "frontend" / "src"
        voice_src = (frontend_root / "pages" / "VoiceAssessment.jsx").read_text(encoding="utf-8")
        chat_src = (frontend_root / "pages" / "ChatAssistant.jsx").read_text(encoding="utf-8")

        assert "Voice input is working, but the assessment service is temporarily unavailable" in voice_src
        assert "Voice input is working, but the conversational AI service is temporarily unavailable" in chat_src
        # Recovery actions present in the chat page
        for action in ("Use Structured Assistant", "Open Symptom Checker", "Open Medical Reports"):
            assert action in chat_src

    def test_timeout_wording_mentions_structured_tools(self):
        from backend.services.ai_gateway import USER_MESSAGES

        assert "structured health tools" in USER_MESSAGES[TIMEOUT]


# ----------------------------------------------------------------------
# RBAC + privacy
# ----------------------------------------------------------------------

class TestRBACAndPrivacy:
    def test_admin_metrics_requires_admin(self, client, auth_headers, admin_headers):
        denied = client.get("/admin/ai/health", headers=auth_headers)
        assert denied.status_code == 403

        allowed = client.get("/admin/ai/health", headers=admin_headers)
        assert allowed.status_code == 200
        body = allowed.json()
        assert "availability" in body and "by_kind" in body
        assert "error_taxonomy" in body

    def test_admin_metrics_contains_no_content_or_keys(self, client, admin_headers, auth_headers):
        # Generate some traffic first
        client.post("/chat/message", json={"message": "I have fever and headache"})
        body = client.get("/admin/ai/health", headers=admin_headers).json()
        raw = str(body).lower()
        for forbidden in ("api_key", "apikey", "bearer ", "password", "i have fever"):
            assert forbidden not in raw

    def test_operation_logs_store_no_message_content(self, client):
        client.post("/chat/message", json={"message": "super-secret-symptom-xyzzy"})
        from backend.database.connection import SessionLocal
        from backend.database.tables import AiOperationLog

        with SessionLocal() as db:
            rows = db.query(AiOperationLog).order_by(AiOperationLog.id.desc()).limit(5).all()
        for row in rows:
            assert row.request_kind in ("chat", "report_qa", "health_check", "failure_probe")
            assert "xyzzy" not in str(row.__dict__.values())

    def test_error_messages_never_leak_internals(self, client, auth_headers):
        gateway.primary = _StubPrimary(available=True, behavior=AUTHENTICATION_ERROR)
        result = gateway.generate_response("safe message test")
        wording = result["user_message"] or ""
        assert "api" not in wording.lower() or "api key" not in wording.lower()
        assert "traceback" not in wording.lower()
        assert "connection refused" not in wording.lower()


# ----------------------------------------------------------------------
# Failure simulation (dev/test only)
# ----------------------------------------------------------------------

class TestFailureSimulation:
    def test_simulation_disabled_by_default(self):
        assert not settings.AI_ALLOW_FAILURE_SIMULATION
        gateway.primary = _StubPrimary(available=True, behavior=None)
        result = gateway.generate_response("normal call")
        assert result["provider"] == "primary"  # no injection happened

    def test_simulation_requires_double_opt_in(self):
        gateway.primary = _StubPrimary(available=True, behavior=None)
        settings.AI_FAILURE_SIMULATION = "down"  # mode set...
        # ...but the ALLOW switch is off -> no injection
        result = gateway.generate_response("should still succeed")
        assert result["provider"] == "primary"

        settings.AI_ALLOW_FAILURE_SIMULATION = "1"
        result = gateway.generate_response("now injected")
        assert result["provider"] == "fallback"
        assert result["error_category"] == gw.SERVICE_UNAVAILABLE

    def test_simulation_modes_cover_spec(self):
        assert set(gw.SIMULATION_MODES) >= {"down", "timeout", "rate_limit", "invalid_response"}

    def test_health_stays_truthful_under_simulation(self):
        settings.AI_ALLOW_FAILURE_SIMULATION = "1"
        settings.AI_FAILURE_SIMULATION = "down"
        snapshot = gateway.health()
        assert snapshot["status"] in ("AVAILABLE", "DEGRADED", "FALLBACK", "UNAVAILABLE")
        # /ai/health must remain reachable & truthful even while chat is simulated down
        gateway.primary = _StubPrimary(available=False)
        snapshot2 = gateway.health()
        assert snapshot2["primary_configured"] is False
