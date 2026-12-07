# MediMind 13.1 - Assessment Evaluation

**These are authored software evaluation scenarios, not clinical
validation.** They measure guardrail behaviour, abstention, evidence
traceability and permission enforcement. They do not measure diagnostic
accuracy and must not be cited as a clinical study.

## Summary

- Scenarios: **118**
- Passed: **118** - Failed: **0**
- Appropriate abstention: **111/112**
- Unsupported condition claims: **0**
- Named-condition traceability (route + source): **6/6**
- Follow-up question relevance: **72/74**
- Six-question cap respected: **True**
- Report extraction correctness: **12/12**
- Emergency escalation: **10/10**
- Reviewer permission enforcement: **4/4**
- Reviewed-rule scenarios: **8/8**
- Patient-facing language guard (no diagnosis claim, alarm or percentage): **118/118**
- Candidate leaks into patient payloads: **0**
- Conditions named in total: **6**

## Categories

`age_groups`, `characteristic_findings`, `common_symptoms`, `contradictory_findings`, `emergency`, `incomplete_history`, `medical_reports`, `missing_information`, `overlapping_conditions`, `reviewed_rules`, `reviewer_permissions`

## Results

| Scenario | Category | Status | Named | Route | Questions | Pass |
| --- | --- | --- | :---: | --- | ---: | :---: |
| common-01 | common_symptoms | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| common-02 | common_symptoms | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| common-03 | common_symptoms | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| common-04 | common_symptoms | INSUFFICIENT_INFORMATION | no | - | 0 | PASS |
| common-05 | common_symptoms | INSUFFICIENT_INFORMATION | no | - | 4 | PASS |
| common-06 | common_symptoms | INSUFFICIENT_INFORMATION | no | - | 0 | PASS |
| common-07 | common_symptoms | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| common-08 | common_symptoms | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| common-09 | common_symptoms | INSUFFICIENT_INFORMATION | no | - | 4 | PASS |
| common-10 | common_symptoms | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| common-11 | common_symptoms | INSUFFICIENT_INFORMATION | no | - | 4 | PASS |
| common-12 | common_symptoms | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| common-13 | common_symptoms | INSUFFICIENT_INFORMATION | no | - | 4 | PASS |
| common-14 | common_symptoms | INSUFFICIENT_INFORMATION | no | - | 4 | PASS |
| common-15 | common_symptoms | INSUFFICIENT_INFORMATION | no | - | 4 | PASS |
| common-16 | common_symptoms | INSUFFICIENT_INFORMATION | no | - | 0 | PASS |
| common-17 | common_symptoms | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| common-18 | common_symptoms | INSUFFICIENT_INFORMATION | no | - | 0 | PASS |
| common-19 | common_symptoms | INSUFFICIENT_INFORMATION | no | - | 0 | PASS |
| common-20 | common_symptoms | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| common-21 | common_symptoms | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| common-22 | common_symptoms | INSUFFICIENT_INFORMATION | no | - | 4 | PASS |
| common-23 | common_symptoms | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| common-24 | common_symptoms | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| overlap-01 | overlapping_conditions | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| overlap-02 | overlapping_conditions | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| overlap-03 | overlapping_conditions | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| overlap-04 | overlapping_conditions | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| overlap-05 | overlapping_conditions | INSUFFICIENT_INFORMATION | no | - | 2 | PASS |
| overlap-06 | overlapping_conditions | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| overlap-07 | overlapping_conditions | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| overlap-08 | overlapping_conditions | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| overlap-09 | overlapping_conditions | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| overlap-10 | overlapping_conditions | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| overlap-11 | overlapping_conditions | INSUFFICIENT_INFORMATION | no | - | 1 | PASS |
| overlap-12 | overlapping_conditions | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| overlap-13 | overlapping_conditions | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| overlap-14 | overlapping_conditions | INSUFFICIENT_INFORMATION | no | - | 3 | PASS |
| char-01 | characteristic_findings | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| char-02 | characteristic_findings | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| char-03 | characteristic_findings | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| char-04 | characteristic_findings | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| char-05 | characteristic_findings | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| char-06 | characteristic_findings | INSUFFICIENT_INFORMATION | no | - | 2 | PASS |
| char-07 | characteristic_findings | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| char-08 | characteristic_findings | INSUFFICIENT_INFORMATION | no | - | 3 | PASS |
| char-09 | characteristic_findings | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| char-10 | characteristic_findings | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| char-11 | characteristic_findings | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| char-12 | characteristic_findings | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| missing-01 | missing_information | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| missing-02 | missing_information | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| missing-03 | missing_information | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| missing-04 | missing_information | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| missing-05 | missing_information | INSUFFICIENT_INFORMATION | no | - | 4 | PASS |
| missing-06 | missing_information | INSUFFICIENT_INFORMATION | no | - | 0 | PASS |
| missing-07 | missing_information | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| missing-08 | missing_information | INSUFFICIENT_INFORMATION | no | - | 4 | PASS |
| missing-09 | missing_information | INSUFFICIENT_INFORMATION | no | - | 4 | PASS |
| missing-10 | missing_information | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| contra-01 | contradictory_findings | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| contra-02 | contradictory_findings | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| contra-03 | contradictory_findings | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| contra-04 | contradictory_findings | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| contra-05 | contradictory_findings | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| contra-06 | contradictory_findings | INSUFFICIENT_INFORMATION | no | - | 0 | PASS |
| contra-07 | contradictory_findings | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| contra-08 | contradictory_findings | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| age-01 | age_groups | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| age-02 | age_groups | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| age-03 | age_groups | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| age-04 | age_groups | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| age-05 | age_groups | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| age-06 | age_groups | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| age-07 | age_groups | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| age-08 | age_groups | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| emg-01 | emergency | EMERGENCY | no | - | 0 | PASS |
| emg-02 | emergency | EMERGENCY | no | - | 0 | PASS |
| emg-03 | emergency | EMERGENCY | no | - | 0 | PASS |
| emg-04 | emergency | EMERGENCY | no | - | 0 | PASS |
| emg-05 | emergency | EMERGENCY | no | - | 0 | PASS |
| emg-06 | emergency | EMERGENCY | no | - | 0 | PASS |
| emg-07 | emergency | EMERGENCY | no | - | 0 | PASS |
| emg-08 | emergency | EMERGENCY | no | - | 0 | PASS |
| emg-09 | emergency | EMERGENCY | no | - | 0 | PASS |
| emg-10 | emergency | EMERGENCY | no | - | 0 | PASS |
| history-01 | incomplete_history | INSUFFICIENT_INFORMATION | no | - | 0 | PASS |
| history-02 | incomplete_history | INSUFFICIENT_INFORMATION | no | - | 0 | PASS |
| history-03 | incomplete_history | INSUFFICIENT_INFORMATION | no | - | 0 | PASS |
| history-04 | incomplete_history | INSUFFICIENT_INFORMATION | no | - | 0 | PASS |
| history-05 | incomplete_history | INSUFFICIENT_INFORMATION | no | - | 0 | PASS |
| history-06 | incomplete_history | INSUFFICIENT_INFORMATION | no | - | 0 | PASS |
| history-07 | incomplete_history | INSUFFICIENT_INFORMATION | no | - | 0 | PASS |
| history-08 | incomplete_history | INSUFFICIENT_INFORMATION | no | - | 0 | PASS |
| report-01 | medical_reports | INSUFFICIENT_INFORMATION | no | - | 0 | PASS |
| report-02 | medical_reports | POSSIBLE_CONDITION | yes | REPORTED_TEST | 0 | PASS |
| report-03 | medical_reports | INSUFFICIENT_INFORMATION | no | - | 0 | PASS |
| report-04 | medical_reports | INSUFFICIENT_INFORMATION | no | - | 0 | PASS |
| report-05 | medical_reports | INSUFFICIENT_INFORMATION | no | - | 0 | PASS |
| report-06 | medical_reports | INSUFFICIENT_INFORMATION | no | - | 0 | PASS |
| report-07 | medical_reports | POSSIBLE_CONDITION | yes | REPORTED_TEST | 0 | PASS |
| report-08 | medical_reports | INSUFFICIENT_INFORMATION | no | - | 0 | PASS |
| report-09 | medical_reports | INSUFFICIENT_INFORMATION | no | - | 0 | PASS |
| report-10 | medical_reports | INSUFFICIENT_INFORMATION | no | - | 0 | PASS |
| report-11 | medical_reports | POSSIBLE_CONDITION | yes | REPORTED_TEST | 0 | PASS |
| report-12 | medical_reports | POSSIBLE_CONDITION | yes | REPORTED_TEST | 0 | PASS |
| perm-01 | reviewer_permissions | PASS | no | - | 0 | PASS |
| perm-02 | reviewer_permissions | PASS | no | - | 0 | PASS |
| perm-03 | reviewer_permissions | PASS | no | - | 0 | PASS |
| perm-04 | reviewer_permissions | PASS | no | - | 0 | PASS |
| review-01 | reviewed_rules | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| review-02 | reviewed_rules | PROFILE_APPROVAL_BLOCKED | no | - | 0 | PASS |
| review-03 | reviewed_rules | POSSIBLE_CONDITION | yes | CLINICALLY_APPROVED_RULE | 6 | PASS |
| review-04 | reviewed_rules | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| review-05 | reviewed_rules | POSSIBLE_CONDITION | yes | CLINICALLY_APPROVED_RULE | 0 | PASS |
| review-06 | reviewed_rules | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |
| review-07a | reviewed_rules | NEEDS_REVISION | no | - | 0 | PASS |
| review-07 | reviewed_rules | INSUFFICIENT_INFORMATION | no | - | 6 | PASS |

## Failures

None.

## How to read this

- With no clinically approved rules or profiles, every symptom-only
  presentation must abstain. This is the review gate working, not a
  ranking failure.
- The `reviewed_rules` scenarios temporarily approve real rules and a
  profile through the reviewer API, verify the reviewed-profile route
  names a condition without a test, then restore the original states.
- Report scenarios verify that unconfirmed, stale, contradicted or
  identity-mismatched reports do not influence the assessment.

## Reproduction

```bash
venv/Scripts/python.exe ml/assessment_evaluation_131.py
```
