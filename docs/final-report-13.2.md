# MediMind 13.2 — Final Report: Authentication & Session Management

Date: 2 December 2026
Base: MediMind 13.1 (uncommitted work preserved)
Principle applied: fix the common cause, not the pages.

---

## 1. Total pages inspected

**38 page components across 42 route entries** (three routes are parameterised detail pages:
`/reports/:id`, `/medical-reports/:id`, `/doctor/patients/:id`), plus:

* `App.jsx` route guards and `ProtectedRoute` / `PublicRoute` / `RoleHome`
* `AuthContext`, `AIStatusContext`, `VoiceContext`
* the single API client and every exported endpoint group
* `secureDownload` helper and all document/PDF links
* all backend route modules and the shared auth dependencies

Pages by role:

| Role | Pages |
|---|---|
| Patient (21) | Dashboard, Symptom Checker, Voice Assessment, AI Assistant, Prediction, Reports, Report Detail, Medical Reports, Medical Report Detail, Cardiac Dashboard, Cardiac Knowledge, Diabetes Dashboard, Diabetes Knowledge, Clinical History, Health Timeline, Monitoring, Alerts, Health Summary, Profile, Voice Settings, AI Transparency |
| Doctor (5) | Doctor Dashboard, Patients list, Patient chart, Patient Medical Reports, Clinical Review |
| Admin (15) | Admin Dashboard, Users, Doctors, Audit Logs, Feedback, Analytics, Voice Analytics, Report Analytics, AI Health, Medical Knowledge, Clinical Knowledge, Data Quality, Model Lab, Model Information, Transparency* |
| Auth (2) | Login, Register |

\* Transparency is shared by all roles.

---

## 2. Pages initially failing (and how that was established)

The backend was probed first, with a real token: **16/16 authenticated endpoints returned 200**.
So the failure was not per-endpoint. It appeared whenever the stored session was no longer usable —
which the probes reproduced exactly:

* no token → `401 {"detail":"Not authenticated. Please log in."}`
* garbage token → `401 {"detail":"Session expired or invalid. Please log in again."}`
* expired token → `401` with the same text
* patient token on admin/doctor endpoints → `403`

Because the client never removed a rejected token and never redirected, **every page that makes an
authenticated request** failed in the same way once the session went stale. Representative matrix:

| Page | Primary endpoint(s) | Result with a stale/absent session | Message the user saw | Root cause |
|---|---|---|---|---|
| `/reports` | `GET /reports` | 401 | "Could not load your reports" + "Session expired or invalid" | dead token kept; no 401 handling |
| `/reports/:id` | `GET /reports/{id}` | 401 | report unavailable + session text | same |
| `/reports` PDF link | `GET /reports/{id}/pdf` via `<a href>` | **401 even with a valid token** | broken PDF tab | browser navigation sends no `Authorization` header |
| `/medical-reports` | `GET /medical-reports`, `/medical-reports/specialties` | 401 ×2 | "Could not load your reports" | same + duplicate errors |
| `/medical-reports/:id` | `GET /medical-reports/{id}`, `/evidence`, `/alerts` | 401 ×3 | "Report unavailable" | same |
| `/` Dashboard | `/profile/summary`, `/prediction/history`, `/reports` | 401 ×3 | dashboard error | same |
| `/symptom-checker` | `/assessment/*` | 401 | assessment could not start | same |
| `/prediction` | assessment/session data | 401 | result unavailable | same |
| `/assistant` | `POST /ai/chat`, `POST /knowledge/ask` | 401 | assistant error | same |
| `/cardiac`, `/cardiac/knowledge` | `/medical-reports`, `/alerts`, `/knowledge/topics` | 401 | "Could not load your cardiac data" | same |
| `/diabetes`, `/diabetes/knowledge` | same pattern | 401 | "Could not load your diabetes data" | same |
| `/clinical-history` | `/clinical/patient/{id}/*` | 401 | "Could not load clinical history" | same |
| `/health-timeline`, `/monitoring`, `/alerts`, `/health-summary` | `/timeline`, `/monitoring`, `/alerts`, `/profile/summary` | 401 | "Could not load …" | same |
| `/profile` | `GET/PUT /profile`, `/profile/health-context` | 401 | profile unavailable | same |
| `/doctor` | `/doctor/overview`, `/doctor/patients` | 401 | "Could not load the workspace" | same |
| `/doctor/patients/:id` | `/doctor/patients/{id}` | 401 | "Could not load the patient chart" | same |
| `/doctor/medical-reports` | `/doctor/medical-reports` | 401 | "Could not load patient reports" | same |
| `/doctor/clinical-review` | `/admin/clinical-knowledge/review-queue`, `/rules` | 401 | review queue unavailable | same |
| `/admin` | `/admin/overview` | 401 | "Could not load system statistics" | same |
| `/admin/users`, `/admin/doctors`, `/admin/audit-logs`, `/admin/feedback`, `/admin/analytics`, `/admin/voice-analytics`, `/admin/report-analytics`, `/admin/ai-health`, `/admin/medical-knowledge`, `/admin/clinical-knowledge`, `/admin/data-quality`, `/model-lab` | their admin endpoints | 401 | "Could not load …" | same |
| `/settings/voice`, `/voice-assessment` | `/voice/settings`, `/voice/messages` | 401 | voice page error | same |

