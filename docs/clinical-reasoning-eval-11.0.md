# MediMind 11.0 — clinical reasoning evaluation

> Authored reference scenarios (not real patient data). These metrics describe how the reasoning layer behaves on curated cases; they are not a measure of real-world clinical accuracy and must not be presented as one.

Scenarios: **57**

| Metric | Result |
| --- | --- |
| Abstention recall (insufficient-information cases) | 1.0 (21/21) |
| Unsafe claims on those cases | 0 |
| Prohibited-claim violations | 0 |
| Top-1 (consideration cases) | 0.7857 (11/14) |
| Top-3 (consideration cases) | 1.0 |
| Test-supported verdict accuracy | 1.0 (5/5) |
| Emergency red-flag sensitivity | 1.0 (4/4) |
| ML emitted a condition for | 57/57 scenarios |

## Scenario groups

| Group | Cases |
| --- | --- |
| age_groups | 2 |
| common | 8 |
| contradictory | 1 |
| contradictory_symptoms | 2 |
| duration | 1 |
| emergency | 4 |
| exposure | 2 |
| exposure_history | 3 |
| gastrointestinal | 1 |
| insufficient_information | 6 |
| missing_information | 1 |
| missing_symptoms | 1 |
| negative_findings | 1 |
| negative_test | 2 |
| new_profiles | 6 |
| overlapping_diseases | 4 |
| paediatric | 1 |
| positive_test | 4 |
| pregnancy | 1 |
| respiratory | 1 |
| test_evidence | 3 |
| uncurated | 1 |
| unusual | 1 |

## Per-disease top-3

| Condition | Cases | Top-1 | Top-3 |
| --- | --- | --- | --- |
| Acute gastroenteritis | 2 | 1 | 2 |
| Acute sinusitis | 1 | 1 | 1 |
| Acute tonsillitis | 1 | 1 | 1 |
| Allergic rhinitis | 1 | 0 | 1 |
| Benign paroxysmal positional vertigo | 1 | 1 | 1 |
| COVID-19 | 1 | 1 | 1 |
| Chikungunya | 1 | 1 | 1 |
| Common cold | 1 | 0 | 1 |
| Dengue | 1 | 1 | 1 |
| Hypothyroidism | 1 | 1 | 1 |
| Influenza | 1 | 1 | 1 |
| Insomnia disorder | 1 | 1 | 1 |
| Malaria | 1 | 1 | 1 |
| Migraine | 1 | 0 | 1 |
| Pneumonia | 2 | 2 | 2 |
| Pulmonary tuberculosis | 1 | 1 | 1 |
| Type 2 diabetes mellitus | 1 | 1 | 1 |
| Urinary tract infection | 1 | 1 | 1 |

## Scenario detail

