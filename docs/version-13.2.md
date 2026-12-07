# MediMind 13.2 — Global Authentication & Session Management Repair

**Status:** implemented and verified on 2 December 2026
**Scope:** one centralized authentication/session mechanism for every page and API.
**Clinical logic:** unchanged. No rule, profile, threshold or gate was edited in this release.

---

## 1. The single root cause

The backend authentication was healthy. Every authenticated endpoint returned **200** with a
valid token (verified live against 16 endpoints). The failures came from **one client-side
session-lifecycle defect**:

1. The JWT was stored in `localStorage` forever. Nothing checked `exp` before using it.
2. `AuthContext` called `/auth/me` once on mount and **swallowed the error**. A rejected token
   therefore left a "logged-in" user in React state and in storage.
3. `ProtectedRoute` trusted that stored user, so protected pages kept rendering.
4. There was **no response interceptor**: a 401 was handed to each page as a generic data-loading
   error. Every page printed the backend text *"Session expired or invalid. Please log in again."*
   next to its own heading ("Could not load your reports", "Could not load the workspace", …).
5. Nothing ever cleared the dead token or navigated to `/login`, so **every page kept failing**
   until the user manually cleared storage — exactly the reported symptom across modules.

Two secondary defects belonged to the same theme:

* **Protected files bypassed authentication.** `Reports`, `ReportDetail` and the doctor patient
  chart linked to `/reports/{id}/pdf` with a plain `<a href>`. Browsers do not attach
  `Authorization` headers to navigations, so those downloads returned **401 even with a perfectly
  valid session**. `secureDownload.js` also used its own axios instance, outside central handling.
* **The database path depended on the process working directory.** `DATABASE_URL` was
  `sqlite:///medimind.db` (relative). Starting uvicorn from another folder opened a different
  database, so a valid token referenced a user id that "did not exist" and looked like an invalid
  session.

---

## 2. The centralized design

### One client, one session store — `frontend/src/services/api.js`

| Concern | Implementation |
|---|---|
| Token storage | `medimind_token` / `medimind_user` (unchanged keys, so existing sessions still work) |
| Token validation | `getSessionStatus()` decodes the JWT payload and classifies `missing / expired / invalid / valid` with a 5 s clock-skew margin |
| Header | One request interceptor attaches `Authorization: Bearer <token>` to every call |
| Doomed requests | An already-expired/invalid token is never sent; the request fails locally with a typed error, so a page cannot produce a pointless 401 |
| Session end | `invalidateSession()` clears storage **once** and emits one `medimind:session-invalid` event (single-flight: a page loading four endpoints causes one redirect, not four) |
| Error taxonomy | Every failure is classified: `auth`, `credentials`, `forbidden`, `not_found`, `validation`, `server`, `network`, `timeout` |
| Login safety | 401 from `/auth/login`, `/auth/register`, `/auth/bootstrap-admin` is **never** treated as an expired session |

### One React authority — `frontend/src/context/AuthContext.jsx`

* **Blocking bootstrap:** `ready` is false until the stored session is validated; protected routes
  render a loading state, never a page with a dead token.
* **Server revalidation:** `/auth/me` refreshes role and permissions on load and when the tab
  regains focus (throttled to once a minute), so an admin role change is picked up.
* **Central redirect:** a 401 anywhere navigates to `/login` with `reason` (`expired` / `invalid`)
  and the intended `from` path. The login page shows the reason and returns the user to that page.
* **Cross-tab sync:** `storage`/login events keep other tabs consistent; logging out in one tab
  ends the session in the others.
* **Network failures are not logouts:** if the server is unreachable, the cached session is kept so
  the user sees "server unavailable / try again", not "session expired".
* **Logout** clears server audit, local state and navigates to `/login`.

### Protected files

`secureDownload.js` now fetches through the shared client (`api.get(path, { responseType: 'blob' })`),
and the URL helpers return API-relative paths (`reportAPI.pdfPath`, `medicalReportsAPI.downloadPath`,
`doctorAPI.reportPdfPath`). The doctor chart now uses the **doctor-scoped** PDF endpoint instead of
the patient-owned one.

---

## 3. Backend changes

| File | Change |
|---|---|
| `backend/utils/security.py` | `decode_access_token_verbose()` returns `(payload, None)`, `(None, "expired")` or `(None, "invalid")`. `decode_access_token()` kept as a compatible wrapper. |
| `backend/utils/authentication.py` | 401 now says *"Your session expired…"* vs *"Invalid authentication token…"* and sends `WWW-Authenticate: Bearer error="invalid_token"` (RFC 6750). Role and ownership checks untouched. |
| `backend/config.py` | `_resolve_database_url()` anchors a relative SQLite path to the project root. Absolute paths, `:memory:` and non-SQLite URLs are unchanged. |

