# MediMind — Testing Guide

## 1. Running the suite

```bash
# from the project root
venv/Scripts/python -m pytest tests/ -q
```

Current status: **405 passed** (334 at 8.5 + 71 added in 9.0 clinical
knowledge: 68 original 3.0 tests + 85 added across
4.0 RBAC/monitoring/reports and 5.0 voice/multilingual + 44 added in 6.0
medical reports + 32 added in 6.5 AI availability/reliability + 33 added
in 7.0 evidence-grounded knowledge + 34 added in 8.0 clinical data
intelligence + 38 added in 8.5 diabetes specialized intelligence).
The original suite is untouched and must always keep passing.

Frontend build check:

```bash
cd frontend && npm run build
```

## 2. Test infrastructure

`tests/conftest.py`:

* Swaps the engine to a throwaway SQLite file per session — real user data
  (`medimind.db`) is never touched.
* `client` — TestClient wired to the isolated DB.
* `auth_headers` — registers a fresh user, returns bearer headers.
* `admin_account` / `admin_headers` — one platform admin for the whole
  session. The admin bootstrap endpoint is one-time-only, so every module
  shares this single bootstrapped account.
* `doctor_account` / `doctor_headers` — a doctor created via a temporary
  invite code (setting restored afterwards).

## 3. Suite layout

