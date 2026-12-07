# MediMind — Database

Default engine: **SQLite** (`medimind.db` at the project root). Configure a
production database via `DATABASE_URL` in `backend/.env`:

```
mysql+pymysql://user:password@localhost:3306/medimind
postgresql+psycopg://user:password@localhost:5432/medimind
```

Tables are created at startup by `init_db()` (`Base.metadata.create_all`),
followed by `run_safe_migrations()` which adds 4.0 columns to pre-existing
3.0 databases via `ALTER TABLE ... ADD COLUMN` with defaults — **existing
rows and data are never dropped or rewritten**, and the migration is
idempotent.

## Schema overview (12 tables + 6.0/6.5/7.0/8.0 additions)

```
users ──< symptoms ──< predictions ──< reports
  │           │             │
  │           │             ├──< doctor_notes (> users as doctor)
  │           │             └──< alerts (also ← monitoring_records)
  │           └──< monitoring_records
  ├──< doctor_assignments (> users as doctor)
  ├──< audit_logs          (SET NULL — log survives user deletion)
  ├──< feedback            (SET NULL)
  └──< model_versions      (platform-level registry)
```

---

## users

| Column | Type | Notes |
|---|---|---|
| id | INTEGER PK | autoincrement |
| name | VARCHAR(120) | |
| email | VARCHAR(255) | unique, indexed |
| password_hash | VARCHAR(255) | bcrypt — never plaintext |
| **role** | VARCHAR(20) | PATIENT (default) / DOCTOR / ADMIN, indexed |
| age | INTEGER | nullable, optional profile field |
| gender | VARCHAR(20) | nullable |
| created_at | DATETIME(tz) | default now (UTC) |

## symptoms

| Column | Type | Notes |
|---|---|---|
| id | INTEGER PK | |
| user_id | FK → users.id | CASCADE, indexed |
| symptom_text | TEXT | raw user description |
| extracted_symptoms | TEXT | JSON array of dataset terms |
| duration | VARCHAR(120) | nullable |
| severity | VARCHAR(20) | nullable |
| created_at | DATETIME(tz) | |

## predictions

| Column | Type | Notes |
|---|---|---|
| id | INTEGER PK | |
| user_id | FK → users.id | CASCADE, indexed |
| symptom_record_id | FK → symptoms.id | CASCADE, indexed |
| predicted_condition | VARCHAR(150) | model output (immutable to doctors) |
| confidence | FLOAT | probability or NULL |
| alternatives | TEXT | JSON array of {condition, probability} |
| model_name | VARCHAR(80) | e.g. `logistic_regression` |
| **review_status** | VARCHAR(20) | PENDING (default) / REVIEWED / FLAGGED |
| **reviewed_by** | FK → users.id | SET NULL; the doctor who reviewed |
| **reviewed_at** | DATETIME(tz) | nullable |
| created_at | DATETIME(tz) | |

## reports

| Column | Type | Notes |
|---|---|---|
| id | INTEGER PK | |
| user_id | FK → users.id | CASCADE, indexed |
| prediction_id | FK → predictions.id | CASCADE, indexed |
| report_content | TEXT | JSON snapshot: patient, assessment, prediction, explanation, agent trail, monitoring, alerts, doctor review, model version, report id, disclaimer |
| created_at | DATETIME(tz) | |

## monitoring_records *(new in 4.0)*

Patient-entered observations. There is **no** device/IoT source; every value
is manual.

| Column | Type | Notes |
|---|---|---|
| id | INTEGER PK | |
| user_id | FK → users.id | CASCADE, indexed |
| symptom_note | TEXT | nullable free text |
| severity | VARCHAR(20) | mild / moderate / severe, nullable |
| duration | VARCHAR(120) | nullable |
| temperature_c | FLOAT | nullable (input range 30–45) |
| heart_rate | INTEGER | nullable (25–250) |
| systolic_bp / diastolic_bp | INTEGER | nullable (50–260 / 30–160) |
| blood_glucose | FLOAT | nullable (20–600) |
| agent_status | VARCHAR(20) | OK / ATTENTION / URGENT (Monitoring Agent verdict) |
| agent_notes | TEXT | rule explanations, nullable |
| created_at | DATETIME(tz) | |

## alerts *(new in 4.0)*

| Column | Type | Notes |
|---|---|---|
| id | INTEGER PK | |
| patient_id | FK → users.id | CASCADE, indexed |
| alert_type | VARCHAR(30) | emergency / abnormal / follow_up / assessment_review / monitoring_concern / system |
| severity | VARCHAR(20) | critical / high / medium / low |
| title | VARCHAR(160) | |
| message | TEXT | safe, non-diagnostic guidance |
| source | VARCHAR(40) | e.g. monitoring_agent / system |
| status | VARCHAR(20) | UNREAD (default) / READ / ACKNOWLEDGED / RESOLVED |
| acknowledged_at / resolved_at | DATETIME(tz) | nullable |
| monitoring_record_id | FK → monitoring_records.id | SET NULL |
| prediction_id | FK → predictions.id | SET NULL |
| created_at | DATETIME(tz) | indexed |

