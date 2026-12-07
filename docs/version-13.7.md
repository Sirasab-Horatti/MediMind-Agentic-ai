# MediMind 13.7 - Disease Prediction in the Patient Assessment

## Objective

Show the possible condition supported by the evidence, not only the
assessment status, while keeping the 13.0 clinical gate as the only
patient-facing authorization point.

## Root cause of missing disease predictions

1. MediMind 13.0 deliberately stopped using the ML model's top class as a
   diagnosis. A condition can now be named only through a reported positive
   test, an approved discriminating rule, or a reviewed profile pattern.
2. All 50 disease profiles and 244 discriminating rules are still
   `PENDING_REVIEW`, and 0 rules are approved. The gate therefore abstains on
   live data even when the model has a candidate.
3. MediMind 13.6 added the display block, but the live database had no
   approved evidence to display.
4. Laboratory values were shown in context but were not passed into the
   evidence engine, so report findings could not support a condition.

## What changed in 13.7

### Laboratory evidence path

- `backend/services/clinical_intelligence.py`: `_lab_matches` now records
  whether a reported value is abnormal, using the stored reference band or an
  explicit report flag. A value inside the band is a contradiction, never
  support. Lab findings are passed to the evidence engine as disease-specific
  evidence.
- `backend/services/evidence_reasoning.py`: accepts `lab_evidence`. An
  abnormal matching value sets diagnostic evidence and can make a condition
  test-supported; a normal matching value adds an evidence conflict.

### Evidence strength

- `backend/services/condition_consideration.py`: adds `Moderate supporting
  evidence`. Strong = positive test/abnormal lab or two approved rules;
  Moderate = one approved rule or a profile pattern with three or more
  characteristic findings; Limited = profile pattern with fewer findings;
  Insufficient = no authorization.
- Every strength includes a patient-facing meaning and an explicit note that
  no percentage is shown because the model is not clinically calibrated.

### Gate

- The reviewed-profile route no longer counts symptom duration or severity as
  independent corroboration. Two symptoms plus a duration can no longer name
  a condition.
- Policy text now states that abnormal matching laboratory values can
  authorize, and that duration alone and model confidence cannot.
- Emergency results still attach an authorized condition as a possibility,
  without changing the `EMERGENCY` status, message or instructions.

### Frontend

- `AssessmentResult.jsx`: prominent "POSSIBLE CONDITION" eyebrow, disease
  name, "Evidence strength" label and meaning, "Confidence" note, assessment
  status, and "Other possibilities considered". Emergency banner remains
  first.
- `index.css`: condition eyebrow, confidence note and status styles.
- Footer label updated to patient guidance 13.7.

## Evidence rules

- ML output is a candidate generator only. It is never the final diagnosis.
- Pending and rejected rules/profiles remain out of authoritative evidence.
- No percentage is fabricated. Model softmax confidence is not shown.
- Emergency detection is independent of condition identification.
- Missing values are never imputed.

## Database status (unchanged by this release)

- 50 disease profiles, all `PENDING_REVIEW`.
- 244 discriminating rules `PENDING_REVIEW`, 1 `RETIRED`, 0 approved.
- 0 profiles missing cited sources; 37 profiles have no laboratory finding.

## Files changed

- `backend/services/clinical_intelligence.py`
- `backend/services/evidence_reasoning.py`
- `backend/services/assessment_gate.py`
- `backend/services/condition_consideration.py`
- `backend/services/patient_guidance.py`
- `backend/services/assessment_workflow.py`
- `frontend/src/components/AssessmentResult.jsx`
- `frontend/src/index.css`
- `ml/disease_prediction_eval_137.py` (new)
- `tools/clinical_review_package_137.py` (new)
- `docs/clinical-review-package-13.7.json` / `.md` (new)
- `docs/disease-prediction-evaluation-13.7.md` (new)
- `docs/version-13.7.md`, `docs/final-report-13.7.md` (new)
