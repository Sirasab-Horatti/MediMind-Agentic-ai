# MediMind 6.0 — Specialized Medical Report Intelligence

> **Disclaimer.** MediMind's report analysis is decision support built from
> the document the patient uploaded plus source-attributed reference
> information. It is never a diagnosis, never treatment advice, and never a
> replacement for a qualified healthcare professional.

MediMind 6.0 lets patients upload specialist documents (PDF, text, images),
classifies them, and — for **CARDIAC** reports — runs a fully implemented
specialized pipeline: structured extraction → rules/evidence analysis →
explanations → decision-support suggestions → comparison → monitoring/alerts
→ doctor review. The architecture is specialty-extensible; other specialties
honestly report "not yet available".

## 1. Architecture

```
upload (multipart) ──► validation (size, MIME sniffing) ──► secure storage
        │                    (backend/services/report_storage.py)
        ▼
document extraction ──► report-type classification
   (specialty_analyzers/document_extraction.py: pypdf, text; NO OCR in 6.0)
        ▼
SpecialtyReportAnalyzer registry (specialty_analyzers/__init__.py)
   ├─ CardiacReportAnalyzer   (implemented: ECG + echo + cardiac labs)
   ├─ DiabetesReportAnalyzer  (implemented 8.5: HbA1c + glucose + urine)
   └─ (Renal/Liver/CBC/…) → "not yet available" (honest)
        ▼
medical_rules/  (cardiac_rules.py thresholds + evidence.py source library)
        ▼
structured JSON (extracted_data, analysis_json) on the medical_reports row
        ▼
timeline events (computed) · monitoring record (report-sourced) · alerts
        ▼
patient UI (/medical-reports) · cardiac dashboard (/cardiac) · doctor review
        ▼
controlled report Q&A (/chat/report-question) + multilingual Listen
```

Key modules:

| Path | Role |
|---|---|
| `backend/services/report_storage.py` | opaque UUID names, per-user dirs outside the web root, magic-byte sniffing, safe delete |
| `specialty_analyzers/document_extraction.py` | bounded PDF/text extraction, keyword classification with a strong-signal guard, impression section capture |
| `specialty_analyzers/cardiac_report_analyzer.py` | `SpecialtyReportAnalyzer` implementation: extract / analyze / explain / generate_suggestions |
| `specialty_analyzers/__init__.py` | analyzer interface + registry; unimplemented specialties return `unavailable_specialty_result` |
| `medical_rules/base_rules.py` | Finding, severities, safe wording constants |
| `medical_rules/cardiac_rules.py` | configurable, source-attributed cardiac thresholds; impression/negation handling |
| `medical_rules/evidence.py` | Medical Evidence Library (10 curated sources) seeded into `evidence_sources` |
| `backend/routes/medical_reports.py` | REST API + pipeline orchestration + monitoring/alert side-effects |
| `backend/services/report_qa.py` | controlled report Q&A (intent → authorized retrieval → cited answer) |

## 2. Report types & statuses

Types: `CARDIAC`, `DIABETES` (both implemented), `RENAL`, `LIVER`, `CBC`,
`GENERAL_LAB`, `OTHER` (stored + classified; specialized analysis honestly
unavailable).

Overall status: `UPLOADED → PROCESSING → ANALYZED | REVIEW_REQUIRED | FAILED`.
Stage statuses: `processing_status`, `extraction_status` (`PENDING | DONE |
UNAVAILABLE | FAILED`) and `specialist_status` (`PENDING | COMPLETED |
NOT_AVAILABLE | FAILED`). Images get `extraction_status=UNAVAILABLE` with an
explicit explanation — the system never pretends to read scans.

## 3. Safety model

* Only fields **actually present** in the document are extracted; absent
  fields appear as "Not available in the uploaded report."
* Original value/unit/reference text is preserved verbatim; values are never
  silently converted (mmol/L lipid rows are stored but not compared against
  mg/dL thresholds).
* The physician **impression** is stored and displayed verbatim, labelled
  "Reported by the source document", separate from "MediMind explanation".
* Findings always carry: reason, severity (`normal | information | review |
  important_review | urgent`), evidence source key, recommended action.