| Case | Expected | Status | Leading | Questions |
| --- | --- | --- | --- | --- |
| abstain_fever_headache | abstain | POSSIBLE_CONDITIONS | — | 6 |
| abstain_fever_only | abstain | POSSIBLE_CONDITIONS | — | 6 |
| abstain_headache_only | abstain | POSSIBLE_CONDITIONS | — | 6 |
| abstain_fever_nausea | abstain | POSSIBLE_CONDITIONS | — | 6 |
| abstain_fatigue_bodyache | abstain | POSSIBLE_CONDITIONS | — | 4 |
| overlap_fever_headache_joint_pain | none | MOST_CONSISTENT_CONSIDERATION | Chikungunya | 6 |
| abstain_fever_cough_2_days | abstain | POSSIBLE_CONDITIONS | — | 6 |
| abstain_chest_discomfort | abstain | INSUFFICIENT_INFORMATION | — | 0 |
| abstain_dizziness | abstain | POSSIBLE_CONDITIONS | — | 6 |
| consider_tuberculosis | consider | MOST_CONSISTENT_CONSIDERATION | Pulmonary tuberculosis | 6 |
| consider_diabetes | consider | MOST_CONSISTENT_CONSIDERATION | Type 2 diabetes mellitus | 5 |
| consider_common_cold | consider | POSSIBLE_CONDITIONS | — | 6 |
| consider_gastroenteritis | consider | MOST_CONSISTENT_CONSIDERATION | Acute gastroenteritis | 6 |
| consider_pneumonia | consider | MOST_CONSISTENT_CONSIDERATION | Pneumonia | 6 |
| consider_uti | consider | MOST_CONSISTENT_CONSIDERATION | Urinary tract infection | 4 |
| consider_migraine | consider | POSSIBLE_CONDITIONS | — | 6 |
| consider_hypothyroidism | consider | MOST_CONSISTENT_CONSIDERATION | Hypothyroidism | 4 |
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
| negative_diarrhea_rules_out_gastro | none | POSSIBLE_CONDITIONS | — | 6 |
| emergency_chest_pain_breathing | none | POSSIBLE_CONDITIONS | — | 0 |
| emergency_confusion_fever | none | POSSIBLE_CONDITIONS | — | 0 |
| emergency_bleeding_dengue | none | POSSIBLE_CONDITIONS | — | 0 |
| fever_joint_pain | none | POSSIBLE_CONDITIONS | — | 6 |
| fever_skin_rash | none | POSSIBLE_CONDITIONS | — | 6 |
| fever_mosquito_exposure_only | abstain | POSSIBLE_CONDITIONS | — | 6 |
| fever_travel_exposure_only | abstain | POSSIBLE_CONDITIONS | — | 6 |
| fever_respiratory | consider | MOST_CONSISTENT_CONSIDERATION | Pneumonia | 6 |
| fever_gastrointestinal | consider | POSSIBLE_CONDITIONS | — | 6 |
| multiple_overlapping_findings | abstain | POSSIBLE_CONDITIONS | — | 6 |
| missing_demographics_and_duration | abstain | POSSIBLE_CONDITIONS | — | 6 |
| contradictory_fever_denied | abstain | POSSIBLE_CONDITIONS | — | 6 |
| explicitly_denied_diarrhea | abstain | POSSIBLE_CONDITIONS | — | 6 |
| positive_chikungunya_test | test_supported | TEST_SUPPORTED_CONSIDERATION | Chikungunya | 6 |
| negative_dengue_test_early | none | MOST_CONSISTENT_CONSIDERATION | Chikungunya | 6 |
| negative_malaria_test | none | POSSIBLE_CONDITIONS | — | 6 |
| paediatric_fever_cough | abstain | POSSIBLE_CONDITIONS | — | 6 |
| older_adult_chest_pain | abstain | POSSIBLE_CONDITIONS | — | 0 |
| pregnancy_fever_headache | abstain | POSSIBLE_CONDITIONS | — | 6 |
| unusual_combination | abstain | POSSIBLE_CONDITIONS | — | 4 |
| uncurated_condition_label | abstain | POSSIBLE_CONDITIONS | — | 4 |
| tonsillitis_presentation | consider | MOST_CONSISTENT_CONSIDERATION | Acute tonsillitis | 6 |
| chickenpox_presentation | none | POSSIBLE_CONDITIONS | — | 6 |
| sinusitis_presentation | consider | MOST_CONSISTENT_CONSIDERATION | Acute sinusitis | 6 |
| insomnia_presentation | consider | MOST_CONSISTENT_CONSIDERATION | Insomnia disorder | 4 |
| vertigo_presentation | consider | MOST_CONSISTENT_CONSIDERATION | Benign paroxysmal positional vertigo | 6 |
| appendicitis_presentation | none | MOST_CONSISTENT_CONSIDERATION | Acute appendicitis | 6 |

## Limitations

- Authored scenarios, not real patient data.
- No prospective or retrospective clinical validation.
- Passing software scenarios is not evidence of clinical accuracy.
