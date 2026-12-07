# MediMind 13.3 — Backend Health Audit

Date: 4 December 2026
Scope: complete backend inspection before any change, then fixes.
Method: code reading + live probes against the running API + full test suite + database inspection.

---

## 1. Architecture as found

| Layer | Implementation |
|---|---|
| Entry point | `backend/main.py`, FastAPI app, 32 routers registered, startup hook `init_db()` + model warm-up + knowledge seed |
| Config | `backend/config.py`, `Settings` class reading `backend/.env` via python-dotenv (with a fallback parser), relative SQLite path anchored to project root (13.2) |
| Database | SQLAlchemy 2.x, `sessionmaker(autoflush=False, autocommit=False)`, `pool_pre_ping=True`, SQLite `check_same_thread=False`, per-connection `PRAGMA foreign_keys=ON`, `journal_mode=WAL`, `busy_timeout=5000` |
| Auth | `utils/security.py` (bcrypt via passlib, HS256 JWT), `utils/authentication.py` (HTTPBearer, DB-truthed roles, ownership guards) |
| Audit | `utils/audit.py`, one sanctioned writer, never stores passwords/tokens |
| Errors | Per-route `HTTPException`; two app-level handlers (validation, catch-all) |
| Tests | `tests/` — 654 tests, own temporary SQLite database |

**Verdict:** the architecture is sound and already layered (routes → services → models). Nothing required a rewrite. The defects were operational and integration-level.

---

## 2. Findings

### F1 — Login failure: the backend was not running (CRITICAL, the reported bug)

Evidence:

```
frontend log:  [vite] http proxy error: /auth/login
               Error: connect ECONNREFUSED 127.0.0.1:8000
curl /health   -> HTTP 000 (no listener)
POST /auth/login (direct, after restart) -> 401 {"detail":"Invalid email or password."}  (correct)
POST /auth/login (via proxy)             -> 401   (correct)
```

The Vite dev proxy answers **500** when it cannot reach the backend. The 13.2 error handler
classifies 5xx as "The MediMind server could not complete this request" — accurate for a crash,
misleading for "nothing is listening". So the user's message was a *symptom of a stopped process*,
not a code defect in `/auth/login`.

Aggravating factor found during the audit: an **orphaned uvicorn (PID 27152)** still held port 8000
after its parent shell exited. A newly started instance could not bind, exited, and the old code kept
serving — which is why a restart appeared to "do nothing". Diagnosis rule adopted for this project:
check `netstat` for the PID that actually owns 8000 before concluding a restart happened.

Fix: backend started as a managed background process, `/health` polled to 200 before testing, and the
client now distinguishes "server not responding" from "server error" (F5).

### F2 — No structured logging, no request identity (HIGH)

`print()` calls only; a production failure left no traceable record of which request failed or how
long it took. Uvicorn's access log had no request id and could not be correlated with application
errors.

Fix: `backend/utils/logging_config.py` (JSON formatter, `request_id` context variable, uvicorn
handlers routed through it) and `backend/middleware.py` (`RequestContextMiddleware` assigning
`X-Request-ID`, measuring duration, logging status and category). Bodies, query strings, cookies and
the `Authorization` header are never logged.

### F3 — Database failures surfaced as generic 500s; sessions were not rolled back (HIGH)

* `get_db()` closed the session but never rolled back an aborted transaction. A request that failed
  mid-write could hold a SQLite lock until close.
* `SQLAlchemyError` fell into the catch-all handler → HTTP 500 "Something went wrong", which tells
  the client to suspect a bug instead of retrying, and hides availability problems from monitoring.

Fix: `get_db()` now rolls back on any exception (guarded, so an unusable connection cannot mask the
original error) and always closes; a dedicated handler returns **503** with a safe message and logs
the technical detail server-side.

### F4 — Health endpoint was a liveness check that could not gate a deployment (MEDIUM)

`/health` returned 200 with `"status":"degraded"` when the database or model was unavailable, so any
supervisor or proxy would keep routing traffic to a broken instance. There was no readiness probe,
no storage check and no configuration check.

Fix (public, no sensitive detail):

| Endpoint | Behaviour |
|---|---|
| `GET /health` | Liveness; 200 while the process answers; includes version, model, DB state |
| `GET /health/ready` | 200 only when database + model + upload storage + configuration are all OK, else 503 |
| `GET /health/db` | Database-only probe |

### F5 — The frontend could not tell "server down" from "server error" (HIGH, user-visible)

Behind the dev proxy both are HTTP 500. Every failure produced the same sentence, which is exactly
the complaint that started this release.

Fix: on any 5xx the API client probes `/health` once (cached 5 s, 2.5 s timeout). No answer →
`kind:'unavailable'`, message *"MediMind is temporarily unavailable: the server is not responding."*
Answer + 503 → dependency outage message. Answer + 500 → genuine server-error message. A session is
never cleared by any of these.

### F6 — `POST /voice/search` returned 422 on the symptom page (MEDIUM)

`SymptomForm` combined two unrelated conditions with `||`:

```js
if (q.length < 2 || /[native script]/.test(q)) { voiceAPI.search(q) ... }
```

