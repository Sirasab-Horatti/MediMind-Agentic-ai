# MediMind — Security

## AI gateway security & privacy (6.5)

The AI gateway (`backend/services/ai_gateway.py`) is the single path for
assistant features; it is built so that adding an external provider can never
create a new leak path:

* **Provider credentials are server-side only.** `AI_PROVIDER_API_KEY` lives
  in the environment/backend `.env`, is read by `PrimaryAIProvider` alone and
  is NEVER returned by any endpoint — `/ai/health`, `/admin/ai/health` and all
  audit/telemetry payloads are key-free by construction (enforced by tests).
* **Content stays local for patient-specific questions.** Report Q&A answers
  are produced by the controlled `report_qa` service from authorized rows even
  when a primary provider is configured — patient report data is never sent to
  an external provider for question answering.
* **Metadata-only telemetry.** `ai_operation_logs` stores timestamp, request
  kind, provider, status, latency, fallback flag, error category, user id.
  It never stores message text, report content, keys, JWTs or audio.
  Admin metrics are aggregate counts/categories — never content.
* **Safe error surface.** Eight error categories map to fixed user wording;
  provider exceptions, status codes, stack traces and connection details are
  never surfaced to users (enforced by tests).
* **Dev-only failure simulation is double-gated** (`AI_ALLOW_FAILURE_SIMULATION`
  AND a mode value) and must stay unset in production; the health endpoint
  remains truthful under simulation.
* **Audited AI operations.** Chat through the gateway and admin health views
  write sanitized audit entries (`ai_chat`, `ai_admin_view`) via the standard
  `_FORBIDDEN_KEYS` sanitizer.

## Evidence-grounded knowledge (7.0)

* **Curated sources only**: answers may cite only registered knowledge
  sources; the registry is admin-managed (`/admin/medical-knowledge`) and
  every create/status change is audited (`knowledge_source_updated`).
* **Authorization before retrieval**: report-grounded answers load only the
  caller's own reports; a `report_id` owned by someone else is ignored, and
  doctors reach patient reports only through assignment-scoped routes.
* **Metadata-only audits**: `report_question_answered` and
  `medical_evidence_used` record intent, source label, evidence count and
  parameters — never the question text or report content.
* **Value integrity**: numeric values, units and reference ranges are
  inserted verbatim into localized answers and are never translated or
  reformatted (test-enforced).

## Medical report document security (6.0)

Uploaded medical reports are the most sensitive data MediMind handles.

* **Storage**: `uploads/medical_reports/{user_id}/<uuid>.<ext>` (gitignored),
  outside any web-served directory. On-disk names are opaque UUIDs; the
  original filename is sanitized metadata only, never a path component.
* **No public URLs**: documents are served exclusively by
  `GET /medical-reports/{id}/download` after an ownership / doctor-assignment
  / admin check, with `Cache-Control: no-store` and
  `X-Content-Type-Options: nosniff`. Browser previews fetch the file as an
  authenticated blob (JWT attached), never a linkable URL.
* **Validation before disk**: size cap enforced while reading the stream;
  file type decided by magic-byte sniffing (declared MIME never trusted);
  text files must decode as UTF-8 with no NUL bytes.
* **Audited access**: `medical_report_upload / view / access (doctor) /
  download / delete / review / analyze / question / fusion` — every read,
  including doctor and admin views, writes an audit entry.
* **Safe deletion**: the file is removed first, then the DB row (cascade);
  the result is reported honestly in the response and audit metadata.
* **Aggregate-only admin analytics**: counts by type/status/format and
  processing times — never report content.
* **No content in logs**: report text is never written to logs or audit
  metadata; only opaque identifiers and non-sensitive flags.
* **Medical-safety wording**: generated analysis never diagnoses and never
  instructs starting/stopping medication (enforced by automated
  forbidden-phrase tests, see `tests/test_medical_reports.py`).

## Voice data security (5.0)

Voice messages are sensitive biometric-adjacent data and are treated as such:

* **Opt-in retention.** Audio is captured only when the user enables
  *Save Voice Messages* (default OFF). Otherwise, speech → text happens in
  the browser and the audio is discarded.
* **Owner-scoped endpoints.** Every `/voice/messages*` handler filters by
  `user_id`; another user's message returns **404** (no existence leak).
