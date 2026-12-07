# MediMind 6.5 — AI Availability, Fallback & Reliability

> Status: **root cause fixed + full gateway architecture implemented and tested**
> (229/229 tests pass, including 32 new reliability tests).

## 1. The reported problem and its root cause

Users saw **"MediMind AI is temporarily unavailable"**. Diagnosis (verified live,
not guessed):

| # | Finding | Detail |
|---|---------|--------|
| 1 | MediMind has **no external AI provider** | chat is rule-based (`classify_intent` → NLP → local ML); report Q&A is deterministic; zero AI SDKs installed |
| 2 | The string was a **generic error label** | `ErrorState`'s default title in `frontend/src/components/States.jsx`; ~7 pages rendered `<ErrorState text={...} />` without a title, so *any* failed API call (backend down, timeout, 500) displayed "AI unavailable" |
| 3 | Chat had a **generic catch-all** | `ChatAssistant` appended "could not reach the assessment service" with no recovery actions |
| 4 | The sidebar **conflated app health with AI health** | `/health` (model+DB) mapped to a binary "Operational/Degraded" label |

**Fix:** the misleading default was removed (per-page accurate titles), and a
real availability + fallback architecture was built so a genuine AI failure —
now or after a future provider is configured — degrades gracefully instead of
breaking the experience.

## 2. Architecture

```
Chat · Report Q&A · Voice Q&A · Summary · Explanation
                    ↓
              AI GATEWAY  (backend/services/ai_gateway.py)
                    ↓
   ┌────────────────┼──────────────────┐
   ↓                ↓                  ↓
Primary AI     Local AI (optional)  Structured Fallback
(optional,      Ollama/OpenAI-compat  (deterministic: NLP + ML +
env-gated)      future slot           report Q&A + evidence)
   └────────────────┼──────────────────┘
                    ↓
          Existing MediMind engines (NLP · ML · agents · reports)
```

* **`backend/services/ai_gateway.py`** — the single entry point.
* **`AIProvider` ABC** — `generate_response`, `answer_question`, `summarize`,
  `explain`, `is_available`.
* **`PrimaryAIProvider`** — *optional* OpenAI-compatible endpoint, configured
  only via env vars. Unconfigured ⇒ `is_available() == False` and everything
  runs locally. Never mandatory, never required for medical correctness.
* **`LocalFallbackProvider`** — deterministic engines (the *same* code path as
  `/chat/message`, via `backend/services/local_assistant.py` + controlled
  `report_qa.answer_report_question`). Always available. Never fakes an LLM.

## 3. Health check

`GET /api/ai/health` (public, **no keys or secrets**):

```json
{
  "status": "AVAILABLE",            // AVAILABLE | DEGRADED | FALLBACK | UNAVAILABLE
  "provider": "local",              // or "primary"
  "primary_configured": false,
  "breaker_state": "CLOSED",
  "fallback_available": true,
  "response_time_ms": null,
  "last_success": null,
  "last_failure": null,
  "stats": { "total_requests": 0, "successful": 0, "failed": 0,
             "fallback_used": 0, "timeouts": 0, "avg_response_ms": null }
}
```

`GET /api/admin/ai/health` (admin-only) adds per-kind aggregates, recent error
categories, the error→wording taxonomy and a boolean for the dev failure
simulation (value never exposed).

## 4. Reliability mechanics

| Mechanism | Behavior | Config (`backend/.env`) |
|---|---|---|
| Timeout | every primary call is hard-bounded | `AI_TIMEOUT_SECONDS=12` |
| Retry | transient failures (timeout/network/rate-limit/5xx) retried **once**, exponential backoff | `AI_MAX_RETRIES=1`, `AI_RETRY_BASE_DELAY_MS=400` |
| Circuit breaker | CLOSED → (N failures) → OPEN → (cooldown) → HALF_OPEN probe → CLOSED; failures are *per-request* (retries included) | `AI_BREAKER_FAILURE_THRESHOLD=3`, `AI_BREAKER_RESET_SECONDS=30` |
| Auto-recovery | half-open probe succeeds ⇒ breaker closes; **no restart needed** | — |
| Error classification | AUTHENTICATION_ERROR, RATE_LIMIT, TIMEOUT, NETWORK_ERROR, PROVIDER_ERROR, INVALID_RESPONSE, SERVICE_UNAVAILABLE, UNKNOWN_ERROR → safe user wording; auth errors are **never** retried | `USER_MESSAGES` in the gateway |
| Failure simulation | dev/test only, **double env-gated** | `AI_ALLOW_FAILURE_SIMULATION=1` + `AI_FAILURE_SIMULATION=down\|timeout\|rate_limit\|invalid_response\|network_error` |