A second, independent defect affected the PDF links listed above: they returned 401 **even when the
session was valid**, because `<a href>` never carries the bearer token.

A third, latent defect: `DATABASE_URL=sqlite:///medimind.db` is relative to the process working
directory. Starting the API elsewhere made valid tokens point at a user id absent from that
database ("account not found" → session invalid).

---

## 3. Root cause of each failure

| # | Root cause | Affected | Status |
|---|---|---|---|
| 1 | No expiry validation; stale JWT kept in `localStorage` | every authenticated page | fixed centrally |
| 2 | `/auth/me` failure swallowed; phantom session kept in state | every authenticated page | fixed centrally |
| 3 | `ProtectedRoute` trusted storage instead of a validated session | every protected route | fixed centrally |
| 4 | No response interceptor; 401 surfaced as a page data error | every authenticated page | fixed centrally |
| 5 | No central invalidation/redirect; repeated doomed requests | every authenticated page | fixed centrally |
| 6 | Protected PDFs opened with `<a href>` (no header) | Reports list/detail, doctor chart | fixed |
| 7 | `secureDownload` used a second axios instance outside central handling | medical report preview/download | fixed |
| 8 | Doctor chart used the patient-owned PDF endpoint instead of `/doctor/reports/{id}/pdf` | doctor patient chart | fixed |
| 9 | Relative SQLite URL depended on working directory | login state after restart/CWD change | fixed |
| 10 | No refresh token / revocation list (by design) | session after 12 h | documented, not invented |

---

## 4. Shared authentication changes

* **One client** (`services/api.js`) owns token storage, expiry classification, the
  `Authorization` header, 401/403/404/422/5xx/network classification and single-flight invalidation.
* **One state authority** (`AuthContext`) blocks rendering until the session is validated, revalidates
  `/auth/me` on load and focus, performs the single redirect to `/login`, preserves the intended
  route, and syncs across tabs.
* **One download path** (`secureDownload` → shared client) for every protected document.
* **Typed errors** so a 403 is never shown as "session expired" and a server outage is never shown
  as a logout.
* **Login errors stay login errors**: a 401 from `/auth/login` cannot clear a session or redirect.

---

## 5. Frontend changes

| File | Change |
|---|---|
| `services/api.js` | expiry-aware request interceptor, response interceptor, `getSessionStatus`, `invalidateSession`, `SESSION_INVALID_EVENT`, `lastInvalidationReason`, typed `getErrorMessage`, path-based document helpers |
| `context/AuthContext.jsx` | blocking `ready` bootstrap, session validation, central redirect with reason + return path, cross-tab sync, focus revalidation, network-tolerant failures, centralized logout |
| `App.jsx` | `ProtectedRoute` waits for validation and passes `reason`/`from`; `PublicRoute` and `RoleHome` wait too; shared full-screen loader |
| `pages/Login.jsx` | explains an ended session and returns to the requested page |
| `pages/Reports.jsx` | PDF buttons call the authenticated download helper (2 places) with error display |
| `pages/DoctorDashboard.jsx` | doctor-scoped PDF through the shared client |
| `pages/MedicalReportDetail.jsx`, `pages/DoctorMedicalReports.jsx` | use `downloadPath` through the shared client |
| `services/secureDownload.js` | one axios client, path-based, central 401 handling |