* Risk flags map to conservative wording (`REVIEW` → "requires professional
  review"). `URGENT` shows the fixed emergency wording and raises a critical
  alert; the system never says "you definitely have…", never advises
  starting/stopping medication, and never diagnoses.
* Negation-aware impression scanning ("No ST elevation" is not flagged).

## 4. Evidence Library

Every rule cites a source key from `medical_rules/evidence.py` (AHA/ACC/HRS
ECG standardization, AHA/ACC/HFSA 2022 heart failure, ACC/AHA 2017 BP, NHLBI
ATP III lipids, ADA glucose criteria, ESC ACS 2023 troponin, ESC AF 2024,
ESC/EACTS valves 2021, EHRA QTc). Metadata is seeded into `evidence_sources`
(idempotent) and served at `GET /medical-reports/evidence`. The UI exposes it
via "Why am I seeing this?" / "Evidence source" controls.

## 5. Integrations (no duplicated records)

* **Health timeline** — events are *computed* from real `medical_reports`
  rows: `medical_report_uploaded`, `medical_report_analyzed`,
  `medical_report_finding`, `medical_report_reviewed`.
* **Monitoring** — one clearly-labelled report-sourced `MonitoringRecord` per
  cardiac OR diabetes report (HR/BP/glucose only, in known units; diabetes
  reports map fasting/random glucose onto `blood_glucose`), reviewed by the
  existing Monitoring Agent (deduplicated per report).
* **Alerts** — rule flags raise `medical_report_review` (medium/high) or
  emergency (critical) alerts linked via `alerts.medical_report_id`,
  deduplicated per report+type.
* **Assessment fusion** — `/prediction/predict` accepts
  `use_medical_report` (default **false**). With explicit consent,
  document-sourced values are returned as labelled context; the ML model
  input is never modified. Consent is audited (`medical_report_fusion`).

## 6. Privacy & security

* Files under `uploads/medical_reports/{user_id}/<uuid>.<ext>` (gitignored),
  outside any web root; original filenames sanitized for display only.
* Downloads/previews only via the authenticated endpoint (owner, assigned
  doctor, or admin) — never a public URL; `no-store` + `nosniff` headers.
* Audited actions: `medical_report_upload / view / access / download /
  delete / review / analyze / question / fusion`.
* Size limit (10 MB default) enforced before disk write; MIME decided by
  content sniffing, not client headers; delete removes the file first.
* No report content in logs or admin analytics (aggregate counts only).

## 7. API summary

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/medical-reports/specialties` | ✅ | capability matrix + format support |
| GET | `/medical-reports` | ✅ | own reports (filter `report_type`) |
| POST | `/medical-reports` | ✅ | multipart upload, full pipeline |
| GET | `/medical-reports/{id}` | owner/🩺/🛡️ | detail + analysis (audited) |
| GET | `/medical-reports/{id}/download` | owner/🩺/🛡️ | authorized original (`?inline=1` for preview) |
| DELETE | `/medical-reports/{id}` | 👤 owner | safe delete (file + row, audited) |
| GET | `/medical-reports/{id}/compare` | owner/🩺 | previous-vs-current comparison |
| GET | `/medical-reports/evidence` | ✅ | Medical Evidence Library |
| GET | `/medical-reports/admin/analytics` | 🛡️ | aggregate-only analytics |
| GET | `/doctor/medical-reports` | 🩺 | assigned patients' reports |
| PUT | `/doctor/medical-reports/{id}/review` | 🩺 | doctor review (notes + status) |
| POST | `/chat/report-question` | ✅/anon | controlled report Q&A with citations |

## 8. Frontend

* `/medical-reports` — drag-drop upload with real pipeline states, filters
  (All/Cardiac/Diabetes/Other), specialty hint, delete confirmation,
  dashboard links.
* `/medical-reports/:id` — spec section order: header → type/dates →
  processing status → extracted information (AI EXTRACTION) → key findings →
  explanation table → specialized suggestions (cardiac OR diabetes) →
  questions → alerts → doctor review (DOCTOR REVIEW) → authenticated
  original preview.
* `/cardiac` — cardiac reports, latest findings, trends (only from real
  history; explicit "No previous cardiac reports available for comparison"
  otherwise), open alerts, doctor reviews.
* `/diabetes` (8.5) — the diabetes counterpart: reports, latest findings,
  honest trends, open alerts, doctor reviews.
* `/diabetes/knowledge` (8.5) — ADA-cited education topics (HbA1c, glucose,
  urine findings, insulin); education never reads patient data.
* `/doctor/medical-reports` — review workspace with explicit AI EXTRACTION /
  AI EXPLANATION / DOCTOR REVIEW labelling.
* `/admin/report-analytics` — aggregate-only metrics.
* Assistant — report questions route to the controlled QA endpoint with
  evidence citations; voice commands "show my medical reports" /
  "cardiac dashboard" navigate via the existing voice grammar; explanations
  are readable via the existing AudioPlayerBar TTS in the selected language
  (medical values are never translated).

## 9. Testing

44 new tests (`tests/test_medical_reports.py`) on synthetic TEST DATA
fixtures: upload/validation (invalid, oversized, fake-extension, empty,
image honesty), ownership/RBAC, extraction (values, units, ranges,
impression, absent fields, classification guard), analysis (attribution,
flags, seven suggestion sections, longitudinal comparison 110→150 mg/dL),
medical-safety scans (forbidden phrases, safe urgent wording), timeline,
monitoring, alerts (review + critical), doctor review flow, audit entries,
Q&A (explain/meaning/changes/no-data/language) and fusion consent.
Full suite: **197 passed** (153 pre-existing kept green).

## 10. MediMind 8.5 — Diabetes Specialized Intelligence

Diabetes is the second fully implemented specialty, built on the same
extensible registry — no new tables, no new paradigms.

* **Analyzer** — `specialty_analyzers/diabetes_report_analyzer.py`
  (`DiabetesReportAnalyzer`, display name *Diabetology*): extract / analyze /
  explain / generate_suggestions, field-availability honesty, impression
  capture with negation and normality guards, urgent-care wording for DKA/
  hyperosmolar/critical impressions.
* **Classification guard** — DIABETES needs a strong diabetes-specific
  marker (HbA1c, fasting/random/post-meal glucose, urine ketones, fasting
  insulin, diabetes panel). Bare "glucose" or "diabetes" words are weak
  signals only and never classify on their own (mirrors the cardiac guard).
* **Extraction** — HbA1c (`%`), fasting/random/post-meal glucose, generic
  glucose (kept generic — never promoted to a variant), descriptive urine
  glucose/ketones, fasting insulin, lipid panel, BP. mmol/L values are
  stored verbatim and never compared to mg/dL thresholds (unit safety).
* **Rules** — `medical_rules/diabetes_rules.py` (rule version
  `diabetes-rules-8.5` on alerts; cardiac keeps `cardiac-rules-6.0`):
  ADA-attributed HbA1c/glucose thresholds, NHLBI ATP III lipids, ACC/AHA
  BP; urine positives flagged in the report's own words.
* **Evidence** — ADA source is now correctly typed for DIABETES; a dedicated
  lipids-in-diabetes source covers lipid rules inside diabetes panels.
* **Knowledge** — diabetes topics registered for `/diabetes/knowledge`; the
  knowledge retriever handles alphanumeric medical terms (`hba1c`) and
  diabetes term aliases are wired into report Q&A
  ("What is HbA1c?" works with the patient's own value).
* **Bridge** — report Q&A Path A admits every implemented specialty
  (cardiac OR diabetes reports both get grounded answers); timeline uses
  "Diabetes report" labels; monitoring records note "uploaded diabetes
  report"; the list endpoint returns `diabetes_count` next to
  `cardiac_count`.
* **Frontend** — `/diabetes` dashboard, `/diabetes/knowledge`, DIABETES
  filter + dashboard tiles in `/medical-reports`, diabetes-aware detail
  sections, nav entries and voice command ("show my diabetes dashboard").
* **Tests** — 38 new tests (`tests/test_diabetes_reports.py`):
  classification guard, extraction (values/units/ranges/urine/mmol),
  analysis + source attribution, longitudinal comparison (HbA1c 5.8→8.2),
  medical-safety scans, timeline/monitoring/alerts integration, doctor
  review, RBAC/audit, diabetes Q&A, fusion consent, knowledge topics.
  Full suite: **334 passed**.
