# MediMind 9.1 — Disease Intelligence, Differential Assessment & Report Linking

This layer **extends** MediMind 9.0. It does not rebuild the platform, remove
features, duplicate a database or change the existing ML prediction contract.
Everything below composes existing pieces:

```
5.0 multilingual NLP  ->  9.1 symptom normalizer (variants, typos, negation)
  -> provenanced disease knowledge (disease_symptoms / disease_findings)
  -> authorized patient context (age/sex/history/labs) — only if supplied
  -> existing ML artifact (top-k, shown separately)
  -> deterministic red-flag engine (never model-dependent)
  -> existing 9.0 recommendation engine (safe categories + evidence)
```

Output is always a **ranked list of possible considerations**, never a
diagnosis. Ranking scores are explicitly **not** clinical probabilities.

---

## 1. API

All endpoints require authentication. Patient/report context is authorized
with the same rules as the 8.0 clinical layer (self, assigned doctor, admin).
Every call writes an audit entry containing metadata only — never symptom
text, values or tokens.

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/clinical/differential/assess` | Text/canonical symptoms + optional age, sex, duration, severity, history, labs, patient/report context → ranked considerations, red flags, missing information, evidence, limitations, model metadata |
| GET | `/clinical/diseases/{id}/knowledge` | Full knowledge model: symptoms, risk factors, findings, investigations, causes, prevention, monitoring, red-flag summaries, differentials — each with source provenance |
| GET | `/clinical/red-flags/rules` | Read-only catalogue of deterministic combination rules + count of persisted 9.0 flags |
| GET | `/clinical/report-integration/types` | Which report types have real analyzers vs knowledge linking only |
| POST | `/clinical/report-integration/analyze` | Extracted observations (or an authorized stored report) → disease-knowledge links, verbatim values, unmapped parameters, context-aware reference comparison |

New audit actions: `differential_assessed`, `report_knowledge_linked`.

### Response shape (differential)

`recognized_symptoms` (canonical, variants, negated, raw text preserved,
language), `possible_conditions` (supporting symptoms, relationship types,
`knowledge_relevance`, `context_support`, `model_confidence`,
`ranking_score`, matched risk factors, documented lab findings, missing
information, distinguishing features, investigations to discuss,
`why_it_appeared`, `evidence_sources`), `red_flags`, `urgent_warning`,
`missing_information`, `questions_to_ask`, `context_used`, `model`,
`limitations`, `engine_version`, `disclaimer`.

---

## 2. Database changes

Backup taken before any migration:
`medimind_backup_phase1_20261122_101915.db`.

**Nullable columns added via safe `ADD COLUMN` migrations** (no table was
dropped, no row rewritten):

- `diseases.causes_json`, `diseases.prevention_json`, `diseases.monitoring_json`,
  `diseases.red_flags_json`
- `symptom_dictionary.common_names_json`, `medical_term`,
  `misspellings_json`, `body_system`, `body_location`, `severity_hint`,
  `duration_hint`, `frequency_hint`, `related_json`, `red_flag`

Existing relationship tables (`disease_symptoms`, `disease_risk_factors`,
`disease_findings`, `disease_tests`, `disease_complications`,
`disease_differentials`, `disease_evidence`, `clinical_red_flags`,
`clinical_parameters`, `clinical_reference_ranges`) were **reused**, never
duplicated.

**Seeded expansion** (`seed_clinical_expansion`, idempotent — a second run
inserts zero rows):

| Item | Added | Total now |
| --- | --- | --- |
| Diseases | 25 | 35 |
| Disease–symptom links | 176 | 223 |
| Clinical sources | 20 | 41 |
| Risk factors | 95 | 136 |
| Investigations | 68 | 91 |
| Clinical findings | 12 (report layer) | 33 |
| Complications | 72 | 103 |
| Differentials | 36 | 38 |
| Guidelines | 25 | (per curated disease) |
| Red flags (persisted) | — | 28 active |
| Evidence links | 40 | 40 |
| Parameters | 16 | 34 |
| Reference bands | 2 | 20 |

The seeder reported 30 flag insertions on the first run while the live table
holds 28 active rows; both figures are reported as observed rather than
reconciled by assumption. Re-running the seeder inserts nothing, so the
state is stable and repeatable.

New disease coverage spans cardiovascular, respiratory, neurological, renal,
hepatic, endocrine, gastrointestinal, haematological and infectious
categories, plus dermatology, musculoskeletal and mental health. Every new
disease carries a source key from the curated registry (WHO, ICMR, ADA, ESC,
ACC/AHA, KDIGO, GINA, GOLD, ACG, AASLD, ATA, NICE, ILAE, ACR, NIDDK, IDSA,
CDC and peer-reviewed education sources).

Current coverage and every gap are listed in
[`docs/database-audit.md`](database-audit.md), generated read-only from the
live database by `tools/audit_knowledge_db.py`.

**Known knowledge gaps (reported, not fabricated):**

- 4 diseases (acne vulgaris, allergic rhinitis, gastritis, osteoarthritis)
  have no condition-specific red-flag summary in the curated set. They remain
  empty rather than filled with generic text.
- 33 of the dataset's 66 labels resolve to a curated disease by explicit
  mapping/alias. The rest (e.g. appendicitis, malaria, common cold) are
  **not** guessed onto a curated disease.

---

## 3. Symptom recognition

`nlp/symptom_normalizer.py` adds, on top of the existing 5.0 extractor:

- curated phrase variants ("pain in the chest" → `chest pain`)
- explicit misspellings ("fevr", "cought", "cheast pane")
- conservative fuzzy correction (same-length phrases, ratio ≥ 0.87)
- negation windows ("no chest pain" excluded and reported as denied)
- Kannada/Hindi and the other supported languages via the existing 5.0
  dictionaries; Kannada inflected forms were added
  ("ಎದೆಯಲ್ಲಿ ನೋವು", "ಉಸಿರಾಟದ ತೊಂದರೆ")
- the original raw text is always preserved verbatim

Verified examples: `fevr and cought with cheast pane` →
`fever, cough, chest pain`; Kannada chest pain + breathing difficulty →
`chest pain, difficulty breathing`; `burning pain in upper abdomen` →
`upper abdominal pain`.

---

## 4. Red flags (independent of ML)

`backend/services/red_flag_engine.py` implements 13 deterministic
combination/crisis rules, for example:

- chest pain/tightness + breathing difficulty → EMERGENCY
- sudden weakness/facial drooping + speech difficulty → EMERGENCY
- severe breathlessness (only when severity is severe/critical) → EMERGENCY
- loss of consciousness → EMERGENCY
- swelling/rash + breathing difficulty → EMERGENCY
- severe headache + fever/confusion/vomiting → EMERGENCY
- fever + severe headache + confusion → EMERGENCY
- seizure + impaired consciousness → URGENT
- severe abdominal pain + tenderness/vomiting/fever → EMERGENCY
- severe flank pain + fever/vomiting → EMERGENCY
- jaundice + confusion → EMERGENCY
- blood in urine + severe flank pain/fever → URGENT
- explicit self-harm language → EMERGENCY (crisis wording with local services)

A single common symptom never escalates on its own. These rules run before
any model output and do not depend on it.

---

## 5. Report integration

`backend/services/report_disease_bridge.py` links **only values actually
extracted from a report**:

- values, units and reference text are preserved verbatim
- a comparator is shown only when a cited, context-matching band exists and
  units match exactly (no implicit conversion)
- unknown parameters are listed as `unmapped_parameters`
- unsupported report types return `supported: false` and perform no analysis

Supported now: CARDIAC and DIABETES have full specialty analyzers; CBC,
renal, liver, thyroid and general-lab reports link to provenanced knowledge
without claiming an analyzer that does not exist. Curated findings were added
for creatinine/eGFR/urine ACR (CKD), AST/bilirubin/albumin (hepatitis,
cirrhosis), LDL (IHD), random glucose (T2DM), free T4 (thyroid), WBC
(dengue) and the existing haemoglobin/platelets/TSH/HbA1c/troponin links.

---

## 6. Evaluation (identical conditions)

`ml/evaluation_suite.py` reproduces the deployed family and compares
candidates on the **same** stratified split
(`train_test_split(test_size=0.2, random_state=42, stratify=y)`), with the
same TF-IDF settings. Output: `ml/models/evaluation_suite.json`.

| Model | Accuracy | Macro F1 | Top-3 | ECE (top-1) |
| --- | --- | --- | --- | --- |
| Deployed artifact (as-is) | 0.9802 | 0.9805 | — | — |
| Baseline logistic regression (reproduction) | 0.9802 | 0.9805 | 1.0000 | 0.1119 |
| Balanced logistic regression | **0.9815** | **0.9818** | 1.0000 | 0.1120 |
| Calibrated linear SVC | 0.9799 | 0.9802 | 1.0000 | **0.0331** |
| SGD (log loss) | 0.9797 | 0.9801 | 1.0000 | 0.3294 |
| Complement naive Bayes | 0.9558 | 0.9556 | 0.9987 | 0.5224 |

Interpretation, without overclaiming:

- The reproduction matches the deployed artifact exactly, so the comparison
  is valid.
- Balanced LR is marginally better on this split (+0.0013 accuracy,
  +0.0013 macro F1) — not enough evidence to replace anything.
- Calibrated SVC keeps F1 but reduces ECE roughly 3.4×, which would make
  confidence values more honest. It is **not promoted**: one split, a
  synthetic/augmented dataset and no prospective validation.
- **Leakage warning:** 25 of 3,735 test rows (0.67 %) repeat an exact symptom
  string from training, and 3 duplicate rows exist inside the test split.
  Reported metrics are therefore optimistic.

**No model was promoted.** `promotion.promoted` is `false` in the report and
the deployed artifact is unchanged.

Dataset-label coverage: 33 of 66 labels resolve to a curated disease by
explicit mapping; 33 remain unresolved and are reported in the JSON.

---

## 7. Frontend

`frontend/src/components/DifferentialPanel.jsx`, rendered under the existing
result on the Prediction page, shows:

- recognized symptoms, denied symptoms and matched phrasing
- ranked possible conditions with supporting symptoms, `why it appeared`,
  missing common features, context risk factors and investigations to discuss
- warning indicators (urgent banner + rules)
- missing information and follow-up questions
- evidence sources with tier and link
- model name, engine version, collapsible limitations and the disclaimer

Existing pages, routes and visual language are unchanged; the panel is
additive and only loads when symptoms exist.

---

## 8. Verification performed

- `python -m py_compile` on every changed backend module — OK
- safe migrations + idempotent seed applied to the live DB (backup exists)
- `pytest tests/` — **445 passed** (405 existing + 40 new in
  `tests/test_disease_intelligence.py`)
- `npm run build` (frontend) — succeeded
- `ml/evaluation_suite.py` — completed; report written
- `tools/audit_knowledge_db.py` — audit written

**Not performed:** browser end-to-end clicking, visual review of the new
panel, external/prospective clinical validation, performance benchmarking of
the new endpoints. The specialty analyzers for CBC/renal/liver/thyroid were
not newly built — only their knowledge linking is supported.

---

## 9. Limitations

- Single synthetic/augmented dataset and a single random split; no external
  validation.
- Knowledge base is a controlled 35-disease set; absence of a condition in
  the ranking is not reassurance.
- Four curated diseases lack red-flag summaries (explicit gaps).
- Only two report types have full analyzers.
- Missing patient information is never imputed; the ranking reflects only
  what was supplied.
- Emergency rules are screening aids, not triage.
- A qualified healthcare professional remains responsible for diagnosis and
  treatment.