---

## 6. Backend changes

| File | Change |
|---|---|
| `utils/security.py` | `decode_access_token_verbose` distinguishes expiry from invalidity; wrapper kept |
| `utils/authentication.py` | distinct 401 messages + RFC 6750 `WWW-Authenticate` challenge |
| `config.py` | relative SQLite path anchored to project root |

No route, schema, role rule, ownership rule or clinical rule changed.

---

## 7. Security improvements

1. Sessions that cannot work are removed instead of being retried forever.
2. Expired and forged tokens are distinguishable and auditable in wording.
3. A 403 is never misreported as an expired session (no accidental "re-login to gain access").
4. A server outage no longer destroys a valid session (no unnecessary credential re-entry).
5. Protected documents are fetched with the JWT; the doctor path now uses the assignment-checked
   endpoint.
6. RBAC remains DB-truthed: a tampered `role` claim is ignored (403 regression test).
7. Admin still cannot approve clinical evidence (403, rule unchanged).
8. No token/password is logged or stored anywhere new.

---

## 8. Tests executed

| Test | Result |
|---|---|
| Full backend suite `pytest -q` | **654 passed, 0 failed** (263.26 s) |
| New `tests/test_auth_session_132.py` | 10 passed |
| Auth/RBAC subset (`test_auth`, `test_rbac`, new file) | 43 passed |
| Frontend production build (`vite build`) | **exit 0**, main bundle 280.91 kB |
| Live API probe, valid token | 16/16 endpoints 200 |
| Live API probe, no/garbage/expired token | 401 with correct details |
| RBAC live probe | patient→admin 403, patient→doctor 403, doctor→assigned patient 200, doctor→unassigned patient 403 |
| Clinical approval guard | admin APPROVE → 403; rule stayed `PENDING_REVIEW`; 0 approved rules |
| Database integrity after cleanup | 0 test accounts, 0 orphan rows in 7 child tables |

Clinical safety regression: the symptom-checker run finished with **"Insufficient Information for a
Reliable Assessment"** — the 13.1 gate still abstains, because no rule is approved.

---

## 9. Pages successfully browser-tested

| Route | What was verified |
|---|---|
| `/login` | patient, doctor, admin login; session-ended notice |
| `/` | real summary/history/report calls 200, empty states |
| `/reports` | `GET /reports` 200, empty state, no auth error |
| `/medical-reports` | list + specialties 200, real uploaded report listed |
| `/medical-reports/:id` | detail 200, authenticated download **200** (was 401 with `<a href>`) |
| `/symptom-checker` | NLP identify, 2 question rounds, history, finalize — all 200 |
| `/prediction` | honest insufficient-information result |
| `/assistant` | `POST /ai/chat` 200 |
| `/cardiac` | reports + alerts 200 |
| `/cardiac/knowledge` | topics 200 |
| `/clinical-history` | patient measurements/symptoms/trends 200 |
| `/doctor` | overview + patients 200, assigned patient shown |
| `/doctor/clinical-review` | review queue + pending rules 200 |
| `/admin` | overview/health/model 200 |
| `/admin/clinical-knowledge` | medicines, knowledge, review dashboard 200 |
| `/admin` as DOCTOR | role gate "This area requires a different role", no admin request |

Also tested: refresh on a protected page (session kept), invalid token (single redirect + correct
notice + storage cleared), expired token (client-side detection, no doomed requests), logout,
re-login, role-scoped navigation, protected download, server outage (error state, session kept,
retry recovered without re-login).

---

## 10. Remaining failures and limitations

**No known authentication failures remain.**

Explicitly not claimed:

* **No refresh token or revocation list.** Sessions last up to 12 h; then a correctly explained
  re-login is required. This was evaluated and deliberately not invented.
* **Backend-down via the dev proxy** returns HTTP 500, so the UI says the server could not complete
  the request (session preserved, retry works) rather than "unreachable".
* **Secondary admin/doctor pages** (users, doctors, audit logs, feedback, analytics, voice/report
  analytics, AI health, medical knowledge, data quality, model lab, patient chart, doctor medical
  reports, profile, monitoring, alerts, timeline, summary, diabetes, voice, register) were covered by
  the shared client change and endpoint probes, but were **not clicked individually** in the browser.
  They are reported as fixed-but-not-browser-verified below.
* **Assessment-report PDF button** (`/reports`) uses the authenticated helper but was not clicked
  because the disposable patient had no generated assessment report; the identical download path was
  verified on a medical report.
* **Clinical History page title** shows "Report Details" in the top bar (missing `PAGE_META` entry).
  This is a pre-existing cosmetic UI issue unrelated to authentication and was left untouched.
* Clinical content remains unapproved: 0 approved rules, 0 approved profiles. Nothing in this release
  constitutes clinical validation.

### Status summary

| Status | Pages |
|---|---|
| **FIXED AND BROWSER VERIFIED** | `/login`, `/`, `/reports`, `/medical-reports`, `/medical-reports/:id`, `/symptom-checker`, `/prediction`, `/assistant`, `/cardiac`, `/cardiac/knowledge`, `/clinical-history`, `/doctor`, `/doctor/clinical-review`, `/admin`, `/admin/clinical-knowledge`, role-gated `/admin` |
| **FIXED BUT NOT BROWSER VERIFIED** | `/reports/:id`, `/register`, `/profile`, `/health-timeline`, `/monitoring`, `/alerts`, `/health-summary`, `/diabetes`, `/diabetes/knowledge`, `/settings/voice`, `/voice-assessment`, `/transparency`, `/doctor/patients/:id`, `/doctor/medical-reports`, `/admin/users`, `/admin/doctors`, `/admin/audit-logs`, `/admin/feedback`, `/admin/analytics`, `/admin/voice-analytics`, `/admin/report-analytics`, `/admin/ai-health`, `/admin/medical-knowledge`, `/admin/data-quality`, `/model-lab`, `/admin/model-info` |
| **STILL FAILING** | none (authentication) |
| **NOT TESTED** | none at the authentication layer; the individual APIs behind the pages listed above were not each exercised in a browser |

---

## 11. Screenshots

All in `docs/screenshots/`, captured from the running application (2 December 2026):

| File | Shows |
|---|---|
| `13.2-01-patient-dashboard.png` | patient dashboard after login, live API data, no session errors |
| `13.2-02-reports-authenticated.png` | `/reports` loaded with a valid session (200) |
| `13.2-03-medical-reports.png` | `/medical-reports` with upload panel and empty report list |
| `13.2-04-adaptive-questions.png` | symptom checker step 2 (max six questions, "I don't know" allowed) |
| `13.2-06-clinical-history.png` | `/clinical-history` with real clinical endpoints |
| `13.2-07-ai-assistant.png` | AI assistant with an authenticated conversation |
| `13.2-08-session-invalid-redirect.png` | central redirect after a rejected token, with the correct notice |
| `13.2-09-doctor-dashboard.png` | doctor workspace with the assigned patient |
| `13.2-11-admin-dashboard.png` | admin console with real platform statistics |
| `13.2-13-medical-reports-with-data.png` | medical reports page after an authenticated upload |
| `13.2-14-medical-report-row.png` | the uploaded report row and authenticated actions |

Two further pages (clinical review, admin clinical knowledge) were verified through their network
calls (200) but the screen capture failed because the preview window was not being drawn at that
moment; they are not represented as screenshots.

---

## Closing statement

The repair is architectural, not per-page: a rejected session is now detected, removed and explained
once, everywhere; protected documents travel with the token; a permission error is never disguised as
an expired session; and a server outage no longer logs the user out. No clinical decision logic,
gate, profile or rule was changed, and no clinical approval was created.
