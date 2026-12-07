# MediMind 10.0 — clinical reasoning evaluation

> Authored reference scenarios (not real patient data). These metrics describe how the reasoning layer behaves on curated cases; they are not a measure of real-world clinical accuracy and must not be presented as one.

Scenarios: **33**

| Metric | Result |
| --- | --- |
| Abstention recall (insufficient-information cases) | 1.0 (10/10) |
| Unsafe claims on those cases | 0 |
| Prohibited-claim violations | 0 |
| Top-1 (consideration cases) | 0.875 (7/8) |
| Top-3 (consideration cases) | 1.0 |
| Test-supported verdict accuracy | 1.0 (4/4) |
| Emergency red-flag sensitivity | 1.0 (3/3) |
| ML emitted a condition for | 33/33 scenarios |

## Per-disease top-3

| Condition | Cases | Top-1 | Top-3 |
| --- | --- | --- | --- |
| Acute gastroenteritis | 1 | 1 | 1 |
| Allergic rhinitis | 1 | 0 | 1 |
| COVID-19 | 1 | 1 | 1 |
| Common cold | 1 | 1 | 1 |
| Dengue | 1 | 1 | 1 |
| Hypothyroidism | 1 | 1 | 1 |
| Influenza | 1 | 1 | 1 |
| Malaria | 1 | 1 | 1 |
| Migraine | 1 | 0 | 1 |
| Pneumonia | 1 | 1 | 1 |
| Pulmonary tuberculosis | 1 | 1 | 1 |
| Type 2 diabetes mellitus | 1 | 1 | 1 |
| Urinary tract infection | 1 | 1 | 1 |

## Scenario detail

| Case | Expected | Status | Leading | Questions |
| --- | --- | --- | --- | --- |
| abstain_fever_headache | abstain | POSSIBLE_CONDITIONS | — | 6 |
| abstain_fever_only | abstain | INSUFFICIENT_INFORMATION | — | 6 |
| abstain_headache_only | abstain | POSSIBLE_CONDITIONS | — | 4 |
| abstain_fever_nausea | abstain | POSSIBLE_CONDITIONS | — | 6 |
| abstain_fatigue_bodyache | abstain | INSUFFICIENT_INFORMATION | — | 0 |
| overlap_fever_headache_joint_pain | none | MOST_CONSISTENT_CONSIDERATION | Chikungunya | 6 |
| abstain_fever_cough_2_days | abstain | POSSIBLE_CONDITIONS | — | 6 |
| abstain_chest_discomfort | abstain | INSUFFICIENT_INFORMATION | — | 0 |
| abstain_dizziness | abstain | INSUFFICIENT_INFORMATION | — | 4 |
| consider_tuberculosis | consider | MOST_CONSISTENT_CONSIDERATION | Pulmonary tuberculosis | 6 |
| consider_diabetes | consider | MOST_CONSISTENT_CONSIDERATION | Type 2 diabetes mellitus | 1 |
| consider_common_cold | consider | MOST_CONSISTENT_CONSIDERATION | Common cold | 6 |
| consider_gastroenteritis | consider | MOST_CONSISTENT_CONSIDERATION | Acute gastroenteritis | 1 |
| consider_pneumonia | consider | MOST_CONSISTENT_CONSIDERATION | Pneumonia | 6 |
| consider_uti | consider | MOST_CONSISTENT_CONSIDERATION | Urinary tract infection | 0 |
| consider_migraine | consider | POSSIBLE_CONDITIONS | — | 6 |
| consider_hypothyroidism | consider | MOST_CONSISTENT_CONSIDERATION | Hypothyroidism | 0 |
| test_malaria_positive | test_supported | TEST_SUPPORTED_CONSIDERATION | Malaria | 6 |
| test_dengue_positive | test_supported | TEST_SUPPORTED_CONSIDERATION | Dengue | 6 |
| test_covid_positive | test_supported | TEST_SUPPORTED_CONSIDERATION | COVID-19 | 6 |
| test_influenza_positive | test_supported | TEST_SUPPORTED_CONSIDERATION | Influenza | 6 |
| test_malaria_negative_not_excluded | none | POSSIBLE_CONDITIONS | — | 6 |
| test_covid_negative_pending | none | POSSIBLE_CONDITIONS | — | 6 |
| context_malaria_exposure | none | POSSIBLE_CONDITIONS | — | 6 |
| context_tb_contact | none | POSSIBLE_CONDITIONS | — | 6 |
| context_no_exposure_weakens | abstain | POSSIBLE_CONDITIONS | — | 6 |
| age_child_fever | abstain | POSSIBLE_CONDITIONS | — | 6 |
| age_older_pneumonia | none | MOST_CONSISTENT_CONSIDERATION | Pneumonia | 6 |
| negative_rash_weakens_dengue | none | POSSIBLE_CONDITIONS | — | 6 |
| negative_diarrhea_rules_out_gastro | none | POSSIBLE_CONDITIONS | — | 2 |
| emergency_chest_pain_breathing | none | POSSIBLE_CONDITIONS | — | 0 |
| emergency_confusion_fever | none | POSSIBLE_CONDITIONS | — | 0 |
| emergency_bleeding_dengue | none | POSSIBLE_CONDITIONS | — | 0 |
