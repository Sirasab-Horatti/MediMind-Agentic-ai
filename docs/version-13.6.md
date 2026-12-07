# MediMind 13.6 - Intelligent Disease Prediction & Confidence-Based Results

## Summary

MediMind 13.6 integrates authorized disease considerations into the existing
circular result indicator. The ML model remains an internal candidate
generator only; the clinical assessment gate still decides whether any
condition name may be shown to a patient. Evidence strength is qualitative
(Strong / Limited / Insufficient), never a percentage.

## What changed

- `backend/services/condition_consideration.py` (new): builds the
  patient-facing condition consideration block (evidence strength, why
  considered, alternatives, caveat). Qualitative only.
- `backend/services/assessment_gate.py`: condition is now attached whenever
  the gate authorizes it, including on `EMERGENCY` results (as a possibility,
  never reducing urgency). Added `condition_consideration` to the gate output.
  Engine version `assessment-gate-13.6`.
- `backend/services/patient_guidance.py`: guidance now carries
  `condition_consideration`. Engine version `patient-guidance-13.6`.
- `backend/services/assessment_workflow.py`: engine version
  `assessment-workflow-13.6`.
- `frontend/src/components/AssessmentResult.jsx`: circle shows "Possible
  condition", name, assessment status, evidence-strength label and caveat;
  new "Why this condition was considered" section.
- `frontend/src/index.css`: `mm-condition-hero`, `mm-evidence-strength` styles.

## What did not change

- The clinical assessment gate's authorization routes (reported test,
  approved rule, reviewed profile pattern) are unchanged. Pending rules and
  profiles still cannot authorize a condition.
- Emergency screening, follow-up engine, medicine safety, auth, RBAC, audit.
- No ML confidence percentage is shown to patients (ECE 0.1152 on a
  group-aware split; softmax confidence not clinically validated).

## Confidence

- ML model: logistic regression, 98.0% random-split accuracy, but symptom
  sets are generated from disease signatures (leakage risk).
- Group-aware split: accuracy 0.9865, macro F1 0.9864, Brier 0.0488,
  ECE 0.1152. Confidence is not calibrated for patient-facing use.
- MediMind therefore displays "Strong / Limited / Insufficient supporting
  evidence" instead of a percentage.

## Live data status

All 50 disease profiles and 244 discriminators remain `PENDING_REVIEW` in
the live database. No profile or rule was auto-approved. Disease names
therefore do not appear in the live app until a verified clinician reviews
them through the existing clinical review console. The display path is
verified in tests using a reviewer-approved fixture database.