No endpoint was added, removed or renamed. No authentication endpoint was invented. The stateless
JWT model and its 12-hour lifetime are unchanged.

---

## 4. Client error handling matrix

| HTTP result | Class | What the user sees | Session effect |
|---|---|---|---|
| 401 from a session endpoint | `credentials` | "Invalid email or password." | none |
| 401 elsewhere | `auth` | "Your session expired / is no longer valid. Please sign in again." | cleared once, redirect to `/login` |
| 403 | `forbidden` | Backend permission message (never worded as expiry) | none |
| 404 | `not_found` | "The requested item could not be found." | none |
| 422 | `validation` | Field-specific validation message | none |
| 5xx | `server` | "The MediMind server could not complete this request. Please try again." + retry | none |
| No response | `network` | "Cannot reach the MediMind server…" | none |
| Timeout | `timeout` | "The request timed out…" | none |

---

## 5. Security properties preserved

* RBAC is still enforced server-side; the JWT `role` claim is **never** trusted — the role is
  re-read from the database on every request. A hand-signed token claiming `ADMIN` for a patient
  still gets **403** (covered by a regression test).
* Patient ownership and doctor assignment checks are untouched: an assigned doctor gets 200, an
  unassigned patient record gets 403 (verified live).
* Admin still cannot approve clinical evidence without a verified doctor account; the probe returned
  **403** and the rule stayed `PENDING_REVIEW` (0 approved rules afterwards).
* No password or token is stored anywhere new; no token is logged.
* The clinical gate, emergency screen, pending rules and report confirmation were not modified.

---

## 6. Refresh tokens — evaluation, not invention

The existing architecture is a **stateless access-token-only** design: no refresh token table, no
rotation, no revocation list, no refresh endpoint. Introducing one is a new security mechanism
(storage, rotation, replay detection, revocation), not a repair. It was therefore **not** added.

Consequences, stated plainly: a session lasts up to 12 hours; after that the user is returned to
login with an accurate explanation and lands back on the page they wanted. Active users are
revalidated on focus, so role changes and server-side account removal take effect without waiting
for expiry.

---

## 7. Files changed in 13.2

Frontend:
`src/services/api.js`, `src/context/AuthContext.jsx`, `src/App.jsx`, `src/pages/Login.jsx`,
`src/pages/Reports.jsx`, `src/pages/DoctorDashboard.jsx`, `src/pages/MedicalReportDetail.jsx`,
`src/pages/DoctorMedicalReports.jsx`, `src/services/secureDownload.js`

Backend:
`backend/utils/security.py`, `backend/utils/authentication.py`, `backend/config.py`

Tests and tooling:
`tests/test_auth_session_132.py`, `tools/auth132_setup.py`, `tools/auth132_cleanup.py`

---

## 8. Verification summary

| Check | Result |
|---|---|
| Backend test suite | **654 passed, 0 failed** (263 s) |
| New auth/session tests | 10 passed (expired vs invalid, forged signature, missing subject, deleted account, role tampering, 403 wording, DB path) |
| Frontend production build | **exit 0** (`vite build`) |
| Live endpoint probe (valid token) | 16/16 authenticated endpoints **200** |
| Live probe (no token / bad token / expired token) | 401 with correct messages |
| RBAC probe | patient→admin/doctor **403**; doctor→unassigned patient **403**; admin→rule approval **403**, rule unchanged |
| Database cleanup | 0 disposable accounts, 0 orphan rows, 0 approved rules |

Browser-verified in 13.2: login, patient dashboard, reports, medical reports (list + detail +
authenticated download), symptom checker → assessment, AI assistant, cardiac dashboard, cardiac
knowledge, clinical history, doctor dashboard, clinical review, admin dashboard, admin clinical
knowledge, role-gated admin page, refresh persistence, invalid-token redirect, expired-token
redirect, logout, re-login, and backend-unavailable recovery.

---

## 9. Known limitations

1. No refresh token/revocation list (see §6); 12-hour expiry means re-login.
2. With the Vite dev proxy, a stopped backend answers HTTP 500 rather than a connection error, so the
   UI reports a server error (correctly preserving the session) instead of "unreachable". Direct
   network failures (no proxy) do produce the network message.
3. `voiceAPI.audioPath` exists but no page embeds it in an `<audio src>`; such a use would need a
   blob fetch like the document helper. No current page is affected.
4. Secondary admin/doctor pages were exercised through the shared client and endpoint probes, not
   clicked one by one in the browser (see `final-report-13.2.md`).
5. Clinical knowledge still has **0 approved rules and 0 approved profiles** — no approval was
   created or simulated for this release.
