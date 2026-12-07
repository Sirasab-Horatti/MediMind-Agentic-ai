# MediMind 8.0 — Clinical Data Dictionary

> Reference for the structured clinical data layer: every important field's
> meaning, unit, source, allowed values, privacy level and relationships.
> Pair with `docs/database.md` and `docs/medical-knowledge.md`.

## 1. Provenance vocabulary (§17)

Every clinical datum carries a `source`:

| Value | Meaning | Trusted as |
|---|---|---|
| `PATIENT_ENTERED` | typed/voiced by the patient | patient-reported only |
| `REPORT_EXTRACTED` | extracted from an uploaded document | faithful to the document |
| `DOCTOR_ENTERED` | written by a clinician | doctor-confirmed |
| `MONITORING_DEVICE` | device-derived (reserved; MediMind has no devices) | n/a |
| `AI_DERIVED` | computed/inferred by MediMind | NEVER an original measurement |

Rule (§5/§18/§48): patient-entered is never doctor-confirmed; AI-derived is
never presented as an observation; stored values are never overwritten with
interpretations.

## 2. Clinical observations — `report_observations`

One row per value extracted from an uploaded report (§9). Verbatim by design.

| Field | Meaning | Privacy |
|---|---|---|
| `report_id` → medical_reports | the source document | PHI, owner-scoped |
| `patient_id` → users | owner | PHI |
| `specialty_code` | CARDIAC / GENERAL_LAB | low |
| `parameter_code` → clinical_parameters | e.g. `qtc_ms` | low |
| `value_numeric` | parsed number (e.g. 410.0) | PHI |
| `value_text` | display form exactly as reported ("410") | PHI |
| `unit` | e.g. `ms`, `mg/dL` | low |
| `reference_text` | the report's own reference text, verbatim | PHI |
| `reference_low/high` | parsed bounds only when unambiguous | PHI |
| `status` | NORMAL / INFORMATION / REVIEW / URGENT — a rules LABEL, not a diagnosis | low |
| `source_text` | bounded source-document context | PHI |
| `extraction_confidence` | 0–1 extraction confidence | low |
| `observed_at` | report date (or upload time) | low |

Unique: one observation per (report, parameter). Sections live in
`report_sections` (report_id, section_code, title, order).

## 3. Time-series measurements — `clinical_measurements`

The longitudinal spine (§15). Query indexes:
`(patient_id, parameter_code, observed_at)`.

| Field | Meaning |
|---|---|
| `patient_id`, `parameter_code`, `observed_at` | who / what / when |
| `value_numeric`, `unit` | the value as recorded |
| `original_value`, `original_unit` | §10: as-reported originals, never discarded |
| `source` | provenance value from §1 above |
| `source_id`, `report_id`, `monitoring_record_id` | traceable origin |
| `deleted_at` | §34 soft delete (privacy horizon `CLINICAL_SOFT_DELETE_DAYS`) |

Feeds: latest / previous / history / trends / timeline queries and the
patient health graph (only when ≥ 2 real observations exist).

## 4. Catalogs

### `specialties` (§12)
`code` (CARDIAC…), `name`, `status` (`ACTIVE` only when analyzer + rules +
knowledge + tests exist; `PLANNED` otherwise), `description`.

### `clinical_parameters` (§11)
`code` (e.g. `qtc_ms`, `ldl_mg_dl`, `hba1c`), `name`, `specialty_code`,
`category` (ECG / ECHOCARDIOGRAM / CARDIAC_LABS / DIABETES), `default_unit`,
`description`, `active`. Diabetes-ready parameters are registered under the
PLANNED specialty — no values are fabricated for them.

### `symptom_dictionary` (§7)
`canonical_name` (dataset vocabulary, e.g. `stomach pain`), `language`,
`aliases_json` mapping language codes to recognized phrases
(`"hi": ["पेट दर्द"]`, `"kn": ["ಹೊಟ್ಟೆ ನೋವು"]`), `active`.

### `clinical_rules` (§27)
`specialty_code` + `rule_code` (e.g. `threshold.qtc_ms`) + `version`
(the guideline source key) + `description` + `source_key` +
`effective_date`/`retired_date`. Thresholds are never changed silently.

## 5. Longitudinal records

### `medical_history` (§5)
`patient_id`, `category` (condition/allergy/procedure/hospitalization/
family_history/medication/other — CHECK-constrained), `description`,
`start_date`, `end_date`, `status` (ACTIVE/RESOLVED/…), `source`
(provenance §1), `source_report_id`, `deleted_at`, timestamps.

### `symptom_occurrences` (§6)
`patient_id`, `canonical_symptom` (dictionary concept), `original_text`
(the patient's own words, preserved), `language`, `duration`, `severity`,
`negated`, `source`, `assessment_id` → predictions, `symptom_record_id` →
symptoms, `created_at`. Answers "how often has this patient reported X?"
as a fact — never a diagnosis.

### `patient_profiles` (§4)
1:1 with users; healthcare data only (DOB, sex, blood group, conditions,
allergies, medications, family history, lifestyle). Only explicitly
entered values are stored; authentication data stays in `users`.

## 6. Model & dataset lineage (§29/§30)

`datasets`: name + version (unique), source, record_count, features,
checksum. `model_versions`: model_name, version, algorithm, **dataset_id**,
training_date, feature_version, metrics_json, artifact_path, status.
Every `predictions.model_version_id` answers "which model produced this?".

`prediction_evidence` (§20): prediction_id, source_type
(ML_ALTERNATIVE / MEDICAL_REPORT / …), source_id, reason, relevance.
`prediction_context` (§21): prediction_id, report_id,
`use_medical_report` (explicit 6.0 consent), snapshot JSON, created_at.

## 7. Knowledge layer (§22/§23)

`knowledge_sources` (admin registry) → `knowledge_documents` (title,
version, published_on, url, content) → `knowledge_chunks` (section, text,
metadata_json + optional `embedding`, `embedding_model`,
`embedding_version`). Retrieval never loses source provenance.

## 8. Alerts provenance (§26)

`alerts` gained `source_record_id` (the monitoring/report row that raised
it), `rule_code` (e.g. `monitoring.monitoring_concern`,
`report.urgent_findings`), `rule_version`. Every alert is traceable to a
record AND a rule version.

## 9. Reports integrity (§32/§34)

`medical_reports.file_hash` (SHA-256) enables content-based duplicate
detection (never filename alone); `deleted_at` enables soft delete. The
data-quality engine (`/admin/data-quality`) flags duplicates, empty
structured reports, unmapped parameters, numeric/text mismatches,
future-dated rows and dangling references — never silently fixes values.

## 10. Who may read what (§43)

| Endpoint | Patient | Doctor | Admin |
|---|---|---|---|
| `/clinical/patient/{id}/*` | own id only | assigned patients only | any |
| `/clinical/reports/{id}/*` | owner only | — (via chart) | any |
| `/clinical/search` | own data | own scope | aggregate metadata only |
| `/admin/data-quality` | ✗ | ✗ | ✓ (audited) |
