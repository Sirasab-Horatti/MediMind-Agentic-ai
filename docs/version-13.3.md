# MediMind 13.3 — Backend Stabilization, Authentication Repair & Recovery

Date: 4 December 2026
Base: MediMind 13.1/13.2 code (not rebuilt)
Clinical logic: unchanged — no rule, profile, threshold, gate or workflow was modified.

---

## 1. What actually broke

The login screen showed *"The MediMind server could not complete this request. Please try again."*
That sentence came from the 13.2 central error handler, and it was telling the truth: **the backend
process was not running.**

```
[vite] http proxy error: /auth/login
Error: connect ECONNREFUSED 127.0.0.1:8000
```

The Vite dev proxy turns an unreachable backend into HTTP 500, and a 500 was rendered as a generic
server error. Every page that needs data then failed the same way, and some pages showed
session-expired wording because their request had no successful response at all.

One more trap was found: an **orphaned uvicorn process still owned port 8000**. A fresh start could
not bind, exited silently, and the stale build kept answering — so a "restart" changed nothing.
The audit now begins with `netstat -ano | grep :8000` to identify the real owner.

There was no defect in `/auth/login` itself. With the server up:

```
POST /auth/login  wrong password -> 401 {"detail":"Invalid email or password."}
POST /auth/login  valid account  -> 200 {access_token, user}
POST via proxy    valid account  -> 200
```

---

## 2. Backend hardening

### Structured logging with request identity

`backend/utils/logging_config.py` + `backend/middleware.py`:

* every response carries `X-Request-ID`;
* one JSON line per request with method, path, status, duration and category;
* uvicorn's own access logger is disabled to avoid duplicate lines; its error logger is routed
  through the same formatter;
* **never logged**: request bodies, query strings, cookies, `Authorization`, tokens, patient content.

### Real health and readiness

| Endpoint | Purpose |
|---|---|
| `GET /health` | liveness, version, model, database state |
| `GET /health/ready` | 200 only if database, model, upload storage and configuration are healthy; otherwise 503 |
| `GET /health/db` | database probe |

`/health` previously returned 200 while reporting `"degraded"`, so nothing could gate on it.

### Central error handling

* `SQLAlchemyError` → **503** "The database is temporarily unavailable" (+ server-side detail log).
  Previously a database problem was reported as an internal server error.
* Catch-all → 500 with a safe message, logged with the request id and full traceback server-side.
* Validation handler unchanged (safe, field-specific messages).

### Database sessions

`get_db()` rolls back an aborted transaction before closing and always returns the connection to the
pool. A failed request can no longer leave a write transaction holding a lock.

### Configuration validation

`ENVIRONMENT` (`development` / `production`), `LOG_LEVEL`, and `validate_settings()`:

* production aborts startup on a weak/default `SECRET_KEY`, a SQLite URL, an out-of-range token
  lifetime, an invalid upload limit, empty CORS origins or an empty database URL;
* development logs warnings instead of blocking local work;
* messages name the variable, never the value.

`backend/.env.example` documents every supported variable with no real credentials.

---

## 3. Frontend error semantics

`services/api.js` now separates four situations that previously produced one message:

| Situation | Kind | Message |
|---|---|---|
| Nothing listening (proxy 500 / 502 / 504) | `unavailable` | "MediMind is temporarily unavailable: the server is not responding." |
| Dependency outage (real 503) | `unavailable` | backend detail or "temporarily unavailable" |
| Genuine endpoint failure (500, server reachable) | `server` | "The server could not complete this request." |
| Expired/invalid session (401) | `auth` | session message + one redirect |

The distinction is made with a cached (5 s) `/health` probe, so a page with several failing requests
does not produce a burst of probes. None of these paths clears the session or logs the user out.

---

## 4. Two real page defects fixed

### 4.1 Symptom page sent invalid search requests (422)

