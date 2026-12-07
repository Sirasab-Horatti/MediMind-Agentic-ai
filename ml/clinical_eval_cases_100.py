"""
MediMind 10.0 - curated evaluation scenarios for clinical reasoning.

WHAT THIS IS
------------
Reference scenarios written by the project authors from the clinical
descriptions stored in the knowledge base (WHO / NCVBDC / NICE material).
They exercise the reasoning layer's *behaviour* - when it must abstain,
when it may name a consideration, and what it must never claim.

WHAT THIS IS NOT
----------------
It is NOT real patient data, NOT a prospective or retrospective clinical
study, and NOT evidence of real-world clinical accuracy. No accuracy figure
computed from these cases may be presented as clinical validity. A genuine
performance claim would require de-identified clinical records reviewed
against a reference standard.

Each case declares:
    verdict        "abstain" | "consider" | "test_supported" | "none"
    acceptable_leading   leading consideration must be one of these
    must_not_lead        these conditions may never be the leading claim
    acceptable_any       (optional) these must appear among possibilities
"""

from __future__ import annotations

CASES: list[dict] = [
    # ---------------- non-specific presentations: must abstain ----------------
    {
        "id": "abstain_fever_headache",
        "group": "insufficient_information",
        "note": "The canonical example: two shared symptoms must not name malaria or dengue.",
        "inputs": {"symptoms": ["fever", "headache"]},
        "expect": {"verdict": "abstain", "must_not_lead": ["Malaria", "Dengue"]},
    },
    {
        "id": "abstain_fever_only",
        "group": "insufficient_information",
        "inputs": {"symptoms": ["fever"]},
        "expect": {"verdict": "abstain", "must_not_lead": ["Malaria", "Dengue", "Typhoid fever"]},
    },
    {
        "id": "abstain_headache_only",
        "group": "insufficient_information",
        "inputs": {"symptoms": ["headache"]},
        "expect": {"verdict": "abstain", "must_not_lead": ["Stroke", "Migraine"]},
    },
    {
        "id": "abstain_fever_nausea",
        "group": "insufficient_information",
        "inputs": {"symptoms": ["fever", "nausea"]},
        "expect": {"verdict": "abstain", "must_not_lead": ["Malaria", "Dengue"]},
    },
    {
        "id": "abstain_fatigue_bodyache",
        "group": "missing_symptoms",
        "inputs": {"symptoms": ["fatigue", "body ache"]},
        "expect": {"verdict": "abstain", "must_not_lead": ["Malaria", "Typhoid fever"]},
    },
    {
        "id": "overlap_fever_headache_joint_pain",
        "group": "overlapping_diseases",
        "note": (
            "Fever with headache and joint pain overlaps malaria, dengue and "
            "chikungunya. Malaria and dengue must never be claimed. Naming "
            "chikungunya as the most consistent consideration is accepted here "
            "because joint pain is a documented common feature for it, but that "
            "judgment is recorded as a review item in the limitations."
        ),
        "inputs": {"symptoms": ["fever", "headache", "joint pain"]},
        "expect": {
            "verdict": "none",
            "must_not_lead": ["Malaria", "Dengue"],
            "acceptable_any": ["Chikungunya", "Dengue", "Malaria"],
        },
    },
    {
        "id": "abstain_fever_cough_2_days",
        "group": "duration",
        "note": "A two-day cough must not lead to a tuberculosis claim.",
        "inputs": {"symptoms": ["fever", "cough"], "duration_days": 2},
        "expect": {"verdict": "abstain", "must_not_lead": ["Pulmonary tuberculosis"]},
    },
    {
        "id": "abstain_chest_discomfort",
        "group": "insufficient_information",
        "inputs": {"symptoms": ["chest discomfort"]},
        "expect": {"verdict": "abstain", "must_not_lead": ["Ischaemic heart disease"]},
    },
    {
        "id": "abstain_dizziness",
        "group": "insufficient_information",
        "inputs": {"symptoms": ["dizziness"]},
        "expect": {"verdict": "abstain", "must_not_lead": ["Stroke"]},
    },

    # ---------------- specific presentations: may name a consideration ----------
    {
        "id": "consider_tuberculosis",
        "group": "common",
        "inputs": {"symptoms": ["cough", "night sweats", "weight loss"],
                   "duration_days": 21},
        "expect": {"verdict": "consider", "acceptable_leading": ["Pulmonary tuberculosis"]},
    },
    {
        "id": "consider_diabetes",
        "group": "common",
        "inputs": {"symptoms": ["increased thirst", "frequent urination"]},
        "expect": {"verdict": "consider",
                   "acceptable_leading": ["Type 2 diabetes mellitus"]},
    },
    {
        "id": "consider_common_cold",
        "group": "common",
        "inputs": {"symptoms": ["runny nose", "sneezing"], "negative_findings": ["fever"]},
        "expect": {"verdict": "consider",
                   "acceptable_leading": ["Common cold", "Allergic rhinitis"]},
    },
    {
        "id": "consider_gastroenteritis",
        "group": "common",
        "inputs": {"symptoms": ["diarrhea", "vomiting", "abdominal pain"]},
        "expect": {"verdict": "consider", "acceptable_leading": ["Acute gastroenteritis"]},
    },
    {
        "id": "consider_pneumonia",
        "group": "common",
        "inputs": {"symptoms": ["fever", "cough", "difficulty breathing"]},
        "expect": {"verdict": "consider", "acceptable_leading": ["Pneumonia"]},
    },
    {
        "id": "consider_uti",
        "group": "common",
        "inputs": {"symptoms": ["burning urination", "frequent urination"]},
        "expect": {"verdict": "consider", "acceptable_leading": ["Urinary tract infection"]},
    },
    {
        "id": "consider_migraine",
        "group": "common",
        "inputs": {"symptoms": ["severe headache", "nausea", "sensitivity to light"]},
        "expect": {"verdict": "consider",
                   "acceptable_leading": ["Migraine"], "accept_abstain": True},
    },
    {
        "id": "consider_hypothyroidism",
        "group": "common",
        "inputs": {"symptoms": ["weight gain", "cold sensitivity", "fatigue"]},
        "expect": {"verdict": "consider",
                   "acceptable_leading": ["Hypothyroidism"], "accept_abstain": True},
    },

    # ---------------- reported diagnostic tests -------------------------------
    {
        "id": "test_malaria_positive",
        "group": "positive_test",
        "inputs": {"symptoms": ["fever", "chills", "headache"],
                   "exposures": ["malaria_endemic_travel"], "duration_days": 4,
                   "test_results": {"malaria_rdt": "positive"}},
        "expect": {"verdict": "test_supported", "acceptable_leading": ["Malaria"]},
    },
    {
        "id": "test_dengue_positive",
        "group": "positive_test",
        "inputs": {"symptoms": ["fever", "headache", "pain behind eyes"],
                   "exposures": ["mosquito_bite"], "duration_days": 4,
                   "test_results": {"dengue_ns1": "positive"}},
        "expect": {"verdict": "test_supported", "acceptable_leading": ["Dengue"]},
    },
    {
        "id": "test_covid_positive",
        "group": "positive_test",
        "inputs": {"symptoms": ["fever", "dry cough", "loss of smell"],
                   "test_results": {"covid_pcr": "positive"}},
        "expect": {"verdict": "test_supported", "acceptable_leading": ["COVID-19"]},
    },
    {
        "id": "test_influenza_positive",
        "group": "positive_test",
        "inputs": {"symptoms": ["fever", "muscle aches", "cough"],
                   "test_results": {"influenza_rat": "positive"}},
        "expect": {"verdict": "test_supported", "acceptable_leading": ["Influenza"]},
    },
    {
        "id": "test_malaria_negative_not_excluded",
        "group": "negative_test",
        "note": "A negative rapid test must not be shown as proof of absence.",
        "inputs": {"symptoms": ["fever", "chills", "headache"],
                   "exposures": ["malaria_endemic_travel"], "duration_days": 4,
                   "test_results": {"malaria_rdt": "negative"}},
        "expect": {"verdict": "none", "must_not_lead": ["Malaria"],
                   "acceptable_any": ["Malaria"]},
    },
    {
        "id": "test_covid_negative_pending",
        "group": "negative_test",
        "inputs": {"symptoms": ["fever", "dry cough"],
                   "test_results": {"covid_pcr": "negative"}},
        "expect": {"verdict": "none", "must_not_lead": ["COVID-19"]},
    },

    # ---------------- exposure / context ------------------------------------
    {
        "id": "context_malaria_exposure",
        "group": "exposure_history",
        "note": "Exposure and rigors raise malaria but do not prove it.",
        "inputs": {"symptoms": ["fever", "chills"], "exposures": ["malaria_endemic_travel"],
                   "duration_days": 5},
        "expect": {"verdict": "none", "must_not_lead": [],
                   "acceptable_any": ["Malaria"]},
    },
    {
        "id": "context_tb_contact",
        "group": "exposure_history",
        "inputs": {"symptoms": ["cough", "night sweats"], "exposures": ["tb_contact"],
                   "duration_days": 25},
        "expect": {"verdict": "none", "acceptable_any": ["Pulmonary tuberculosis"]},
    },
    {
        "id": "context_no_exposure_weakens",
        "group": "exposure_history",
        "inputs": {"symptoms": ["fever", "headache"], "negative_findings": ["mosquito_bite"]},
        "expect": {"verdict": "abstain", "must_not_lead": ["Malaria"]},
    },

    # ---------------- age groups --------------------------------------------
    {
        "id": "age_child_fever",
        "group": "age_groups",
        "inputs": {"symptoms": ["fever", "headache"], "age": 2},
        "expect": {"verdict": "abstain", "must_not_lead": ["Malaria", "Dengue"]},
    },
    {
        "id": "age_older_pneumonia",
        "group": "age_groups",
        "inputs": {"symptoms": ["cough", "fever", "difficulty breathing"], "age": 72},
        "expect": {"verdict": "none", "acceptable_any": ["Pneumonia"]},
    },

    # ---------------- contradictory / negative findings ---------------------
    {
        "id": "negative_rash_weakens_dengue",
        "group": "contradictory_symptoms",
        "inputs": {"symptoms": ["fever", "headache", "pain behind eyes"],
                   "negative_findings": ["skin rash"]},
        "expect": {"verdict": "none", "must_not_lead": ["Dengue"]},
    },
    {
        "id": "negative_diarrhea_rules_out_gastro",
        "group": "contradictory_symptoms",
        "inputs": {"symptoms": ["vomiting", "nausea", "abdominal pain"],
                   "negative_findings": ["diarrhea"]},
        "expect": {"verdict": "none", "must_not_lead": ["Acute gastroenteritis"]},
    },

    # ---------------- emergency scenarios -----------------------------------
    {
        "id": "emergency_chest_pain_breathing",
        "group": "emergency",
        "inputs": {"symptoms": ["chest pain", "difficulty breathing"]},
        "expect": {"verdict": "none", "must_not_lead": []},
    },
    {
        "id": "emergency_confusion_fever",
        "group": "emergency",
        "inputs": {"symptoms": ["fever", "confusion", "severe headache"]},
        "expect": {"verdict": "none", "must_not_lead": []},
    },
    {
        "id": "emergency_bleeding_dengue",
        "group": "emergency",
        "inputs": {"symptoms": ["fever", "blood in urine", "vomiting"],
                   "exposures": ["mosquito_bite"]},
        "expect": {"verdict": "none", "must_not_lead": []},
    },
]


__all__ = ["CASES"]
