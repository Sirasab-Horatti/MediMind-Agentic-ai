# MediMind 13.7 - Final Report

## Root cause of missing disease predictions

The 13.0 gate intentionally stopped treating the ML top class as a diagnosis.
A condition can be named only from a positive test, an approved rule, or a
reviewed profile pattern. The live database has 0 approved rules and 0
approved profiles, so the gate abstains. In addition, extracted laboratory
values were displayed but never entered the evidence engine. 13.7 fixes the
laboratory gap and keeps the approval requirement.

## Prediction architecture

1. ML model generates ranked disease candidates (never shown directly).
2. Knowledge base matches reported symptoms, risk factors, exposures,
   duration, tests and laboratory findings.
3. `evidence_reasoning` scores candidates, records supporting and
   contradicting findings, and decides whether a leading candidate is
   separable.
4. `assessment_gate` is the only patient-facing authorization point. Routes:
   reported test/abnormal laboratory value, approved discriminating rules, or
   reviewed profile pattern with independent corroboration.
5. `condition_consideration` turns an authorized condition into qualitative
   evidence strength, drivers, alternatives and a no-probability note.
6. `patient_guidance` and `AssessmentResult.jsx` present the result in the
   required order.

## Files changed

See `docs/version-13.7.md`.

## Database changes

None. No profile or rule was auto-approved, edited or deleted.

- 50 disease profiles: 50 `PENDING_REVIEW`, 0 approved.
- 244 discriminating rules pending, 1 retired, 0 approved.
- 0 profiles missing cited sources; 37 profiles have no laboratory finding.
- A read-only review package was generated at
  `docs/clinical-review-package-13.7.md`.

## Evaluation results (synthetic, 220 scenarios, simulated approval)

| Metric | Value |
|---|---|
| Macro precision | 0.6364 |
| Macro recall | 0.6364 |
| Sensitivity | 0.6250 |
| Specificity | 0.8649 |
| Abstention quality | 0.8649 |
| Emergency detection | 1.0000 |
| Evidence traceability | 1.0000 |
| Candidate generation coverage | 1.0000 |
| Unauthorized disease-name exposure | 0 |
| Same condition named after negative test | 0 |

Regression cases:

- Case A (fever + headache only): 10/10 no unsupported malaria/dengue.
- Case B (HbA1c + fasting glucose + thirst + urination): 10/10 diabetes
  consideration.
- Case C (chest pain + troponin + urgent): 10/10 urgent with supported
  ischaemic heart disease.
- Case D (urgent, no cause evidence): 20/20 urgent with no fabricated
  disease.
- Case E (conflicting/normal laboratory values): 20/20 no unsupported
  conclusion.

## False-positive and false-negative analysis

- False positives: 20, all "abdominal pain + nausea -> acute appendicitis"
  under simulated approval of a rule. This is a plausible consideration, not
  an unauthorized name; with live pending rules it does not appear. It does
  show that common presentations can still reach the profile route when a
  rule is approved, so reviewers should scrutinise abdominal-pain rules.
- False negatives: 27. Most are respiratory cases where two or more
  conditions (influenza, acute tonsillitis) fit equally and the gate
  deliberately abstains. The expected condition was present in the candidate
  list in 100% of expected cases (candidate generation coverage 1.0), so the
  loss is in authorization, not candidate generation.
- No same-condition name followed a negative test result.

## Confidence

The ML model is a candidate generator, not a calibrated diagnostic. The 13.6
group-aware audit reported ECE 0.1152, Brier 0.0488, accuracy 0.9865. That is
not sufficient for a patient-facing percentage, so MediMind shows
Strong / Moderate / Limited / Insufficient supporting evidence and states
that no percentage is shown.

## Browser verification

Verified in a real Chromium browser against the running Vite app:

- Mild / low concern: green ring, no condition.
- More information needed: blue ring, no condition.
- Possible condition: "POSSIBLE CONDITION", "Type 2 diabetes mellitus",
  "Evidence strength: Strong supporting evidence", confidence note and
  assessment status.
- Urgent: red emergency banner first, urgent instructions.
- Urgent with supported cause: emergency banner first, then "Ischaemic heart
  disease" as a possible condition; urgency unchanged.

The result JSON for the possible/urgent-condition states came from a
throwaway database copy with simulated approvals; the live database was not
modified. Screenshots are in `docs/screenshots/13.7-*.png`.

## Checks run

- Frontend production build: exit 0 (`Prediction` 39.16 kB, `index` 282.40 kB).
- Backend targeted suite (assessment_130, visual_assessment_135,
  patient_guidance_134): 43 passed.
- Evaluation harness: 220 scenarios, exit 0.
- Clinical review package export: read-only, exit 0.

## Remaining limitations

- Live data still has no approved profiles/rules, so live patients see the
  assessment status and an honest abstention, not a disease name.
- Synthetic evaluation is not clinical validation or real-world prevalence.
- 37 profiles have no laboratory finding; report-based prediction is limited
  for those conditions.
- Troponin interpretation is assay-dependent; an explicit abnormal flag or a
  stored band is required. A single value is never diagnostic.
- Respiratory differentials often abstain because the knowledge base cannot
  separate them.
- No screen-reader or physical-device pass was performed.

## Clinical review requirements

A qualified clinician must review each condition profile, symptom
relationship, discriminating rule, laboratory finding and cited source before
approval. High-priority conditions and their missing evidence are listed in
`docs/clinical-review-package-13.7.md`. Until approval, the gate keeps those
conditions out of patient-facing evidence.
