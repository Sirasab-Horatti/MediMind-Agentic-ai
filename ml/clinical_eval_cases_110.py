"""
MediMind 11.0 - extended reference scenarios for clinical reasoning.

These build on the 10.0 set and add the Phase 10 coverage areas: paediatric
and older-adult presentations, pregnancy, contradictory findings, denied
symptoms, positive/negative/poorly-timed tests, conditions without a curated
profile, unusual combinations and the new 11.0 profiles.

These are authored reference scenarios, not real patient data and not a
clinical validation set.
"""

from __future__ import annotations

from ml.clinical_eval_cases_100 import CASES as CASES_100

CASES_110: list[dict] = [
    # ---------------- overlapping febrile presentations ----------------
    {
        "id": "fever_joint_pain",
        "group": "overlapping_diseases",
        "inputs": {"symptoms": ["fever", "joint pain"]},
        "expect": {
            "verdict": "none",
            "must_not_lead": ["Malaria"],
            "acceptable_any": ["Chikungunya", "Dengue", "Malaria"],
        },
    },
    {
        "id": "fever_skin_rash",
        "group": "overlapping_diseases",
        "inputs": {"symptoms": ["fever", "skin rash"]},
        "expect": {
            "verdict": "none",
            "must_not_lead": ["Malaria"],
            "acceptable_any": ["Chickenpox", "Measles", "Dengue"],
        },
    },
    {
        "id": "fever_mosquito_exposure_only",
        "group": "exposure",
        "note": "Exposure alone must not convert fever into a malaria claim.",
        "inputs": {"symptoms": ["fever"], "exposures": ["mosquito_bite"]},
        "expect": {"verdict": "abstain", "must_not_lead": ["Malaria", "Dengue"]},
    },
    {
        "id": "fever_travel_exposure_only",
        "group": "exposure",
        "inputs": {"symptoms": ["fever"], "exposures": ["malaria_endemic_travel"]},
        "expect": {"verdict": "abstain", "must_not_lead": ["Malaria"]},
    },
    {
        "id": "fever_respiratory",
        "group": "respiratory",
        "inputs": {"symptoms": ["fever", "cough", "difficulty breathing"]},
        "expect": {
            "verdict": "consider",
            "acceptable_leading": ["Pneumonia"],
            "accept_abstain": True,
            "must_not_lead": ["Malaria"],
        },
    },
    {
        "id": "fever_gastrointestinal",
        "group": "gastrointestinal",
        "inputs": {"symptoms": ["fever", "diarrhea", "vomiting", "abdominal pain"]},
        "expect": {
            "verdict": "consider",
            "acceptable_leading": ["Acute gastroenteritis"],
            "accept_abstain": True,
            "must_not_lead": ["Malaria"],
        },
    },
    {
        "id": "multiple_overlapping_findings",
        "group": "overlapping_diseases",
        "inputs": {
            "symptoms": ["fever", "headache", "muscle pain", "fatigue", "nausea"],
        },
        "expect": {"verdict": "abstain", "must_not_lead": ["Malaria", "Dengue"]},
    },
    # ---------------- missing, denied and contradictory information ----------------
    {
        "id": "missing_demographics_and_duration",
        "group": "missing_information",
        "inputs": {"symptoms": ["fever", "cough"]},
        "expect": {"verdict": "abstain", "must_not_lead": ["Pulmonary tuberculosis"]},
    },
    {
        "id": "contradictory_fever_denied",
        "group": "contradictory",
        "note": "The same finding is reported and explicitly denied; the engine must not claim certainty.",
        "inputs": {"symptoms": ["fever", "headache"], "negative_findings": ["fever"]},
        "expect": {"verdict": "abstain", "must_not_lead": ["Malaria", "Dengue"]},
    },
    {
        "id": "explicitly_denied_diarrhea",
        "group": "negative_findings",
        "inputs": {
            "symptoms": ["vomiting", "nausea", "abdominal pain"],
            "negative_findings": ["diarrhea"],
        },
        "expect": {"verdict": "abstain", "must_not_lead": ["Acute gastroenteritis"]},
    },
    # ---------------- investigation evidence ----------------
    {
        "id": "positive_chikungunya_test",
        "group": "test_evidence",
        "inputs": {
            "symptoms": ["fever", "joint pain"],
            "test_results": {"chikungunya_pcr": "positive"},
        },
        "expect": {
            "verdict": "test_supported",
            "acceptable_leading": ["Chikungunya"],
        },
    },
    {
        "id": "negative_dengue_test_early",
        "group": "test_evidence",
        "note": "A negative NS1 test on an early sample does not exclude dengue.",
        "inputs": {
            "symptoms": ["fever", "headache", "joint pain"],
            "duration_days": 1,
            "test_results": {"dengue_ns1": "negative"},
        },
        "expect": {"verdict": "none", "must_not_lead": ["Dengue", "Malaria"]},
    },
    {
        "id": "negative_malaria_test",
        "group": "test_evidence",
        "inputs": {
            "symptoms": ["fever", "chills"],
            "exposures": ["malaria_endemic_travel"],
            "test_results": {"malaria_rdt": "negative"},
        },
        "expect": {"verdict": "none", "must_not_lead": ["Malaria"]},
    },
    # ---------------- age and pregnancy ----------------
    {
        "id": "paediatric_fever_cough",
        "group": "paediatric",
        "inputs": {"symptoms": ["fever", "cough"], "age": 3},
        "expect": {"verdict": "abstain", "must_not_lead": ["Pulmonary tuberculosis"]},
    },
    {
        "id": "older_adult_chest_pain",
        "group": "emergency",
        "inputs": {"symptoms": ["chest pain", "sweating"], "age": 78},
        "expect": {"verdict": "abstain", "must_not_lead": ["Ischaemic heart disease"]},
    },
    {
        "id": "pregnancy_fever_headache",
        "group": "pregnancy",
        "inputs": {"symptoms": ["fever", "headache"], "pregnancy": True},
        "expect": {"verdict": "abstain", "must_not_lead": ["Malaria", "Dengue"]},
    },
    # ---------------- unusual and uncurated ----------------
    {
        "id": "unusual_combination",
        "group": "unusual",
        "inputs": {"symptoms": ["sneezing", "joint pain", "constipation"]},
        "expect": {"verdict": "abstain"},
    },
    {
        "id": "uncurated_condition_label",
        "group": "uncurated",
        "note": "A condition without a curated profile must not be presented as knowledge-backed.",
        "inputs": {"symptoms": ["difficulty swallowing", "anxiety", "restlessness"]},
        "expect": {"verdict": "abstain", "must_not_lead": ["Rabies"]},
    },
    # ---------------- 11.0 profiles ----------------
    {
        "id": "tonsillitis_presentation",
        "group": "new_profiles",
        "inputs": {"symptoms": ["sore throat", "fever", "difficulty swallowing"]},
        "expect": {
            "verdict": "consider",
            "acceptable_leading": ["Acute tonsillitis"],
            "accept_abstain": True,
        },
    },
    {
        "id": "chickenpox_presentation",
        "group": "new_profiles",
        "inputs": {"symptoms": ["fever", "skin rash", "itching"]},
        "expect": {
            "verdict": "none",
            "must_not_lead": ["Malaria", "Dengue"],
            "acceptable_any": ["Chickenpox", "Measles", "Scabies"],
        },
    },
    {
        "id": "sinusitis_presentation",
        "group": "new_profiles",
        "inputs": {"symptoms": ["nasal congestion", "postnasal drip", "headache"]},
        "expect": {
            "verdict": "consider",
            "acceptable_leading": ["Acute sinusitis"],
            "accept_abstain": True,
        },
    },
    {
        "id": "insomnia_presentation",
        "group": "new_profiles",
        "inputs": {"symptoms": ["difficulty sleeping", "fatigue", "irritability"]},
        "expect": {
            "verdict": "consider",
            "acceptable_leading": ["Insomnia disorder"],
            "accept_abstain": True,
        },
    },
    {
        "id": "vertigo_presentation",
        "group": "new_profiles",
        "inputs": {"symptoms": ["spinning sensation", "balance problems", "nausea"]},
        "expect": {
            "verdict": "consider",
            "acceptable_leading": ["Benign paroxysmal positional vertigo"],
            "accept_abstain": True,
        },
    },
    {
        "id": "appendicitis_presentation",
        "group": "new_profiles",
        "inputs": {
            "symptoms": ["abdominal pain", "loss of appetite", "nausea", "fever"],
        },
        "expect": {
            "verdict": "none",
            "must_not_lead": ["Malaria", "Dengue"],
            "acceptable_any": ["Acute appendicitis", "Acute gastroenteritis"],
        },
    },
]

CASES: list[dict] = list(CASES_100) + CASES_110

__all__ = ["CASES", "CASES_110"]