## doctor_notes *(new in 4.0)*

| Column | Type | Notes |
|---|---|---|
| id | INTEGER PK | |
| doctor_id | FK → users.id | CASCADE, indexed |
| patient_id | FK → users.id | CASCADE, indexed |
| prediction_id | FK → predictions.id | CASCADE, nullable |
| note_type | VARCHAR(30) | clinical_review / follow_up |
| note_text | TEXT | professional note (separate from AI output) |
| created_at | DATETIME(tz) | |

## doctor_assignments *(new in 4.0)*

The authorization backbone for doctor access — doctors see only assigned
patients.

| Column | Type | Notes |
|---|---|---|
| id | INTEGER PK | |
| doctor_id | FK → users.id | CASCADE, indexed |
| patient_id | FK → users.id | CASCADE, indexed |
| created_by | FK → users.id | SET NULL (admin who granted) |
| created_at | DATETIME(tz) | |
| *unique* | (doctor_id, patient_id) | no duplicate authorizations |

## audit_logs *(new in 4.0)*

| Column | Type | Notes |
|---|---|---|
| id | INTEGER PK | |
| user_id | FK → users.id | **SET NULL** — entries survive account deletion |
| user_email / user_role | VARCHAR | denormalized actor info |
| action | VARCHAR(60) | login, login_failed, role_change, doctor_patient_access, … |
| resource_type / resource_id | VARCHAR(40) | what was acted on |
| ip_address | VARCHAR(64) | best-effort, proxy-aware |
| metadata | TEXT | sanitized JSON — **never** passwords/tokens |
| timestamp | DATETIME(tz) | indexed |

## feedback *(new in 4.0)*

| Column | Type | Notes |
|---|---|---|
| id | INTEGER PK | |
| user_id | FK → users.id | SET NULL |
| prediction_id | FK → predictions.id | SET NULL |
| rating | VARCHAR(20) | HELPFUL / NOT_HELPFUL / INCORRECT / OTHER |
| comment | TEXT | optional |
| created_at | DATETIME(tz) | |

Feedback is review data only — never used to auto-retrain the model.

## model_versions *(new in 4.0)*

| Column | Type | Notes |
|---|---|---|
| id | INTEGER PK | |
| version | VARCHAR(60) | indexed |
| algorithm | VARCHAR(80) | |
| dataset_version / feature_version | VARCHAR(120) | provenance |
| metrics_json | TEXT | metrics snapshot at registration |
| status | VARCHAR(20) | ACTIVE / CANDIDATE / RETIRED |
| created_at | DATETIME(tz) | |

Registry only — the deployed model is never switched automatically.

---

## medical_reports / evidence_sources *(new in 6.0)*

`medical_reports` — uploaded specialist documents: report metadata
(`report_type`, sanitized `file_name`, opaque `stored_name`, `file_type`,
`file_size`, `report_date`, `uploaded_at`), lifecycle statuses (`status`,
`processing_status`, `extraction_status`, `specialist_status`), bounded
extraction (`extracted_text`, `extracted_data` JSON), specialized analysis
(`analysis_json` JSON: findings / explanations / suggestions / comparison),
`processing_error`, `processing_ms` and doctor review columns
(`review_status` / `reviewed_by` / `reviewed_at` / `review_notes`). The
original document lives OUTSIDE the DB under
`uploads/medical_reports/{user_id}/<uuid>.<ext>`; the row stores only
metadata + structured JSON.

`evidence_sources` — the Medical Evidence Library (source_key unique,
organization, document_title, version, section, url, specialty) cited by
rule findings.

6.0 also adds nullable `alerts.medical_report_id` and
`monitoring_records.medical_report_id` (SET NULL) linking report-sourced
alerts and monitoring records to their originating report; both are added
idempotently by `run_safe_migrations()`.

## MediMind 8.0 — clinical data layer

New tables (all created by `create_all`; backfilled idempotently by
`backend/database/migrations_8.py`):

* **Catalogs**: `specialties` (CARDIAC + DIABETES ACTIVE as of 8.5; others
  PLANNED until real
  analyzers exist), `clinical_parameters`, `symptom_dictionary`,
  `clinical_rules` (versioned thresholds with guideline sources), `datasets`.
* **Clinical structure**: `patient_profiles`, `medical_history`,
  `symptom_occurrences`, `report_sections`, `report_observations`,
  `clinical_measurements` (time-series), `knowledge_documents`,
  `knowledge_chunks`, `prediction_evidence`, `prediction_context`.