* **No admin bypass for audio.** Admins receive aggregate counts only
  (`/voice/admin/voice-analytics`) — never patient audio or transcripts.
* **No public URLs.** Audio streams only through the authorized endpoint
  with a bearer token; nothing under `/voice` is publicly cacheable.
* **Upload validation.** 5 MB byte cap, MIME allow-list (webm/ogg/wav/mp4/mpeg),
  strict base64 decoding, bounded transcript length.
* **No secrets in logs.** Voice audit events record the action and opaque IDs
  (`voice_message_store`, `voice_settings_update`, …) — never transcript
  content, audio, tokens, or passwords.
* **Text alternatives everywhere.** No feature requires voice; the transcript
  gate ("You said …") guarantees the user approves what enters the clinical
  pipeline before analysis.

---
 Model

MediMind is a multi-role healthcare **decision-support** platform. This document
describes how authentication, authorization, ownership and auditing work, and
what the system deliberately never does.

---

## 1. Authentication

| Control | Implementation |
|---|---|
| Password storage | bcrypt with per-user salt (`backend/utils/security.py`) |
| Session tokens | Signed JWT (HS256), `sub` + `email` + `role` claims, expiring |
| Token transport | `Authorization: Bearer` header only — never URLs, never localStorage-visible secrets beyond the session token the SPA itself uses |
| Login probing | Unknown email and wrong password return the identical generic error |
| Token trust | The JWT `role` claim is a hint; **every** authorization decision re-reads the role from the database |

Secrets come from environment variables (`backend/config.py`): `SECRET_KEY`,
`ACCESS_TOKEN_EXPIRE_MINUTES`, `DOCTOR_INVITE_CODE`, `DATABASE_URL`,
`ALLOWED_ORIGINS`. Nothing sensitive is hardcoded.

## 2. Role-Based Access Control (RBAC)

Roles: `PATIENT` (default) · `DOCTOR` · `ADMIN` (`backend/database/tables.py`).

```
require_user          any authenticated user
require_role(*roles)  DB-truthed role assertion (403 otherwise)
require_doctor        DOCTOR or ADMIN
require_admin         ADMIN only
get_bootstrap_admin   one-time admin bootstrap (refuses once an admin exists)
get_owned_patient     role check + doctor-assignment ownership check
```

Enforcement points:

* Public signup is always `PATIENT`. A `DOCTOR` request requires a server-side
  invite code (`DOCTOR_INVITE_CODE`); `ADMIN` cannot be requested at all.
* One-time `POST /auth/bootstrap-admin` promotes only the calling account, and
  only while the platform has zero admins.
* Admin user management can change roles; an admin cannot demote or delete
  themselves.
* Every protected endpoint re-verifies authentication **and** role on the
  backend. Frontend route guards are UX, never the security boundary.

## 3. Resource ownership

| Resource | Rule |
|---|---|
| Symptoms, predictions, reports, timeline, monitoring, alerts | Owner-only; every query filters by `user_id` from the token-resolved user |
| Patient chart / timeline / reports (doctor) | Requires an explicit row in `doctor_assignments` (admins may inspect for administration) |
| Doctor notes | Writable only by assigned doctors; visible to the patient and to admins |
| Review status | Doctors may set `PENDING / REVIEWED / FLAGGED`; the ML prediction itself is immutable to everyone |
| Audit logs, feedback review, analytics, model registry | ADMIN only |
| Model catalog | ADMIN (public `/model/info` exposes only the deployed model's public metrics) |

Unrelated patients are never reachable: a doctor querying an unassigned
patient gets `403`; a patient has no endpoint at all that accepts another
patient's id.

## 4. Audit logging

Every security-relevant action is recorded (`backend/utils/audit.py`) into
`audit_logs`: login, logout, failed login, registration, role change,
doctor-patient access, note creation, review updates, feedback, monitoring
creation, admin actions, alert acknowledgement/resolution.

Guarantees:

* **Never** stores passwords, tokens, or secrets — metadata is sanitized
  against a blocklist (`password`, `token`, `access_token`, `secret`,
  `authorization`, `jwt`).
* Denormalized `user_email` / `user_role` keep the log readable even after an
  account deletion (`ON DELETE SET NULL` preserves the entry).
* Audit writes never break the user's request (failures are swallowed and
  rolled back).