| File | Coverage |
|---|---|
| `test_auth.py` | registration, login, logout, token access (3.0) |
| `test_api.py` | assessments, persistence, reports, PDF, profile (3.0) |
| `test_agents.py` | agent pipeline unit behavior (3.0) |
| `test_prediction.py` | prediction/NLP edge cases (3.0) |
| `test_rbac.py` | signup roles, invite-gated doctor signup, one-time admin bootstrap, role enforcement (patient/doctor/anonymous vs admin endpoints), role change + audit, self-demote block, user deletion, assignments, failed-login audit without secrets, audit filters |
| `test_doctor.py` | role enforcement on doctor endpoints, assignment-scoped patient list, chart access + audit, clinical notes, review status (with ML output immutability), unauthorized review denial, note validation |
| `test_monitoring.py` | empty timeline, real-event timeline, timeline auth/ownership, monitoring validation, normal/abnormal/emergency agent outcomes, repeat-pattern + dedup, privacy of monitoring history, alert lifecycle + ownership, Monitoring Agent unit rules, never-diagnoses language check, live explanation from the real model |
| `test_voice.py` | multilingual canonicalization (English/Hindi/Kannada → same canonical symptoms), negation/duration/severity preservation across languages, language auto-detection, unknown-language and empty-input safety, `/voice` endpoints (languages, capabilities, normalize, search, settings validation), multilingual input through the EXISTING `/symptoms/analyze`, `/prediction/predict` and `/chat/message`, voice-message opt-in storage, owner-scoped audio access, cross-user 404s, size/format limits, admin-only voice analytics |
| `test_medical_reports.py` | upload validation (invalid MIME, oversized, fake extension, empty, image honesty), capability matrix, cardiac extraction (values/units/reference ranges/impression/absent fields marked unavailable), classification strong-signal guard, source-attributed findings, seven suggestion sections, longitudinal comparison on real values, MEDICAL SAFETY scans (no "you definitely have / start-stop medication"; safe urgent wording), timeline + monitoring + alert integration (incl. critical urgent alerts), doctor review flow (assignment-scoped, patient-visible, timeline event), audit entries for every access, controlled Q&A (explain/meaning/changes/no-data/language with values never translated), prediction fusion only with explicit consent and unchanged model output |
| `test_ai_gateway.py` | health endpoint shape + no-secrets, local-mode status, breaker OPEN status, primary success/unavailable/timeout/rate-limit/invalid-response routing, bounded retry-then-recover, no-retry-on-auth, breaker fail-fast under OPEN, auto-recovery without restart, controlled report-QA fallback with evidence citations, no fabricated medical advice, symptom-assessment independence (breaker OPEN), ML prediction independence, `/chat/message` independence, admin RBAC 403/200, no content/keys in admin metrics or operation logs, safe error wording, failure simulation double-gate (off by default, health stays truthful) |
| `test_clinical_data.py` | catalog seeding (CARDIAC-only ACTIVE specialty, parameter units, multilingual symptom aliases, versioned rules with sources, dataset↔model linkage), verbatim report observations + time-series measurements at upload, SAVEPOINT atomicity, identical-bytes hash duplicates flagged by data quality, backfill idempotency (unique constraints), latest/previous/history queries, two-report factual comparison, INCOMPATIBLE_UNIT blocking, safe-only unit conversion, repeated-symptom facts (no disease inference), monitoring vitals → PATIENT_ENTERED measurements, alert rule provenance (report + monitoring), prediction→model_version linkage, consent-preserving prediction context, no context without consent, patient self-access, cross-patient 403, doctor assignment flow, admin access, data-quality RBAC + shape, history categories/sources, soft delete hiding rows, migration data preservation, audited admin endpoints |
| `test_medical_knowledge.py` | curated chunk index + parameter-hit ranking, unknown-topic honesty (no fabricated answers), citation metadata, no citations without registered sources, multilingual intents (English/Kannada/Hindi, values never translated), unified `/knowledge/ask` for typed AND voice questions, general-question gateway fallback label, cardiac report Q&A from real uploaded values, cross-user report isolation, report_id ownership, doctor self-scope, no-report honesty, breaker-OPEN evidence answers, audit actions written, forbidden-phrase safety across question types, admin source RBAC + deactivate/reactivate + registration, topic catalog + cited detail, summary-sections real-data contract, compare evidence links |
| `test_diabetes_reports.py` | diabetes classification strong-signal guard (HbA1c/glucose variants classify; weak "diabetic"+glucose never does), hint-respected upload, diabetes extraction (HbA1c %, fasting/random/post-meal glucose, BP, reference ranges verbatim, absent fields honest, descriptive urine ketones, mmol/L preserved and never thresholded), source-attributed analysis (high HbA1c review flag, normal-value information, urine-positives review, safe urgent wording, seven suggestion sections, "No previous diabetes reports" comparison note, HbA1c 5.8→8.2 longitudinal comparison, explanation sources), MEDICAL SAFETY scans, timeline diabetes labels + events, review/critical alerts with `diabetes-rules-8.5` provenance, monitoring record from report glucose ("uploaded diabetes report"), `diabetes_count` listing, doctor review flow, RBAC (cross-user 403, unassigned doctor), audit, diabetes Q&A (explain/meaning/important findings), fusion with "values from your uploaded diabetes report" context + unchanged model output, diabetes knowledge topics + grounded HbA1c answer |
| `test_clinical_knowledge.py` | 9.0 clinical knowledge: tiered source hierarchy (WHO Tier 1, hospital education never Tier 1, tier ordering), controlled disease master + ICD-11 uniqueness (BA00/5A11), multilingual aliases, provenanced relationships, recommendation engine (fever+cough+SOB conservative — no false urgent, chest pain+cold sweat → EMERGENCY_CARE, diabetes triad → 5A11, safe recommendation types only, every recommendation carries an evidence chain, INDIA default + jurisdiction normalization, tier-ordered evidence, persistence), red flags (TB haemoptysis URGENT_REVIEW, cough alone never fires, safe action vocabulary, IHD breathlessness PROMPT_REVIEW), governance (conflict disclosure not merged, INDIA prefers 140/90, freshness never deletes, idempotent source versions), WHO layer (offline-sync status honesty, POPULATION STATISTICS label + never-in-recommendations), semantic retrieval (embedding sanity, hybrid search provenance), ingestion flow (NEW never auto-ACTIVE, full approval chain enforced, retire preserves history), disease API (list/detail/subresources/404), search (common name, ICD code, Hindi alias मधुमेह, misspelling "hypertenison"), assess API (canonical + free text via 5.0 NLP, 422 without input, emergency flow, unassigned-doctor 404, cross-patient 403), doctor review (role gate 403, verdict validation, 404), population-stats + admin knowledge center RBAC + sections + tier dashboard + hospital registry label + maintenance, audit trail (recommendation_generated, disease_retrieved), knowledge data quality, NLP↔knowledge vocabulary alignment |

## 4. Security invariants covered

