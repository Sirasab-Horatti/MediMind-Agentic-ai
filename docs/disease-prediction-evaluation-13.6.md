# MediMind 13.6 - Disease Prediction Evaluation

## Method

- 295 authored synthetic scenarios covering mild common symptoms, fever and
  headache, fever and joint pain, respiratory, digestive, similar
  presentations, multiple possible conditions, confirmed positive tests,
  negative tests, contradictory findings, missing information, emergency
  symptoms, children and older adults, relevant medical histories.
- Run against a throwaway copy of the database with all profiles and
  discriminators approved by a simulated reviewer.
- Metrics computed from the gate's final decision.

## Results

| Metric | Value |
|---|---|
| Scenarios | 295 |
| Macro precision | 0.5312 |
| Macro recall | 0.6250 |
| Macro F1 | 0.5500 |
| Sensitivity | 0.4167 |
| Specificity | 0.7447 |
| Abstention quality | 0.7447 |
| False disease-name exposure | 60 |
| Emergency detection | 1.0000 |
| Evidence traceability | 1.0000 |

## Confidence calibration (ML model)

| Metric | Value |
|---|---|
| Random split accuracy (leaky) | 0.9802 |
| Group-aware accuracy | 0.9865 |
| Group-aware macro F1 | 0.9864 |
| Brier score | 0.0488 |
| Expected calibration error | 0.1152 |

## Interpretation

- The ML model is a strong internal candidate generator but its softmax
  confidence is not calibrated for patient-facing use. MediMind shows a
  qualitative evidence-strength label instead of a percentage.
- Synthetic scenarios are not clinical validation; no clinical accuracy is
  claimed.
- Live data remains pending review, so no condition name appears in
  production until a clinician approves profiles/rules.