Any query shorter than two characters — including the empty string on first render — was sent to an
endpoint that requires `query` with `min_length=1`, producing a 422 (visible in the browser console
as a failed request). Fix: short queries return early and never call the API.

### F7 — Wrong page titles from an incomplete route map (LOW, user-visible)

`PAGE_META` in `AppLayout.jsx` had no entry for `/clinical-history`, `/cardiac/knowledge`,
`/admin/data-quality`, `/admin/ai-health`, `/admin/medical-knowledge`; unknown paths fell back to
**"Report Details"**. Fix: the missing entries plus a `pageMetaFor()` resolver for `:id` routes and a
neutral fallback.

### F8 — Login queried the same user row twice (LOW)

The failed-login audit path re-queried the user it had just loaded. Fixed by reusing the loaded row.

### F9 — Default JWT secret and unvalidated configuration (HIGH for production)

`SECRET_KEY` defaulted to `CHANGE-ME-dev-secret`, and nothing validated token lifetime, CORS origins,
upload limits or database URL at startup. Fix: `validate_settings()` / `enforce_settings()` — fatal
in production (`ENVIRONMENT=production`) for a weak/absent secret or a SQLite URL, warnings in
development; validated ranges for token lifetime (5–43200 min), upload size (1–100 MB), non-empty
origins and database URL. Values are never printed.

### F10 — No environment template (LOW)

`backend/.env.example` added with every supported variable and no real credentials.

---

## 3. Checked and found healthy (no change made)

| Area | Result |
|---|---|
| Broken imports / circular imports | none — all 78 modules import; app starts clean |
| Route registration | 32 routers, no duplicate prefixes, no missing auth dependencies on private routes |
| Password hashing | bcrypt via passlib, per-password salt, no plaintext anywhere |
| JWT | HS256, `sub`/`email`/`role`/`exp`, signature and expiry verified, role re-read from DB |
| CORS | explicit origins, `Authorization` + `Content-Type` only; **no route uses PATCH**, so the method list is complete |
| Indexes | all hot foreign keys and sort columns already indexed (predictions, reports, audit, assignments, sessions, alerts, monitoring) — no new index justified by evidence |
| Foreign keys | `PRAGMA foreign_key_check` → 0 violations |
| Migrations | additive-only `run_safe_migrations`; no schema change was needed in 13.3 |
| File uploads | size/type validated before disk write; stored outside web root; served only through authorized endpoints |
| Audit logging | never receives passwords or tokens; failures never break the request |
| Async correctness | endpoints are sync (thread pool) with blocking SQLAlchemy — correct for this stack; no async DB calls that block the loop |
| Duplicate records | none found in users, reports or predictions |

---

## 4. Database work (Phase 3)

1. Backup created **before** any change: `medimind_backup_133_20261204_211707.db`
   (1.9 MB, `PRAGMA integrity_check` → `ok`, 15 users at that moment, 245 clinical rules).
2. Recovery test: the backup was opened independently and integrity-checked; it is a consistent
   point-in-time copy.
3. No schema change, no data rewrite, no deletion of patient records. Production database was never
   replaced or overwritten.
4. Session hygiene hardened (F3); connection pooling settings were already correct
   (`pool_pre_ping`, `pool_size`, `max_overflow`, `pool_recycle` for server databases).
5. Post-work verification: `integrity_check` → `ok`, 0 FK violations, **10 users** (the pre-test
   baseline), 0 disposable accounts, 0 orphan rows in 7 child tables.

---

## 5. Performance (measured, not assumed)

| Observation | Value | Action |
|---|---|---|
| Slowest endpoint after a clean run | `GET /admin/clinical-knowledge/quality-audit` — 1610 ms | Acceptable for an admin-only aggregate over 244 rules; left unchanged |
| Second slowest | `GET /admin/clinical-knowledge/hospital-registry` — 948 ms | Same |
| All other 67 checks | ≤ ~610 ms | No action |
| Login | replaced one duplicate query | Done |
| Table scans | none identified; `EXPLAIN`-level review of indexed lookups plus index list above | No index added |
| Caching | **not introduced** — patient data must not be cached without per-user isolation and invalidation | Deliberate |
| Pagination | already present on users, audit logs, feedback, reports, medical reports, timeline, alerts | No change |
| Dev-mode double requests | React StrictMode mounts effects twice in development only | Not a production issue; noted |

---

## 6. Files changed by this audit

New: `backend/utils/logging_config.py`, `backend/middleware.py`, `backend/.env.example`,
`tools/audit133_api.py`, `tools/auth133_setup.py`, `tools/auth133_cleanup.py`.

Modified: `backend/main.py` (logging, middleware, DB-error handler, health probes, startup
diagnostics), `backend/config.py` (environment + validation), `backend/database/connection.py`
(rollback), `backend/routes/auth.py` (duplicate query), `frontend/src/services/api.js`
(unavailable classification), `frontend/src/components/AppLayout.jsx` (page titles),
`frontend/src/components/SymptomForm.jsx` (422).

No route path, request schema, response schema, permission rule or clinical rule was changed.
