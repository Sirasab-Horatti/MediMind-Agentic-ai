# MediMind 13.7 - Disease Prediction Evaluation

## Method

- 220 authored synthetic scenarios, each run through
  `clinical_intelligence.assess` and `assessment_gate.evaluate(final=True)`.
- A throwaway copy of the database with all profiles and discriminators
  approved by a simulated reviewer. The live database was not touched.
- Scenario groups: fever + headache only, infectious, respiratory, urinary,
  neurological, gastrointestinal, diabetes report values, cardiac report
  values, emergency without cause, contradictory laboratory values, ambiguous
  symptoms, missing information, children, older adults, and general report
  findings.
- Metrics are synthetic. They are not real-world clinical validation and do
  not represent disease prevalence.

## Results

| Metric | Value |
|---|---|
| Scenarios | 220 |
| True positives | 45 |
| False positives | 20 |
| False negatives | 27 |
| True negatives | 128 |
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

## Regression cases

| Case | Description | Result |
|---|---|---|
| A | Fever + headache only | 10/10 no unsupported malaria/dengue |
| B | HbA1c 8.2%, fasting glucose 168 mg/dL, thirst, urination | 10/10 diabetes |
| C | Chest pain, troponin 2.4 ng/mL flagged abnormal | 10/10 urgent + ischaemic heart disease |
| D | Urgent symptoms without cause evidence | 20/20 urgent, no disease |
| E | Normal/conflicting laboratory values | 20/20 no unsupported conclusion |

## False positives

All 20 are "abdominal pain + nausea -> acute appendicitis" when a
symptom-based discriminating rule is approved. The gate's reviewed-profile
route authorized it because the profile was approved and two characteristic
findings plus an approved rule were present. This is a plausible
consideration rather than an unauthorized name, but it is a reminder that
common abdominal-pain rules need careful review. Duration and severity no
longer count as independent corroboration.

## False negatives

27 expected conditions were not named. Most are respiratory or overlapping
presentations where the evidence engine could not separate two conditions
(for example influenza vs acute tonsillitis) and the gate correctly
abstained. Candidate generation coverage was 1.0: the expected condition
appeared in the candidate list for every expected case, so the loss is at
authorization, not at candidate generation.

## Calibration

From the 13.6 group-aware audit:

- Accuracy 0.9865
- Macro F1 0.9864
- Brier score 0.0488
- Expected calibration error 0.1152

ECE 0.1152 is too high for a patient-facing percentage. MediMind therefore
shows qualitative evidence strength only and explicitly states that no
percentage is displayed.

## Evidence traceability

Every named condition had an authorization route, a supporting-finding list
and at least one cited source (1.0000). The percentage shown to the patient
is always absent, not zero.