`SymptomForm` used `if (q.length < 2 || nativeScript.test(q))` and then called
`POST /voice/search` — including for an empty query, which the backend correctly rejects
(`query` requires `min_length=1`). Every such keystroke produced a 422 in the browser console.

Fixed: queries shorter than two characters return early and never call the API.

### 4.2 Wrong page titles

`PAGE_META` had no entries for `/clinical-history`, `/cardiac/knowledge`, `/admin/data-quality`,
`/admin/ai-health`, `/admin/medical-knowledge`, and unknown paths fell back to **"Report Details"**.
Fixed with the missing entries, a `pageMetaFor()` resolver for `:id` routes (report detail, medical
report, patient chart) and a neutral "MediMind" fallback. Verified in the browser: Clinical History
and Cardiac Knowledge now show their own names.

---

## 5. Database

* Backup created before work and verified: `medimind_backup_133_20261204_211707.db`
  (1.9 MB, `integrity_check` = `ok`, 15 users, 245 clinical rules).
* No schema change, no migration, no data rewrite, no deletion of real records.
* Indexes reviewed against real queries: all hot columns already indexed — nothing added.
* Final state: `integrity_check` = `ok`, 0 foreign-key violations, 10 users (pre-test baseline),
  0 disposable accounts, 0 orphan rows across seven child tables.

---

## 6. Files changed

| File | Change |
|---|---|
| `backend/utils/logging_config.py` | new — JSON logging, request-id context |
| `backend/middleware.py` | new — request context, timing, safe access log |
| `backend/.env.example` | new — configuration template |
| `backend/main.py` | logging + middleware, SQLAlchemy handler, readiness/db probes, startup diagnostics |
| `backend/config.py` | `ENVIRONMENT`, `LOG_LEVEL`, `validate_settings`, `enforce_settings` |
| `backend/database/connection.py` | rollback-on-error in `get_db` |
| `backend/routes/auth.py` | removed duplicate user query on failed login |
| `frontend/src/services/api.js` | `unavailable` classification with cached health probe |
| `frontend/src/components/AppLayout.jsx` | complete page-title map, detail resolver |
| `frontend/src/components/SymptomForm.jsx` | no search request for queries shorter than 2 chars |
| `tools/audit133_api.py` | new — 69-check authenticated API matrix |
| `tools/auth133_setup.py`, `tools/auth133_cleanup.py` | new — disposable role fixtures |

---

## 7. Verification

| Check | Result |
|---|---|
| Backend test suite | **654 passed, 0 failed** (598 s, run under CPU contention) |
| Production frontend build | **exit 0** (main bundle 282 kB) |
| Authenticated API matrix | **69/69 passed** (see `api-health-report-13.3.md`) |
| Security negatives | 401/403 all correct; admin cannot approve clinical rules (rule unchanged) |
| Database integrity | `ok`, 0 FK violations, 0 orphans after cleanup |
| Browser — routes | 38 page routes opened by role (19 patient, 4 doctor, 15 admin), correct titles, no error banners |
| Browser — assessment | full flow to result; gate correctly returned "Insufficient Information for a Reliable Assessment" |
| Browser — sessions | login/logout for patient, doctor, admin; role-specific navigation |

---

## 8. Limits of this release

1. **No refresh token / revocation list.** The architecture is access-token-only; adding one is a new
   security mechanism, not a repair. Sessions last up to 12 h, then a clearly explained re-login.
2. **Backend-down behind the dev proxy** is now worded correctly but is still HTTP 500 at the proxy
   layer; a production reverse proxy should return 502/503 (the client handles both).
3. **Detail routes with ids** (`/reports/:id`, `/medical-reports/:id`, `/doctor/patients/:id`) were
   not browser-opened in 13.3 because the disposable fixtures owned no records of those types; their
   APIs and list pages were verified.
4. **`/register`** was not walked in the browser in 13.3; registration is covered by the test suite.
5. **Clinical content remains unapproved**: 0 approved rules, 0 approved profiles, 244 rules pending.
   Nothing here constitutes clinical validation.