* Logs are readable **only** through the admin-only paginated endpoint.

## 5. Input validation & safe errors

* All request bodies are Pydantic-validated with explicit bounds (e.g. vitals
  ranges, string lengths, role patterns).
* A global handler converts validation errors into friendly messages and a
  catch-all handler returns a generic 500 — stack traces never reach clients.
* CORS is restricted to configured origins; only `GET/POST/PUT/DELETE` and
  `Authorization`/`Content-Type` headers are allowed.

## 6. Data-fabrication policy (safety)

* Monitoring values are **patient-entered only**; no IoT/device integration
  exists and none is simulated. UI and reports label values
  "patient-entered".
* Model metrics come from stored training artifacts (`ml/models/*.json`) —
  never hardcoded, never estimated.
* Analytics, dashboards, and timelines are computed from real rows; empty
  platforms show honest zeros or empty states.
* The Monitoring Agent applies reference rules and never diagnoses; alerts
  direct to professional care instead of giving treatment instructions.

## 7. Known limitations

* SQLite in development; a migration tool (Alembic) is recommended before any
  real deployment.
* Account lockout / rate limiting is not implemented (failed logins are
  audited for manual review).
* JWT revocation is stateless: logging out discards the token client-side;
  server-side revocation would require a token blocklist.
* Admins can inspect patient data by design; this administrative access is
  audited but not consent-gated per record.

## Clinical knowledge & decision support security (9.0)

* **RBAC on every knowledge route** — disease/assess/review endpoints reuse
  the standard `require_user` / `require_doctor` / `require_admin`
  dependencies (role re-read from DB); patient context in assessments passes
  through the same `authorize_patient_access` rule as the 8.0 clinical data
  layer (self / assigned doctor / admin, 404 on missing, 403 on unrelated).
* **Audited trail (§37)** — `recommendation_generated`, `evidence_used`,
  `patient_context_used`, `disease_retrieved`, `doctor_reviewed`,
  `population_stats_viewed`, `knowledge_source_updated` actions; metadata
  only (counts, ids, jurisdiction) — never symptom text or patient content.
* **Approval chain** — new clinical guidance cannot become ACTIVE without the
  explicit admin transition chain (NEW → QUALITY_CHECK → REVIEW_REQUIRED →
  APPROVED → ACTIVE); every transition is audited and versioned.
* **No fabrication** — WHO sync failures return `network_error`/`no_data`
  status instead of inventing values; evaluation runs report `no_cases`
  when no curated data exists; unavailable sources are stated as "No
  verified source is available for this item."
* **Doctor review ≠ training** — recommendation reviews (AGREE/DISAGREE/
  MODIFY/ADD_NOTE) are stored for oversight and dataset candidacy only;
  no automatic production retraining path exists.
* **Population statistics isolation** — WHO GHO values are stored separately
  from patient measurements and always labelled POPULATION STATISTICS;
  a test asserts they can never appear inside personal assessments.

## MediMind 9.4 — clinical reviewer separation

Clinical approval is a **professional** action, not an administrative one.

* `User` now carries `clinical_credential`, `clinical_reviewer_verified`,
  `clinical_reviewer_verified_at` and `clinical_reviewer_verified_by`
  (additive migration; no existing data is changed).
* Approving a medicine entry (`POST /admin/medicines/{id}/review` with
  `APPROVED`) requires a `DOCTOR` account whose credential an administrator has
  verified. An `ADMIN` account receives **403** even though it can manage every
  other part of the platform.
* Administrators may still `REJECT` or `RETIRE` unsafe content — withdrawal is a
  safety action, not a clinical endorsement.
* `GET /admin/clinical-reviewers`, `POST /admin/clinical-reviewers/{id}/verify`
  and `POST /admin/clinical-reviewers/{id}/revoke` are admin-only and audited
  (`clinical_reviewer_verified` / `clinical_reviewer_revoked`).
* Health-context endpoints (`GET/PUT /profile/health-context`) only ever read or
  write the caller's own record. Assessments by a doctor or admin must name the
  patient and still pass the 8.0 patient-access guard.
* Unapproved medicine entries remain invisible to patients (directory and
  guidance options).