## 5. Partial availability (the critical guarantee)

Conversational-AI failure **never** means MediMind is down. These keep working
with the AI layer unavailable, degraded, or unconfigured:

login · registration · dashboard · NLP symptom extraction · ML prediction ·
cardiac report analysis · medical report upload/analysis · monitoring · alerts ·
timeline · PDF reports · browser voice transcription · Model Lab · doctor
dashboard · admin dashboard.

The frontend (`AIStatusContext` + `AIStatusBadge` / `AIUnavailableBanner`)
shows honest states — **Online / Limited Mode / temporarily unavailable** — and
always explains that assessment and report features remain available.

## 6. Fallback behaviour & response labels

Every assistant reply is labelled with its source (never mixed):

| Label | Meaning |
|---|---|
| AI Assistant | primary external provider (only when configured) |
| Structured MediMind Assistant | deterministic local engine |
| Cardiac Report Analyzer | specialized 6.0 analyzer |
| Evidence-Based Explanation | controlled report Q&A + evidence library |
| ML Assessment | local trained model |
| Doctor Review | clinician-authored |

Safety: fallback answers use **only** authorized stored data + cited evidence;
they never fabricate diagnoses or medication advice ("Based on the available
information…", "This report states…"). Patient-specific report questions are
answered by the controlled report-QA service **even when a primary provider is
configured** — patient data never leaves the platform for Q&A.

## 7. Chat & voice recovery UX

* Chat failure ⇒ recovery card, **not** a dead end and **not** a saved invalid
  AI message: **Retry · Use Structured Assistant · Open Symptom Checker ·
  Open Medical Reports** (assessment failures: Retry Assessment).
* Voice: if the transcript exists, the mic worked — the message says
  **"Voice input is working, but the conversational AI service is temporarily
  unavailable"** with Use Text / Retry / Symptom Checker paths. TTS failures
  never block reading.
* Offline / backend unreachable ⇒ pages show accurate per-page titles
  ("Could not load your cardiac data", etc.) and the AI badge shows
  *temporarily unavailable* — local-first features remain usable.

## 8. Privacy & monitoring

* `ai_operation_logs` stores **only**: timestamp, kind, provider, status,
  latency, fallback flag, error category, user id. **Never** message content,
  report contents, keys, JWTs, or raw audio.
* `/admin/ai/health` shows aggregates only (same policy as voice analytics).
* AI operations by authenticated users are audited (`ai_chat`, `ai_admin_view`)
  through the standard sanitizer (`backend/utils/audit.py`).

## 9. Tests

`tests/test_ai_gateway.py` (32): health shape & no-secrets · local mode ·
breaker states · primary success/unavailable/timeout/invalid/rate-limit ·
retry-then-recover · no-retry-on-auth · breaker-open fail-fast · auto-recovery
without restart · controlled report-QA fallback with citations ·
no-fabricated-advice · symptom-assessment independence (breaker OPEN) ·
ML prediction independence · `/chat/message` independence · RBAC 403/200 ·
no-content/no-key log assertions · wording contracts for the voice fallback ·
failure-simulation double-gate (off by default, health stays truthful).

## 10. Configuration reference

```ini
# No external AI needed - all defaults keep MediMind fully functional
AI_PROVIDER=none                    # none | openai-compatible
AI_PROVIDER_BASE_URL=               # e.g. https://api.example.com/v1
AI_PROVIDER_API_KEY=                # server-side only, never exposed
AI_MODEL=
AI_TIMEOUT_SECONDS=12
AI_MAX_RETRIES=1
AI_RETRY_BASE_DELAY_MS=400
AI_BREAKER_FAILURE_THRESHOLD=3
AI_BREAKER_RESET_SECONDS=30
# Dev/test only - MUST stay empty in production (double-gated)
AI_ALLOW_FAILURE_SIMULATION=
AI_FAILURE_SIMULATION=
```

A future local model (Ollama etc.) slots in as another `AIProvider` without
frontend changes: Primary → Local → Deterministic fallback.
