# MediMind 9.0 — Global Clinical Knowledge, Disease Database & Evidence-Grounded Decision Support

MediMind 9.0 adds a structured, source-aware, versioned, multilingual,
evidence-grounded clinical knowledge layer on top of the existing 8.5
platform. It is an **incremental** upgrade: every 8.5 feature (cardiac +
diabetes specialties, report intelligence, monitoring, alerts, doctor
review, multilingual voice) is unchanged, and there is no parallel
medical system — the 9.0 layer *consumes* the same database.

The doctor remains the clinical decision-maker. MediMind never claims
guaranteed medical accuracy.

---

## 1. Source hierarchy (§1)

Every piece of clinical knowledge carries an explicit authority tier:

| Tier | Meaning | Examples (seeded) |
|---|---|---|
| 1 | Official / national / international | WHO, WHO ICD-11, WHO GHO, MoHFW NP-NCD, ICMR |
| 2 | Specialty professional organizations | ESH/ISH 2023, ACC/AHA 2017, ADA, AHA/ACC/HFSA 2022, ESC 2023, GINA 2024, KDIGO 2024, ICHD-3, EHRA 2020 |
| 3 | Peer-reviewed evidence | Ettehad et al., Lancet 2016 |
| 4 | Academic/tertiary centers (education-only) | Mayo Clinic, Johns Hopkins (patient education, terminology, supplementary context) |

Tier 1 outranks Tier 4. Hospital education pages are **never**
automatically equivalent to a formal guideline (`order_sources_by_authority`,
`TIER_PRIORITY` in `backend/database/tables.py`).

## 2. Source registry & governance (§2/§18/§21)

`clinical_sources` stores organization, country, source type (WHO /
GOVERNMENT / NATIONAL_GUIDELINE / SPECIALTY_SOCIETY / PEER_REVIEWED /
ACADEMIC_HOSPITAL / PATIENT_EDUCATION / STATISTICS / CLASSIFICATION),
tier, jurisdiction, status lifecycle, dates and version.

* **Status lifecycle**: `NEW → QUALITY_CHECK → REVIEW_REQUIRED → APPROVED
  → ACTIVE` (→ `OUTDATED`/`RETIRED`). New clinical guidance **never**
  becomes active automatically (§20). `source_governance.check_source_freshness`
  flags stale sources (config `SOURCE_FRESHNESS_DAYS`, default 730);
  historical rows are never deleted.
* **Versioning**: every approved/activated document appends a
  `source_versions` row (`register_source_version`); history is
  immutable and auditable.
* **Quality components** (§21) — transparent, metadata-derived, and
  explicitly **not** a "medical accuracy score": `source_quality`,
  `evidence_completeness`, `freshness`, `applicability`,
  `verification_status`.

## 3. Disease master & ICD-11 backbone (§4/§5/§6)

`diseases` holds a **controlled** seed batch (10 canonical entries:
essential hypertension BA00, type 2 diabetes 5A11, ischaemic heart
disease BA41, heart failure BAD0, asthma CA23, pneumonia CA40, CKD GB61,
iron-deficiency anaemia 3A00, migraine 8A80, pulmonary tuberculosis
1B10) with 11-language aliases, curated descriptions and the
`disease_codes` ICD-11 mapping table. Classification (ICD-11) is never
conflated with treatment guidance.

Provenanced relationship tables: `disease_symptoms` (COMMON /
ASSOCIATED / POSSIBLE / RED_FLAG_ASSOCIATION), `disease_risk_factors`
(categorised), `disease_findings`, `disease_tests`, `disease_complications`,
`clinical_red_flags`, `disease_differentials`, `disease_guidelines`,
`disease_evidence`, `disease_specialties`. Every relationship cites its
source; symptom → disease is always a set of **possible considerations**,
never `symptom = disease`.

## 4. Reference ranges & parameters (§11/§12)

`clinical_parameters` gained `allowed_units_json`, `reference_context`,
`source_id`, `source_version` (safe ALTER migrations). `clinical_reference_ranges`
are context-specific (population / age / sex / pregnancy / jurisdiction /
effective-retired dates) with a governing source. When no context row
matches, the engine honestly says: *"Context-specific reference
information may apply."* No universal ranges are pretended.

## 5. Recommendation engine (§13/§14/§15/§22/§45)

`backend/services/clinical_recommendation_engine.py` — `assess()`:

```
canonical symptoms (5.0 NLP path; text or voice)
  + patient age/sex context + authorized report context
  → disease knowledge retrieval (relevance-scored, provenanced)
  → red-flag evaluation (conservative phrase matcher)
  → differentials, missing information
  → safe recommendations + evidence chain (tier-ordered)
  → structured preliminary assessment (never a diagnosis)
```

Recommendation types are limited to EDUCATIONAL, MONITORING, FOLLOW_UP,
PROFESSIONAL_REVIEW, TEST_DISCUSSION, SPECIALIST_REFERRAL, URGENT_CARE —
no medication changes, no prescriptions, ever. Every recommendation
carries a reason, evidence chain, severity, jurisdiction and limitations
(§15), so "Why did MediMind recommend this?" is always answerable.