* **Column migrations (ADD COLUMN only)**:
  `medical_reports.file_hash` (SHA-256 duplicate detection) + `.deleted_at`
  (soft delete), `alerts.source_record_id/rule_code/rule_version`,
  `predictions.model_version_id`, `model_versions.model_name/dataset_id/
  training_date/artifact_path`.
* **Query service**: `backend/services/clinical_history.py`
  (latest/previous/history/compare/timeline/repeats + ClinicalQueryService).
* **APIs**: `/clinical/patient/{id}/history|observations|measurements|
  trends|specialties|symptoms|timeline`, `/clinical/search`,
  `/clinical/reports/{id}/observations|history`, `/admin/data-quality`.
* **Engine**: PostgreSQL-preferred (env `DATABASE_URL`), pooled connections,
  SQLite dev fallback with FK/WAL pragmas.

Full field reference: **docs/data-dictionary.md**.

## Indexes

Column indexes on every FK, plus composites for common queries:

* `ix_symptoms_user_created`, `ix_predictions_user_created`, `ix_reports_user_created`
* `ix_audit_user_timestamp (user_id, timestamp)`
* `ix_doctor_notes_patient (patient_id, created_at)`
* unique `uq_doctor_patient` on assignments
* 8.0: `ix_measurements_patient_param_time (patient_id, parameter_code,
  observed_at)`, `ix_observations_patient_specialty`, `ix_history_patient_category`,
  `ix_occurrences_patient_symptom`, `ix_alerts_patient_created`

## 9.0 knowledge tables

MediMind 9.0 adds the global clinical knowledge layer (see
[clinical-knowledge.md](clinical-knowledge.md)) — all seeded idempotently by
`seed_clinical_knowledge()` during `init_db()` (runs after `seed_catalogs`
so reference ranges attach to catalog parameters):

* `clinical_sources` — source registry with authority tier (1 WHO/national →
  4 academic-hospital education), jurisdiction, status lifecycle
  (NEW→QUALITY_CHECK→REVIEW_REQUIRED→APPROVED→ACTIVE→OUTDATED/RETIRED) and
  transparent quality components (source_quality, evidence_completeness,
  freshness, applicability, verification_status).
* `source_versions` — immutable version history (rows never deleted);
  unique (source_id, version).
* `hospital_knowledge` — Leading Medical Center Knowledge Registry
  (supplementary education only).
* `diseases` — controlled disease master (canonical name unique, ICD-11 code,
  specialty FK, 11-language `aliases_json`).
* `disease_codes` — classification backbone; unique (code_system, code).
* `disease_symptoms`, `disease_risk_factors`, `disease_findings`,
  `disease_tests`, `disease_complications`, `disease_differentials`,
  `disease_guidelines`, `disease_evidence`, `disease_specialties` — every
  relationship cites `source_id` + `source_version` (unique constraints make
  seeding idempotent).
* `clinical_red_flags` — safe action vocabulary (URGENT_REVIEW /
  EMERGENCY_CARE / PROMPT_PROFESSIONAL_REVIEW), jurisdiction-scoped.
* `clinical_reference_ranges` — context-specific ranges (population, age,
  sex, pregnancy, jurisdiction, effective/retired); no universal ranges.
* `population_health_statistics` — WHO GHO values with methodology notes,
  always presented as POPULATION STATISTICS (never personal risk).
* `guideline_conflicts` — documented differences between guideline sources
  with resolution status; guidance is disclosed, never merged.
* `clinical_recommendations` + `recommendation_evidence` — persisted
  assessment output and its per-recommendation evidence chain
  (PATIENT_DATA / REPORT_DATA / MEASUREMENT / CLINICAL_RULE /
  DISEASE_KNOWLEDGE / EVIDENCE_SOURCE / MODEL); user/prediction FKs are
  SET NULL so aggregate value survives account deletion.
* `recommendation_reviews` — doctor verdicts (AGREE/DISAGREE/MODIFY/ADD_NOTE)
  on stored recommendations; never used for automatic retraining.
* `ingestion_documents` — ingestion pipeline records with approval-chain
  status; admins approve/retire, never silently edit documents.
* `evaluation_runs`, `clinical_evaluation_cases` — per-capability metrics
  (never combined into one accuracy number) and curated
  TRAIN/VALIDATION/TEST cases.
* `clinical_parameters` gained `allowed_units_json`, `reference_context`,
  `source_id`, `source_version` via safe ADD COLUMN migrations.

The pre-9.0 database backup is `medimind_backup_pre90.db`; migrations are
additive and the seed is idempotent (a second run performs zero inserts).

## Integrity & privacy rules

* Child data cascades from `users`; audit logs and feedback survive deletion (SET NULL).
* Every personal-data query filters by the token-resolved `user_id`.
* Only safe schemas (`UserOut`, etc. — never `password_hash`) are serialized.
* Migration path: `run_safe_migrations()` backfilled `users.role='PATIENT'`
  and review columns onto existing 3.0 databases with zero data loss.
