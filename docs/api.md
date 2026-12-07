# MediMind — REST API Reference

Base URL (development): `http://127.0.0.1:8000` — interactive docs at `/docs`.

Authentication uses JWT bearer tokens:
`Authorization: Bearer <access_token>`

Roles: responses and guards use `PATIENT` / `DOCTOR` / `ADMIN`. Every
protected endpoint re-verifies authentication + role on the backend; ✅ =
any authenticated user, 👤 = patient-scoped (owner), 🩺 = DOCTOR/ADMIN,
🛡️ = ADMIN only.

---

## System

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/` | — | API metadata |
| GET | `/health` | — | Model + database status |
| GET | `/model/info` | — | Deployed model name, real metrics, class list |

## Voice (5.0)

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/voice/languages` | — | 11 supported languages with locales |
| GET | `/voice/capabilities` | — | Server-side voice inventory (storage = opt-in) |
| GET | `/voice/settings` | ✅ | User voice preferences |
| PUT | `/voice/settings` | ✅ | Update voice preferences (validated + audited) |
| POST | `/voice/normalize` | — | Canonicalize native-language text → English + NLP preview (`{text, language}`; `language=auto` detects script) |
| POST | `/voice/search` | — | Multilingual symptom search over dataset vocabulary (`{query, language, limit}`) |
| POST | `/voice/messages` | 👤 | Store a voice message (403 unless `save_voice_messages` is ON; audio validated: 5 MB cap, MIME allow-list) |
| GET | `/voice/messages` | 👤 | List own voice messages |
| DELETE | `/voice/messages/{id}` | 👤 | Delete own voice message (404 for others') |
| GET | `/voice/messages/{id}/audio` | 👤 | Stream own audio (404 for anyone else) |
| GET | `/voice/admin/voice-analytics?days=N` | 🛡️ | Aggregate adoption metrics — never audio or transcripts |

Note: `/symptoms/analyze`, `/chat/message` and `/prediction/predict` accept an
optional `language` field (`auto` = script detection) and canonicalize
non-English input before the unchanged pipeline runs.

## Medical Reports (6.0)

Full architecture: `docs/medical-reports.md`. Uploads are validated by
content sniffing (10 MB default cap), stored outside the web root under
opaque UUID names, and served ONLY through the authorized endpoints below -
every access is audited. Only CARDIAC has specialized analysis; other types
are stored/classified with an honest "not yet available" response.

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/medical-reports/specialties` | ✅ | capability matrix + supported formats |
| GET | `/medical-reports` | ✅ | own reports (`report_type` filter; totals incl. `cardiac_count` / `diabetes_count`) |
| POST | `/medical-reports` | ✅ | multipart upload → extraction → classification → specialized analysis |
| GET | `/medical-reports/{id}` | 👤/🩺/🛡️ | full detail: extraction, findings, explanations, suggestions, comparison |
| GET | `/medical-reports/{id}/download` | 👤/🩺/🛡️ | authorized original (`?inline=1` preview; audited) |
| DELETE | `/medical-reports/{id}` | 👤 | safe delete (file + row, audited) |
| GET | `/medical-reports/{id}/compare` | 👤/🩺 | previous vs current (real values only) |
| GET | `/medical-reports/evidence` | ✅ | Medical Evidence Library metadata |
| GET | `/medical-reports/admin/analytics` | 🛡️ | aggregate counts only - never report content |
| GET | `/doctor/medical-reports` | 🩺 | reports of assigned patients |
| PUT | `/doctor/medical-reports/{id}/review` | 🩺 | `{review_status, review_notes}` - doctor's own conclusion |
| POST | `/chat/report-question` | ✅ | controlled report Q&A (`{question, report_id?, language?}`) - answers only from authorized reports + cited evidence |

`/prediction/predict` additionally accepts `use_medical_report` (default
`false`) + `medical_report_id?`: with explicit consent, document-sourced
values are returned as `medical_report_context` (labelled, model input
unchanged, consent audited).

## Authentication

| Method | Path | Auth | Body | Success |
|---|---|---|---|---|
| POST | `/auth/register` | — | `{name, email, password, requested_role?, invite_code?}` | `201` → `{access_token, user{...role}}` |
| POST | `/auth/login` | — | `{email, password}` | `200` → `{access_token, user}` |
| POST | `/auth/logout` | ✅ | — | `200` → `{message}` |
| GET | `/auth/me` | ✅ | — | current profile incl. `role` |
| POST | `/auth/bootstrap-admin` | ✅ (special) | `{name, email, password}` | one-time first-admin promotion |

Registration rules: public signup is always PATIENT. `requested_role:
"DOCTOR"` requires the server-side `DOCTOR_INVITE_CODE`. `ADMIN` cannot be
requested publicly — use bootstrap (only while no admin exists).
Errors: `409` duplicate email · `401` invalid credentials · `403` bad
invite/role request · `422` validation.

## Symptoms

| Method | Path | Auth | Body / Params |
|---|---|---|---|
| GET | `/symptoms/vocabulary` | — | — → `{symptoms: [dataset terms]}` |
| POST | `/symptoms/analyze` | — | `{text}` → extracted/negated symptoms, duration, severity, suggestions |

## Prediction

| Method | Path | Auth | Body |
|---|---|---|---|
| POST | `/prediction/predict` | optional | `{text?, symptoms?, age?, gender?, severity?, duration?, save_history?}` |
| GET | `/prediction/history` | ✅ | `?skip=0&limit=10` |

`predict` runs the five-agent workflow and returns a feature-based
`explanation` (see below). Authenticated callers get the assessment stored
with `symptom_record_id` / `prediction_id`.

Response (abridged):

```json
{
  "extracted_symptoms": ["severe headache", "nausea", "fever"],
  "negated_symptoms": ["cough"],
  "duration": "for two days",
  "severity": "severe",
  "predicted_condition": "Malaria",
  "confidence": 0.1367,
  "alternatives": [{"condition": "Migraine", "probability": 0.134}],
  "model_name": "logistic_regression",
  "explanation": {
    "available": true,
    "method": "linear_feature_contributions",
    "matched_features": [{"feature": "headache", "value": 0.42}],
    "supporting_evidence": [{"feature": "headache", "contribution": 0.31, "tfidf_value": 0.42}],
    "contradicting_evidence": [],
    "alternative_evidence": [{"condition": "Migraine", "probability": 0.134, "supporting_features": []}],
    "summary": "The model weighted these reported symptom terms most strongly...",
    "limitations": "Contributions show which reported symptom terms moved the model's decision..."
  },
  "executed_agents": ["interaction_agent", "symptom_agent", "preprocessing_agent", "diagnosis_agent", "recommendation_agent"],
  "disclaimer": "This is a preliminary AI-generated assessment..."
}
```

## Health Timeline

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/timeline` | 👤 | own chronological events (symptoms, assessments, reports, notes) |
| GET | `/timeline/{patient_id}` | 🩺 | authorized patient's timeline (audited) |

Event shape: `{event_type, timestamp, title, description, status, confidence, resource_id, link, actor, details}`.

## Monitoring (patient-entered only)

| Method | Path | Auth | Body / Description |
|---|---|---|---|
| POST | `/monitoring` | ✅ | `{symptom_note?, severity?, duration?, temperature_c?, heart_rate?, systolic_bp?, diastolic_bp?, blood_glucose?}` — stores the record, runs the Monitoring Agent, creates alerts |
| GET | `/monitoring` | ✅ | own history `?skip&limit` |
| GET | `/monitoring/summary` | ✅ | latest values + real trend series + attention count |

No device/IoT integration exists; values are labelled patient-entered in
every response and report.

## Alerts

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/alerts` | 👤 | own alerts `?alert_status=UNREAD\|READ\|ACKNOWLEDGED\|RESOLVED&skip&limit` |
| POST | `/alerts/{id}/read` | 👤 | UNREAD → READ |
| POST | `/alerts/{id}/acknowledge` | 👤 | sets acknowledged_at (audited) |
| POST | `/alerts/{id}/resolve` | 👤 | sets resolved_at (audited) |
| GET | `/doctor/alerts` | 🩺 | alerts for assigned patients only |
| GET | `/admin/alert-stats` | 🛡️ | system-wide counts by type/status/severity |

Alert types: `emergency`, `abnormal`, `follow_up`, `assessment_review`,
`monitoring_concern`, `system`. Emergency alerts always instruct the user to
seek professional/emergency care — never treatment steps.

## Doctor workspace

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/doctor/overview` | 🩺 | real workspace stats for the doctor's assignments |
| GET | `/doctor/patients` | 🩺 | assigned patients with last assessment + review state |
| GET | `/doctor/patients/{id}` | 🩺 | full patient chart (predictions, notes, reports) — audited |
| POST | `/doctor/patients/{id}/notes` | 🩺 | `{note_type: clinical_review\|follow_up, note_text, prediction_id?}` |
| PUT | `/doctor/predictions/{id}/review` | 🩺 | `{review_status: PENDING\|REVIEWED\|FLAGGED}` — ML output is immutable |
| GET | `/doctor/reports/{id}` | 🩺 | authorized patient's report content |
| GET | `/doctor/reports/{id}/pdf` | 🩺 | authorized patient's report PDF |

Unassigned patient access returns `403`; unknown patient `404`.

## Admin

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/admin/overview` | 🛡️ | real counts: users by role, assessments, predictions, reports, notes, assignments, audit events |
| GET | `/admin/users` | 🛡️ | `?search&role&skip&limit` — directory with assessment counts |
| POST | `/admin/users` | 🛡️ | create a user with any role |
| PUT | `/admin/users/{id}/role` | 🛡️ | change role (audited; no self-demotion) |
| DELETE | `/admin/users/{id}` | 🛡️ | delete account + cascaded data (not self) |
| GET | `/admin/doctors` | 🛡️ | doctor directory with assignment counts |
| GET | `/admin/assignments` | 🛡️ | all doctor→patient authorizations |
| POST | `/admin/assignments` | 🛡️ | `{doctor_id, patient_id}` (idempotent) |
| DELETE | `/admin/assignments/{id}` | 🛡️ | revoke authorization |
| GET | `/admin/audit-logs` | 🛡️ | `?search&action&user_id&date_from&date_to&skip&limit` + `actions_available` |
| GET | `/admin/feedback` | 🛡️ | feedback review queue + rating statistics |
| GET | `/admin/analytics` | 🛡️ | `?days=7\|30\|90` real per-day series |
| GET | `/admin/alert-stats` | 🛡️ | alert counts by type/status/severity |

## Feedback

| Method | Path | Auth | Body |
|---|---|---|---|
| POST | `/feedback` | ✅ | `{prediction_id, rating: HELPFUL\|NOT_HELPFUL\|INCORRECT\|OTHER, comment?}` — own predictions only |

Feedback is reviewed by humans; there is no auto-retraining path.

## Model Lab

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/models/catalog` | 🛡️ | all five candidate models with REAL stored metrics + dataset info + deployed identity |
| GET | `/models/dataset-info` | ✅ | dataset inspection stored at training time |
| GET | `/models/versions` | 🛡️ | version registry (ACTIVE/CANDIDATE/RETIRED) |
| POST | `/models/versions` | 🛡️ | register a version — metadata only, never switches the deployed model |

## Reports

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/reports` | 👤 | List with joined condition/confidence/symptoms |
| GET | `/reports/{id}` | 👤 | Full structured content (owner-only) |
| POST | `/reports/generate` | 👤 | `{prediction_id}` → creates (or idempotently returns) the report |
| GET | `/reports/{id}/pdf` | 👤 | `application/pdf` — advanced report with explainability, agent trail, monitoring, alerts, doctor review, model version, report ID |

## Profile

| Method | Path | Auth | Body |
|---|---|---|---|
| GET | `/profile` | ✅ | — |
| PUT | `/profile` | ✅ | `{name?, age?, gender?}` (role never editable here) |
| GET | `/profile/summary` | ✅ | Real counts: assessments, reports, symptom records |

## Clinical Knowledge (9.0)

All authenticated (👤 patient self / doctor assigned / admin; 🛡️ admin-only).
Structured knowledge output is a set of POSSIBLE considerations — never a
diagnosis (§29/§30).

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/clinical/diseases` | 👤 | Disease master list (`?specialty=&q=`) |
| GET | `/clinical/diseases/search` | 👤 | Multilingual search: aliases (11 languages), ICD-11 codes, common names, misspellings (§42) |
| GET | `/clinical/diseases/{id}` | 👤 | Full knowledge model: codes, aliases, specialty links, source |
| GET | `/clinical/diseases/{id}/symptoms` | 👤 | Provenanced symptom links (COMMON/ASSOCIATED/POSSIBLE/RED_FLAG) |
| GET | `/clinical/diseases/{id}/risk-factors` | 👤 | Categorised risk factors with source |
| GET | `/clinical/diseases/{id}/findings` | 👤 | Clinical findings with source |
| GET | `/clinical/diseases/{id}/tests` | 👤 | Investigations (discussion material, never an order) |
| GET | `/clinical/diseases/{id}/complications` | 👤 | Known complications with source |
| GET | `/clinical/diseases/{id}/red-flags` | 👤 | Red-flag associations (safe action vocabulary) |
| GET | `/clinical/diseases/{id}/evidence` | 👤 | Evidence links, guidelines, differentials (tier-ordered) |
| POST | `/clinical/recommendations/assess` | 👤 | `{text\|canonical_symptoms, patient_id?, report_id?, jurisdiction?, response_language?}` → possible considerations, red flags, safe recommendations, evidence chain, limitations. Persists + audits (§30) |
| GET | `/clinical/recommendations/{id}` | 👤 | Stored recommendation + evidence rows + doctor reviews |
| POST | `/clinical/recommendations/{id}/review` | 👨‍⚕️ | Doctor verdict `{AGREE\|DISAGREE\|MODIFY\|ADD_NOTE, note?}` (§35; never auto-retrains) |
| GET | `/clinical/population-statistics` | 👤 | POPULATION STATISTICS label + warning — never personal risk (§41) |
| POST | `/admin/clinical-knowledge/who/sync` | 🛡️ | WHO GHO sync (offline-safe: `network_error`, never fabricated) |
| GET | `/admin/clinical-knowledge` | 🛡️ | Knowledge center: sources, diseases, rules, ranges, conflicts, pending reviews, outdated sources, data quality (§38) |
| GET | `/admin/clinical-knowledge/sources` | 🛡️ | Tier-grouped source dashboard (§39) |
| POST | `/admin/clinical-knowledge/sources/{id}/verify` | 🛡️ | Mark verified now + recompute quality components |
| POST | `/admin/clinical-knowledge/documents/{id}/transition` | 🛡️ | Approval flow: advance/approve/activate/reject/retire (§20) |
| GET | `/admin/clinical-knowledge/hospital-registry` | 🛡️ | Leading Medical Center Knowledge Registry (supplementary, §40) |
| GET | `/admin/clinical-knowledge/conflicts` | 🛡️ | Guideline conflict register (never silently merged) |
| POST | `/admin/clinical-knowledge/maintenance/refresh` | 🛡️ | Freshness pass + knowledge-quality checks |

## Error format

All errors return `{"detail": "<human-readable message>"}`. Validation
failures return `422` with a friendly field message; authorization failures
return `403`; ownership misses return `404` (no data leakage); unexpected
errors return `500` with a generic message (no stack traces).
