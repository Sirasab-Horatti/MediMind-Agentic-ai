# MediMind 13.3 — API Health & Monitoring Report

Date: 4 December 2026
Base URL: `http://127.0.0.1:8000` (direct) and `http://127.0.0.1:5173/api` (Vite proxy)
Raw data: `docs/api-health-13.3.json` (69 checks with status and latency)

---

## 1. Health endpoints

| Endpoint | Auth | 200 means | Failing status | Exposure |
|---|---|---|---|---|
| `GET /health` | public | process alive; reports version, model, DB | always 200 while alive | liveness |
| `GET /health/ready` | public | DB + model + upload storage + configuration all OK | 503 | readiness / deploy gate |
| `GET /health/db` | public | `SELECT 1` and a real table read succeeded | 503 | database probe |
| `GET /ai/health` | public | AI gateway availability, breaker, recent errors | 200 with status detail | AI capability |

Live results:

```json
GET /health       200  {"status":"ok","version":"1.0.0","model_loaded":true,
                        "model_name":"logistic_regression","database":"connected"}
GET /health/ready 200  {"status":"ready","version":"1.0.0",
                        "checks":{"database":"ok","model":"ok","storage":"ok","configuration":"ok"}}
GET /health/db    200  {"status":"ok","database":"connected"}
```

Responses contain no paths, credentials, SQL, stack traces or secret values.

---

## 2. Request observability

Every response carries `X-Request-ID` (client-supplied value honoured, otherwise a 12-hex id).
One structured line per request:

```json
{"ts":"2026-12-04T15:46:46.859+00:00","level":"INFO","logger":"medimind.request",
 "request_id":"1e28f5ed15ce","message":"request completed","method":"POST",
 "path":"/auth/login","status":401,"duration_ms":28.6,"category":"auth"}
```

Categories: `success`, `auth`, `forbidden`, `not_found`, `validation`, `rate_limited`,
`client_error`, `server_error`, `database`, `unhandled`. Health probes are logged at DEBUG to keep
the log usable. Verified: no password, token, request body or patient content appears in any log
line produced during this release.

---

## 3. Authenticated endpoint matrix

Run as three real accounts (patient, doctor, admin), 69 checks, **69 passed / 0 failed**.

### System (5)

| Endpoint | Status | ms |
|---|---|---|
| `/health` | 200 | 3 |
| `/health/ready` | 200 | 6 |
| `/health/db` | 200 | 2 |
| `/model/info` | 200 | 8 |
| `/ai/health` | 200 | 461 |

### Patient pages (27)

`/auth/me`, `/profile`, `/profile/summary`, `/profile/summary/sections`,
`/profile/health-context`, `/prediction/history?limit=8`, `/reports`, `/medical-reports`,
`/medical-reports/specialties`, `/medical-reports/evidence`, `/alerts`, `/monitoring`,
`/monitoring/summary`, `/timeline?limit=50`, `/voice/settings`, `/voice/languages`,
`/voice/capabilities`, `/voice/messages?limit=10`, `/knowledge/topics`,
`/clinical/patient/{id}/history|observations|measurements|trends|specialties|symptoms|timeline`,
`/clinical/health-guidance/conditions`, `/clinical/diseases?limit=10` — **all 200**.

### Doctor pages (8)

`/doctor/overview` 200, `/doctor/patients` 200, `/doctor/medical-reports` 200, `/doctor/alerts` 200,
`/admin/clinical-knowledge/review-queue` 200, `/admin/clinical-knowledge/rules` 200,
`/admin/clinical-knowledge/review-dashboard` 200, `/clinical/diseases?limit=10` 200.

### Admin pages (22)

`/admin/overview`, `/admin/users`, `/admin/doctors`, `/admin/assignments`,
`/admin/audit-logs?limit=20`, `/admin/feedback`, `/admin/analytics?days=30`, `/admin/alert-stats`,
`/admin/ai/health`, `/admin/knowledge/sources`, `/admin/knowledge/stats`, `/admin/clinical-knowledge`,
`/admin/clinical-knowledge/sources|conflicts|quality-audit|hospital-registry`, `/admin/medicines`,
`/medical-reports/admin/analytics`, `/voice/admin/voice-analytics?days=30`, `/models/catalog`,
`/models/dataset-info`, `/models/versions` — **all 200**.

### Security negatives (7)

| Probe | Expected | Result |
|---|---|---|
| `GET /reports` no token | 401 | 401 |
| `GET /reports` forged token | 401 | 401 |
| patient → `/admin/overview` | 403 | 403 |
| patient → `/doctor/overview` | 403 | 403 |
| doctor → `/admin/overview` | 403 | 403 |
| doctor → unrelated patient's clinical data | 403 | 403 |
| admin → approve a clinical rule | 403 | 403 (rule unchanged, 0 approvals) |

Token wording is correct per RFC 6750: missing token → "Not authenticated", expired →
"Your session expired", forged → "Invalid authentication token", each with a
`WWW-Authenticate: Bearer error="invalid_token"` challenge.

---

## 4. Latency (clean run, no concurrent test suite)

| Endpoint | ms |
|---|---|
| `/admin/clinical-knowledge/quality-audit` | 1610 |
| `/admin/clinical-knowledge/hospital-registry` | 948 |
| all other 67 checks | ≤ ~610 (median well under 100) |

No endpoint exceeded the client's 60 s request budget; uploads keep their 120 s budget. No
optimisation was applied where no problem was measured.

---

## 5. Failure-mode behaviour (verified)

| Condition | Client sees | Session | Retry |
|---|---|---|---|
| Backend not running (proxy) | "MediMind is temporarily unavailable: the server is not responding." | kept | works after start |
| Database failure | 503 "The database is temporarily unavailable. Please try again." | kept | works |
| Expired token | "Your session expired. Please log in again." | cleared once, redirect | n/a |
| Forged token | "Your session is no longer valid." | cleared once, redirect | n/a |
| Forbidden | backend permission message (never "expired") | kept | n/a |
| Validation error | field-specific message | kept | fix input |
| Timeout | "The request timed out." | kept | manual retry only |

Non-idempotent operations (assessment start, upload, review actions, role changes) are never retried
automatically by the client.

---

## 6. Operational notes

* Port 8000 must be owned by the instance you intend to test. An orphaned uvicorn was found holding
  the port while a restart silently failed to bind — check `netstat -ano | grep :8000` after starting.
* Startup now logs environment, database dialect, token lifetime and storage configuration, so a bad
  deployment is identifiable from the first log lines.
* A configuration problem in production aborts startup with a message naming the variable (never its
  value).
