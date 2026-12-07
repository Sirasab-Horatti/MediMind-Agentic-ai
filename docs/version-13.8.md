# MediMind 13.8 — disease knowledge, prediction and review

13.8 expands the clinical knowledge database and makes the patient result show a
predicted disease by name when the existing clinical gate authorizes one. The
gate itself is unchanged in authority: no condition is named from unreviewed
knowledge.

## What changed

### Knowledge database

| Measure | Before 13.8 | After 13.8 |
| --- | --- | --- |
| Disease profiles | 50 | **76** (+26) |
| Symptom-disease relationships | 323 | **521** (+198) |
| Discrimination rules | 245 | **390** (389 pending, 1 retired) |
| Registered sources | 77 | **104** (+27) |
| Curated profile sections | 0 | **204** |

New profiles cover endocrinology (type 1 diabetes, DKA, hypoglycaemia, vitamin D
deficiency), cardiology (atrial fibrillation, pericarditis, DVT, pulmonary
embolism, pneumothorax), infectious disease (bacterial meningitis, scrub typhus,
leptospirosis), gastroenterology (pancreatitis, cholecystitis), nephrology (AKI,
pyelonephritis), neurology (TIA, tension-type headache), musculoskeletal (RA,
gout, mechanical low back pain) and dermatology (atopic dermatitis, urticaria,
tinea, cellulitis), plus acute otitis media.

Each new profile carries up to the 20 required fields. Completeness is measured
and stored per profile; the gaps are listed rather than filled with invented
text. 24 profiles have no verified ICD-11 code and record that gap instead of
guessing. The 13 codes introduced for 13.8 were verified against the WHO ICD-11
MMS/Reference Guide; pre-existing codes were not re-verified in this release.

### Symptom-disease relationships

Every stored relationship now carries:

- clinical significance (`HIGHLY_DISCRIMINATING`, `CHARACTERISTIC`, `COMMON`,
  `ASSOCIATED`, `POSSIBLE`, `CONTRADICTING`),
- direction (`SUPPORTS`, `WEAKENS`),
- stage (`EARLY`, `ESTABLISHED`, `ADVANCED`, `ANY`),
- evidence quality, review status, source and source date.

Common symptoms are counted as part of the documented picture, but conditions
are ranked by characteristic findings and specificity first. A curated
contradiction blocks a pattern rather than raising it.

### Prediction engine

- `clinical-intelligence-13.8`, `evidence-reasoning-13.8`,
  `assessment-gate-13.8`, `condition-consideration-13.8`,
  `patient-guidance-13.8`, `assessment-workflow-13.8`.
- A leading consideration now requires at least one **approved**
  discriminating rule. A specific-looking pattern alone stays a possible
  consideration.
- Direct investigation evidence (a reported positive test or abnormal value
  matching a documented finding) outranks a higher symptom-only score.
- Ranking prefers characteristic evidence over the volume of shared symptoms.
- Two candidates are treated as indistinguishable only when they match the
  same number of characteristic findings, have almost the same specificity and
  no distinguishing exposure or approved-rule margin.
- Knowledge corrections: glucose values no longer make type 1 diabetes or DKA
  "test-supported" (the criteria diagnose diabetes, not its type); DVT no
  longer lists breathlessness; pericarditis chest pain is characteristic, not
  highly discriminating; scrub typhus and leptospirosis no longer mark fever
  and headache as characteristic.

### Patient result

`AssessmentResult.jsx` now shows, in the main result card:

- **PREDICTED DISEASE** and the condition name,
- **confidence level** (strong / moderate / limited) with an explicit statement
  that no percentage is shown because the model is not calibrated,
- **other possible diseases** from the differential,
- a short **why** derived from the supporting findings,
- what remains uncertain (missing information, contradictions, alternatives).

When no condition is authorized it shows "No disease named" and says why.
Emergency warnings stay in a separate alert block.

### Patient-entered laboratory values

The history step accepts HbA1c (%), fasting/random glucose (mg/dL), haemoglobin
(g/dL) and troponin (ng/mL, with an explicit "flagged high" answer). Values are
validated against an allow-list, one unit and a plausibility window; anything
else is rejected and reported back, never converted. A confirmed report takes
precedence over a typed value for the same parameter.

### Clinician review

- `GET /admin/clinical-knowledge/review-packages` — worklist ordered by review
  priority.
- `GET /admin/clinical-knowledge/profiles/{id}/review-package` — profile,
  relationships, rules, findings, tests, sources, gaps, blockers and priority.
- `tools/clinical_review_package_138.py` exports
  `docs/clinical-review-package-13.8.json` and `.md`.
- Nothing is approved automatically. Approval still requires a verified
  DOCTOR account, a review note and at least one approved sourced rule.

## Current approval state (live database)

| Item | Approved | Pending |
| --- | --- | --- |
| Disease profiles | **0** | **76** |
| Discrimination rules | **0** | **389** (1 retired) |

This is the exact restriction on symptom-only prediction: the gate's
reviewed-profile route requires an APPROVED profile plus approved discriminating
rules, so a pattern of symptoms alone cannot name a disease until a clinician
approves that knowledge. Report-backed evidence (the test route) can still name
a condition without profile approval.
