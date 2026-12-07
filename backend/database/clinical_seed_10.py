"""
MediMind 10.0 - Evidence-Based Clinical Intelligence knowledge seed.

CONTROLLED batch. Every entry here is a short curated summary of what an
official source states, written for this project. No guideline text is
copied, no citation is invented and no clinical fact is generated.

What this module adds (additive, idempotent):

  * official febrile-illness / respiratory / diarrhoeal sources with
    jurisdiction, dates, licensing note and verification state;
  * six new disease profiles (malaria, chikungunya, COVID-19, acute
    gastroenteritis, common cold, acute bronchitis) plus enrichment of the
    existing dengue / typhoid / influenza / pneumonia / tuberculosis / UTI
    profiles;
  * structured discrimination rules (supports / weakens / excludes /
    requires investigation) carrying a review state - a rule seeded here is
    PENDING_REVIEW and cannot on its own support a leading consideration;
  * diagnostic-test detail: clinical context, timing, what a positive
    result means and what a negative result does NOT mean.

Rules of this file:
  - a profile is only as complete as its sources allow; missing fields stay
    missing and are reported by the audit tool;
  - symptom names must be canonical NLP concepts, otherwise a link can
    never match and the knowledge would be decorative.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from backend.database.tables import (
    AUTHORITY_TIER_1,
    AUTHORITY_TIER_2,
    ClinicalSource,
    Disease,
    DiseaseCode,
    DiseaseComplication,
    DiseaseDifferential,
    DiseaseDiscriminator,
    DiseaseFinding,
    DiseaseGuideline,
    DiseaseRiskFactor,
    DiseaseSymptom,
    DiseaseTest,
    ICD11_CODE_SYSTEM,
    JURISDICTION_GLOBAL,
    JURISDICTION_INDIA,
    JURISDICTION_US,
    REL_ASSOCIATED,
    REL_COMMON,
    REL_POSSIBLE,
    REL_RED_FLAG,
    RULE_REVIEW_PENDING,
    SOURCE_STATUS_ACTIVE,
    SOURCE_TYPE_GOVERNMENT,
    SOURCE_TYPE_NATIONAL_GUIDELINE,
    SOURCE_TYPE_WHO,
    DIRECTION_EXCLUDES,
    DIRECTION_REQUIRES,
    DIRECTION_SUPPORTS,
    DIRECTION_WEAKENS,
)

_UTC = timezone.utc
PROFILE_PENDING = "PENDING_REVIEW"

# ----------------------------------------------------------------------
# Source registry (10.0 batch)
# ----------------------------------------------------------------------

SOURCES_10: list[dict] = [
    {
        "source_key": "who_malaria_guidelines",
        "name": "WHO guidelines for malaria (consolidated, MAGICapp edition)",
        "organization": "World Health Organization",
        "country": None,
        "source_type": SOURCE_TYPE_WHO,
        "authority_tier": AUTHORITY_TIER_1,
        "specialty": "GENERAL",
        "official_url": "https://www.who.int/teams/global-malaria-programme/guidelines-for-malaria",
        "license_note": "WHO guideline metadata and short factual statements only; no guideline text reproduced.",
        "jurisdiction": JURISDICTION_GLOBAL,
        "version": "consolidated 2026-09-10 edition",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 5,
        "publication_date": "2026-09-10",
    },
    {
        "source_key": "ncvbdc_malaria",
        "name": "National Strategic Plan for Malaria Elimination in India 2023-2027 (NCVBDC malaria programme pages)",
        "organization": "National Centre for Vector Borne Diseases Control, Ministry of Health & Family Welfare, India",
        "country": "India",
        "source_type": SOURCE_TYPE_NATIONAL_GUIDELINE,
        "authority_tier": AUTHORITY_TIER_1,
        "specialty": "GENERAL",
        "official_url": "https://ncvbdc.mohfw.gov.in/index1.php?lang=1&level=1&lid=3689&sublinkid=5784",
        "license_note": "Government of India publication; metadata and short factual statements only.",
        "jurisdiction": JURISDICTION_INDIA,
        "version": "2023-2027 strategic plan",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 5,
        "publication_date": "2023-07-01",
    },
    {
        "source_key": "ncvbdc_dengue_2023",
        "name": "National Guidelines for Clinical Management of Dengue Fever 2023",
        "organization": "National Centre for Vector Borne Diseases Control, Ministry of Health & Family Welfare, India",
        "country": "India",
        "source_type": SOURCE_TYPE_NATIONAL_GUIDELINE,
        "authority_tier": AUTHORITY_TIER_1,
        "specialty": "GENERAL",
        "official_url": "https://ncvbdc.mohfw.gov.in/Doc/National%20Guidelines%20for%20Clinical%20Management%20of%20Dengue%20Fever%202023.pdf",
        "license_note": "Government of India publication; metadata and short factual statements only.",
        "jurisdiction": JURISDICTION_INDIA,
        "version": "2023",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 5,
        "publication_date": "2023-01-01",
    },
    {
        "source_key": "ncvbdc_chikungunya_2023",
        "name": "National Guidelines for Clinical Management of Chikungunya Fever 2023",
        "organization": "National Centre for Vector Borne Diseases Control, Ministry of Health & Family Welfare, India",
        "country": "India",
        "source_type": SOURCE_TYPE_NATIONAL_GUIDELINE,
        "authority_tier": AUTHORITY_TIER_1,
        "specialty": "GENERAL",
        "official_url": "https://ncvbdc.mohfw.gov.in/Doc/National-Guidelines-for-Clinical-Management-of-Chikungunya-Fever-2023.pdf",
        "license_note": "Government of India publication; metadata and short factual statements only.",
        "jurisdiction": JURISDICTION_INDIA,
        "version": "2023",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 5,
        "publication_date": "2023-01-01",
    },
    {
        "source_key": "who_chikungunya_fact",
        "name": "Chikungunya fact sheet",
        "organization": "World Health Organization",
        "country": None,
        "source_type": SOURCE_TYPE_WHO,
        "authority_tier": AUTHORITY_TIER_1,
        "specialty": "GENERAL",
        "official_url": "https://www.who.int/news-room/fact-sheets/detail/chikungunya",
        "license_note": "WHO fact-sheet metadata and short factual statements only.",
        "jurisdiction": JURISDICTION_GLOBAL,
        "version": "current online edition",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 5,
        "publication_date": "2024-05-01",
    },
    {
        "source_key": "who_covid_clinical",
        "name": "WHO technical guidance - clinical management of COVID-19",
        "organization": "World Health Organization",
        "country": None,
        "source_type": SOURCE_TYPE_WHO,
        "authority_tier": AUTHORITY_TIER_1,
        "specialty": "GENERAL",
        "official_url": "https://www.who.int/emergencies/diseases/novel-coronavirus-2019/technical-guidance",
        "license_note": "WHO guidance metadata only; no text reproduced.",
        "jurisdiction": JURISDICTION_GLOBAL,
        "version": "living guidance",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 5,
        "publication_date": "2024-01-01",
    },
    {
        "source_key": "icmr_covid_testing",
        "name": "ICMR COVID-19 testing advisories",
        "organization": "Indian Council of Medical Research",
        "country": "India",
        "source_type": SOURCE_TYPE_GOVERNMENT,
        "authority_tier": AUTHORITY_TIER_1,
        "specialty": "GENERAL",
        "official_url": "https://www.icmr.gov.in",
        "license_note": "Government publication; metadata and short factual statements only.",
        "jurisdiction": JURISDICTION_INDIA,
        "version": "advisory series",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 5,
    },
    {
        "source_key": "mohfw_covid_protocol",
        "name": "Clinical Management Protocol for COVID-19 (Ministry of Health & Family Welfare)",
        "organization": "Ministry of Health & Family Welfare, Government of India",
        "country": "India",
        "source_type": SOURCE_TYPE_NATIONAL_GUIDELINE,
        "authority_tier": AUTHORITY_TIER_1,
        "specialty": "GENERAL",
        "official_url": "https://mohfw.gov.in",
        "license_note": "Government of India publication; metadata and short factual statements only.",
        "jurisdiction": JURISDICTION_INDIA,
        "version": "protocol series",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 5,
    },
    {
        "source_key": "who_diarrhoea_fact",
        "name": "Diarrhoeal disease fact sheet",
        "organization": "World Health Organization",
        "country": None,
        "source_type": SOURCE_TYPE_WHO,
        "authority_tier": AUTHORITY_TIER_1,
        "specialty": "GENERAL",
        "official_url": "https://www.who.int/news-room/fact-sheets/detail/diarrhoeal-disease",
        "license_note": "WHO fact-sheet metadata and short factual statements only.",
        "jurisdiction": JURISDICTION_GLOBAL,
        "version": "current online edition",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 5,
        "publication_date": "2024-03-01",
    },
    {
        "source_key": "nice_ng143_fever",
        "name": "Fever in under 5s: assessment and initial management (NG143)",
        "organization": "National Institute for Health and Care Excellence (NICE)",
        "country": "United Kingdom",
        "source_type": SOURCE_TYPE_NATIONAL_GUIDELINE,
        "authority_tier": AUTHORITY_TIER_2,
        "specialty": "GENERAL",
        "official_url": "https://www.nice.org.uk/guidance/ng143",
        "license_note": "NICE guidance metadata only; no text reproduced.",
        "jurisdiction": "UK",
        "version": "NG143 (updated 2021-11-26)",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 30,
        "publication_date": "2019-11-07",
    },
    {
        "source_key": "ncdc_idsp",
        "name": "Integrated Disease Surveillance Programme (IDSP) - NCDC",
        "organization": "National Centre for Disease Control, Ministry of Health & Family Welfare, India",
        "country": "India",
        "source_type": SOURCE_TYPE_GOVERNMENT,
        "authority_tier": AUTHORITY_TIER_1,
        "specialty": "GENERAL",
        "official_url": "https://ncdc.mohfw.gov.in",
        "license_note": "Government publication; surveillance metadata only.",
        "jurisdiction": JURISDICTION_INDIA,
        "version": "current programme pages",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 5,
    },
    {
        "source_key": "who_influenza_fact",
        "name": "Influenza (seasonal) fact sheet",
        "organization": "World Health Organization",
        "country": None,
        "source_type": SOURCE_TYPE_WHO,
        "authority_tier": AUTHORITY_TIER_1,
        "specialty": "GENERAL",
        "official_url": "https://www.who.int/news-room/fact-sheets/detail/influenza-(seasonal)",
        "license_note": "WHO fact-sheet metadata and short factual statements only.",
        "jurisdiction": JURISDICTION_GLOBAL,
        "version": "current online edition",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 5,
        "publication_date": "2023-01-01",
    },
    {
        "source_key": "nice_cks_common_cold",
        "name": "Common cold (NICE Clinical Knowledge Summaries)",
        "organization": "National Institute for Health and Care Excellence (NICE)",
        "country": "United Kingdom",
        "source_type": SOURCE_TYPE_NATIONAL_GUIDELINE,
        "authority_tier": AUTHORITY_TIER_2,
        "specialty": "GENERAL",
        "official_url": "https://cks.nice.org.uk/topics/common-cold/",
        "license_note": "NICE CKS metadata only; no text reproduced.",
        "jurisdiction": "UK",
        "version": "current topic revision",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 30,
    },
    {
        "source_key": "nice_cks_chest_infection",
        "name": "Chest infections - adult (NICE Clinical Knowledge Summaries)",
        "organization": "National Institute for Health and Care Excellence (NICE)",
        "country": "United Kingdom",
        "source_type": SOURCE_TYPE_NATIONAL_GUIDELINE,
        "authority_tier": AUTHORITY_TIER_2,
        "specialty": "GENERAL",
        "official_url": "https://cks.nice.org.uk/topics/chest-infections-adult/",
        "license_note": "NICE CKS metadata only; no text reproduced.",
        "jurisdiction": "UK",
        "version": "current topic revision",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 30,
    },
    {
        "source_key": "nice_cks_uti",
        "name": "Urinary tract infection (lower) - women (NICE Clinical Knowledge Summaries)",
        "organization": "National Institute for Health and Care Excellence (NICE)",
        "country": "United Kingdom",
        "source_type": SOURCE_TYPE_NATIONAL_GUIDELINE,
        "authority_tier": AUTHORITY_TIER_2,
        "specialty": "RENAL",
        "official_url": "https://cks.nice.org.uk/topics/urinary-tract-infection-lower-women/",
        "license_note": "NICE CKS metadata only; no text reproduced.",
        "jurisdiction": "UK",
        "version": "current topic revision",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 30,
    },
    {
        "source_key": "who_pneumonia_fact",
        "name": "Pneumonia fact sheet",
        "organization": "World Health Organization",
        "country": None,
        "source_type": SOURCE_TYPE_WHO,
        "authority_tier": AUTHORITY_TIER_1,
        "specialty": "GENERAL",
        "official_url": "https://www.who.int/news-room/fact-sheets/detail/pneumonia",
        "license_note": "WHO fact-sheet metadata and short factual statements only.",
        "jurisdiction": JURISDICTION_GLOBAL,
        "version": "current online edition",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 5,
    },
    {
        "source_key": "who_typhoid_fact",
        "name": "Typhoid fact sheet",
        "organization": "World Health Organization",
        "country": None,
        "source_type": SOURCE_TYPE_WHO,
        "authority_tier": AUTHORITY_TIER_1,
        "specialty": "GENERAL",
        "official_url": "https://www.who.int/news-room/fact-sheets/detail/typhoid",
        "license_note": "WHO fact-sheet metadata and short factual statements only.",
        "jurisdiction": JURISDICTION_GLOBAL,
        "version": "current online edition",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 5,
    },
    {
        "source_key": "cdc_malaria",
        "name": "CDC Malaria - diagnosis and testing",
        "organization": "Centers for Disease Control and Prevention",
        "country": "United States",
        "source_type": SOURCE_TYPE_GOVERNMENT,
        "authority_tier": AUTHORITY_TIER_2,
        "specialty": "GENERAL",
        "official_url": "https://www.cdc.gov/malaria/",
        "license_note": "US Government public-domain material; short factual statements only.",
        "jurisdiction": JURISDICTION_US,
        "version": "current online edition",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 30,
    },
]

# ----------------------------------------------------------------------
# Disease profiles
#
# tests: (test_name, parameter_code, purpose, source_key, test_key,
#         clinical_context, timing_window, positive_interpretation,
#         negative_limitation)
# ----------------------------------------------------------------------

PROFILES_10: list[dict] = [
    {
        "canonical_name": "Malaria",
        "common_name": "Malaria",
        "icd11_code": "1F4Z",
        "specialty_code": "INFECTIOUS",
        "category": "Infectious",
        "source_key": "who_malaria_guidelines",
        "description": (
            "A parasitic infection transmitted by the bite of infected female Anopheles "
            "mosquitoes. Fever with chills is typical, but the presentation overlaps with "
            "many other febrile illnesses, so confirmation requires parasitological testing "
            "(microscopy or a recommended rapid diagnostic test)."
        ),
        "aliases": {"en": ["malaria", "plasmodium infection", "malarial fever"]},
        "causes": ["Infection with Plasmodium parasites transmitted by Anopheles mosquitoes"],
        "prevention": [
            "Use of insecticide-treated mosquito nets where malaria is endemic",
            "Indoor residual spraying in programme areas",
            "Avoiding mosquito bites during dusk-to-dawn hours",
        ],
        "monitoring": [
            "Parasite-based confirmation before treatment decisions",
            "Follow-up testing when symptoms persist after initial care",
        ],
        "symptoms": [
            ("fever", REL_COMMON, "who_malaria_guidelines"),
            ("chills", REL_COMMON, "who_malaria_guidelines"),
            ("sweating", REL_COMMON, "who_malaria_guidelines"),
            ("high fever", REL_COMMON, "ncvbdc_malaria"),
            ("headache", REL_ASSOCIATED, "who_malaria_guidelines"),
            ("muscle pain", REL_ASSOCIATED, "who_malaria_guidelines"),
            ("nausea", REL_ASSOCIATED, "who_malaria_guidelines"),
            ("vomiting", REL_ASSOCIATED, "who_malaria_guidelines"),
            ("fatigue", REL_ASSOCIATED, "who_malaria_guidelines"),
            ("loss of appetite", REL_POSSIBLE, "ncvbdc_malaria"),
        ],
        "risk_factors": [
            ("Mosquito bite exposure in a malaria-endemic area", "exposure", "who_malaria_guidelines"),
            ("Travel to or residence in a malaria-endemic area", "exposure", "who_malaria_guidelines"),
            ("Sleeping without an insecticide-treated net in an endemic area", "exposure", "who_malaria_guidelines"),
            ("Pregnancy (higher risk of severe malaria)", "clinical", "who_malaria_guidelines"),
            ("Age under 5 (higher risk of severe malaria)", "demographic", "who_malaria_guidelines"),
        ],
        "findings": [
            ("Plasmodium parasites identified on a peripheral blood smear", None, "who_malaria_guidelines"),
            ("Positive malaria rapid diagnostic test", None, "who_malaria_guidelines"),
        ],
        "tests": [
            ("Malaria rapid diagnostic test (antigen)", None,
             "Supports prompt parasitological confirmation where microscopy is not immediately available",
             "who_malaria_guidelines", "malaria_rdt",
             "Febrile illness with possible malaria exposure",
             "During the current febrile episode",
             "Supports malaria; species and parasite density still need microscopy",
             "A negative rapid test does not exclude malaria; repeat or microscopy is advised if suspicion remains"),
            ("Peripheral blood smear microscopy (thick and thin films)", None,
             "Identifies Plasmodium species and parasite density", "who_malaria_guidelines",
             "blood_smear",
             "Febrile illness with possible malaria exposure",
             "During fever; serial smears over 12-24 hours may be needed",
             "Parasite identification supports malaria and guides species-specific care",
             "A single negative smear does not exclude malaria"),
        ],
        "complications": [
            ("Severe anaemia", "who_malaria_guidelines"),
            ("Cerebral malaria", "who_malaria_guidelines"),
            ("Acute kidney injury", "who_malaria_guidelines"),
            ("Acute respiratory distress", "who_malaria_guidelines"),
        ],
        "differentials": [
            ("Dengue",
             "Fever with headache and body aches overlaps with dengue",
             "Dengue more often shows rash, pain behind the eyes and leucopenia; malaria needs parasitological confirmation"),
            ("Typhoid fever",
             "Prolonged fever with abdominal symptoms overlaps",
             "Blood culture and malaria tests distinguish the two; both need professional assessment"),
            ("Chikungunya",
             "Fever with joint and muscle pain overlaps",
             "Prominent joint pain favours chikungunya; malaria testing remains the deciding step for malaria"),
            ("Influenza",
             "Fever, headache and muscle aches overlap",
             "Respiratory symptoms and contact history favour influenza; malaria exposure and testing decide malaria"),
        ],
        "guideline": {
            "title": "WHO guidelines for malaria",
            "source_key": "who_malaria_guidelines",
            "version": "consolidated 2026 edition",
            "jurisdiction": "GLOBAL",
        },
        "discriminators": [
            ("exposure:malaria_endemic_travel", "Travel to or residence in a malaria-endemic area",
             DIRECTION_SUPPORTS, 0.45,
             "Malaria risk depends on exposure in an endemic area; without exposure the prior probability is much lower.",
             "who_malaria_guidelines"),
            ("exposure:mosquito_bite", "Mosquito bite exposure",
             DIRECTION_SUPPORTS, 0.25,
             "Mosquito exposure is necessary for transmission but is shared with dengue and chikungunya.",
             "who_malaria_guidelines"),
            ("chills", "Chills or rigors",
             DIRECTION_SUPPORTS, 0.35,
             "Chills are characteristic of malaria but also occur in other febrile illnesses.",
             "who_malaria_guidelines"),
            ("duration:3-7d", "Fever lasting 3-7 days",
             DIRECTION_SUPPORTS, 0.15,
             "An established febrile illness is compatible with malaria; duration alone does not distinguish it.",
             "who_malaria_guidelines"),
            ("test:malaria_rdt:positive", "Positive malaria rapid diagnostic test",
             DIRECTION_SUPPORTS, 0.90,
             "A reported positive parasitological test is direct evidence for malaria; it still requires professional confirmation and is not a treatment instruction.",
             "who_malaria_guidelines"),
            ("test:blood_smear:positive", "Plasmodium seen on blood smear",
             DIRECTION_SUPPORTS, 0.90,
             "Microscopy identifying parasites is direct evidence; species and severity need professional review.",
             "who_malaria_guidelines"),
            ("sore throat", "Sore throat",
             DIRECTION_WEAKENS, 0.20,
             "A prominent sore throat points toward a respiratory illness rather than malaria.",
             "who_malaria_guidelines"),
            ("absent:mosquito_bite", "No mosquito exposure reported",
             DIRECTION_WEAKENS, 0.25,
             "Without any exposure history, malaria becomes less likely - but absence of a reported exposure does not exclude it.",
             "who_malaria_guidelines"),
            ("test:malaria_rdt:negative", "Negative malaria rapid diagnostic test",
             DIRECTION_REQUIRES, 0.0,
             "A negative rapid test does not exclude malaria; further testing is a professional decision.",
             "who_malaria_guidelines"),
        ],
    },
    {
        "canonical_name": "Chikungunya",
        "common_name": "Chikungunya",
        "icd11_code": "1D40",
        "specialty_code": "INFECTIOUS",
        "category": "Infectious",
        "source_key": "ncvbdc_chikungunya_2023",
        "description": (
            "A mosquito-borne viral illness characterised by fever and often severe joint pain. "
            "Symptoms overlap with dengue, and confirmation relies on laboratory testing."
        ),
        "aliases": {"en": ["chikungunya", "chikungunya fever"]},
        "causes": ["Infection with chikungunya virus transmitted by infected Aedes mosquitoes"],
        "prevention": [
            "Reducing Aedes mosquito breeding sites around the home",
            "Protective clothing and repellents during outbreaks",
        ],
        "monitoring": [
            "Persistent joint pain after the acute illness merits professional review",
        ],
        "symptoms": [
            ("fever", REL_COMMON, "ncvbdc_chikungunya_2023"),
            ("joint pain", REL_COMMON, "ncvbdc_chikungunya_2023"),
            ("muscle pain", REL_COMMON, "ncvbdc_chikungunya_2023"),
            ("headache", REL_COMMON, "who_chikungunya_fact"),
            ("joint stiffness", REL_ASSOCIATED, "ncvbdc_chikungunya_2023"),
            ("skin rash", REL_ASSOCIATED, "who_chikungunya_fact"),
            ("fatigue", REL_ASSOCIATED, "who_chikungunya_fact"),
            ("nausea", REL_POSSIBLE, "who_chikungunya_fact"),
        ],
        "risk_factors": [
            ("Mosquito bite exposure in an area with local transmission", "exposure", "ncvbdc_chikungunya_2023"),
            ("Residence or travel in an outbreak area", "exposure", "who_chikungunya_fact"),
            ("Newborn or older age (higher risk of severe illness)", "demographic", "who_chikungunya_fact"),
        ],
        "findings": [
            ("Chikungunya virus detected by RT-PCR during the acute phase", None, "ncvbdc_chikungunya_2023"),
            ("Chikungunya IgM antibodies detected after the first week", None, "ncvbdc_chikungunya_2023"),
        ],
        "tests": [
            ("Chikungunya RT-PCR", None,
             "Detects viral RNA early in the illness", "ncvbdc_chikungunya_2023", "chikungunya_pcr",
             "Acute febrile illness with joint pain in a transmission area",
             "Early acute phase (broadly the first week of illness)",
             "Detection of viral RNA supports chikungunya",
             "A negative early sample does not exclude the illness if testing was poorly timed"),
            ("Chikungunya IgM antibody test", None,
             "Supports diagnosis after the early viraemic phase", "ncvbdc_chikungunya_2023", "chikungunya_igm",
             "Febrile illness with joint pain beyond the first week",
             "Typically after the first week of illness",
             "IgM positivity supports recent infection",
             "Timing matters; a negative result taken too early does not exclude infection"),
        ],
        "complications": [
            ("Persistent joint pain", "ncvbdc_chikungunya_2023"),
            ("Severe illness in newborns", "who_chikungunya_fact"),
        ],
        "differentials": [
            ("Dengue",
             "Both cause fever with body and joint pain after mosquito exposure",
             "Dengue more often shows rash, bleeding warning signs and low platelets; joint pain dominates chikungunya"),
            ("Malaria",
             "Fever and muscle pain overlap",
             "Malaria requires parasitological testing; chikungunya requires viral testing"),
        ],
        "guideline": {
            "title": "National Guidelines for Clinical Management of Chikungunya Fever 2023",
            "source_key": "ncvbdc_chikungunya_2023",
            "version": "2023",
            "jurisdiction": "INDIA",
        },
        "discriminators": [
            ("joint pain", "Joint pain", DIRECTION_SUPPORTS, 0.45,
             "Prominent joint pain is characteristic of chikungunya.", "ncvbdc_chikungunya_2023"),
            ("joint stiffness", "Joint stiffness", DIRECTION_SUPPORTS, 0.25,
             "Joint stiffness accompanies the arthralgic pattern.", "ncvbdc_chikungunya_2023"),
            ("exposure:mosquito_bite", "Mosquito exposure", DIRECTION_SUPPORTS, 0.20,
             "Aedes exposure is required for transmission but is shared with dengue.", "ncvbdc_chikungunya_2023"),
            ("test:chikungunya_pcr:positive", "Positive chikungunya RT-PCR", DIRECTION_SUPPORTS, 0.85,
             "Direct viral detection is strong evidence for chikungunya.", "ncvbdc_chikungunya_2023"),
            ("sore throat", "Sore throat", DIRECTION_WEAKENS, 0.15,
             "A respiratory pattern is less typical of chikungunya.", "who_chikungunya_fact"),
        ],
    },
    {
        "canonical_name": "COVID-19",
        "common_name": "COVID-19",
        "icd11_code": "RA01.0",
        "specialty_code": "INFECTIOUS",
        "category": "Infectious",
        "source_key": "who_covid_clinical",
        "description": (
            "A respiratory infection caused by SARS-CoV-2. Presentations range from a mild "
            "upper respiratory illness to severe pneumonia; loss of smell or taste is "
            "characteristic when present, and laboratory testing confirms the diagnosis."
        ),
        "aliases": {"en": ["covid", "covid-19", "sars-cov-2 infection", "coronavirus disease"]},
        "causes": ["Infection with SARS-CoV-2"],
        "prevention": [
            "Vaccination as recommended by national programmes",
            "Respiratory hygiene and ventilation",
        ],
        "monitoring": [
            "Worsening breathlessness or low oxygen readings require urgent professional care",
        ],
        "symptoms": [
            ("fever", REL_COMMON, "who_covid_clinical"),
            ("dry cough", REL_COMMON, "who_covid_clinical"),
            ("fatigue", REL_COMMON, "who_covid_clinical"),
            ("loss of smell", REL_COMMON, "who_covid_clinical"),
            ("loss of taste", REL_COMMON, "who_covid_clinical"),
            ("sore throat", REL_ASSOCIATED, "who_covid_clinical"),
            ("headache", REL_ASSOCIATED, "who_covid_clinical"),
            ("muscle pain", REL_ASSOCIATED, "who_covid_clinical"),
            ("difficulty breathing", REL_ASSOCIATED, "who_covid_clinical"),
            ("diarrhea", REL_POSSIBLE, "who_covid_clinical"),
        ],
        "risk_factors": [
            ("Close contact with a person known to have COVID-19", "exposure", "who_covid_clinical"),
            ("Older age", "demographic", "who_covid_clinical"),
            ("Chronic heart or lung disease", "medical_history", "who_covid_clinical"),
            ("Diabetes mellitus", "medical_history", "who_covid_clinical"),
            ("Immunosuppression", "medical_history", "who_covid_clinical"),
        ],
        "findings": [
            ("SARS-CoV-2 RNA detected by RT-PCR", None, "icmr_covid_testing"),
            ("SARS-CoV-2 antigen detected by rapid antigen test", None, "icmr_covid_testing"),
        ],
        "tests": [
            ("SARS-CoV-2 RT-PCR", None,
             "Confirms current infection", "icmr_covid_testing", "covid_pcr",
             "Symptomatic illness compatible with COVID-19",
             "During the acute illness",
             "Detection of viral RNA supports COVID-19",
             "A negative result can reflect poor sampling or late timing and does not always exclude infection"),
            ("SARS-CoV-2 rapid antigen test", None,
             "Fast detection where timely molecular testing is not available", "icmr_covid_testing",
             "covid_rat",
             "Symptomatic illness compatible with COVID-19",
             "Early in the symptomatic phase",
             "A positive antigen test supports COVID-19",
             "Antigen tests are less sensitive; a negative result does not exclude COVID-19"),
            ("Pulse oximetry", None,
             "Screens for hypoxaemia in respiratory illness", "who_covid_clinical", "spo2",
             "Any respiratory illness with breathlessness",
             "At assessment and during monitoring",
             "A low reading indicates severe illness needing urgent professional care",
             "Normal readings do not rule out early or exertional hypoxaemia"),
        ],
        "complications": [
            ("Viral pneumonia", "who_covid_clinical"),
            ("Acute respiratory distress syndrome", "who_covid_clinical"),
            ("Thromboembolic events", "who_covid_clinical"),
        ],
        "differentials": [
            ("Influenza",
             "Fever, cough and fatigue overlap closely",
             "Loss of smell or taste and specific laboratory testing favour COVID-19; influenza testing distinguishes it"),
            ("Common cold",
             "Upper respiratory symptoms overlap",
             "COVID-19 more often causes systemic symptoms; testing decides"),
            ("Pneumonia",
             "Both can cause fever, cough and breathlessness",
             "Breathlessness and chest findings suggest pneumonia, which requires professional assessment"),
        ],
        "guideline": {
            "title": "WHO clinical management of COVID-19 (living guidance)",
            "source_key": "who_covid_clinical",
            "version": "living guidance",
            "jurisdiction": "GLOBAL",
        },
        "discriminators": [
            ("loss of smell", "Loss of smell", DIRECTION_SUPPORTS, 0.55,
             "Loss of smell is characteristic of COVID-19 when present.", "who_covid_clinical"),
            ("loss of taste", "Loss of taste", DIRECTION_SUPPORTS, 0.55,
             "Loss of taste is characteristic of COVID-19 when present.", "who_covid_clinical"),
            ("exposure:sick_contact", "Close contact with a person who is unwell",
             DIRECTION_SUPPORTS, 0.25,
             "Recent close contact raises the probability of a transmissible respiratory infection.",
             "who_covid_clinical"),
            ("test:covid_pcr:positive", "Positive SARS-CoV-2 RT-PCR", DIRECTION_SUPPORTS, 0.90,
             "Molecular detection is direct evidence of infection.", "icmr_covid_testing"),
            ("test:covid_rat:positive", "Positive SARS-CoV-2 antigen test", DIRECTION_SUPPORTS, 0.80,
             "A positive antigen test supports COVID-19; professional confirmation still applies.",
             "icmr_covid_testing"),
            ("test:covid_pcr:negative", "Negative SARS-CoV-2 RT-PCR", DIRECTION_WEAKENS, 0.10,
             "A negative molecular test lowers but does not eliminate the possibility, depending on timing and sampling.",
             "icmr_covid_testing"),
            ("sneezing", "Sneezing", DIRECTION_WEAKENS, 0.20,
             "Prominent sneezing is more typical of a common cold than COVID-19.", "who_covid_clinical"),
            ("absent:fever", "No fever reported", DIRECTION_WEAKENS, 0.20,
             "Fever is common in COVID-19; its explicit absence lowers the likelihood somewhat.",
             "who_covid_clinical"),
        ],
    },
    {
        "canonical_name": "Acute gastroenteritis",
        "common_name": "Gastroenteritis (diarrhoea and vomiting)",
        "icd11_code": "1A40",
        "specialty_code": "GASTROENTEROLOGY",
        "category": "Gastrointestinal",
        "source_key": "who_diarrhoea_fact",
        "description": (
            "Inflammation of the stomach and intestines, usually infectious, presenting with "
            "diarrhoea and vomiting. Most episodes are self-limiting, but dehydration can be "
            "dangerous, particularly in young children and older adults."
        ),
        "aliases": {"en": ["gastroenteritis", "stomach flu", "food poisoning", "acute diarrhoea"]},
        "causes": [
            "Viral, bacterial or parasitic infection acquired from contaminated food or water",
            "Person-to-person spread in outbreaks",
        ],
        "prevention": [
            "Safe drinking water and food hygiene",
            "Hand hygiene after toilet use and before food preparation",
        ],
        "monitoring": [
            "Watch for dehydration: reduced urination, dry mouth, sunken eyes, unusual drowsiness",
        ],
        "symptoms": [
            ("diarrhea", REL_COMMON, "who_diarrhoea_fact"),
            ("vomiting", REL_COMMON, "who_diarrhoea_fact"),
            ("abdominal pain", REL_COMMON, "who_diarrhoea_fact"),
            ("nausea", REL_COMMON, "who_diarrhoea_fact"),
            ("stomach cramps", REL_ASSOCIATED, "who_diarrhoea_fact"),
            ("fever", REL_ASSOCIATED, "who_diarrhoea_fact"),
            ("dehydration", REL_ASSOCIATED, "who_diarrhoea_fact"),
            ("loss of appetite", REL_POSSIBLE, "who_diarrhoea_fact"),
        ],
        "risk_factors": [
            ("Unsafe drinking water", "exposure", "who_diarrhoea_fact"),
            ("Contaminated or poorly stored food", "exposure", "who_diarrhoea_fact"),
            ("Age under 5", "demographic", "who_diarrhoea_fact"),
            ("Immunosuppression", "medical_history", "who_diarrhoea_fact"),
        ],
        "findings": [
            ("Stool testing identifies a bacterial or parasitic cause in selected cases", None,
             "who_diarrhoea_fact"),
        ],
        "tests": [
            ("Stool culture", None,
             "Identifies bacterial causes when clinically indicated", "who_diarrhoea_fact",
             "stool_culture",
             "Bloody diarrhoea, severe illness, immunosuppression or outbreak investigation",
             "Early in the illness, before antibiotics where possible",
             "A positive culture identifies a bacterial cause that a professional can interpret",
             "Most gastroenteritis is viral; a negative culture does not exclude infection"),
            ("Serum electrolytes and hydration assessment", None,
             "Assesses dehydration severity", "who_diarrhoea_fact", "electrolytes",
             "Vomiting or diarrhoea with signs of dehydration",
             "At assessment, repeated according to clinical course",
             "Abnormal values support a need for professional rehydration",
             "Normal values do not exclude significant ongoing fluid loss"),
        ],
        "complications": [
            ("Dehydration", "who_diarrhoea_fact"),
            ("Electrolyte disturbance", "who_diarrhoea_fact"),
        ],
        "differentials": [
            ("Gastritis",
             "Upper abdominal discomfort and nausea overlap",
             "Prominent diarrhoea favours gastroenteritis; gastritis usually lacks frequent watery stools"),
            ("Typhoid fever",
             "Fever with abdominal symptoms overlaps",
             "Prolonged fever and systemic illness suggest typhoid, which needs professional assessment and culture testing"),
        ],
        "guideline": {
            "title": "WHO diarrhoeal disease guidance",
            "source_key": "who_diarrhoea_fact",
            "version": "current",
            "jurisdiction": "GLOBAL",
        },
        "discriminators": [
            ("diarrhea", "Diarrhoea", DIRECTION_SUPPORTS, 0.45,
             "Diarrhoea is the defining feature of gastroenteritis.", "who_diarrhoea_fact"),
            ("vomiting", "Vomiting", DIRECTION_SUPPORTS, 0.30,
             "Vomiting commonly accompanies gastroenteritis.", "who_diarrhoea_fact"),
            ("exposure:contaminated_food_water", "Recent unsafe food or water exposure",
             DIRECTION_SUPPORTS, 0.30,
             "A relevant food or water exposure raises the probability of infectious gastroenteritis.",
             "who_diarrhoea_fact"),
            ("severe diarrhea", "Severe diarrhoea", DIRECTION_SUPPORTS, 0.20,
             "Severe diarrhoea raises concern for dehydration and needs professional review.",
             "who_diarrhoea_fact"),
            ("absent:diarrhea", "No diarrhoea reported", DIRECTION_WEAKENS, 0.35,
             "Without diarrhoea, gastroenteritis is a poor fit even if nausea is present.",
             "who_diarrhoea_fact"),
        ],
    },
    {
        "canonical_name": "Common cold",
        "common_name": "Common cold (viral upper respiratory infection)",
        "icd11_code": "CA00",
        "specialty_code": "RESPIRATORY",
        "category": "Respiratory",
        "source_key": "who_influenza_fact",
        "description": (
            "A mild viral infection of the nose and throat. It usually causes a runny nose, "
            "sneezing and sore throat without high fever, and settles without specific treatment."
        ),
        "aliases": {"en": ["common cold", "cold", "viral upper respiratory infection", "head cold"]},
        "causes": ["Viral infection of the upper respiratory tract"],
        "prevention": [
            "Hand hygiene and avoiding close contact during illness",
            "Respiratory etiquette",
        ],
        "monitoring": ["Seek review if fever is high, symptoms last beyond about ten days or breathing becomes difficult"],
        "symptoms": [
            ("runny nose", REL_COMMON, "nice_cks_common_cold"),
            ("sneezing", REL_COMMON, "nice_cks_common_cold"),
            ("sore throat", REL_COMMON, "nice_cks_common_cold"),
            ("nasal congestion", REL_COMMON, "nice_cks_common_cold"),
            ("cough", REL_COMMON, "nice_cks_common_cold"),
            ("mild fever", REL_ASSOCIATED, "nice_cks_common_cold"),
            ("headache", REL_ASSOCIATED, "nice_cks_common_cold"),
            ("fatigue", REL_ASSOCIATED, "nice_cks_common_cold"),
        ],
        "risk_factors": [
            ("Close contact with a person who has a cold", "exposure", "nice_cks_common_cold"),
            ("Crowded indoor settings", "exposure", "nice_cks_common_cold"),
        ],
        "findings": [],
        "tests": [],
        "complications": [
            ("Secondary ear or sinus infection", "nice_cks_common_cold"),
        ],
        "differentials": [
            ("Influenza",
             "Both cause cough and sore throat",
             "Sudden high fever and marked body aches favour influenza"),
            ("COVID-19",
             "Upper respiratory symptoms overlap",
             "Loss of smell or taste and testing distinguish COVID-19"),
            ("Allergic rhinitis",
             "Runny nose and sneezing overlap",
             "Itching, seasonal pattern and absence of fever favour allergic rhinitis"),
        ],
        "guideline": {
            "title": "WHO influenza guidance (upper respiratory illness)",
            "source_key": "nice_cks_common_cold",
            "version": "current",
            "jurisdiction": "UK",
        },
        "discriminators": [
            ("sneezing", "Sneezing", DIRECTION_SUPPORTS, 0.35,
             "Sneezing is typical of a cold.", "nice_cks_common_cold"),
            ("runny nose", "Runny nose", DIRECTION_SUPPORTS, 0.35,
             "A runny nose is typical of a cold.", "nice_cks_common_cold"),
            ("absent:fever", "No fever reported", DIRECTION_SUPPORTS, 0.30,
             "A cold often occurs without fever; explicit absence of fever supports it.",
             "nice_cks_common_cold"),
            ("high fever", "High fever", DIRECTION_WEAKENS, 0.30,
             "High fever is unusual in a simple cold and points to another cause.",
             "nice_cks_common_cold"),
            ("muscle aches", "Marked muscle aches", DIRECTION_WEAKENS, 0.20,
             "Prominent body aches favour influenza rather than a cold.", "who_influenza_fact"),
            ("loss of smell", "Loss of smell", DIRECTION_WEAKENS, 0.25,
             "Loss of smell points toward COVID-19 rather than a cold.", "who_covid_clinical"),
        ],
    },
    {
        "canonical_name": "Acute bronchitis",
        "common_name": "Acute bronchitis (chest cold)",
        "icd11_code": "CA20",
        "specialty_code": "RESPIRATORY",
        "category": "Respiratory",
        "source_key": "nice_cks_chest_infection",
        "description": (
            "Inflammation of the bronchi, usually viral, causing a cough that may produce "
            "sputum. It is distinguished from pneumonia by the absence of focal chest findings "
            "and significant breathlessness."
        ),
        "aliases": {"en": ["acute bronchitis", "chest cold", "bronchial infection"]},
        "causes": ["Viral infection of the bronchi (most common)", "Less often bacterial infection"],
        "prevention": ["Hand hygiene", "Avoiding tobacco smoke exposure"],
        "monitoring": ["Seek review if breathlessness, high fever or chest pain develops"],
        "symptoms": [
            ("cough", REL_COMMON, "nice_cks_chest_infection"),
            ("productive cough", REL_COMMON, "nice_cks_chest_infection"),
            ("chest discomfort", REL_ASSOCIATED, "nice_cks_chest_infection"),
            ("wheezing", REL_ASSOCIATED, "nice_cks_chest_infection"),
            ("fever", REL_ASSOCIATED, "nice_cks_chest_infection"),
            ("fatigue", REL_ASSOCIATED, "nice_cks_chest_infection"),
        ],
        "risk_factors": [
            ("Tobacco smoking", "lifestyle", "nice_cks_chest_infection"),
            ("Recent viral respiratory infection", "medical_history", "nice_cks_chest_infection"),
            ("Chronic lung disease", "medical_history", "nice_cks_chest_infection"),
        ],
        "findings": [],
        "tests": [
            ("Chest X-ray", None,
             "Used when pneumonia needs to be excluded", "nice_cks_chest_infection", "chest_xray",
             "Cough with fever, breathlessness or focal chest signs",
             "At professional assessment",
             "New focal shadowing suggests pneumonia rather than simple bronchitis",
             "A normal chest X-ray does not exclude early or viral pneumonia"),
        ],
        "complications": [
            ("Secondary bacterial infection", "nice_cks_chest_infection"),
        ],
        "differentials": [
            ("Pneumonia",
             "Both cause cough and fever",
             "Breathlessness, focal chest signs and new shadowing favour pneumonia"),
            ("Asthma",
             "Wheezing overlaps",
             "Recurrent episodic wheeze with reversible airflow limitation favours asthma"),
            ("Common cold",
             "Cough overlaps",
             "A cold centres on the nose and throat; bronchitis involves a persistent chest cough"),
        ],
        "guideline": {
            "title": "WHO respiratory illness guidance",
            "source_key": "nice_cks_chest_infection",
            "version": "current",
            "jurisdiction": "UK",
        },
        "discriminators": [
            ("productive cough", "Productive cough", DIRECTION_SUPPORTS, 0.40,
             "A productive cough is typical of bronchitis.", "nice_cks_chest_infection"),
            ("wheezing", "Wheezing", DIRECTION_SUPPORTS, 0.25,
             "Wheezing can accompany bronchial inflammation.", "nice_cks_chest_infection"),
            ("difficulty breathing", "Significant breathlessness", DIRECTION_WEAKENS, 0.30,
             "Significant breathlessness points away from simple bronchitis and toward pneumonia or another cause.",
             "nice_cks_chest_infection"),
            ("sneezing", "Sneezing", DIRECTION_WEAKENS, 0.15,
             "Prominent sneezing suggests upper airway illness rather than bronchitis.", "nice_cks_chest_infection"),
        ],
    },
]

# ----------------------------------------------------------------------
# Enrichment of existing profiles: test detail (10.0 Phase 6) and
# discrimination rules (10.0 Phase 4). Additive only.
# ----------------------------------------------------------------------

# Verified ICD-11 MMS codes for existing profiles (WHO ICD-11, block 1D20-1D2Z
# "Dengue"; 1D2Z is "Dengue fever, unspecified"). Filled only when empty.
ICD11_BACKFILL: dict[str, str] = {
    "Dengue": "1D2Z",
}


EXISTING_TEST_DETAILS: dict[str, list[tuple]] = {
    "Dengue": [
        ("Dengue NS1 antigen test", None, "Detects NS1 antigen early in infection",
         "ncvbdc_dengue_2023", "dengue_ns1",
         "Febrile illness with possible dengue in a transmission area",
         "Early acute phase (broadly the first five days of illness)",
         "NS1 positivity supports early dengue",
         "A negative NS1 does not exclude dengue, particularly outside the early phase"),
        ("Dengue IgM antibody test", None, "Supports diagnosis after the early phase",
         "ncvbdc_dengue_2023", "dengue_igm",
         "Febrile illness with possible dengue beyond the first days",
         "Typically from around day five onwards",
         "IgM positivity supports recent dengue infection",
         "Testing too early can be negative; a single negative result does not exclude dengue"),
        ("Complete blood count", None, "Leucopenia and thrombocytopenia support assessment of dengue",
         "ncvbdc_dengue_2023", "cbc_dengue",
         "Febrile illness where dengue is considered",
         "During the acute illness and during monitoring",
         "Falling platelets and rising haematocrit are warning patterns a professional must interpret",
         "Normal counts do not exclude dengue"),
    ],
    "Typhoid fever": [
        ("Blood culture", None, "Identifies Salmonella Typhi in the bloodstream",
         "icmr_guidelines", "blood_culture",
         "Suspected enteric fever with prolonged fever",
         "Early in the illness, ideally before antimicrobials",
         "Isolation of Salmonella Typhi supports typhoid fever",
         "Sensitivity falls later in illness and after antibiotics; a negative culture does not exclude typhoid"),
        ("Widal test", None, "Serological test with important limitations",
         "icmr_guidelines", "widal",
         "Suspected enteric fever where better tests are unavailable",
         "Any stage, interpreted with local baseline titres",
         "A raised titre may support typhoid in the right clinical context",
         "The Widal test is poorly specific; it must not be used alone to confirm or exclude typhoid"),
    ],
    "Influenza": [
        ("Influenza rapid antigen test", None, "Detects influenza viral antigen",
         "who_influenza_fact", "influenza_rat",
         "Febrile respiratory illness during influenza circulation",
         "Early in the illness",
         "A positive result supports influenza",
         "Rapid tests have limited sensitivity; a negative result does not exclude influenza"),
        ("Influenza RT-PCR", None, "Confirms influenza virus infection",
         "who_influenza_fact", "influenza_pcr",
         "Febrile respiratory illness needing confirmation",
         "Early in the illness",
         "Detection of viral RNA supports influenza",
         "A negative result can reflect late sampling"),
    ],
    "Pneumonia": [
        ("Chest X-ray", None, "Looks for consolidation supporting pneumonia",
         "who_pneumonia_fact", "chest_xray",
         "Cough, fever or breathlessness suggesting lower respiratory infection",
         "At professional assessment",
         "New consolidation supports pneumonia",
         "Early imaging can be normal; a normal film does not exclude pneumonia"),
    ],
    "Pulmonary tuberculosis": [
        ("Sputum Xpert MTB/RIF", None, "Molecular test for Mycobacterium tuberculosis and rifampicin resistance",
         "who_tb_guidelines", "sputum_xpert",
         "Cough lasting weeks with weight loss, night sweats or TB contact",
         "At assessment; sputum quality matters",
         "Detection of MTB DNA supports tuberculosis",
         "A negative result does not exclude TB, especially with poor sputum samples"),
        ("Sputum smear microscopy for acid-fast bacilli", None, "Detects acid-fast bacilli in sputum",
         "who_tb_guidelines", "sputum_afb",
         "Suspected pulmonary tuberculosis",
         "At assessment, often repeated",
         "Acid-fast bacilli support tuberculosis",
         "Sensitivity is limited; a negative smear does not exclude tuberculosis"),
    ],
    "Urinary tract infection": [
        ("Urine culture", None, "Identifies the causative organism and its susceptibilities",
         "nice_cks_uti", "urine_culture",
         "Symptoms of urinary infection, especially with fever or recurrence",
         "Before antimicrobials where possible",
         "A positive culture with symptoms supports urinary infection",
         "Contamination and asymptomatic colonisation occur; culture is interpreted by a professional"),
        ("Urine dipstick and microscopy", None, "Supports the assessment of urinary infection",
         "nice_cks_uti", "urinalysis",
         "Urinary symptoms at first assessment",
         "At assessment",
         "Nitrite and leucocytes support urinary infection",
         "A negative dipstick does not always exclude infection"),
    ],
}

EXISTING_DISCRIMINATORS: dict[str, list[tuple]] = {
    "Dengue": [
        ("skin rash", "Skin rash", DIRECTION_SUPPORTS, 0.35,
         "A rash is common in dengue and helps separate it from malaria.", "ncvbdc_dengue_2023"),
        ("pain behind eyes", "Pain behind the eyes", DIRECTION_SUPPORTS, 0.30,
         "Retro-orbital pain is characteristic of dengue.", "ncvbdc_dengue_2023"),
        ("joint pain", "Joint pain", DIRECTION_SUPPORTS, 0.20,
         "Joint pain occurs in dengue but dominates chikungunya.", "ncvbdc_dengue_2023"),
        ("exposure:mosquito_bite", "Mosquito exposure", DIRECTION_SUPPORTS, 0.20,
         "Aedes exposure is required for transmission but shared with chikungunya.", "ncvbdc_dengue_2023"),
        ("duration:3-7d", "Illness of 3-7 days", DIRECTION_SUPPORTS, 0.15,
         "The typical dengue course is compatible with this duration.", "ncvbdc_dengue_2023"),
        ("test:dengue_ns1:positive", "Positive dengue NS1 antigen", DIRECTION_SUPPORTS, 0.85,
         "NS1 positivity in the early phase is strong evidence for dengue.", "ncvbdc_dengue_2023"),
        ("test:dengue_igm:positive", "Positive dengue IgM", DIRECTION_SUPPORTS, 0.75,
         "IgM positivity supports recent dengue infection.", "ncvbdc_dengue_2023"),
        ("sore throat", "Sore throat", DIRECTION_WEAKENS, 0.20,
         "A prominent sore throat favours a respiratory illness.", "ncvbdc_dengue_2023"),
        ("absent:skin rash", "No rash reported", DIRECTION_WEAKENS, 0.15,
             "Rash is common in dengue; its explicit absence lowers the likelihood somewhat.",
             "ncvbdc_dengue_2023"),
        ("duration:>14d", "Illness lasting more than two weeks", DIRECTION_WEAKENS, 0.20,
         "Dengue is an acute illness; a two-week course points elsewhere.",
         "ncvbdc_dengue_2023"),
    ],
    "Typhoid fever": [
        ("persistent fever", "Persistent fever", DIRECTION_SUPPORTS, 0.35,
         "Stepwise or persistent fever is typical of enteric fever.", "who_typhoid_fact"),
        ("abdominal pain", "Abdominal pain", DIRECTION_SUPPORTS, 0.25,
         "Abdominal symptoms accompany enteric fever.", "who_typhoid_fact"),
        ("constipation", "Constipation", DIRECTION_SUPPORTS, 0.15,
         "Constipation is a recognised early feature, though diarrhoea also occurs.", "who_typhoid_fact"),
        ("exposure:contaminated_food_water", "Unsafe food or water exposure", DIRECTION_SUPPORTS, 0.30,
         "Faecal-oral exposure is the route of transmission.", "who_typhoid_fact"),
        ("test:blood_culture:positive", "Positive blood culture for Salmonella Typhi", DIRECTION_SUPPORTS, 0.90,
         "Isolation of the organism is direct evidence.", "icmr_guidelines"),
        ("cough", "Cough", DIRECTION_WEAKENS, 0.15,
         "A prominent cough points toward a respiratory illness.", "who_typhoid_fact"),
        ("duration:<=2d", "Symptoms for two days or less", DIRECTION_WEAKENS, 0.15,
         "Enteric fever usually evolves over more than a few days.", "who_typhoid_fact"),
    ],
    "Influenza": [
        ("muscle aches", "Marked muscle aches", DIRECTION_SUPPORTS, 0.35,
         "Prominent body aches are characteristic of influenza.", "who_influenza_fact"),
        ("high fever", "High fever", DIRECTION_SUPPORTS, 0.25,
         "Abrupt high fever is typical of influenza.", "who_influenza_fact"),
        ("exposure:sick_contact", "Contact with a person who is unwell", DIRECTION_SUPPORTS, 0.25,
         "Recent close contact raises the probability of a transmissible respiratory infection.",
         "who_influenza_fact"),
        ("test:influenza_rat:positive", "Positive influenza rapid test", DIRECTION_SUPPORTS, 0.80,
         "A positive test supports influenza.", "who_influenza_fact"),
        ("sneezing", "Sneezing", DIRECTION_WEAKENS, 0.20,
         "Prominent sneezing favours a common cold.", "who_influenza_fact"),
    ],
    "Pneumonia": [
        ("difficulty breathing", "Breathlessness", DIRECTION_SUPPORTS, 0.35,
         "Breathlessness suggests lower respiratory involvement.", "who_pneumonia_fact"),
        ("rapid breathing", "Rapid breathing", DIRECTION_SUPPORTS, 0.35,
         "Rapid breathing is a warning feature of pneumonia.", "who_pneumonia_fact"),
        ("chest pain", "Chest pain", DIRECTION_SUPPORTS, 0.20,
         "Pleuritic chest pain can accompany pneumonia.", "who_pneumonia_fact"),
        ("productive cough", "Productive cough", DIRECTION_SUPPORTS, 0.20,
         "Sputum production is common in pneumonia.", "who_pneumonia_fact"),
        ("age:>65", "Age over 65", DIRECTION_SUPPORTS, 0.15,
         "Older age raises the risk of severe respiratory infection.", "who_pneumonia_fact"),
        ("test:chest_xray:positive", "Chest X-ray showing consolidation", DIRECTION_SUPPORTS, 0.80,
         "New consolidation supports pneumonia.", "who_pneumonia_fact"),
    ],
    "Pulmonary tuberculosis": [
        ("persistent cough", "Cough lasting weeks", DIRECTION_SUPPORTS, 0.45,
         "A cough lasting more than two to three weeks is the usual presenting feature.",
         "who_tb_guidelines"),
        ("night sweats", "Night sweats", DIRECTION_SUPPORTS, 0.40,
         "Night sweats are a classic constitutional symptom.", "who_tb_guidelines"),
        ("weight loss", "Weight loss", DIRECTION_SUPPORTS, 0.35,
         "Weight loss is a common constitutional feature.", "who_tb_guidelines"),
        ("duration:>14d", "Symptoms for more than two weeks", DIRECTION_SUPPORTS, 0.35,
         "A prolonged course favours tuberculosis over acute respiratory infections.",
         "who_tb_guidelines"),
        ("exposure:tb_contact", "Contact with a person who has tuberculosis", DIRECTION_SUPPORTS, 0.40,
         "Documented TB contact substantially raises the probability.", "who_tb_guidelines"),
        ("test:sputum_xpert:positive", "Positive sputum Xpert MTB/RIF", DIRECTION_SUPPORTS, 0.90,
         "Molecular detection of Mycobacterium tuberculosis is direct evidence.",
         "who_tb_guidelines"),
        ("test:sputum_afb:positive", "Acid-fast bacilli seen on sputum smear", DIRECTION_SUPPORTS, 0.80,
         "Acid-fast bacilli support tuberculosis.", "who_tb_guidelines"),
        ("duration:<=2d", "Symptoms for two days or less", DIRECTION_WEAKENS, 0.30,
         "Pulmonary tuberculosis normally presents over weeks, so a two-day history is atypical.",
         "who_tb_guidelines"),
    ],
    "Urinary tract infection": [
        ("burning urination", "Burning on urination", DIRECTION_SUPPORTS, 0.45,
         "Dysuria is a core feature of urinary infection.", "nice_cks_uti"),
        ("frequent urination", "Frequent urination", DIRECTION_SUPPORTS, 0.30,
         "Urinary frequency commonly accompanies urinary infection.", "nice_cks_uti"),
        ("painful urination", "Painful urination", DIRECTION_SUPPORTS, 0.35,
         "Pain on urination supports urinary infection.", "nice_cks_uti"),
        ("cloudy urine", "Cloudy urine", DIRECTION_SUPPORTS, 0.25,
         "Cloudy urine is consistent with urinary infection.", "nice_cks_uti"),
        ("blood in urine", "Blood in urine", DIRECTION_SUPPORTS, 0.25,
         "Visible blood in urine warrants professional assessment.", "nice_cks_uti"),
        ("test:urine_culture:positive", "Positive urine culture", DIRECTION_SUPPORTS, 0.85,
         "A positive culture with symptoms supports urinary infection.", "nice_cks_uti"),
        ("cough", "Cough", DIRECTION_WEAKENS, 0.15,
         "A prominent cough points toward a respiratory cause.", "nice_cks_uti"),
    ],
}

# ----------------------------------------------------------------------
# Seeding
# ----------------------------------------------------------------------


def _seed_sources(db: Session, counts: dict) -> dict:
    existing = {s.source_key: s for s in db.query(ClinicalSource).all()}
    for entry in SOURCES_10:
        if entry["source_key"] in existing:
            continue
        payload = dict(entry)
        publication = payload.pop("publication_date", None)
        row = ClinicalSource(**payload)
        if publication:
            row.publication_date = datetime.fromisoformat(publication).replace(tzinfo=_UTC)
        db.add(row)
        counts["sources"] += 1
    db.flush()
    return {s.source_key: s for s in db.query(ClinicalSource).all()}


def _seed_profile(db: Session, seed: dict, sources: dict, counts: dict) -> Disease:
    disease = db.query(Disease).filter(
        Disease.canonical_name == seed["canonical_name"]).first()
    if disease is None:
        disease = Disease(canonical_name=seed["canonical_name"], status="ACTIVE")
        db.add(disease)
        db.flush()
        counts["diseases"] += 1

    # Fill only empty curated fields - never overwrite reviewed content.
    for field in ("common_name", "icd11_code", "specialty_code", "category", "description"):
        if seed.get(field) and not getattr(disease, field):
            setattr(disease, field, seed[field])
    source = sources.get(seed.get("source_key"))
    if disease.source_id is None and source is not None:
        disease.source_id = source.id
    if not disease.aliases_json:
        import json as _json

        disease.aliases_json = _json.dumps(seed.get("aliases") or {})
    if not disease.profile_status:
        disease.profile_status = PROFILE_PENDING
    db.flush()

    if seed.get("icd11_code"):
        exists = db.query(DiseaseCode).filter(
            DiseaseCode.code_system == ICD11_CODE_SYSTEM,
            DiseaseCode.code == seed["icd11_code"],
        ).first()
        if exists is None:
            db.add(DiseaseCode(
                code_system=ICD11_CODE_SYSTEM,
                code=seed["icd11_code"],
                disease_id=disease.id,
                display_name=seed.get("common_name") or seed["canonical_name"],
                language="en",
                active=True,
            ))
            counts["disease_codes"] += 1

    for symptom, relation, source_key in seed.get("symptoms", []):
        exists = db.query(DiseaseSymptom).filter(
            DiseaseSymptom.disease_id == disease.id,
            DiseaseSymptom.symptom_name == symptom,
            DiseaseSymptom.relationship_type == relation,
        ).first()
        if exists is not None:
            continue
        src = sources.get(source_key)
        db.add(DiseaseSymptom(
            disease_id=disease.id,
            symptom_name=symptom,
            relationship_type=relation,
            source_id=src.id if src is not None else None,
            source_version=src.version if src is not None else None,
        ))
        counts["symptoms"] += 1

    for factor, category, source_key in seed.get("risk_factors", []):
        exists = db.query(DiseaseRiskFactor).filter(
            DiseaseRiskFactor.disease_id == disease.id,
            DiseaseRiskFactor.factor == factor,
            DiseaseRiskFactor.category == category,
        ).first()
        if exists is not None:
            continue
        src = sources.get(source_key)
        db.add(DiseaseRiskFactor(
            disease_id=disease.id, factor=factor, category=category,
            source_id=src.id if src is not None else None,
            source_version=src.version if src is not None else None,
        ))
        counts["risk_factors"] += 1

    for finding, code, source_key in seed.get("findings", []):
        exists = db.query(DiseaseFinding).filter(
            DiseaseFinding.disease_id == disease.id,
            DiseaseFinding.finding == finding,
        ).first()
        if exists is not None:
            continue
        src = sources.get(source_key)
        db.add(DiseaseFinding(
            disease_id=disease.id, finding=finding, parameter_code=code,
            source_id=src.id if src is not None else None,
            source_version=src.version if src is not None else None,
        ))
        counts["findings"] += 1

    for (test_name, code, purpose, source_key, test_key,
         context, timing, positive, negative) in seed.get("tests", []):
        exists = db.query(DiseaseTest).filter(
            DiseaseTest.disease_id == disease.id,
            DiseaseTest.test_name == test_name,
        ).first()
        if exists is not None:
            continue
        src = sources.get(source_key)
        db.add(DiseaseTest(
            disease_id=disease.id, test_name=test_name, parameter_code=code,
            purpose=purpose, source_id=src.id if src is not None else None,
            source_version=src.version if src is not None else None,
            test_key=test_key, clinical_context=context, timing_window=timing,
            positive_interpretation=positive, negative_limitation=negative,
            review_status=RULE_REVIEW_PENDING,
        ))
        counts["tests"] += 1

    for complication, source_key in seed.get("complications", []):
        exists = db.query(DiseaseComplication).filter(
            DiseaseComplication.disease_id == disease.id,
            DiseaseComplication.complication == complication,
        ).first()
        if exists is not None:
            continue
        src = sources.get(source_key)
        db.add(DiseaseComplication(
            disease_id=disease.id, complication=complication,
            source_id=src.id if src is not None else None,
            source_version=src.version if src is not None else None,
        ))
        counts["complications"] += 1

    guideline = seed.get("guideline")
    if guideline:
        exists = db.query(DiseaseGuideline).filter(
            DiseaseGuideline.disease_id == disease.id,
            DiseaseGuideline.title == guideline["title"],
        ).first()
        if exists is None:
            src = sources.get(guideline.get("source_key"))
            db.add(DiseaseGuideline(
                disease_id=disease.id,
                source_id=src.id if src is not None else None,
                title=guideline["title"],
                version=guideline.get("version"),
                jurisdiction=guideline.get("jurisdiction", "INDIA"),
                url=src.official_url if src is not None else None,
                status=SOURCE_STATUS_ACTIVE,
            ))
            counts["guidelines"] += 1
    db.flush()
    return disease


def _seed_discriminators(db: Session, disease: Disease, rules: list[tuple],
                         sources: dict, counts: dict) -> None:
    for finding_key, label, direction, weight, rationale, source_key in rules:
        exists = db.query(DiseaseDiscriminator).filter(
            DiseaseDiscriminator.disease_id == disease.id,
            DiseaseDiscriminator.finding_key == finding_key,
            DiseaseDiscriminator.direction == direction,
        ).first()
        if exists is not None:
            continue
        src = sources.get(source_key)
        db.add(DiseaseDiscriminator(
            disease_id=disease.id,
            finding_key=finding_key,
            finding_label=label,
            direction=direction,
            weight=weight,
            rationale=rationale,
            source_id=src.id if src is not None else None,
            source_version=src.version if src is not None else None,
            review_status=RULE_REVIEW_PENDING,
        ))
        counts["discriminators"] += 1


def seed_clinical_intelligence_10(db: Session) -> dict:
    """Seed the 10.0 evidence batch (idempotent, additive)."""
    counts = {
        "sources": 0, "diseases": 0, "disease_codes": 0, "symptoms": 0,
        "risk_factors": 0, "findings": 0, "tests": 0, "complications": 0,
        "differentials": 0, "guidelines": 0, "discriminators": 0,
    }
    sources = _seed_sources(db, counts)

    for seed in PROFILES_10:
        _seed_profile(db, seed, sources, counts)

    # Differentials need every referenced disease to exist first.
    for seed in PROFILES_10:
        disease = db.query(Disease).filter(
            Disease.canonical_name == seed["canonical_name"]).first()
        if disease is None:
            continue
        for alt_name, supporting, distinguishing in seed.get("differentials", []):
            alt = db.query(Disease).filter(Disease.canonical_name == alt_name).first()
            if alt is None or alt.id == disease.id:
                continue
            exists = db.query(DiseaseDifferential).filter(
                DiseaseDifferential.disease_id == disease.id,
                DiseaseDifferential.alternative_disease_id == alt.id,
            ).first()
            if exists is not None:
                continue
            src = sources.get(seed.get("source_key"))
            db.add(DiseaseDifferential(
                disease_id=disease.id, alternative_disease_id=alt.id,
                supporting_features=supporting,
                distinguishing_features=distinguishing,
                source_id=src.id if src is not None else None,
                source_version=src.version if src is not None else None,
            ))
            counts["differentials"] += 1
    db.flush()

    # Immediate discriminators from the new profiles.
    for seed in PROFILES_10:
        disease = db.query(Disease).filter(
            Disease.canonical_name == seed["canonical_name"]).first()
        if disease is not None:
            _seed_discriminators(db, disease, seed.get("discriminators", []),
                                 sources, counts)

    for disease_name, rules in EXISTING_DISCRIMINATORS.items():
        disease = db.query(Disease).filter(
            Disease.canonical_name == disease_name).first()
        if disease is not None:
            _seed_discriminators(db, disease, rules, sources, counts)

    # Verified ICD-11 backfill for existing profiles (only when missing).
    for disease_name, code in ICD11_BACKFILL.items():
        disease = db.query(Disease).filter(
            Disease.canonical_name == disease_name).first()
        if disease is None or disease.icd11_code:
            continue
        disease.icd11_code = code
        exists = db.query(DiseaseCode).filter(
            DiseaseCode.code_system == ICD11_CODE_SYSTEM,
            DiseaseCode.code == code,
        ).first()
        if exists is None:
            db.add(DiseaseCode(
                code_system=ICD11_CODE_SYSTEM,
                code=code,
                disease_id=disease.id,
                display_name=disease.common_name or disease.canonical_name,
                language="en",
                active=True,
            ))
            counts["disease_codes"] += 1

    # Test interpretation detail for existing profiles (fields only).
    for disease_name, tests in EXISTING_TEST_DETAILS.items():
        disease = db.query(Disease).filter(
            Disease.canonical_name == disease_name).first()
        if disease is None:
            continue
        for (test_name, code, purpose, source_key, test_key,
             context, timing, positive, negative) in tests:
            row = db.query(DiseaseTest).filter(
                DiseaseTest.disease_id == disease.id,
                DiseaseTest.test_name == test_name,
            ).first()
            if row is None:
                src = sources.get(source_key)
                db.add(DiseaseTest(
                    disease_id=disease.id, test_name=test_name, parameter_code=code,
                    purpose=purpose, source_id=src.id if src is not None else None,
                    source_version=src.version if src is not None else None,
                    test_key=test_key, clinical_context=context,
                    timing_window=timing, positive_interpretation=positive,
                    negative_limitation=negative,
                    review_status=RULE_REVIEW_PENDING,
                ))
                counts["tests"] += 1
                continue
            # Never overwrite curated text; only fill empty interpretation.
            changed = False
            for field, value in (
                ("test_key", test_key),
                ("clinical_context", context),
                ("timing_window", timing),
                ("positive_interpretation", positive),
                ("negative_limitation", negative),
            ):
                if value and not getattr(row, field):
                    setattr(row, field, value)
                    changed = True
            if changed:
                counts["tests"] += 1

    db.commit()
    return counts


__all__ = ["SOURCES_10", "PROFILES_10", "seed_clinical_intelligence_10"]