1. Patient A can never reach Patient B's data (no endpoint accepts it).
2. A doctor sees only assigned patients; unassigned chart/review/report
   access returns 403.
3. A patient (403) or doctor (403) or anonymous user (401) can never reach
   admin endpoints.
4. Role changes are audited; failed logins are audited **without** storing
   the password.
5. Review status can change; the ML condition/confidence cannot.
6. Alerts belong to their owner; status transitions respect ownership.
7. The Monitoring Agent's messages never contain diagnostic claims.
8. Voice audio is stored only with opt-in consent and is readable only by
   its owner (404 — no existence leak — for anyone else, admins included);
   voice analytics expose aggregate counts, never audio or transcripts.
9. English NLP passthrough is byte-identical to 4.0 (no behaviour drift from
   the multilingual layer).
10. Medical report documents live outside the web root with opaque names,
    are served only through authorized (audited) endpoints, and never appear
    in logs or admin analytics; generated analysis never contains diagnostic
    or treatment instructions (automated forbidden-phrase scans).

## 5. Manual verification checklist (per release)

* All 4.0 routes respond: `/health-timeline`, `/monitoring`, `/alerts`,
  `/health-summary`, `/doctor`, `/doctor/patients/:id`, `/admin`,
  `/admin/users`, `/admin/doctors`, `/admin/audit-logs`, `/admin/feedback`,
  `/admin/analytics`, `/model-lab`, `/transparency`.
* All 5.0 routes respond: `/voice-assessment`, `/settings/voice`,
  `/admin/voice-analytics`; the global language selector switches and
  persists; a native-language search returns canonical dataset symptoms.
* All 6.0 routes respond: `/medical-reports` (upload/list/delete with real
  pipeline states), `/medical-reports/:id` (extraction → findings →
  explanation → suggestions → doctor review → original preview), `/cardiac`,
  `/doctor/medical-reports` (review flow), `/admin/report-analytics`; the
  assistant answers report questions with evidence citations.
* All 8.5 routes respond: `/diabetes` and `/diabetes/knowledge`; a synthetic
  diabetes panel classifies as DIABETES, extracts HbA1c/glucose with source
  attribution, raises a diabetes-labelled alert, creates a document-sourced
  monitoring record, and "What is HbA1c?" returns the patient's own value
  with ADA citation; a weak-signal document stays honestly GENERAL_LAB.
* RBAC: patient→admin blocked, doctor→unassigned patient blocked, admin
  endpoints reject non-admins (UI guard + API 403).
* Assessment → explanation panel → feedback → report → PDF includes doctor
  review and monitoring sections.
* Monitoring record with BP 185/115 creates a critical alert; alerts page
  acknowledges/resolves.
* Audit log search/filter/pagination works with real events.
* Responsive at 375 / 768 / 1024 / 1440 px with no horizontal overflow.

## 6. MediMind 9.4 audit and safety tests

New reproducible evaluation scripts (not part of pytest, but required before a
release claim):

```bash
venv/Scripts/python.exe ml/prediction_audit.py
venv/Scripts/python.exe ml/red_flag_audit.py
venv/Scripts/python.exe tools/clinical_knowledge_audit_94.py
venv/Scripts/python.exe tools/readiness_check_94.py
```

New test modules:

| File | Covers |
|---|---|
| `tests/test_prediction_audit_94.py` | grouped split/leakage invariants, report consistency |
| `tests/test_red_flag_evaluation_94.py` | corpus metrics, 100% emergency sensitivity, no false alarms, documented gaps, stiff-neck phrasing |
| `tests/test_patient_context_94.py` | missing-field honesty, review/update, medical-history fallback, implicit self-context, cross-account isolation, 403 for unassigned doctor |
| `tests/test_clinical_reviewer_94.py` | ADMIN cannot approve, unverified doctor cannot approve, verified doctor can, roster/revoke/audit, pending hidden |
| `tests/test_knowledge_audit_94.py` | audit authorization, structure, counts match DB, no patient data leaked |
| `tests/test_e2e_94.py` | normal, emergency, incomplete and unusual workflows end to end |

The 9.3 admin-approval test was updated (not weakened) to assert the new
policy: an administrator receives 403 on approval, while a verified doctor's
approval and an administrator's safety retirement are both exercised.