**Red flags** use the safe action vocabulary (URGENT_REVIEW /
EMERGENCY_CARE / PROMPT_PROFESSIONAL_REVIEW). The matcher is
conservative: a flag phrase must be fully contained in the reported
symptoms ("cough" alone never fires the TB haemoptysis flag; "blood in
cough" does; chest pain + cold sweat → EMERGENCY_CARE with India 108
mention in the urgent disclaimer).

**Conflicting guidelines** (§16) are never silently merged.
`guideline_conflicts` stores both sources, the difference and a
resolution status; the engine discloses the conflict and prefers the
guideline selected for the user's jurisdiction (default INDIA, §17) while
preserving the alternative. E.g. ACC/AHA 130/80 vs ESH/ISH 140/90 →
INDIA prefers 140/90, disclosure shown.

## 6. WHO integration (§3/§41)

`backend/services/population_health.py` fetches curated WHO Global Health
Observatory indicators (obesity, raised glucose, raised BP, NCD mortality)
into `population_health_statistics` with country/year/value/unit and
preserved methodology notes. Network failures degrade gracefully
(`ok | disabled | network_error | no_data`) — values are **never**
fabricated (§47). Stored statistics are always labelled **POPULATION
STATISTICS** with the warning that they are not personal risk (§41), and
are never used inside personal assessments (test-enforced).

## 7. Ingestion pipeline (§19/§20)

`backend/services/knowledge_ingestion.py`: fetch (2 MB cap) → parse
(html/pdf/text) → metadata extraction → checksum dedup → quality check
(metadata completeness, **not** accuracy) → store as `ingestion_documents`
with status **NEW** → admin approval chain → ACTIVE (version registered).
Admins approve/retire; they never silently edit source documents.
Copyright (§48): only metadata, structured facts and links are stored;
no wholesale scraping.

## 8. Semantic retrieval & evaluation (§43/§44/§25/§26)

`backend/services/semantic_retrieval.py` adds local hashed-trigram
embeddings (`hashed-trigram-v1`, 512-d, numpy) over the existing 7.0
keyword retriever — hybrid search keeps keyword behaviour (alpha 0.45).
`backend/services/clinical_evaluation.py` runs **per-capability**
evaluations (RED_FLAG_DETECTION, RECOMMENDATION_RETRIEVAL, keyword-vs-
hybrid retrieval) on curated `clinical_evaluation_cases`
(TRAIN/VALIDATION/TEST) and stores metrics separately in
`evaluation_runs`. Metrics are never merged into one "AI accuracy"
number; no improvement is claimed without measured results; when no
indexed content exists the run reports `no_cases` instead of inventing
numbers (§47).

## 9. APIs (§29/§30/§38)

All authenticated (RBAC: patient self / assigned doctor / admin), audited:

* `GET /clinical/diseases`, `/clinical/diseases/{id}` and sub-resources
  (`/symptoms`, `/risk-factors`, `/findings`, `/tests`, `/complications`,
  `/red-flags`, `/evidence`)
* `GET /clinical/diseases/search` — multilingual aliases (11 languages),
  ICD-11 codes, common names and tolerant misspellings (§42)
* `POST /clinical/recommendations/assess` — structured assessment (§30)
* `GET /clinical/recommendations/{id}`, `POST
  /clinical/recommendations/{id}/review` — doctor verdict
  AGREE/DISAGREE/MODIFY/ADD_NOTE (§35; never automatic retraining, §36)
* `GET /clinical/population-statistics`, `POST
  /admin/clinical-knowledge/who/sync`
* `/admin/clinical-knowledge*` — knowledge center: sources dashboard
  (tier-grouped, §39), diseases, rules, ranges, conflicts, pending
  reviews, outdated sources, knowledge-quality checks, approval-flow
  transitions, hospital registry (§40), maintenance refresh.

## 10. Multilingual & provenance UI (§33/§34/§32)

* §33: canonical concepts → localized explanation
  (`backend/services/multilingual_labels.py`). Codes, parameter names,
  values, units and source attributions are **never** translated.
  `response_language` on the assess endpoint returns localized labels
  alongside unchanged clinical identifiers.
* §34: `frontend/src/components/ProvenanceCards.jsx` renders "Why this
  recommendation?" / "Evidence used" with tier badges, source dates and
  jurisdiction on the assessment results page.
* §32: voice "why" questions ("Why is MediMind suggesting…?", "What are
  the possible causes?", Kannada/Hindi equivalents) route to the SAME
  stored recommendation + evidence rows — text and voice cannot diverge.

## 11. Data quality (§27)

`data_quality.run_data_quality_checks` now additionally flags: duplicate
diseases/sources, outdated guideline links, unprovenanced relationships,
unmapped ICD-11 codes, orphaned classification rows, invalid reference-
range units, and stored recommendations without an evidence chain (a
recommendation without provenance must not be treated as grounded).

## 12. Safety invariants (§23/§46/§47)

* The LLM is never the source of truth; structured DB + evidence +
  rules + patient-authorized data are. The AI may only summarise.
* Never: "you definitely have…", "start/stop this medicine…",
  "change the dose…", "ignore this symptom…".
* Always: "possible consideration", "based on the provided information",
  "discuss with a qualified healthcare professional"; emergencies →
  seek urgent professional care (India 108 in the urgent disclaimer).
* No fabricated prevalence, thresholds, citations or statistics; a
  missing source is reported as "No verified source is available for
  this item."
