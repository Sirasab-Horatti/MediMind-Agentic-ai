"""
MediMind 9.1 - Disease Knowledge Expansion (CONTROLLED, SOURCE-ATTRIBUTED).

This module strengthens the EXISTING 9.0 clinical knowledge layer. It does
not create a parallel database and does not modify the ML artifact:

  * adds curated sources for the disease categories that had no coverage
  * adds structured disease knowledge (23 diseases across the 12 required
    categories) using the EXISTING disease_* tables
  * enriches the 10 original diseases with causes / prevention / monitoring
    / red-flag summaries and dataset-label aliases
  * adds curated symptom concept metadata to symptom_dictionary
  * registers the laboratory parameters needed by report integration

Ground rules (unchanged from 9.0):
  * every relationship cites a source; no relationship is invented
  * descriptions are short, factual summaries written for this project
  * no copyrighted guideline text is copied
  * seeding is idempotent: re-running never duplicates rows
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from backend.database.tables import (
    AUTHORITY_TIER_1,
    Specialty,
    AUTHORITY_TIER_2,
    AUTHORITY_TIER_3,
    AUTHORITY_TIER_4,
    ClinicalParameter,
    ClinicalRedFlag,
    ClinicalReferenceRange,
    ClinicalSource,
    Disease,
    DiseaseCode,
    DiseaseComplication,
    DiseaseDifferential,
    DiseaseEvidenceLink,
    DiseaseFinding,
    DiseaseGuideline,
    DiseaseRiskFactor,
    DiseaseSpecialtyLink,
    DiseaseSymptom,
    DiseaseTest,
    ICD11_CODE_SYSTEM,
    JURISDICTION_GLOBAL,
    JURISDICTION_INDIA,
    JURISDICTION_UK,
    JURISDICTION_US,
    REL_ASSOCIATED,
    REL_COMMON,
    REL_POSSIBLE,
    REL_RED_FLAG,
    SOURCE_STATUS_ACTIVE,
    SOURCE_STATUS_APPROVED,
    SOURCE_TYPE_ACADEMIC_HOSPITAL,
    SOURCE_TYPE_GOVERNMENT,
    SOURCE_TYPE_NATIONAL_GUIDELINE,
    SOURCE_TYPE_PEER_REVIEWED,
    SOURCE_TYPE_SPECIALTY_SOCIETY,
    SOURCE_TYPE_WHO,
    SymptomDictionary,
)

# Evidence levels used on disease-symptom relationships. These describe the
# TYPE of supporting document - never a fabricated "percentage accuracy".
EVID_GUIDELINE = "GUIDELINE_RECOMMENDATION"
EVID_REVIEW = "SYSTEMATIC_REVIEW"
EVID_OBS = "OBSERVATIONAL"
EVID_CONSENSUS = "EXPERT_CONSENSUS"

_UTC = timezone.utc


# ----------------------------------------------------------------------
# Sources for the categories that had no dedicated reference (all real,
# publicly documented organisations/documents; metadata only).
# ----------------------------------------------------------------------

EXPANSION_SOURCES: list[dict] = [
    {
        "source_key": "gold_2024_copd",
        "name": "Global Strategy for Prevention, Diagnosis and Management of COPD (GOLD)",
        "organization": "Global Initiative for Chronic Obstructive Lung Disease",
        "country": None,
        "source_type": SOURCE_TYPE_SPECIALTY_SOCIETY,
        "authority_tier": AUTHORITY_TIER_2,
        "specialty": "RESPIRATORY",
        "official_url": "https://goldcopd.org",
        "license_note": "Guideline metadata only; no guideline text reproduced.",
        "jurisdiction": JURISDICTION_GLOBAL,
        "version": "2024 report",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 30,
        "publication_date": "2023-11-01",
    },
    {
        "source_key": "aria_2019_rhinitis",
        "name": "ARIA guidelines - Allergic Rhinitis and its Impact on Asthma",
        "organization": "ARIA initiative",
        "country": None,
        "source_type": SOURCE_TYPE_SPECIALTY_SOCIETY,
        "authority_tier": AUTHORITY_TIER_2,
        "specialty": "RESPIRATORY",
        "official_url": "https://www.ariascience.org",
        "license_note": "Guideline metadata only.",
        "jurisdiction": JURISDICTION_GLOBAL,
        "version": "2019 revision",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 30,
        "publication_date": "2019-01-01",
    },
    {
        "source_key": "cdc_influenza",
        "name": "CDC influenza (flu) information for health professionals",
        "organization": "Centers for Disease Control and Prevention",
        "country": "United States",
        "source_type": SOURCE_TYPE_GOVERNMENT,
        "authority_tier": AUTHORITY_TIER_1,
        "specialty": "RESPIRATORY",
        "official_url": "https://www.cdc.gov/flu/",
        "license_note": "Public-domain US government information; short factual statements only.",
        "jurisdiction": JURISDICTION_US,
        "version": "current online edition",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 20,
        "publication_date": "2024-08-01",
    },
    {
        "source_key": "who_covid19",
        "name": "WHO coronavirus disease (COVID-19) information and guidance",
        "organization": "World Health Organization",
        "country": None,
        "source_type": SOURCE_TYPE_WHO,
        "authority_tier": AUTHORITY_TIER_1,
        "specialty": "INFECTIOUS",
        "official_url": "https://www.who.int/emergencies/diseases/novel-coronavirus-2019",
        "license_note": "Metadata and short factual statements only.",
        "jurisdiction": JURISDICTION_GLOBAL,
        "version": "current online edition",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 10,
        "publication_date": "2024-01-01",
    },
    {
        "source_key": "aha_asa_2019_stroke",
        "name": "2019 AHA/ASA Guidelines for the Early Management of Acute Ischemic Stroke",
        "organization": "American Heart Association / American Stroke Association",
        "country": "United States",
        "source_type": SOURCE_TYPE_SPECIALTY_SOCIETY,
        "authority_tier": AUTHORITY_TIER_2,
        "specialty": "NEUROLOGY",
        "official_url": "https://www.ahajournals.org/doi/10.1161/STR.0000000000000211",
        "license_note": "Guideline metadata only.",
        "jurisdiction": JURISDICTION_GLOBAL,
        "version": "2019",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 30,
        "publication_date": "2019-12-01",
    },
    {
        "source_key": "ilae_epilepsy",
        "name": "ILAE classification and diagnostic guidance for epilepsies",
        "organization": "International League Against Epilepsy",
        "country": None,
        "source_type": SOURCE_TYPE_SPECIALTY_SOCIETY,
        "authority_tier": AUTHORITY_TIER_2,
        "specialty": "NEUROLOGY",
        "official_url": "https://www.ilae.org/guidelines",
        "license_note": "Classification metadata only.",
        "jurisdiction": JURISDICTION_GLOBAL,
        "version": "2017 classification (current)",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 30,
        "publication_date": "2017-03-01",
    },
    {
        "source_key": "nice_ng71_parkinsons",
        "name": "NICE NG71 - Parkinson's disease in adults",
        "organization": "National Institute for Health and Care Excellence (UK)",
        "country": "United Kingdom",
        "source_type": SOURCE_TYPE_NATIONAL_GUIDELINE,
        "authority_tier": AUTHORITY_TIER_1,
        "specialty": "NEUROLOGY",
        "official_url": "https://www.nice.org.uk/guidance/ng71",
        "license_note": "Guideline metadata only.",
        "jurisdiction": JURISDICTION_UK,
        "version": "NG71 (updated)",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 10,
        "publication_date": "2017-07-01",
    },
    {
        "source_key": "acg_clinical_guidelines",
        "name": "American College of Gastroenterology clinical guidelines",
        "organization": "American College of Gastroenterology",
        "country": "United States",
        "source_type": SOURCE_TYPE_SPECIALTY_SOCIETY,
        "authority_tier": AUTHORITY_TIER_2,
        "specialty": "GASTROENTEROLOGY",
        "official_url": "https://gi.org/guidelines/",
        "license_note": "Guideline metadata only.",
        "jurisdiction": JURISDICTION_GLOBAL,
        "version": "current",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 30,
    },
    {
        "source_key": "who_hepatitis",
        "name": "WHO hepatitis fact sheets and guidance",
        "organization": "World Health Organization",
        "country": None,
        "source_type": SOURCE_TYPE_WHO,
        "authority_tier": AUTHORITY_TIER_1,
        "specialty": "HEPATOLOGY",
        "official_url": "https://www.who.int/health-topics/hepatitis",
        "license_note": "Metadata and short factual statements only.",
        "jurisdiction": JURISDICTION_GLOBAL,
        "version": "current online edition",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 10,
    },
    {
        "source_key": "aasld_practice_guidance",
        "name": "AASLD practice guidance and guidelines",
        "organization": "American Association for the Study of Liver Diseases",
        "country": "United States",
        "source_type": SOURCE_TYPE_SPECIALTY_SOCIETY,
        "authority_tier": AUTHORITY_TIER_2,
        "specialty": "HEPATOLOGY",
        "official_url": "https://www.aasld.org/practice-guidelines",
        "license_note": "Guideline metadata only.",
        "jurisdiction": JURISDICTION_GLOBAL,
        "version": "current",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 30,
    },
    {
        "source_key": "acr_oa_2019",
        "name": "2019 ACR/Arthritis Foundation guideline for the management of osteoarthritis",
        "organization": "American College of Rheumatology",
        "country": "United States",
        "source_type": SOURCE_TYPE_SPECIALTY_SOCIETY,
        "authority_tier": AUTHORITY_TIER_2,
        "specialty": "RHEUMATOLOGY",
        "official_url": "https://rheumatology.org/clinical-practice-guidelines",
        "license_note": "Guideline metadata only.",
        "jurisdiction": JURISDICTION_GLOBAL,
        "version": "2019",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 30,
        "publication_date": "2019-11-01",
    },
    {
        "source_key": "nih_osteoporosis",
        "name": "NIH Osteoporosis and Related Bone Diseases - health information",
        "organization": "National Institutes of Health (US)",
        "country": "United States",
        "source_type": SOURCE_TYPE_GOVERNMENT,
        "authority_tier": AUTHORITY_TIER_2,
        "specialty": "RHEUMATOLOGY",
        "official_url": "https://www.bones.nih.gov/health-info/bone/osteoporosis",
        "license_note": "Public-domain US government information; short factual statements only.",
        "jurisdiction": JURISDICTION_US,
        "version": "current online edition",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 30,
    },
    {
        "source_key": "aad_psoriasis_guideline",
        "name": "AAD psoriasis clinical guidelines",
        "organization": "American Academy of Dermatology",
        "country": "United States",
        "source_type": SOURCE_TYPE_SPECIALTY_SOCIETY,
        "authority_tier": AUTHORITY_TIER_2,
        "specialty": "DERMATOLOGY",
        "official_url": "https://www.aad.org/member/clinical-quality/guidelines/psoriasis",
        "license_note": "Guideline metadata only.",
        "jurisdiction": JURISDICTION_GLOBAL,
        "version": "current",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 30,
    },
    {
        "source_key": "who_mental_health",
        "name": "WHO mental health fact sheets and mhGAP guidance",
        "organization": "World Health Organization",
        "country": None,
        "source_type": SOURCE_TYPE_WHO,
        "authority_tier": AUTHORITY_TIER_1,
        "specialty": "MENTAL_HEALTH",
        "official_url": "https://www.who.int/health-topics/mental-health",
        "license_note": "Metadata and short factual statements only.",
        "jurisdiction": JURISDICTION_GLOBAL,
        "version": "current online edition",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 10,
    },
    {
        "source_key": "apa_dsm5tr",
        "name": "DSM-5-TR classification (diagnostic criteria reference)",
        "organization": "American Psychiatric Association",
        "country": "United States",
        "source_type": SOURCE_TYPE_SPECIALTY_SOCIETY,
        "authority_tier": AUTHORITY_TIER_2,
        "specialty": "MENTAL_HEALTH",
        "official_url": "https://www.psychiatry.org/psychiatrists/practice/dsm",
        "license_note": "Classification metadata only; no diagnostic criteria text reproduced.",
        "jurisdiction": JURISDICTION_GLOBAL,
        "version": "DSM-5-TR (2022)",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 30,
        "publication_date": "2022-03-01",
    },
    {
        "source_key": "niddk_kidney_stones",
        "name": "NIDDK kidney stones health information",
        "organization": "National Institute of Diabetes and Digestive and Kidney Diseases (US)",
        "country": "United States",
        "source_type": SOURCE_TYPE_GOVERNMENT,
        "authority_tier": AUTHORITY_TIER_2,
        "specialty": "RENAL",
        "official_url": "https://www.niddk.nih.gov/health-information/urologic-diseases/kidney-stones",
        "license_note": "Public-domain US government information; short factual statements only.",
        "jurisdiction": JURISDICTION_US,
        "version": "current online edition",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 30,
    },
    {
        "source_key": "idsa_uti_guideline",
        "name": "IDSA clinical practice guideline for uncomplicated cystitis and pyelonephritis",
        "organization": "Infectious Diseases Society of America",
        "country": "United States",
        "source_type": SOURCE_TYPE_SPECIALTY_SOCIETY,
        "authority_tier": AUTHORITY_TIER_2,
        "specialty": "RENAL",
        "official_url": "https://www.idsociety.org/practice-guideline/",
        "license_note": "Guideline metadata only.",
        "jurisdiction": JURISDICTION_GLOBAL,
        "version": "2010 (current)",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 30,
        "publication_date": "2010-03-01",
    },
    {
        "source_key": "ata_thyroid_guidelines",
        "name": "American Thyroid Association clinical practice guidelines",
        "organization": "American Thyroid Association",
        "country": "United States",
        "source_type": SOURCE_TYPE_SPECIALTY_SOCIETY,
        "authority_tier": AUTHORITY_TIER_2,
        "specialty": "ENDOCRINE",
        "official_url": "https://www.thyroid.org/professionals/ata-professional-guidelines/",
        "license_note": "Guideline metadata only.",
        "jurisdiction": JURISDICTION_GLOBAL,
        "version": "current",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 30,
    },
    {
        "source_key": "who_dengue_guidelines",
        "name": "WHO dengue guidelines for diagnosis, treatment, prevention and control",
        "organization": "World Health Organization",
        "country": None,
        "source_type": SOURCE_TYPE_WHO,
        "authority_tier": AUTHORITY_TIER_1,
        "specialty": "INFECTIOUS",
        "official_url": "https://www.who.int/publications/i/item/9789241547871",
        "license_note": "Metadata and short factual statements only.",
        "jurisdiction": JURISDICTION_GLOBAL,
        "version": "2009 (current guidance)",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 10,
        "publication_date": "2009-01-01",
    },
    {
        "source_key": "cdc_typhoid",
        "name": "CDC typhoid fever information",
        "organization": "Centers for Disease Control and Prevention",
        "country": "United States",
        "source_type": SOURCE_TYPE_GOVERNMENT,
        "authority_tier": AUTHORITY_TIER_1,
        "specialty": "INFECTIOUS",
        "official_url": "https://www.cdc.gov/typhoid-fever/",
        "license_note": "Public-domain US government information; short factual statements only.",
        "jurisdiction": JURISDICTION_US,
        "version": "current online edition",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 10,
    },
]


# Specialties referenced by the expanded disease knowledge. They are
# registered as PLANNED: a specialty is ACTIVE only when an analyzer,
# rules, knowledge and tests exist (the 8.0 activation rule).
SPECIALTY_EXTENSION: list[dict] = [
    {"code": "RESPIRATORY", "name": "Pulmonology"},
    {"code": "NEUROLOGY", "name": "Neurology"},
    {"code": "GASTROENTEROLOGY", "name": "Gastroenterology"},
    {"code": "HEPATOLOGY", "name": "Hepatology"},
    {"code": "ENDOCRINE", "name": "Endocrinology"},
    {"code": "HEMATOLOGY", "name": "Hematology"},
    {"code": "RHEUMATOLOGY", "name": "Rheumatology"},
    {"code": "DERMATOLOGY", "name": "Dermatology"},
    {"code": "MENTAL_HEALTH", "name": "Mental Health"},
    {"code": "INFECTIOUS", "name": "Infectious Diseases"},
]


# Disease entries are appended below in controlled batches.
DISEASE_EXTENSION: list[dict] = [
    {
        "canonical_name": "Chronic obstructive pulmonary disease",
        "common_name": "COPD",
        "icd11_code": "CA22",
        "specialty_code": "RESPIRATORY",
        "category": "Respiratory",
        "source_key": "gold_2024_copd",
        "description": (
            "A common, preventable and treatable lung condition characterised by "
            "persistent respiratory symptoms and airflow limitation that is not fully "
            "reversible. The diagnosis requires spirometry showing a post-bronchodilator "
            "FEV1/FVC ratio below 0.70, interpreted by a professional."
        ),
        "aliases": {
            "en": ["COPD", "chronic bronchitis with obstruction", "emphysema"],
            "hi": ["सीओपीडी", "दीर्घकालिक फेफड़े की बीमारी"],
            "kn": ["ಸಿಒಪಿಡಿ", "ದೀರ್ಘಕಾಲಿಕ ಶ್ವಾಸಕೋಶ ಕಾಯಿಲೆ"],
            "te": ["సీఓపీడీ"],
        },
        "symptoms": [
            ("persistent cough", REL_COMMON, "gold_2024_copd", EVID_GUIDELINE),
            ("productive cough", REL_COMMON, "gold_2024_copd", EVID_GUIDELINE),
            ("shortness of breath", REL_COMMON, "gold_2024_copd", EVID_GUIDELINE),
            ("wheezing", REL_ASSOCIATED, "gold_2024_copd", EVID_GUIDELINE),
            ("chest tightness", REL_ASSOCIATED, "gold_2024_copd", EVID_CONSENSUS),
            ("fatigue", REL_POSSIBLE, "gold_2024_copd", EVID_CONSENSUS),
        ],
        "risk_factors": [
            ("Tobacco smoking", "lifestyle", "gold_2024_copd"),
            ("Long-term exposure to biomass smoke or air pollution", "environmental", "gold_2024_copd"),
            ("Occupational dust and chemical exposure", "environmental", "gold_2024_copd"),
            ("Recurrent childhood respiratory infections", "medical_history", "gold_2024_copd"),
        ],
        "causes": [
            "Cigarette smoking is the most commonly documented cause.",
            "Long-term inhalation of biomass smoke, dusts or fumes.",
            "Genetic factors such as alpha-1 antitrypsin deficiency in a minority of cases.",
        ],
        "findings": [
            ("Post-bronchodilator FEV1/FVC below 0.70 supports airflow obstruction", "fev1_fvc_ratio", "gold_2024_copd"),
        ],
        "tests": [
            ("Spirometry with bronchodilator", "fev1_fvc_ratio", "Confirms persistent airflow limitation", "gold_2024_copd"),
            ("Chest imaging when clinically indicated", None, "Excludes alternative explanations", "gold_2024_copd"),
            ("Pulse oximetry", None, "Screens for low blood oxygen", "gold_2024_copd"),
        ],
        "complications": [
            ("Acute exacerbations", "gold_2024_copd"),
            ("Respiratory failure", "gold_2024_copd"),
            ("Pulmonary hypertension and cor pulmonale", "gold_2024_copd"),
        ],
        "differentials": [
            ("Asthma", "Variable wheeze and breathlessness occur in both",
             "Asthma usually has variable, largely reversible obstruction and often starts earlier", "gold_2024_copd"),
            ("Heart failure", "Breathlessness and reduced exercise tolerance overlap",
             "Spirometry, natriuretic peptides and cardiac imaging distinguish them", "gold_2024_copd"),
        ],
        "prevention": [
            "Avoid tobacco smoke and support smoking cessation.",
            "Reduce exposure to biomass smoke, occupational dust and air pollution.",
            "Follow professional advice on vaccination and inhaled therapy where prescribed.",
        ],
        "monitoring": [
            "Track breathlessness, cough and sputum changes.",
            "Record exacerbations and any rescue-treatment use for professional review.",
            "Attend scheduled spirometry and review appointments.",
        ],
        "red_flags": [
            ("difficulty breathing", "severe breathlessness at rest, confusion, or bluish lips",
             "critical", "EMERGENCY_CARE",
             "Severe breathlessness with confusion or bluish lips is an emergency. Seek emergency care now.",
             "gold_2024_copd"),
        ],
        "guideline": {"title": "GOLD 2024 Report", "source_key": "gold_2024_copd",
                      "version": "2024", "jurisdiction": JURISDICTION_GLOBAL},
        "evidence": [
            ("overview", "Diagnosis requires post-bronchodilator spirometry; symptoms alone are not diagnostic.", "gold_2024_copd"),
            ("management", "Smoking cessation and avoidance of inhaled irritants are central.", "gold_2024_copd"),
        ],
    },
    {
        "canonical_name": "Allergic rhinitis",
        "common_name": "Hay fever",
        "icd11_code": "CA08",
        "specialty_code": "RESPIRATORY",
        "category": "Respiratory",
        "source_key": "aria_2019_rhinitis",
        "description": (
            "An IgE-mediated inflammation of the nasal lining triggered by allergens such "
            "as pollen, house dust mite or animal dander, producing sneezing, rhinorrhoea, "
            "nasal blockage and often itchy eyes. Diagnosis and allergen testing are "
            "professional tasks."
        ),
        "aliases": {
            "en": ["hay fever", "allergic rhinitis", "nasal allergy"],
            "hi": ["एलर्जी राइनाइटिस", "नाक की एलर्जी"],
            "kn": ["ಅಲರ್ಜಿ ನೆಗಡಿ"],
            "te": ["అలర్జీ జలుబు"],
        },
        "symptoms": [
            ("sneezing", REL_COMMON, "aria_2019_rhinitis", EVID_GUIDELINE),
            ("runny nose", REL_COMMON, "aria_2019_rhinitis", EVID_GUIDELINE),
            ("nasal congestion", REL_COMMON, "aria_2019_rhinitis", EVID_GUIDELINE),
            ("itchy eyes", REL_ASSOCIATED, "aria_2019_rhinitis", EVID_GUIDELINE),
            ("watery eyes", REL_ASSOCIATED, "aria_2019_rhinitis", EVID_GUIDELINE),
            ("postnasal drip", REL_ASSOCIATED, "aria_2019_rhinitis", EVID_CONSENSUS),
            ("loss of smell", REL_POSSIBLE, "aria_2019_rhinitis", EVID_CONSENSUS),
        ],
        "risk_factors": [
            ("Personal or family history of atopy", "family_history", "aria_2019_rhinitis"),
            ("Allergen exposure (pollen, dust mite, animal dander)", "environmental", "aria_2019_rhinitis"),
            ("Asthma or eczema", "medical_history", "aria_2019_rhinitis"),
        ],
        "causes": [
            "IgE-mediated hypersensitivity to inhaled allergens.",
            "Seasonal pollen exposure or perennial indoor allergens.",
        ],
        "findings": [],
        "tests": [
            ("Clinical history and examination", None, "Typical symptoms with allergen pattern support the diagnosis", "aria_2019_rhinitis"),
            ("Skin prick test or specific IgE", None, "Identifies relevant allergens when indicated", "aria_2019_rhinitis"),
        ],
        "complications": [
            ("Poor sleep and reduced daytime performance", "aria_2019_rhinitis"),
            ("Sinusitis and middle-ear problems", "aria_2019_rhinitis"),
            ("Poorly controlled asthma", "aria_2019_rhinitis"),
        ],
        "differentials": [
            ("Common cold", "Sneezing and rhinorrhoea overlap",
             "A cold is short-lived and often includes fever or sore throat; allergy recurs with exposure", "aria_2019_rhinitis"),
            ("Sinusitis", "Nasal blockage and discharge overlap",
             "Facial pain and purulent discharge favour sinusitis", "aria_2019_rhinitis"),
        ],
        "prevention": [
            "Reduce exposure to identified allergens where practical.",
            "Discuss allergen avoidance and treatment options with a professional.",
        ],
        "monitoring": [
            "Note which exposures trigger symptoms.",
            "Track how symptoms affect sleep and daily activity.",
        ],
        "red_flags": [],
        "guideline": {"title": "ARIA guidelines for allergic rhinitis", "source_key": "aria_2019_rhinitis",
                      "version": "2019", "jurisdiction": JURISDICTION_GLOBAL},
        "evidence": [
            ("overview", "Diagnosis is clinical, supported by allergen testing when needed.", "aria_2019_rhinitis"),
        ],
    },
    {
        "canonical_name": "Influenza",
        "common_name": "Flu",
        "icd11_code": "1E30",
        "specialty_code": "RESPIRATORY",
        "category": "Infectious",
        "source_key": "cdc_influenza",
        "description": (
            "A viral respiratory infection caused by influenza viruses, typically with "
            "abrupt fever, cough, sore throat, muscle aches and fatigue. Most people "
            "recover, but some groups are at higher risk of severe illness and "
            "complications."
        ),
        "aliases": {
            "en": ["flu", "influenza", "seasonal flu"],
            "hi": ["फ्लू", "इन्फ्लुएंजा"],
            "kn": ["ಫ್ಲೂ", "ಇನ್ಫ್ಲುಯೆಂಜಾ"],
            "te": ["ఫ్లూ"],
        },
        "symptoms": [
            ("fever", REL_COMMON, "cdc_influenza", EVID_GUIDELINE),
            ("cough", REL_COMMON, "cdc_influenza", EVID_GUIDELINE),
            ("sore throat", REL_COMMON, "cdc_influenza", EVID_GUIDELINE),
            ("muscle aches", REL_COMMON, "cdc_influenza", EVID_GUIDELINE),
            ("headache", REL_COMMON, "cdc_influenza", EVID_GUIDELINE),
            ("fatigue", REL_COMMON, "cdc_influenza", EVID_GUIDELINE),
            ("chills", REL_ASSOCIATED, "cdc_influenza", EVID_GUIDELINE),
        ],
        "risk_factors": [
            ("Age under 5 or over 65", "demographic", "cdc_influenza"),
            ("Pregnancy", "demographic", "cdc_influenza"),
            ("Chronic lung, heart, kidney or metabolic disease", "medical_history", "cdc_influenza"),
            ("Immunocompromised state", "clinical", "cdc_influenza"),
        ],
        "causes": [
            "Influenza A or B virus infection spread by respiratory droplets.",
        ],
        "findings": [],
        "tests": [
            ("Influenza molecular testing when indicated", None, "Confirms the diagnosis in the right clinical context", "cdc_influenza"),
            ("Pulse oximetry if breathing is affected", None, "Screens for low oxygen saturation", "cdc_influenza"),
        ],
        "complications": [
            ("Pneumonia", "cdc_influenza"),
            ("Worsening of chronic heart or lung disease", "cdc_influenza"),
            ("Hospitalisation in high-risk groups", "cdc_influenza"),
        ],
        "differentials": [
            ("Common cold", "Cough and sore throat overlap",
             "Influenza usually starts abruptly with higher fever and prominent muscle aches", "cdc_influenza"),
            ("COVID-19", "Fever, cough and fatigue overlap closely",
             "Testing distinguishes the viruses; severity and exposure history also differ", "who_covid19"),
        ],
        "prevention": [
            "Follow professional advice on seasonal vaccination.",
            "Hand hygiene and covering coughs reduce transmission.",
            "Avoid close contact with others while unwell.",
        ],
        "monitoring": [
            "Track fever, breathing and fluid intake.",
            "Seek review if symptoms worsen or do not improve as expected.",
        ],
        "red_flags": [
            ("difficulty breathing", "severe breathlessness, chest pain, confusion or dehydration",
             "critical", "EMERGENCY_CARE",
             "Breathing difficulty, chest pain or confusion during a flu-like illness needs urgent emergency assessment.",
             "cdc_influenza"),
        ],
        "guideline": {"title": "CDC influenza guidance", "source_key": "cdc_influenza",
                      "version": "current", "jurisdiction": JURISDICTION_US},
        "evidence": [
            ("overview", "Most people recover, but high-risk groups can develop severe illness.", "cdc_influenza"),
        ],
    },
    {
        "canonical_name": "Stroke",
        "common_name": "Brain attack",
        "icd11_code": "8B20",
        "specialty_code": "NEUROLOGY",
        "category": "Neurological",
        "source_key": "aha_asa_2019_stroke",
        "description": (
            "Sudden loss of brain function caused by interrupted blood flow (ischaemic "
            "stroke) or bleeding (haemorrhagic stroke). Time-critical: sudden face "
            "drooping, arm weakness or speech difficulty requires emergency assessment "
            "immediately."
        ),
        "aliases": {
            "en": ["stroke", "brain attack", "cerebrovascular accident", "CVA"],
            "hi": ["स्ट्रोक", "लकवा", "ब्रेन अटैक"],
            "kn": ["ಪಾರ್ಶ್ವವಾಯು", "ಸ್ಟ್ರೋಕ್"],
            "te": ["పక్షవాతం", "స్ట్రోక్"],
            "ta": ["பக்கவாதம்"],
            "mr": ["पक्षाघात"],
        },
        "symptoms": [
            ("sudden weakness", REL_RED_FLAG, "aha_asa_2019_stroke", EVID_GUIDELINE),
            ("facial drooping", REL_RED_FLAG, "aha_asa_2019_stroke", EVID_GUIDELINE),
            ("speech difficulty", REL_RED_FLAG, "aha_asa_2019_stroke", EVID_GUIDELINE),
            ("confusion", REL_ASSOCIATED, "aha_asa_2019_stroke", EVID_GUIDELINE),
            ("balance problems", REL_ASSOCIATED, "aha_asa_2019_stroke", EVID_GUIDELINE),
            ("vision problems", REL_ASSOCIATED, "aha_asa_2019_stroke", EVID_GUIDELINE),
            ("severe headache", REL_POSSIBLE, "aha_asa_2019_stroke", EVID_GUIDELINE),
            ("dizziness", REL_POSSIBLE, "aha_asa_2019_stroke", EVID_CONSENSUS),
        ],
        "risk_factors": [
            ("Hypertension", "medical_history", "aha_asa_2019_stroke"),
            ("Diabetes", "medical_history", "aha_asa_2019_stroke"),
            ("Tobacco smoking", "lifestyle", "aha_asa_2019_stroke"),
            ("Atrial fibrillation", "medical_history", "aha_asa_2019_stroke"),
            ("Age over 65", "demographic", "aha_asa_2019_stroke"),
        ],
        "causes": [
            "Ischaemic occlusion of a brain artery, often from thrombus or embolus.",
            "Intracerebral or subarachnoid haemorrhage.",
        ],
        "findings": [
            ("Sudden focal neurological deficit on examination", None, "aha_asa_2019_stroke"),
        ],
        "tests": [
            ("Emergency non-contrast brain imaging", None, "Distinguishes ischaemic from haemorrhagic stroke", "aha_asa_2019_stroke"),
            ("Blood glucose and basic blood tests", "glucose_mg_dl", "Excludes stroke mimics such as hypoglycaemia", "aha_asa_2019_stroke"),
            ("ECG and cardiac monitoring", None, "Looks for atrial fibrillation and cardiac causes", "aha_asa_2019_stroke"),
        ],
        "complications": [
            ("Permanent neurological disability", "aha_asa_2019_stroke"),
            ("Aspiration pneumonia", "aha_asa_2019_stroke"),
            ("Recurrent stroke", "aha_asa_2019_stroke"),
        ],
        "differentials": [
            ("Migraine", "Visual or sensory symptoms can resemble a transient event",
             "Migraine usually evolves gradually; sudden focal deficit favours stroke", "aha_asa_2019_stroke"),
            ("Epilepsy", "Post-seizure weakness or confusion can mimic stroke",
             "Witnessed seizure activity and recovery pattern help distinguish them", "aha_asa_2019_stroke"),
        ],
        "prevention": [
            "Control blood pressure, glucose and cholesterol with professional guidance.",
            "Avoid tobacco and limit excess alcohol.",
            "Attend review for heart-rhythm conditions such as atrial fibrillation.",
        ],
        "monitoring": [
            "Track sudden neurological changes and seek emergency help immediately.",
            "Follow up on blood pressure and vascular risk factors.",
        ],
        "red_flags": [
            ("facial drooping", "sudden one-sided weakness or slurred speech",
             "critical", "EMERGENCY_CARE",
             "Sudden face drooping, arm weakness or speech difficulty can signal a stroke. Every minute matters - seek emergency care immediately (India: 108).",
             "aha_asa_2019_stroke"),
        ],
        "guideline": {"title": "2019 AHA/ASA acute ischaemic stroke guideline",
                      "source_key": "aha_asa_2019_stroke", "version": "2019",
                      "jurisdiction": JURISDICTION_GLOBAL},
        "evidence": [
            ("overview", "Stroke is a time-critical emergency; sudden focal deficits need immediate assessment.", "aha_asa_2019_stroke"),
            ("prevention", "Blood pressure and vascular risk-factor control reduce recurrence.", "aha_asa_2019_stroke"),
        ],
    },
    {
        "canonical_name": "Epilepsy",
        "common_name": "Seizure disorder",
        "icd11_code": "8A60",
        "specialty_code": "NEUROLOGY",
        "category": "Neurological",
        "source_key": "ilae_epilepsy",
        "description": (
            "A neurological condition characterised by an enduring predisposition to "
            "generate epileptic seizures. Diagnosis is clinical, supported by eyewitness "
            "description, EEG and imaging; a single provoked seizure is not epilepsy."
        ),
        "aliases": {
            "en": ["epilepsy", "seizure disorder", "recurrent seizures"],
            "hi": ["मिर्गी", "दौरे"],
            "kn": ["ಅಪಸ್ಮಾರ", "ಮೂರ್ಛೆರೋಗ"],
            "te": ["మూర్ఛ", "ఫిట్స్"],
            "ta": ["வலிப்பு நோய்"],
            "mr": ["मिरगी"],
        },
        "symptoms": [
            ("seizures", REL_COMMON, "ilae_epilepsy", EVID_GUIDELINE),
            ("staring spells", REL_COMMON, "ilae_epilepsy", EVID_GUIDELINE),
            ("muscle jerking", REL_ASSOCIATED, "ilae_epilepsy", EVID_GUIDELINE),
            ("loss of consciousness", REL_ASSOCIATED, "ilae_epilepsy", EVID_GUIDELINE),
            ("confusion", REL_ASSOCIATED, "ilae_epilepsy", EVID_CONSENSUS),
            ("memory loss", REL_POSSIBLE, "ilae_epilepsy", EVID_CONSENSUS),
        ],
        "risk_factors": [
            ("Family history of epilepsy", "family_history", "ilae_epilepsy"),
            ("Prior brain injury, stroke or infection", "medical_history", "ilae_epilepsy"),
            ("Sleep deprivation and missed medication", "lifestyle", "ilae_epilepsy"),
        ],
        "causes": [
            "Structural brain abnormalities, including prior injury or stroke.",
            "Genetic factors in a proportion of people.",
            "Metabolic or infectious causes, which need professional assessment.",
        ],
        "findings": [],
        "tests": [
            ("EEG", None, "Supports classification when interpreted with the clinical picture", "ilae_epilepsy"),
            ("Brain MRI", None, "Looks for structural causes", "ilae_epilepsy"),
            ("Blood glucose and electrolytes", "glucose_mg_dl", "Excludes reversible provoked causes", "ilae_epilepsy"),
        ],
        "complications": [
            ("Injury during seizures", "ilae_epilepsy"),
            ("Status epilepticus", "ilae_epilepsy"),
            ("Psychosocial and employment effects", "ilae_epilepsy"),
        ],
        "differentials": [
            ("Migraine", "Visual aura and sensory symptoms can be confused with focal seizures",
             "Aura usually evolves slowly; seizure activity is typically brief and stereotyped", "ilae_epilepsy"),
            ("Stroke", "Sudden neurological deficit follows a seizure in some patients",
             "Witnessed seizure activity and imaging distinguish the two", "ilae_epilepsy"),
        ],
        "prevention": [
            "Protect the head in high-risk activities and treat underlying conditions.",
            "Follow professional advice about sleep and prescribed therapy.",
        ],
        "monitoring": [
            "Keep a seizure diary with date, duration and description.",
            "Record triggers such as missed sleep or illness.",
        ],
        "red_flags": [
            ("seizures", "a first-ever seizure, repeated seizures without recovery, or a seizure lasting more than five minutes",
             "critical", "EMERGENCY_CARE",
             "A first seizure, repeated seizures without recovery, or a seizure lasting more than five minutes needs emergency assessment.",
             "ilae_epilepsy"),
        ],
        "guideline": {"title": "ILAE classification and diagnostic guidance",
                      "source_key": "ilae_epilepsy", "version": "2017",
                      "jurisdiction": JURISDICTION_GLOBAL},
        "evidence": [
            ("overview", "Diagnosis rests on the clinical history; tests support classification and cause.", "ilae_epilepsy"),
        ],
    },
    {
        "canonical_name": "Parkinson's disease",
        "common_name": "Parkinson disease",
        "icd11_code": "8A00",
        "specialty_code": "NEUROLOGY",
        "category": "Neurological",
        "source_key": "nice_ng71_parkinsons",
        "description": (
            "A progressive neurodegenerative condition with bradykinesia plus rest tremor "
            "or rigidity, often accompanied by non-motor features such as sleep and mood "
            "changes. Diagnosis is clinical and specialist assessment is usual."
        ),
        "aliases": {
            "en": ["parkinson disease", "parkinsons", "idiopathic parkinsonism"],
            "hi": ["पार्किंसन रोग"],
            "kn": ["ಪಾರ್ಕಿನ್ಸನ್ ಕಾಯಿಲೆ"],
            "te": ["పార్కిన్సన్ వ్యాధి"],
        },
        "symptoms": [
            ("tremor", REL_COMMON, "nice_ng71_parkinsons", EVID_GUIDELINE),
            ("slow movement", REL_COMMON, "nice_ng71_parkinsons", EVID_GUIDELINE),
            ("muscle stiffness", REL_COMMON, "nice_ng71_parkinsons", EVID_GUIDELINE),
            ("balance problems", REL_ASSOCIATED, "nice_ng71_parkinsons", EVID_GUIDELINE),
            ("stooped posture", REL_ASSOCIATED, "nice_ng71_parkinsons", EVID_CONSENSUS),
            ("reduced mobility", REL_ASSOCIATED, "nice_ng71_parkinsons", EVID_CONSENSUS),
            ("difficulty sleeping", REL_POSSIBLE, "nice_ng71_parkinsons", EVID_CONSENSUS),
        ],
        "risk_factors": [
            ("Age over 60", "demographic", "nice_ng71_parkinsons"),
            ("Family history of Parkinson's disease", "family_history", "nice_ng71_parkinsons"),
        ],
        "causes": [
            "Progressive loss of dopaminergic neurons, with causes still under investigation.",
            "A minority of cases have a recognised genetic contribution.",
        ],
        "findings": [],
        "tests": [
            ("Specialist clinical examination", None, "Bradykinesia with tremor or rigidity supports the diagnosis", "nice_ng71_parkinsons"),
            ("Medication-response assessment by a specialist", None, "Supports diagnosis in selected patients", "nice_ng71_parkinsons"),
            ("Imaging when atypical features are present", None, "Helps exclude alternative causes", "nice_ng71_parkinsons"),
        ],
        "complications": [
            ("Falls and fractures", "nice_ng71_parkinsons"),
            ("Swallowing difficulty and aspiration", "nice_ng71_parkinsons"),
            ("Depression and cognitive change", "nice_ng71_parkinsons"),
        ],
        "differentials": [
            ("Stroke", "Vascular parkinsonism can cause slow movement and gait change",
             "Stepwise onset with vascular risk factors and imaging favour vascular causes", "nice_ng71_parkinsons"),
            ("Essential tremor (not in this knowledge base)", "Action tremor can be mistaken for rest tremor",
             "Tremor timing and associated bradykinesia distinguish them", "nice_ng71_parkinsons"),
        ],
        "prevention": [
            "No proven prevention exists; early specialist assessment supports management.",
            "Stay physically active within professional advice.",
        ],
        "monitoring": [
            "Track falls, swallowing and medication timing for specialist review.",
            "Note changes in mood, sleep and thinking.",
        ],
        "red_flags": [
            ("difficulty swallowing", "choking, inability to swallow fluids, or new breathing difficulty",
             "high", "URGENT_REVIEW",
             "New swallowing difficulty with choking or breathing problems needs same-day professional review.",
             "nice_ng71_parkinsons"),
        ],
        "guideline": {"title": "NICE NG71 Parkinson's disease in adults",
                      "source_key": "nice_ng71_parkinsons", "version": "NG71",
                      "jurisdiction": JURISDICTION_UK},
        "evidence": [
            ("overview", "Diagnosis is clinical; specialist review is recommended.", "nice_ng71_parkinsons"),
        ],
    },
    {
        "canonical_name": "Gastro-oesophageal reflux disease",
        "common_name": "GERD",
        "icd11_code": "DA22",
        "specialty_code": "GASTROENTEROLOGY",
        "category": "Gastrointestinal",
        "source_key": "acg_clinical_guidelines",
        "description": (
            "Reflux of stomach contents into the oesophagus causing troublesome heartburn "
            "or regurgitation. Alarm features (difficulty swallowing, weight loss, bleeding) "
            "and chest pain that could be cardiac require professional assessment."
        ),
        "aliases": {
            "en": ["GERD", "GORD", "acid reflux disease", "reflux disease"],
            "hi": ["एसिड रिफ्लक्स", "गैस्ट्रोएसोफेगल रिफ्लक्स"],
            "kn": ["ಆಸಿಡ್ ರಿಫ್ಲಕ್ಸ್"],
            "te": ["యాసిడ్ రిఫ్లక్స్"],
        },
        "symptoms": [
            ("heartburn", REL_COMMON, "acg_clinical_guidelines", EVID_GUIDELINE),
            ("acid reflux", REL_COMMON, "acg_clinical_guidelines", EVID_GUIDELINE),
            ("regurgitation", REL_COMMON, "acg_clinical_guidelines", EVID_GUIDELINE),
            ("chest discomfort", REL_ASSOCIATED, "acg_clinical_guidelines", EVID_CONSENSUS),
            ("difficulty swallowing", REL_POSSIBLE, "acg_clinical_guidelines", EVID_GUIDELINE),
            ("persistent cough", REL_POSSIBLE, "acg_clinical_guidelines", EVID_CONSENSUS),
            ("bad breath", REL_POSSIBLE, "acg_clinical_guidelines", EVID_CONSENSUS),
        ],
        "risk_factors": [
            ("Overweight or obesity", "clinical", "acg_clinical_guidelines"),
            ("Hiatal hernia", "medical_history", "acg_clinical_guidelines"),
            ("Pregnancy", "demographic", "acg_clinical_guidelines"),
            ("Tobacco smoking", "lifestyle", "acg_clinical_guidelines"),
            ("Large late-evening meals", "lifestyle", "acg_clinical_guidelines"),
        ],
        "causes": [
            "Transient relaxation of the lower oesophageal sphincter allowing reflux.",
            "Hiatal hernia and increased abdominal pressure.",
        ],
        "findings": [],
        "tests": [
            ("Upper endoscopy when alarm features are present", None, "Assesses oesophagitis, stricture and Barrett's oesophagus", "acg_clinical_guidelines"),
            ("Ambulatory reflux monitoring in selected cases", None, "Documents reflux when the diagnosis is unclear", "acg_clinical_guidelines"),
        ],
        "complications": [
            ("Oesophagitis", "acg_clinical_guidelines"),
            ("Oesophageal stricture", "acg_clinical_guidelines"),
            ("Barrett's oesophagus", "acg_clinical_guidelines"),
        ],
        "differentials": [
            ("Ischaemic heart disease", "Chest discomfort can arise from the heart rather than the oesophagus",
             "Exertional pressure, sweating or breathlessness favour a cardiac cause and need urgent assessment", "acg_clinical_guidelines"),
            ("Peptic ulcer disease", "Upper abdominal burning and nausea overlap",
             "Endoscopy and H. pylori testing distinguish ulcer disease from reflux", "acg_clinical_guidelines"),
        ],
        "prevention": [
            "Maintain a healthy weight and avoid large meals close to bedtime.",
            "Reduce tobacco and excess alcohol.",
            "Note individual trigger foods rather than eliminating foods unnecessarily.",
        ],
        "monitoring": [
            "Track symptom frequency and relationship to meals.",
            "Report difficulty swallowing, weight loss or bleeding promptly.",
        ],
        "red_flags": [
            ("difficulty swallowing", "weight loss, vomiting, or food sticking",
             "high", "URGENT_REVIEW",
             "Difficulty swallowing with weight loss or food sticking needs prompt professional assessment.",
             "acg_clinical_guidelines"),
        ],
        "guideline": {"title": "ACG clinical guideline for GERD",
                      "source_key": "acg_clinical_guidelines", "version": "current",
                      "jurisdiction": JURISDICTION_GLOBAL},
        "evidence": [
            ("overview", "Typical reflux symptoms can be assessed clinically; alarm features prompt endoscopy.", "acg_clinical_guidelines"),
            ("safety", "Chest discomfort must be assessed for cardiac causes before attributing it to reflux.", "acg_clinical_guidelines"),
        ],
    },
    {
        "canonical_name": "Peptic ulcer disease",
        "common_name": "Stomach ulcer",
        "icd11_code": None,
        "specialty_code": "GASTROENTEROLOGY",
        "category": "Gastrointestinal",
        "source_key": "acg_clinical_guidelines",
        "description": (
            "An open sore in the stomach or duodenal lining, commonly associated with "
            "Helicobacter pylori infection or non-steroidal anti-inflammatory drug use. "
            "Bleeding or perforation are emergencies."
        ),
        "aliases": {
            "en": ["peptic ulcer", "stomach ulcer", "duodenal ulcer", "gastric ulcer"],
            "hi": ["पेप्टिक अल्सर", "पेट का अल्सर"],
            "kn": ["ಪೆಪ್ಟಿಕ್ ಹುಣ್ಣು", "ಹೊಟ್ಟೆಯ ಹುಣ್ಣು"],
            "te": ["పెప్టిక్ అల్సర్"],
        },
        "symptoms": [
            ("burning stomach pain", REL_COMMON, "acg_clinical_guidelines", EVID_GUIDELINE),
            ("upper abdominal pain", REL_COMMON, "acg_clinical_guidelines", EVID_GUIDELINE),
            ("nausea", REL_ASSOCIATED, "acg_clinical_guidelines", EVID_CONSENSUS),
            ("bloating", REL_ASSOCIATED, "acg_clinical_guidelines", EVID_CONSENSUS),
            ("loss of appetite", REL_POSSIBLE, "acg_clinical_guidelines", EVID_CONSENSUS),
            ("vomiting", REL_POSSIBLE, "acg_clinical_guidelines", EVID_CONSENSUS),
            ("weight loss", REL_POSSIBLE, "acg_clinical_guidelines", EVID_CONSENSUS),
        ],
        "risk_factors": [
            ("Helicobacter pylori infection", "medical_history", "acg_clinical_guidelines"),
            ("Non-steroidal anti-inflammatory drug use", "medical_history", "acg_clinical_guidelines"),
            ("Tobacco smoking", "lifestyle", "acg_clinical_guidelines"),
            ("Excess alcohol use", "lifestyle", "acg_clinical_guidelines"),
        ],
        "causes": [
            "Helicobacter pylori infection of the stomach lining.",
            "NSAID-related mucosal injury.",
            "Rarely, excessive gastric acid secretion from another condition.",
        ],
        "findings": [],
        "tests": [
            ("H. pylori testing", None, "Identifies a treatable cause", "acg_clinical_guidelines"),
            ("Upper endoscopy", None, "Confirms ulcer disease and excludes malignancy when indicated", "acg_clinical_guidelines"),
            ("Complete blood count", "hemoglobin", "Assesses anaemia from chronic blood loss", "acg_clinical_guidelines"),
        ],
        "complications": [
            ("Gastrointestinal bleeding", "acg_clinical_guidelines"),
            ("Perforation", "acg_clinical_guidelines"),
            ("Gastric outlet obstruction", "acg_clinical_guidelines"),
        ],
        "differentials": [
            ("Gastritis", "Upper abdominal pain and nausea overlap",
             "Endoscopy distinguishes mucosal inflammation from an ulcer", "acg_clinical_guidelines"),
            ("Gastro-oesophageal reflux disease", "Burning pain and nausea overlap",
             "Reflux is retrosternal and meal-related; ulcer pain is often epigastric", "acg_clinical_guidelines"),
        ],
        "prevention": [
            "Use anti-inflammatory painkillers only under professional guidance.",
            "Avoid tobacco and excess alcohol.",
            "Test and treat H. pylori when a professional recommends it.",
        ],
        "monitoring": [
            "Track pain pattern, vomiting and any black or bloody stools.",
            "Report dizziness or fainting, which may indicate bleeding.",
        ],
        "red_flags": [
            ("severe abdominal pain", "rigid abdomen, fainting, or vomiting blood",
             "critical", "EMERGENCY_CARE",
             "Sudden severe abdominal pain with a rigid abdomen, fainting or vomiting blood is an emergency.",
             "acg_clinical_guidelines"),
        ],
        "guideline": {"title": "ACG clinical guidelines - peptic ulcer disease",
                      "source_key": "acg_clinical_guidelines", "version": "current",
                      "jurisdiction": JURISDICTION_GLOBAL},
        "evidence": [
            ("overview", "H. pylori and NSAID exposure are the main documented associations.", "acg_clinical_guidelines"),
        ],
    },
    {
        "canonical_name": "Gastritis",
        "common_name": "Stomach lining inflammation",
        "icd11_code": "DA42",
        "specialty_code": "GASTROENTEROLOGY",
        "category": "Gastrointestinal",
        "source_key": "acg_clinical_guidelines",
        "description": (
            "Inflammation of the stomach lining, which may be acute or chronic and is "
            "often associated with H. pylori infection, irritants or autoimmune disease. "
            "Symptoms are non-specific, so professional assessment matters."
        ),
        "aliases": {
            "en": ["gastritis", "stomach inflammation"],
            "hi": ["गैस्ट्राइटिस", "पेट की सूजन"],
            "kn": ["ಗ್ಯಾಸ್ಟ್ರೈಟಿಸ್"],
        },
        "symptoms": [
            ("upper abdominal pain", REL_COMMON, "acg_clinical_guidelines", EVID_GUIDELINE),
            ("nausea", REL_COMMON, "acg_clinical_guidelines", EVID_GUIDELINE),
            ("indigestion", REL_ASSOCIATED, "acg_clinical_guidelines", EVID_CONSENSUS),
            ("bloating", REL_ASSOCIATED, "acg_clinical_guidelines", EVID_CONSENSUS),
            ("loss of appetite", REL_POSSIBLE, "acg_clinical_guidelines", EVID_CONSENSUS),
            ("vomiting", REL_POSSIBLE, "acg_clinical_guidelines", EVID_CONSENSUS),
            ("burning stomach pain", REL_ASSOCIATED, "acg_clinical_guidelines", EVID_CONSENSUS),
        ],
        "risk_factors": [
            ("Helicobacter pylori infection", "medical_history", "acg_clinical_guidelines"),
            ("Non-steroidal anti-inflammatory drug use", "medical_history", "acg_clinical_guidelines"),
            ("Excess alcohol use", "lifestyle", "acg_clinical_guidelines"),
        ],
        "causes": [
            "H. pylori infection.",
            "Irritant medications, alcohol or bile reflux.",
            "Autoimmune gastritis in a minority of cases.",
        ],
        "findings": [],
        "tests": [
            ("H. pylori testing", None, "Identifies a treatable cause", "acg_clinical_guidelines"),
            ("Upper endoscopy with biopsy when indicated", None, "Confirms inflammation and excludes other causes", "acg_clinical_guidelines"),
        ],
        "complications": [
            ("Peptic ulcer disease", "acg_clinical_guidelines"),
            ("Anaemia from chronic blood loss", "acg_clinical_guidelines"),
            ("Atrophic gastritis with nutritional consequences", "acg_clinical_guidelines"),
        ],
        "differentials": [
            ("Peptic ulcer disease", "Epigastric pain and nausea overlap",
             "Endoscopy separates superficial inflammation from an ulcer", "acg_clinical_guidelines"),
            ("Gastro-oesophageal reflux disease", "Burning discomfort overlaps",
             "Reflux is typically retrosternal; gastritis pain is epigastric", "acg_clinical_guidelines"),
        ],
        "prevention": [
            "Limit alcohol and avoid unnecessary irritant painkillers.",
            "Seek professional testing for H. pylori if symptoms persist.",
        ],
        "monitoring": [
            "Track relationship of symptoms to meals and irritants.",
            "Report weight loss or vomiting that does not settle.",
        ],
        "red_flags": [],
        "guideline": {"title": "ACG clinical guidelines - gastritis",
                      "source_key": "acg_clinical_guidelines", "version": "current",
                      "jurisdiction": JURISDICTION_GLOBAL},
        "evidence": [
            ("overview", "Symptoms are non-specific; endoscopy and H. pylori testing inform diagnosis.", "acg_clinical_guidelines"),
        ],
    },
    {
        "canonical_name": "Irritable bowel syndrome",
        "common_name": "IBS",
        "icd11_code": None,
        "specialty_code": "GASTROENTEROLOGY",
        "category": "Gastrointestinal",
        "source_key": "acg_clinical_guidelines",
        "description": (
            "A functional bowel disorder with recurrent abdominal pain related to "
            "defecation or stool form, without an identified structural cause. Alarm "
            "features such as weight loss or anaemia require professional assessment."
        ),
        "aliases": {
            "en": ["IBS", "irritable bowel", "spastic colon"],
            "hi": ["इरिटेबल बोवेल सिंड्रोम", "आईबीएस"],
            "kn": ["ಕರುಳಿನ ಕಿರಿಕಿರಿ", "ಐಬಿಎಸ್"],
            "te": ["ఇరిటబుల్ బవెల్ సిండ్రోమ్"],
        },
        "symptoms": [
            ("abdominal pain", REL_COMMON, "acg_clinical_guidelines", EVID_GUIDELINE),
            ("changes in bowel habits", REL_COMMON, "acg_clinical_guidelines", EVID_GUIDELINE),
            ("bloating", REL_COMMON, "acg_clinical_guidelines", EVID_GUIDELINE),
            ("gas", REL_ASSOCIATED, "acg_clinical_guidelines", EVID_CONSENSUS),
            ("diarrhea", REL_ASSOCIATED, "acg_clinical_guidelines", EVID_CONSENSUS),
            ("constipation", REL_ASSOCIATED, "acg_clinical_guidelines", EVID_CONSENSUS),
        ],
        "risk_factors": [
            ("Female sex", "demographic", "acg_clinical_guidelines"),
            ("Psychological stress", "lifestyle", "acg_clinical_guidelines"),
            ("Prior gastrointestinal infection", "medical_history", "acg_clinical_guidelines"),
            ("Family history of irritable bowel syndrome", "family_history", "acg_clinical_guidelines"),
        ],
        "causes": [
            "Disturbance of gut-brain interaction, without a single established cause.",
            "Post-infectious changes in some patients.",
        ],
        "findings": [],
        "tests": [
            ("Clinical assessment using symptom-based criteria", None, "Rome criteria support a positive clinical diagnosis", "acg_clinical_guidelines"),
            ("Basic blood tests and stool calprotectin when indicated", None, "Screens for inflammation or anaemia that would change the diagnosis", "acg_clinical_guidelines"),
            ("Colonoscopy when alarm features are present", None, "Excludes structural disease in selected patients", "acg_clinical_guidelines"),
        ],
        "complications": [
            ("Reduced quality of life", "acg_clinical_guidelines"),
            ("Anxiety and low mood", "acg_clinical_guidelines"),
        ],
        "differentials": [
            ("Gastritis", "Upper abdominal discomfort and bloating overlap",
             "IBS pain relates to defecation and stool change; gastritis is upper GI", "acg_clinical_guidelines"),
            ("Peptic ulcer disease", "Epigastric discomfort can overlap",
             "Ulcer pain is typically epigastric and meal-related; alarm features need endoscopy", "acg_clinical_guidelines"),
        ],
        "prevention": [
            "Regular meals, hydration and gradual fibre adjustment may help.",
            "Discuss persistent symptoms with a professional rather than self-diagnosing.",
        ],
        "monitoring": [
            "Track stool pattern, pain and food associations.",
            "Report weight loss, anaemia or new bleeding.",
        ],
        "red_flags": [
            ("changes in bowel habits", "weight loss, anaemia, or symptoms starting after age 50",
             "high", "URGENT_REVIEW",
             "A lasting change in bowel habit with weight loss or anaemia needs prompt professional assessment.",
             "acg_clinical_guidelines"),
        ],
        "guideline": {"title": "ACG clinical guideline for irritable bowel syndrome",
                      "source_key": "acg_clinical_guidelines", "version": "current",
                      "jurisdiction": JURISDICTION_GLOBAL},
        "evidence": [
            ("overview", "IBS is a functional disorder; alarm features warrant structural investigation.", "acg_clinical_guidelines"),
        ],
    },
    {
        "canonical_name": "Viral hepatitis",
        "common_name": "Hepatitis",
        "icd11_code": None,
        "specialty_code": "HEPATOLOGY",
        "category": "Hepatic",
        "source_key": "who_hepatitis",
        "description": (
            "Inflammation of the liver caused by hepatitis viruses (notably B and C), "
            "which may be acute or chronic. Many people have no symptoms, so testing is "
            "the only reliable way to know; chronic infection can lead to cirrhosis and "
            "liver cancer."
        ),
        "aliases": {
            "en": ["hepatitis", "hepatitis B", "hepatitis C", "viral liver infection"],
            "hi": ["हेपेटाइटिस", "यकृत शोथ"],
            "kn": ["ಹೆಪಟೈಟಿಸ್", "ಯಕೃತ್ ಉರಿಯೂತ"],
            "te": ["హెపటైటిస్"],
        },
        "symptoms": [
            ("fatigue", REL_COMMON, "who_hepatitis", EVID_GUIDELINE),
            ("jaundice", REL_COMMON, "who_hepatitis", EVID_GUIDELINE),
            ("dark urine", REL_ASSOCIATED, "who_hepatitis", EVID_GUIDELINE),
            ("nausea", REL_ASSOCIATED, "who_hepatitis", EVID_GUIDELINE),
            ("loss of appetite", REL_ASSOCIATED, "who_hepatitis", EVID_CONSENSUS),
            ("upper abdominal pain", REL_ASSOCIATED, "who_hepatitis", EVID_CONSENSUS),
            ("joint pain", REL_POSSIBLE, "who_hepatitis", EVID_CONSENSUS),
            ("fever", REL_POSSIBLE, "who_hepatitis", EVID_CONSENSUS),
        ],
        "risk_factors": [
            ("Unsafe injection or needle exposure", "lifestyle", "who_hepatitis"),
            ("Unsafe blood transfusion history", "medical_history", "who_hepatitis"),
            ("Close household contact with hepatitis B", "environmental", "who_hepatitis"),
            ("Mother-to-child transmission", "medical_history", "who_hepatitis"),
        ],
        "causes": [
            "Hepatitis B or C virus infection, and other hepatitis viruses.",
            "Exposure through blood, needles, sexual contact or birth.",
        ],
        "findings": [
            ("Raised ALT/AST with or without raised bilirubin", "alt", "who_hepatitis"),
        ],
        "tests": [
            ("Hepatitis B surface antigen and hepatitis C antibody", None, "Establishes viral status", "who_hepatitis"),
            ("Liver enzyme and bilirubin panel", "alt", "Assesses liver inflammation", "who_hepatitis"),
            ("Viral load testing when indicated", None, "Guides professional management", "who_hepatitis"),
        ],
        "complications": [
            ("Cirrhosis", "who_hepatitis"),
            ("Liver cancer", "who_hepatitis"),
            ("Chronic liver failure", "who_hepatitis"),
        ],
        "differentials": [
            ("Cirrhosis", "Jaundice and fatigue occur in both",
             "Cirrhosis reflects chronic structural change; viral serology and imaging separate them", "who_hepatitis"),
            ("Malaria", "Fever and jaundice can overlap",
             "Travel history, blood smear and liver tests distinguish them", "who_hepatitis"),
        ],
        "prevention": [
            "Follow professional advice on hepatitis B vaccination.",
            "Avoid unsafe injections, sharing needles and unsterile procedures.",
            "Ensure blood products are screened where transfusion is needed.",
        ],
        "monitoring": [
            "Attend scheduled liver tests and viral monitoring.",
            "Avoid alcohol and discuss all medicines with a professional.",
        ],
        "red_flags": [
            ("confusion", "jaundice with confusion, bleeding, or vomiting blood",
             "critical", "EMERGENCY_CARE",
             "Jaundice with confusion, bleeding or vomiting blood can indicate liver failure and needs emergency care.",
             "who_hepatitis"),
        ],
        "guideline": {"title": "WHO hepatitis guidance", "source_key": "who_hepatitis",
                      "version": "current", "jurisdiction": JURISDICTION_GLOBAL},
        "evidence": [
            ("overview", "Many chronic infections are asymptomatic; testing is required for diagnosis.", "who_hepatitis"),
        ],
    },
    {
        "canonical_name": "Cirrhosis",
        "common_name": "Advanced liver scarring",
        "icd11_code": None,
        "specialty_code": "HEPATOLOGY",
        "category": "Hepatic",
        "source_key": "aasld_practice_guidance",
        "description": (
            "Advanced liver fibrosis with architectural distortion, resulting from chronic "
            "liver injury such as viral hepatitis, alcohol-related disease or metabolic "
            "liver disease. Complications include ascites, bleeding and encephalopathy."
        ),
        "aliases": {
            "en": ["cirrhosis", "liver cirrhosis", "liver scarring", "end-stage liver disease"],
            "hi": ["सिरोसिस", "लिवर सिरोसिस"],
            "kn": ["ಸಿರೋಸಿಸ್", "ಯಕೃತ್ ಕ್ಷಯ"],
            "te": ["సిరోసిస్"],
        },
        "symptoms": [
            ("fatigue", REL_COMMON, "aasld_practice_guidance", EVID_GUIDELINE),
            ("jaundice", REL_COMMON, "aasld_practice_guidance", EVID_GUIDELINE),
            ("abdominal swelling", REL_COMMON, "aasld_practice_guidance", EVID_GUIDELINE),
            ("swollen legs", REL_ASSOCIATED, "aasld_practice_guidance", EVID_GUIDELINE),
            ("loss of appetite", REL_ASSOCIATED, "aasld_practice_guidance", EVID_CONSENSUS),
            ("weight loss", REL_ASSOCIATED, "aasld_practice_guidance", EVID_CONSENSUS),
            ("confusion", REL_POSSIBLE, "aasld_practice_guidance", EVID_GUIDELINE),
            ("nausea", REL_POSSIBLE, "aasld_practice_guidance", EVID_CONSENSUS),
        ],
        "risk_factors": [
            ("Chronic hepatitis B or C", "medical_history", "aasld_practice_guidance"),
            ("Excess alcohol use", "lifestyle", "aasld_practice_guidance"),
            ("Metabolic dysfunction-associated steatotic liver disease", "medical_history", "aasld_practice_guidance"),
            ("Diabetes", "medical_history", "aasld_practice_guidance"),
        ],
        "causes": [
            "Chronic viral hepatitis.",
            "Alcohol-related liver disease.",
            "Metabolic dysfunction-associated steatotic liver disease.",
        ],
        "findings": [
            ("Low platelets or raised bilirubin with impaired synthetic function", "platelets", "aasld_practice_guidance"),
            ("Ascites or varices on imaging/endoscopy", None, "aasld_practice_guidance"),
        ],
        "tests": [
            ("Liver panel including bilirubin and albumin", "total_bilirubin", "Assesses liver function", "aasld_practice_guidance"),
            ("Abdominal ultrasound", None, "Assesses liver shape, ascites and portal flow", "aasld_practice_guidance"),
            ("Liver stiffness measurement", None, "Estimates fibrosis non-invasively", "aasld_practice_guidance"),
            ("Endoscopy for varices when indicated", None, "Detects portal hypertension complications", "aasld_practice_guidance"),
        ],
        "complications": [
            ("Ascites", "aasld_practice_guidance"),
            ("Variceal bleeding", "aasld_practice_guidance"),
            ("Hepatic encephalopathy", "aasld_practice_guidance"),
            ("Liver cancer", "aasld_practice_guidance"),
        ],
        "differentials": [
            ("Viral hepatitis", "Jaundice and fatigue overlap",
             "Cirrhosis implies chronic structural change; serology and imaging separate them", "aasld_practice_guidance"),
            ("Heart failure", "Swelling and breathlessness can mimic fluid overload",
             "Echocardiography and liver imaging distinguish cardiac from hepatic causes", "aasld_practice_guidance"),
        ],
        "prevention": [
            "Treat chronic viral hepatitis and avoid excess alcohol.",
            "Attend surveillance for varices and liver cancer when advised.",
        ],
        "monitoring": [
            "Track weight, abdominal girth and confusion episodes.",
            "Keep scheduled liver tests and imaging appointments.",
        ],
        "red_flags": [
            ("confusion", "jaundice with confusion, drowsiness, bleeding, or vomiting blood",
             "critical", "EMERGENCY_CARE",
             "Confusion or bleeding in a person with liver disease can signal liver failure and needs emergency care.",
             "aasld_practice_guidance"),
        ],
        "guideline": {"title": "AASLD practice guidance - cirrhosis",
                      "source_key": "aasld_practice_guidance", "version": "current",
                      "jurisdiction": JURISDICTION_GLOBAL},
        "evidence": [
            ("overview", "Cirrhosis is the end result of chronic liver injury and requires surveillance.", "aasld_practice_guidance"),
        ],
    },
    {
        "canonical_name": "Osteoarthritis",
        "common_name": "Wear-and-tear arthritis",
        "icd11_code": None,
        "specialty_code": "RHEUMATOLOGY",
        "category": "Musculoskeletal",
        "source_key": "acr_oa_2019",
        "description": (
            "A degenerative joint disease with pain, stiffness and reduced movement, most "
            "often affecting knees, hips and hands. Diagnosis is clinical, with imaging used "
            "when the picture is unclear."
        ),
        "aliases": {
            "en": ["osteoarthritis", "OA", "degenerative joint disease", "arthritis"],
            "hi": ["ऑस्टियोआर्थराइटिस", "गठिया"],
            "kn": ["ಸಂಧಿವಾತ", "ಮೂಳೆಸಂಧಿ ಸವೆತ"],
            "te": ["ఆస్టియో ఆర్థరైటిస్"],
            "mr": ["संधिवात"],
        },
        "symptoms": [
            ("joint pain", REL_COMMON, "acr_oa_2019", EVID_GUIDELINE),
            ("joint stiffness", REL_COMMON, "acr_oa_2019", EVID_GUIDELINE),
            ("reduced mobility", REL_COMMON, "acr_oa_2019", EVID_GUIDELINE),
            ("tender joints", REL_ASSOCIATED, "acr_oa_2019", EVID_CONSENSUS),
            ("muscle pain", REL_POSSIBLE, "acr_oa_2019", EVID_CONSENSUS),
        ],
        "risk_factors": [
            ("Age over 50", "demographic", "acr_oa_2019"),
            ("Overweight or obesity", "clinical", "acr_oa_2019"),
            ("Previous joint injury", "medical_history", "acr_oa_2019"),
            ("Repetitive joint loading", "lifestyle", "acr_oa_2019"),
        ],
        "causes": [
            "Progressive cartilage loss with joint degeneration.",
            "Prior joint injury and mechanical loading contribute.",
        ],
        "findings": [],
        "tests": [
            ("Clinical examination", None, "Typical activity-related pain and stiffness support the diagnosis", "acr_oa_2019"),
            ("Plain X-ray when indicated", None, "Shows joint-space narrowing and osteophytes", "acr_oa_2019"),
        ],
        "complications": [
            ("Chronic pain and disability", "acr_oa_2019"),
            ("Reduced physical activity", "acr_oa_2019"),
        ],
        "differentials": [
            ("Rheumatoid arthritis (inflammatory arthritis)", "Joint pain and stiffness overlap",
             "Inflammatory arthritis often affects small joints symmetrically with prolonged morning stiffness", "acr_oa_2019"),
            ("Osteoporosis", "Both cause back and bone pain in older adults",
             "Osteoporosis is painless until fracture and is assessed by bone density", "acr_oa_2019"),
        ],
        "prevention": [
            "Maintain a healthy weight and stay physically active.",
            "Build strength and balance with professional or physiotherapy guidance.",
        ],
        "monitoring": [
            "Track pain, function and falls.",
            "Review exercise tolerance with a professional.",
        ],
        "red_flags": [],
        "guideline": {"title": "2019 ACR/Arthritis Foundation osteoarthritis guideline",
                      "source_key": "acr_oa_2019", "version": "2019",
                      "jurisdiction": JURISDICTION_GLOBAL},
        "evidence": [
            ("overview", "Diagnosis is clinical; imaging is reserved for unclear cases.", "acr_oa_2019"),
        ],
    },
    {
        "canonical_name": "Osteoporosis",
        "common_name": "Thin bones",
        "icd11_code": "FB83",
        "specialty_code": "RHEUMATOLOGY",
        "category": "Musculoskeletal",
        "source_key": "nih_osteoporosis",
        "description": (
            "A skeletal condition of reduced bone strength that increases fracture risk. "
            "It is usually silent until a fracture occurs; bone density testing and "
            "fracture-risk assessment are professional tasks."
        ),
        "aliases": {
            "en": ["osteoporosis", "brittle bones", "low bone density"],
            "hi": ["ऑस्टियोपोरोसिस", "हड्डियों का कमजोर होना"],
            "kn": ["ಮೂಳೆ ಸವೆತ", "ಆಸ್ಟಿಯೋಪೊರೋಸಿಸ್"],
            "te": ["ఆస్టియోపోరోసిస్"],
        },
        "symptoms": [
            ("back pain", REL_ASSOCIATED, "nih_osteoporosis", EVID_GUIDELINE),
            ("loss of height", REL_ASSOCIATED, "nih_osteoporosis", EVID_GUIDELINE),
            ("stooped posture", REL_ASSOCIATED, "nih_osteoporosis", EVID_GUIDELINE),
            ("fracture", REL_COMMON, "nih_osteoporosis", EVID_GUIDELINE),
            ("bone pain", REL_POSSIBLE, "nih_osteoporosis", EVID_CONSENSUS),
        ],
        "risk_factors": [
            ("Age over 65", "demographic", "nih_osteoporosis"),
            ("Postmenopausal status", "demographic", "nih_osteoporosis"),
            ("Long-term glucocorticoid use", "medical_history", "nih_osteoporosis"),
            ("Low body weight", "clinical", "nih_osteoporosis"),
            ("Family history of hip fracture", "family_history", "nih_osteoporosis"),
        ],
        "causes": [
            "Age-related and postmenopausal bone loss.",
            "Long-term glucocorticoid or other bone-affecting medication.",
            "Secondary causes such as malabsorption or endocrine disease.",
        ],
        "findings": [
            ("DXA T-score at or below -2.5 defines osteoporosis in the appropriate context", None, "nih_osteoporosis"),
        ],
        "tests": [
            ("Bone density (DXA) testing", None, "Measures bone mineral density", "nih_osteoporosis"),
            ("Fracture-risk assessment", None, "Combines risk factors with bone density", "nih_osteoporosis"),
            ("Blood tests for secondary causes when indicated", None, "Looks for treatable contributors", "nih_osteoporosis"),
        ],
        "complications": [
            ("Hip fracture", "nih_osteoporosis"),
            ("Vertebral compression fracture", "nih_osteoporosis"),
            ("Loss of independence after fracture", "nih_osteoporosis"),
        ],
        "differentials": [
            ("Osteoarthritis", "Back and joint pain overlap in older adults",
             "Osteoarthritis affects joints; osteoporosis is defined by bone density and fracture", "nih_osteoporosis"),
        ],
        "prevention": [
            "Maintain adequate calcium and vitamin D through diet with professional advice.",
            "Do weight-bearing and balance exercise appropriate to ability.",
            "Avoid tobacco and excess alcohol.",
        ],
        "monitoring": [
            "Track falls and new back pain.",
            "Keep scheduled bone-density reviews.",
        ],
        "red_flags": [
            ("fracture", "sudden severe back pain, inability to walk, or a fall with new deformity",
             "high", "URGENT_REVIEW",
             "A new fracture or sudden severe back pain after a fall needs prompt professional assessment.",
             "nih_osteoporosis"),
        ],
        "guideline": {"title": "NIH Osteoporosis health information",
                      "source_key": "nih_osteoporosis", "version": "current",
                      "jurisdiction": JURISDICTION_US},
        "evidence": [
            ("overview", "Osteoporosis is typically asymptomatic until fracture.", "nih_osteoporosis"),
        ],
    },
    {
        "canonical_name": "Acne vulgaris",
        "common_name": "Acne",
        "icd11_code": "ED80",
        "specialty_code": "DERMATOLOGY",
        "category": "Dermatological",
        "source_key": "mayo_clinic_education",
        "description": (
            "A common inflammatory disorder of hair follicles and sebaceous glands, "
            "producing comedones, papules and pustules mostly on the face, chest and back. "
            "Diagnosis is clinical; scarring and persistent disease merit professional care."
        ),
        "aliases": {
            "en": ["acne", "pimples", "acne vulgaris", "breakouts"],
            "hi": ["मुंहासे", "एक्ने"],
            "kn": ["ಮೊಡವೆ", "ಆ್ಯಕ್ನೆ"],
            "te": ["మొటిమలు"],
        },
        "symptoms": [
            ("pimples", REL_COMMON, "mayo_clinic_education", EVID_CONSENSUS),
            ("blackheads", REL_COMMON, "mayo_clinic_education", EVID_CONSENSUS),
            ("whiteheads", REL_COMMON, "mayo_clinic_education", EVID_CONSENSUS),
            ("oily skin", REL_ASSOCIATED, "mayo_clinic_education", EVID_CONSENSUS),
            ("small bumps", REL_ASSOCIATED, "mayo_clinic_education", EVID_CONSENSUS),
            ("skin inflammation", REL_POSSIBLE, "mayo_clinic_education", EVID_CONSENSUS),
        ],
        "risk_factors": [
            ("Adolescence and hormonal change", "demographic", "mayo_clinic_education"),
            ("Family history of acne", "family_history", "mayo_clinic_education"),
            ("Certain cosmetic or medication exposures", "environmental", "mayo_clinic_education"),
        ],
        "causes": [
            "Follicular plugging with increased sebum production.",
            "Hormonal and genetic influences.",
            "Skin-colonising bacteria contribute to inflammation.",
        ],
        "findings": [],
        "tests": [
            ("Clinical examination", None, "Diagnosis is visual; tests are not usually needed", "mayo_clinic_education"),
        ],
        "complications": [
            ("Permanent scarring", "mayo_clinic_education"),
            ("Psychological distress", "mayo_clinic_education"),
        ],
        "differentials": [
            ("Psoriasis", "Both can produce scaly, inflamed skin lesions",
             "Psoriasis plaques are well demarcated and silvery; acne is follicular with comedones", "mayo_clinic_education"),
        ],
        "prevention": [
            "Use non-comedogenic skin products.",
            "Avoid picking lesions, which increases scarring.",
        ],
        "monitoring": [
            "Track response to any professional-prescribed treatment.",
            "Report scarring or significant mood impact.",
        ],
        "red_flags": [],
        "guideline": {"title": "Patient education - acne", "source_key": "mayo_clinic_education",
                      "version": "current", "jurisdiction": JURISDICTION_GLOBAL},
        "evidence": [
            ("overview", "Acne is a clinical diagnosis; treatment is a professional decision (education source, supplementary).", "mayo_clinic_education"),
        ],
    },
    {
        "canonical_name": "Psoriasis",
        "common_name": "Plaque psoriasis",
        "icd11_code": "EA90",
        "specialty_code": "DERMATOLOGY",
        "category": "Dermatological",
        "source_key": "aad_psoriasis_guideline",
        "description": (
            "A chronic immune-mediated skin condition with well-demarcated red plaques and "
            "silvery scale, often on elbows, knees and scalp. It can be associated with "
            "joint disease and other systemic conditions."
        ),
        "aliases": {
            "en": ["psoriasis", "plaque psoriasis", "scaly skin patches"],
            "hi": ["सोरायसिस", "सोरायसिस रोग"],
            "kn": ["ಸೊರಿಯಾಸಿಸ್"],
            "te": ["సోరియాసిస్"],
        },
        "symptoms": [
            ("red skin patches", REL_COMMON, "aad_psoriasis_guideline", EVID_GUIDELINE),
            ("silvery scales", REL_COMMON, "aad_psoriasis_guideline", EVID_GUIDELINE),
            ("scaly skin", REL_COMMON, "aad_psoriasis_guideline", EVID_GUIDELINE),
            ("itching", REL_ASSOCIATED, "aad_psoriasis_guideline", EVID_GUIDELINE),
            ("dry skin", REL_ASSOCIATED, "aad_psoriasis_guideline", EVID_CONSENSUS),
            ("cracked skin", REL_POSSIBLE, "aad_psoriasis_guideline", EVID_CONSENSUS),
            ("joint pain", REL_POSSIBLE, "aad_psoriasis_guideline", EVID_GUIDELINE),
        ],
        "risk_factors": [
            ("Family history of psoriasis", "family_history", "aad_psoriasis_guideline"),
            ("Tobacco smoking", "lifestyle", "aad_psoriasis_guideline"),
            ("Stress and skin trauma", "lifestyle", "aad_psoriasis_guideline"),
        ],
        "causes": [
            "Immune-mediated inflammation with genetic susceptibility.",
            "Triggers include infection, stress and skin injury.",
        ],
        "findings": [],
        "tests": [
            ("Clinical examination", None, "Typical plaques and distribution support the diagnosis", "aad_psoriasis_guideline"),
            ("Skin biopsy when the diagnosis is unclear", None, "Confirms the diagnosis in atypical cases", "aad_psoriasis_guideline"),
            ("Joint assessment when pain is present", None, "Screens for psoriatic arthritis", "aad_psoriasis_guideline"),
        ],
        "complications": [
            ("Psoriatic arthritis", "aad_psoriasis_guideline"),
            ("Metabolic and cardiovascular comorbidity", "aad_psoriasis_guideline"),
            ("Psychological distress", "aad_psoriasis_guideline"),
        ],
        "differentials": [
            ("Acne vulgaris", "Facial lesions can be confused",
             "Acne has comedones and pustules; psoriasis has well-demarcated scaly plaques", "aad_psoriasis_guideline"),
            ("Seborrhoeic dermatitis (not in this knowledge base)", "Scaly patches on the scalp overlap",
             "Distribution and scale appearance differ; professional assessment confirms", "aad_psoriasis_guideline"),
        ],
        "prevention": [
            "Avoid skin trauma and known triggers where possible.",
            "Avoid tobacco and maintain general cardiovascular health.",
        ],
        "monitoring": [
            "Track affected areas and joint symptoms.",
            "Review treatment response with a professional.",
        ],
        "red_flags": [
            ("redness", "widespread redness with fever, pain, or skin peeling",
             "critical", "URGENT_REVIEW",
             "Widespread redness with fever or skin peeling needs urgent professional assessment.",
             "aad_psoriasis_guideline"),
        ],
        "guideline": {"title": "AAD psoriasis clinical guidelines",
                      "source_key": "aad_psoriasis_guideline", "version": "current",
                      "jurisdiction": JURISDICTION_GLOBAL},
        "evidence": [
            ("overview", "Psoriasis is a systemic immune-mediated condition, not only a skin problem.", "aad_psoriasis_guideline"),
        ],
    },
    {
        "canonical_name": "Depressive disorder",
        "common_name": "Depression",
        "icd11_code": "6A70",
        "specialty_code": "MENTAL_HEALTH",
        "category": "Mental health",
        "source_key": "apa_dsm5tr",
        "description": (
            "A mood disorder with persistent low mood or loss of interest lasting at least "
            "two weeks, accompanied by changes in sleep, appetite, energy or concentration, "
            "and impairing daily function. Diagnosis and suicide-risk assessment are "
            "professional tasks."
        ),
        "aliases": {
            "en": ["depression", "major depressive disorder", "clinical depression", "low mood"],
            "hi": ["अवसाद", "डिप्रेशन"],
            "kn": ["ಖಿನ್ನತೆ", "ಡಿಪ್ರೆಷನ್"],
            "te": ["నిరాశ", "డిప్రెషన్"],
            "ta": ["மனச்சோர்வு"],
            "mr": ["नैराश्य"],
        },
        "symptoms": [
            ("persistent sadness", REL_COMMON, "apa_dsm5tr", EVID_GUIDELINE),
            ("loss of interest", REL_COMMON, "apa_dsm5tr", EVID_GUIDELINE),
            ("fatigue", REL_COMMON, "apa_dsm5tr", EVID_GUIDELINE),
            ("difficulty sleeping", REL_ASSOCIATED, "apa_dsm5tr", EVID_GUIDELINE),
            ("appetite changes", REL_ASSOCIATED, "apa_dsm5tr", EVID_GUIDELINE),
            ("feelings of worthlessness", REL_ASSOCIATED, "apa_dsm5tr", EVID_GUIDELINE),
            ("difficulty concentrating", REL_ASSOCIATED, "apa_dsm5tr", EVID_GUIDELINE),
            ("irritability", REL_POSSIBLE, "apa_dsm5tr", EVID_CONSENSUS),
        ],
        "risk_factors": [
            ("Previous depressive episode", "medical_history", "apa_dsm5tr"),
            ("Family history of depression", "family_history", "apa_dsm5tr"),
            ("Chronic physical illness", "medical_history", "who_mental_health"),
            ("Major life stress or loss", "lifestyle", "who_mental_health"),
        ],
        "causes": [
            "A combination of biological, psychological and social factors.",
            "No single cause is established for an individual person.",
        ],
        "findings": [],
        "tests": [
            ("Structured clinical assessment", None, "Symptom duration and functional impact guide diagnosis", "apa_dsm5tr"),
            ("Depression severity questionnaire", None, "Tracks symptom severity; not a stand-alone diagnosis", "apa_dsm5tr"),
            ("Thyroid and basic blood tests when indicated", "tsh", "Excludes medical mimics such as thyroid disease", "apa_dsm5tr"),
        ],
        "complications": [
            ("Suicidal thoughts and self-harm risk", "who_mental_health"),
            ("Functional impairment at work or home", "who_mental_health"),
            ("Comorbid anxiety and substance use", "who_mental_health"),
        ],
        "differentials": [
            ("Hypothyroidism", "Fatigue, low mood and sleep change overlap",
             "Thyroid testing distinguishes hypothyroidism from a primary mood disorder", "apa_dsm5tr"),
            ("Generalised anxiety disorder", "Both cause sleep and concentration problems",
             "Predominant persistent worry favours anxiety; low mood and anhedonia favour depression", "apa_dsm5tr"),
        ],
        "prevention": [
            "Early professional help for persistent low mood.",
            "Maintain sleep, activity and social connection where possible.",
        ],
        "monitoring": [
            "Track mood, sleep and function over time.",
            "Agree a safety plan with a professional if self-harm thoughts occur.",
        ],
        "red_flags": [
            ("persistent sadness", "thoughts of self-harm, suicide, or being a burden to others",
             "critical", "EMERGENCY_CARE",
             "Thoughts of self-harm or suicide need immediate help. Contact a local crisis line or emergency service now, and stay with a trusted person.",
             "who_mental_health"),
        ],
        "guideline": {"title": "DSM-5-TR depressive disorders classification",
                      "source_key": "apa_dsm5tr", "version": "DSM-5-TR",
                      "jurisdiction": JURISDICTION_GLOBAL},
        "evidence": [
            ("overview", "Depression is a diagnosable condition, not a personal failing; assessment includes suicide risk.", "apa_dsm5tr"),
            ("safety", "Urgent help is required for thoughts of self-harm or suicide.", "who_mental_health"),
        ],
    },
    {
        "canonical_name": "Generalised anxiety disorder",
        "common_name": "Anxiety disorder",
        "icd11_code": None,
        "specialty_code": "MENTAL_HEALTH",
        "category": "Mental health",
        "source_key": "apa_dsm5tr",
        "description": (
            "Excessive, difficult-to-control worry across several areas of life, present "
            "more days than not for at least six months, with restlessness, tension or sleep "
            "disturbance. Physical causes and other anxiety disorders need professional review."
        ),
        "aliases": {
            "en": ["anxiety", "generalised anxiety disorder", "GAD", "anxiety disorder"],
            "hi": ["चिंता विकार", "एंग्जाइटी"],
            "kn": ["ಆತಂಕ", "ಆ್ಯಂಗ್ಸೈಟಿ"],
            "te": ["ఆందోళన"],
            "ta": ["பதட்டம்"],
        },
        "symptoms": [
            ("excessive worry", REL_COMMON, "apa_dsm5tr", EVID_GUIDELINE),
            ("restlessness", REL_COMMON, "apa_dsm5tr", EVID_GUIDELINE),
            ("fatigue", REL_ASSOCIATED, "apa_dsm5tr", EVID_GUIDELINE),
            ("difficulty concentrating", REL_ASSOCIATED, "apa_dsm5tr", EVID_GUIDELINE),
            ("irritability", REL_ASSOCIATED, "apa_dsm5tr", EVID_GUIDELINE),
            ("sleep problems", REL_ASSOCIATED, "apa_dsm5tr", EVID_GUIDELINE),
            ("rapid heartbeat", REL_POSSIBLE, "apa_dsm5tr", EVID_CONSENSUS),
            ("sweating", REL_POSSIBLE, "apa_dsm5tr", EVID_CONSENSUS),
        ],
        "risk_factors": [
            ("Female sex", "demographic", "apa_dsm5tr"),
            ("Family history of anxiety", "family_history", "apa_dsm5tr"),
            ("Chronic stress or traumatic events", "lifestyle", "who_mental_health"),
            ("Excess caffeine or stimulant use", "lifestyle", "apa_dsm5tr"),
        ],
        "causes": [
            "Combination of genetic, temperamental and environmental factors.",
        ],
        "findings": [],
        "tests": [
            ("Structured clinical assessment", None, "Establishes excessive worry and functional impact", "apa_dsm5tr"),
            ("Anxiety severity questionnaire", None, "Tracks severity; not a stand-alone diagnosis", "apa_dsm5tr"),
            ("Thyroid and cardiac assessment when physical symptoms dominate", "tsh", "Excludes medical mimics", "apa_dsm5tr"),
        ],
        "complications": [
            ("Impaired work and social function", "who_mental_health"),
            ("Depression", "who_mental_health"),
            ("Substance use as self-medication", "who_mental_health"),
        ],
        "differentials": [
            ("Hyperthyroidism", "Palpitations, sweating and anxiety overlap",
             "Thyroid function tests distinguish thyrotoxicosis from primary anxiety", "apa_dsm5tr"),
            ("Depressive disorder", "Sleep and concentration problems overlap",
             "Predominant worry favours anxiety; low mood and anhedonia favour depression", "apa_dsm5tr"),
        ],
        "prevention": [
            "Regular sleep, activity and stress-management practices may help.",
            "Seek professional help early if worry affects daily life.",
        ],
        "monitoring": [
            "Track triggers, sleep and physical symptoms.",
            "Note whether palpitations occur with exertion or chest pain, which need medical review.",
        ],
        "red_flags": [
            ("rapid heartbeat", "fainting, chest pain, or breathlessness at rest",
             "high", "URGENT_REVIEW",
             "A racing heartbeat with fainting, chest pain or breathlessness needs prompt medical assessment before it is attributed to anxiety.",
             "apa_dsm5tr"),
        ],
        "guideline": {"title": "DSM-5-TR anxiety disorders classification",
                      "source_key": "apa_dsm5tr", "version": "DSM-5-TR",
                      "jurisdiction": JURISDICTION_GLOBAL},
        "evidence": [
            ("overview", "Anxiety disorders are common and treatable; physical causes must be considered.", "apa_dsm5tr"),
        ],
    },
    {
        "canonical_name": "Kidney stones",
        "common_name": "Renal calculi",
        "icd11_code": None,
        "specialty_code": "RENAL",
        "category": "Renal",
        "source_key": "niddk_kidney_stones",
        "description": (
            "Hard deposits that form in the urinary tract and can cause severe flank pain, "
            "blood in the urine and obstruction. Fever with flank pain suggests infection "
            "and is an emergency."
        ),
        "aliases": {
            "en": ["kidney stones", "renal calculi", "nephrolithiasis", "ureteric stone"],
            "hi": ["गुर्दे की पथरी", "किडनी स्टोन"],
            "kn": ["ಮೂತ್ರಪಿಂಡದ ಕಲ್ಲು"],
            "te": ["కిడ్నీ రాళ్లు"],
            "ta": ["சிறுநீரக கல்"],
        },
        "symptoms": [
            ("severe flank pain", REL_COMMON, "niddk_kidney_stones", EVID_GUIDELINE),
            ("blood in urine", REL_COMMON, "niddk_kidney_stones", EVID_GUIDELINE),
            ("painful urination", REL_ASSOCIATED, "niddk_kidney_stones", EVID_GUIDELINE),
            ("nausea", REL_ASSOCIATED, "niddk_kidney_stones", EVID_CONSENSUS),
            ("vomiting", REL_ASSOCIATED, "niddk_kidney_stones", EVID_CONSENSUS),
            ("cloudy urine", REL_POSSIBLE, "niddk_kidney_stones", EVID_CONSENSUS),
        ],
        "risk_factors": [
            ("Low fluid intake", "lifestyle", "niddk_kidney_stones"),
            ("Previous kidney stones", "medical_history", "niddk_kidney_stones"),
            ("Family history of kidney stones", "family_history", "niddk_kidney_stones"),
            ("Overweight or obesity", "clinical", "niddk_kidney_stones"),
        ],
        "causes": [
            "Concentration of urinary minerals leading to crystal formation.",
            "Dehydration, diet and metabolic factors contribute.",
        ],
        "findings": [
            ("Blood or stone visible on urinalysis/imaging", None, "niddk_kidney_stones"),
        ],
        "tests": [
            ("Non-contrast CT of the urinary tract", None, "Detects and locates stones", "niddk_kidney_stones"),
            ("Urinalysis", None, "Detects blood and signs of infection", "niddk_kidney_stones"),
            ("Basic metabolic panel", None, "Assesses kidney function and electrolytes", "niddk_kidney_stones"),
        ],
        "complications": [
            ("Urinary obstruction", "niddk_kidney_stones"),
            ("Infected obstructed kidney", "niddk_kidney_stones"),
            ("Recurrent stones", "niddk_kidney_stones"),
        ],
        "differentials": [
            ("Urinary tract infection", "Flank pain and urinary symptoms overlap",
             "Fever and positive urine culture favour infection; imaging identifies stones", "niddk_kidney_stones"),
            ("Appendicitis", "Severe abdominal pain can be referred",
             "Pain migration and imaging distinguish appendicitis from renal colic", "niddk_kidney_stones"),
        ],
        "prevention": [
            "Maintain good fluid intake unless a professional restricts it.",
            "Discuss dietary changes based on stone type with a professional.",
        ],
        "monitoring": [
            "Track pain, urine colour and fever.",
            "Follow up on stone passage and kidney function.",
        ],
        "red_flags": [
            ("severe flank pain", "fever, shivering, confusion, or inability to pass urine",
             "critical", "EMERGENCY_CARE",
             "Flank pain with fever or inability to pass urine can indicate an infected obstruction and needs emergency care.",
             "niddk_kidney_stones"),
        ],
        "guideline": {"title": "NIDDK kidney stones health information",
                      "source_key": "niddk_kidney_stones", "version": "current",
                      "jurisdiction": JURISDICTION_US},
        "evidence": [
            ("overview", "Imaging and urinalysis confirm stones and complications.", "niddk_kidney_stones"),
        ],
    },
    {
        "canonical_name": "Urinary tract infection",
        "common_name": "UTI",
        "icd11_code": None,
        "specialty_code": "RENAL",
        "category": "Renal",
        "source_key": "idsa_uti_guideline",
        "description": (
            "Infection of the bladder or kidneys, typically with burning urination, "
            "frequency and cloudy urine. Fever with flank pain or confusion in an older "
            "adult suggests a more serious infection needing urgent care."
        ),
        "aliases": {
            "en": ["UTI", "urinary tract infection", "bladder infection", "cystitis"],
            "hi": ["मूत्र मार्ग संक्रमण", "यूटीआई"],
            "kn": ["ಮೂತ್ರನಾಳ ಸೋಂಕು", "ಯುಟಿಐ"],
            "te": ["మూత్రనాళ సంక్రమణ"],
            "ta": ["சிறுநீர்ப் பாதை தொற்று"],
        },
        "symptoms": [
            ("burning urination", REL_COMMON, "idsa_uti_guideline", EVID_GUIDELINE),
            ("frequent urination", REL_COMMON, "idsa_uti_guideline", EVID_GUIDELINE),
            ("cloudy urine", REL_COMMON, "idsa_uti_guideline", EVID_GUIDELINE),
            ("strong urine odor", REL_ASSOCIATED, "idsa_uti_guideline", EVID_CONSENSUS),
            ("pelvic pain", REL_ASSOCIATED, "idsa_uti_guideline", EVID_CONSENSUS),
            ("painful urination", REL_ASSOCIATED, "idsa_uti_guideline", EVID_GUIDELINE),
            ("fever", REL_POSSIBLE, "idsa_uti_guideline", EVID_GUIDELINE),
        ],
        "risk_factors": [
            ("Female sex", "demographic", "idsa_uti_guideline"),
            ("Sexual activity", "lifestyle", "idsa_uti_guideline"),
            ("Urinary catheter", "medical_history", "idsa_uti_guideline"),
            ("Diabetes", "medical_history", "idsa_uti_guideline"),
            ("Pregnancy", "demographic", "idsa_uti_guideline"),
        ],
        "causes": [
            "Bacterial infection of the urinary tract, most often from gut bacteria.",
        ],
        "findings": [
            ("Pyuria or positive urine culture", None, "idsa_uti_guideline"),
        ],
        "tests": [
            ("Urinalysis", None, "Detects white cells, nitrites and blood", "idsa_uti_guideline"),
            ("Urine culture", None, "Identifies the organism and guides professional treatment", "idsa_uti_guideline"),
            ("Pregnancy testing when relevant", None, "Changes management and follow-up", "idsa_uti_guideline"),
        ],
        "complications": [
            ("Kidney infection (pyelonephritis)", "idsa_uti_guideline"),
            ("Sepsis", "idsa_uti_guideline"),
            ("Preterm birth in pregnancy", "idsa_uti_guideline"),
        ],
        "differentials": [
            ("Kidney stones", "Flank pain and blood in urine overlap",
             "Fever and positive urine culture favour infection; imaging detects stones", "idsa_uti_guideline"),
        ],
        "prevention": [
            "Adequate fluid intake and good hygiene.",
            "Seek professional advice for recurrent infections rather than repeated self-treatment.",
        ],
        "monitoring": [
            "Track fever, pain and urinary symptoms.",
            "Seek urgent review if confusion, vomiting or flank pain develops.",
        ],
        "red_flags": [
            ("fever", "severe flank pain, shivering, confusion, or vomiting",
             "critical", "EMERGENCY_CARE",
             "Fever with flank pain, shivering or confusion can indicate a kidney infection or sepsis and needs emergency care.",
             "idsa_uti_guideline"),
        ],
        "guideline": {"title": "IDSA uncomplicated cystitis and pyelonephritis guideline",
                      "source_key": "idsa_uti_guideline", "version": "2010",
                      "jurisdiction": JURISDICTION_GLOBAL},
        "evidence": [
            ("overview", "Urine testing confirms infection; treatment is a professional decision.", "idsa_uti_guideline"),
        ],
    },
    {
        "canonical_name": "Hyperthyroidism",
        "common_name": "Overactive thyroid",
        "icd11_code": "5A02",
        "specialty_code": "THYROID",
        "category": "Endocrine",
        "source_key": "ata_thyroid_guidelines",
        "description": (
            "Excess thyroid hormone production causing weight loss, palpitations, heat "
            "intolerance, tremor and anxiety. Thyroid function testing is required; "
            "fever with agitation and confusion is a medical emergency."
        ),
        "aliases": {
            "en": ["hyperthyroidism", "overactive thyroid", "thyrotoxicosis"],
            "hi": ["थायरॉइड अधिक सक्रिय", "हाइपरथायरॉइडिज़्म"],
            "kn": ["ಥೈರಾಯ್ಡ್ ಹೆಚ್ಚಳ", "ಹೈಪರ್ ಥೈರಾಯ್ಡಿಸಂ"],
            "te": ["హైపర్ థైరాయిడిజం"],
        },
        "symptoms": [
            ("weight loss", REL_COMMON, "ata_thyroid_guidelines", EVID_GUIDELINE),
            ("rapid heartbeat", REL_COMMON, "ata_thyroid_guidelines", EVID_GUIDELINE),
            ("heat sensitivity", REL_COMMON, "ata_thyroid_guidelines", EVID_GUIDELINE),
            ("sweating", REL_COMMON, "ata_thyroid_guidelines", EVID_GUIDELINE),
            ("anxiety", REL_ASSOCIATED, "ata_thyroid_guidelines", EVID_GUIDELINE),
            ("tremor", REL_ASSOCIATED, "ata_thyroid_guidelines", EVID_GUIDELINE),
            ("irritability", REL_ASSOCIATED, "ata_thyroid_guidelines", EVID_CONSENSUS),
            ("diarrhea", REL_POSSIBLE, "ata_thyroid_guidelines", EVID_CONSENSUS),
        ],
        "risk_factors": [
            ("Female sex", "demographic", "ata_thyroid_guidelines"),
            ("Family history of thyroid disease", "family_history", "ata_thyroid_guidelines"),
            ("Autoimmune disease", "medical_history", "ata_thyroid_guidelines"),
            ("Recent iodine exposure or contrast", "medical_history", "ata_thyroid_guidelines"),
        ],
        "causes": [
            "Graves' disease (autoimmune stimulation of the thyroid).",
            "Toxic nodular thyroid disease.",
            "Thyroiditis with hormone release.",
        ],
        "findings": [
            ("Suppressed TSH with raised free T4 or T3", "tsh", "ata_thyroid_guidelines"),
        ],
        "tests": [
            ("TSH and free T4", "tsh", "Confirms thyrotoxicosis", "ata_thyroid_guidelines"),
            ("TSH-receptor antibody testing", None, "Identifies Graves' disease", "ata_thyroid_guidelines"),
            ("Thyroid ultrasound or uptake scan when indicated", None, "Characterises nodules or thyroiditis", "ata_thyroid_guidelines"),
        ],
        "complications": [
            ("Atrial fibrillation", "ata_thyroid_guidelines"),
            ("Osteoporosis", "ata_thyroid_guidelines"),
            ("Thyroid storm", "ata_thyroid_guidelines"),
        ],
        "differentials": [
            ("Generalised anxiety disorder", "Palpitations, sweating and anxiety overlap",
             "Thyroid function tests distinguish thyrotoxicosis from primary anxiety", "ata_thyroid_guidelines"),
            ("Type 2 diabetes mellitus", "Weight loss and fatigue overlap",
             "Glucose testing versus thyroid testing separates the two", "ata_thyroid_guidelines"),
        ],
        "prevention": [
            "No specific prevention; early testing for persistent symptoms.",
            "Discuss iodine-containing supplements with a professional.",
        ],
        "monitoring": [
            "Track weight, pulse and symptom changes.",
            "Keep scheduled thyroid blood tests.",
        ],
        "red_flags": [
            ("fever", "agitation, confusion, vomiting, or a very fast heartbeat",
             "critical", "EMERGENCY_CARE",
             "Fever with agitation, confusion or a very fast heartbeat can indicate thyroid storm and needs emergency care.",
             "ata_thyroid_guidelines"),
        ],
        "guideline": {"title": "ATA hyperthyroidism clinical guidelines",
                      "source_key": "ata_thyroid_guidelines", "version": "current",
                      "jurisdiction": JURISDICTION_GLOBAL},
        "evidence": [
            ("overview", "Biochemical thyroid testing is required; symptoms alone are not diagnostic.", "ata_thyroid_guidelines"),
        ],
    },
    {
        "canonical_name": "Hypothyroidism",
        "common_name": "Underactive thyroid",
        "icd11_code": "5A00",
        "specialty_code": "THYROID",
        "category": "Endocrine",
        "source_key": "ata_thyroid_guidelines",
        "description": (
            "Insufficient thyroid hormone causing fatigue, weight gain, cold intolerance, "
            "constipation and dry skin. Diagnosis requires thyroid function testing; "
            "severe untreated hypothyroidism can be life-threatening."
        ),
        "aliases": {
            "en": ["hypothyroidism", "underactive thyroid", "myxoedema"],
            "hi": ["थायरॉइड कम सक्रिय", "हाइपोथायरॉइडिज़्म"],
            "kn": ["ಥೈರಾಯ್ಡ್ ಕೊರತೆ", "ಹೈಪೋ ಥೈರಾಯ್ಡಿಸಂ"],
            "te": ["హైపో థైరాయిడిజం"],
        },
        "symptoms": [
            ("fatigue", REL_COMMON, "ata_thyroid_guidelines", EVID_GUIDELINE),
            ("weight gain", REL_COMMON, "ata_thyroid_guidelines", EVID_GUIDELINE),
            ("cold sensitivity", REL_COMMON, "ata_thyroid_guidelines", EVID_GUIDELINE),
            ("constipation", REL_COMMON, "ata_thyroid_guidelines", EVID_GUIDELINE),
            ("dry skin", REL_ASSOCIATED, "ata_thyroid_guidelines", EVID_GUIDELINE),
            ("hair thinning", REL_ASSOCIATED, "ata_thyroid_guidelines", EVID_CONSENSUS),
            ("depression", REL_POSSIBLE, "ata_thyroid_guidelines", EVID_CONSENSUS),
            ("slow heartbeat", REL_POSSIBLE, "ata_thyroid_guidelines", EVID_GUIDELINE),
        ],
        "risk_factors": [
            ("Female sex", "demographic", "ata_thyroid_guidelines"),
            ("Family history of thyroid disease", "family_history", "ata_thyroid_guidelines"),
            ("Autoimmune disease", "medical_history", "ata_thyroid_guidelines"),
            ("Prior thyroid surgery or radioiodine", "medical_history", "ata_thyroid_guidelines"),
        ],
        "causes": [
            "Autoimmune thyroiditis (Hashimoto's thyroiditis).",
            "Prior thyroid treatment or surgery.",
            "Iodine deficiency or medication effects.",
        ],
        "findings": [
            ("Raised TSH with low free T4 in overt hypothyroidism", "tsh", "ata_thyroid_guidelines"),
        ],
        "tests": [
            ("TSH and free T4", "tsh", "Confirms hypothyroidism", "ata_thyroid_guidelines"),
            ("Thyroid peroxidase antibodies", None, "Supports autoimmune thyroiditis", "ata_thyroid_guidelines"),
            ("Lipid panel when indicated", "total_cholesterol_mg_dl", "Hypothyroidism can raise cholesterol", "ata_thyroid_guidelines"),
        ],
        "complications": [
            ("Raised cholesterol and cardiovascular risk", "ata_thyroid_guidelines"),
            ("Depression and cognitive slowing", "ata_thyroid_guidelines"),
            ("Myxoedema coma in severe untreated disease", "ata_thyroid_guidelines"),
        ],
        "differentials": [
            ("Depressive disorder", "Fatigue, low mood and sleep change overlap",
             "Thyroid testing is needed before attributing symptoms to depression alone", "ata_thyroid_guidelines"),
            ("Iron deficiency anaemia", "Fatigue and hair thinning overlap",
             "Haemoglobin and ferritin testing distinguish anaemia", "ata_thyroid_guidelines"),
        ],
        "prevention": [
            "Use iodised salt where appropriate and avoid unnecessary thyroid medication.",
            "Seek testing for persistent symptoms rather than assuming a cause.",
        ],
        "monitoring": [
            "Track weight, bowel habit and energy.",
            "Keep scheduled thyroid blood tests.",
        ],
        "red_flags": [
            ("slow heartbeat", "confusion, severe cold intolerance, or unresponsiveness",
             "critical", "EMERGENCY_CARE",
             "Confusion or unresponsiveness with severe cold intolerance can indicate severe hypothyroidism and needs emergency care.",
             "ata_thyroid_guidelines"),
        ],
        "guideline": {"title": "ATA hypothyroidism clinical guidelines",
                      "source_key": "ata_thyroid_guidelines", "version": "current",
                      "jurisdiction": JURISDICTION_GLOBAL},
        "evidence": [
            ("overview", "TSH testing is central to diagnosis; symptoms are non-specific.", "ata_thyroid_guidelines"),
        ],
    },
    {
        "canonical_name": "Dengue",
        "common_name": "Dengue fever",
        "icd11_code": None,
        "specialty_code": "INFECTIOUS",
        "category": "Infectious",
        "source_key": "who_dengue_guidelines",
        "description": (
            "A mosquito-borne viral infection with high fever, headache, pain behind the "
            "eyes and body aches. Warning signs such as severe abdominal pain, persistent "
            "vomiting or bleeding require urgent professional assessment."
        ),
        "aliases": {
            "en": ["dengue", "dengue fever", "breakbone fever"],
            "hi": ["डेंगू", "डेंगू बुखार"],
            "kn": ["ಡೆಂಗ್ಯೂ", "ಡೆಂಗ್ಯೂ ಜ್ವರ"],
            "te": ["డెంగ్యూ"],
            "ta": ["டெங்கு காய்ச்சல்"],
            "mr": ["डेंगू"],
        },
        "symptoms": [
            ("high fever", REL_COMMON, "who_dengue_guidelines", EVID_GUIDELINE),
            ("severe headache", REL_COMMON, "who_dengue_guidelines", EVID_GUIDELINE),
            ("pain behind eyes", REL_COMMON, "who_dengue_guidelines", EVID_GUIDELINE),
            ("joint pain", REL_COMMON, "who_dengue_guidelines", EVID_GUIDELINE),
            ("muscle pain", REL_COMMON, "who_dengue_guidelines", EVID_GUIDELINE),
            ("skin rash", REL_ASSOCIATED, "who_dengue_guidelines", EVID_GUIDELINE),
            ("nausea", REL_ASSOCIATED, "who_dengue_guidelines", EVID_GUIDELINE),
            ("fatigue", REL_ASSOCIATED, "who_dengue_guidelines", EVID_CONSENSUS),
        ],
        "risk_factors": [
            ("Living in or travel to a dengue-endemic area", "environmental", "who_dengue_guidelines"),
            ("Mosquito exposure without protection", "environmental", "who_dengue_guidelines"),
            ("Prior dengue infection", "medical_history", "who_dengue_guidelines"),
        ],
        "causes": [
            "Dengue virus infection transmitted by Aedes mosquitoes.",
        ],
        "findings": [
            ("Rising haematocrit with falling platelets during the critical phase", "platelets", "who_dengue_guidelines"),
        ],
        "tests": [
            ("Dengue NS1 antigen or IgM testing", None, "Confirms dengue during the appropriate window", "who_dengue_guidelines"),
            ("Complete blood count", "platelets", "Tracks platelets and haematocrit", "who_dengue_guidelines"),
        ],
        "complications": [
            ("Dengue haemorrhagic fever", "who_dengue_guidelines"),
            ("Shock syndrome", "who_dengue_guidelines"),
            ("Severe bleeding", "who_dengue_guidelines"),
        ],
        "differentials": [
            ("Malaria", "Fever, headache and body aches overlap",
             "Travel history, blood smear and dengue testing separate the two", "who_dengue_guidelines"),
            ("Typhoid fever", "Prolonged fever and abdominal symptoms overlap",
             "Blood culture and dengue serology distinguish them", "who_dengue_guidelines"),
        ],
        "prevention": [
            "Reduce mosquito breeding sites and use protective clothing or repellent.",
            "Seek early professional assessment for fever in an endemic area.",
        ],
        "monitoring": [
            "Track fever days, fluid intake and urine output.",
            "Watch for warning signs during the defervescence phase.",
        ],
        "red_flags": [
            ("severe abdominal pain", "persistent vomiting, bleeding, drowsiness, or cold clammy skin",
             "critical", "URGENT_REVIEW",
             "Severe abdominal pain, persistent vomiting, bleeding or drowsiness during dengue needs urgent professional assessment.",
             "who_dengue_guidelines"),
        ],
        "guideline": {"title": "WHO dengue guidelines", "source_key": "who_dengue_guidelines",
                      "version": "2009", "jurisdiction": JURISDICTION_GLOBAL},
        "evidence": [
            ("overview", "Warning signs define the critical phase and require urgent review.", "who_dengue_guidelines"),
        ],
    },
    {
        "canonical_name": "Typhoid fever",
        "common_name": "Typhoid",
        "icd11_code": "1A07",
        "specialty_code": "INFECTIOUS",
        "category": "Infectious",
        "source_key": "cdc_typhoid",
        "description": (
            "A bacterial infection caused by Salmonella Typhi, with prolonged fever, "
            "headache and abdominal symptoms. Diagnosis requires culture; intestinal "
            "perforation is a serious complication."
        ),
        "aliases": {
            "en": ["typhoid", "typhoid fever", "enteric fever"],
            "hi": ["टाइफाइड", "मियादी बुखार"],
            "kn": ["ಟೈಫಾಯಿಡ್"],
            "te": ["టైఫాయిడ్"],
            "ur": ["ٹائیفائیڈ"],
        },
        "symptoms": [
            ("persistent fever", REL_COMMON, "cdc_typhoid", EVID_GUIDELINE),
            ("headache", REL_COMMON, "cdc_typhoid", EVID_GUIDELINE),
            ("abdominal pain", REL_COMMON, "cdc_typhoid", EVID_GUIDELINE),
            ("constipation", REL_ASSOCIATED, "cdc_typhoid", EVID_CONSENSUS),
            ("diarrhea", REL_ASSOCIATED, "cdc_typhoid", EVID_CONSENSUS),
            ("fatigue", REL_ASSOCIATED, "cdc_typhoid", EVID_CONSENSUS),
            ("loss of appetite", REL_ASSOCIATED, "cdc_typhoid", EVID_CONSENSUS),
            ("stomach cramps", REL_POSSIBLE, "cdc_typhoid", EVID_CONSENSUS),
        ],
        "risk_factors": [
            ("Travel to or living in an endemic area", "environmental", "cdc_typhoid"),
            ("Contaminated food or water exposure", "environmental", "cdc_typhoid"),
            ("Close contact with an infected person", "environmental", "cdc_typhoid"),
        ],
        "causes": [
            "Salmonella Typhi infection from contaminated food or water.",
        ],
        "findings": [],
        "tests": [
            ("Blood culture", None, "Confirms typhoid in the first week of illness", "cdc_typhoid"),
            ("Stool culture", None, "Supports diagnosis and public-health follow-up", "cdc_typhoid"),
            ("Complete blood count", "hemoglobin", "Assesses the general infection picture", "cdc_typhoid"),
        ],
        "complications": [
            ("Intestinal perforation", "cdc_typhoid"),
            ("Intestinal bleeding", "cdc_typhoid"),
            ("Sepsis", "cdc_typhoid"),
        ],
        "differentials": [
            ("Malaria", "Prolonged fever and headache overlap",
             "Blood smear and culture distinguish malaria from typhoid", "cdc_typhoid"),
            ("Dengue", "Fever and body aches overlap",
             "Dengue serology and blood culture separate the diagnoses", "cdc_typhoid"),
        ],
        "prevention": [
            "Safe drinking water and food hygiene.",
            "Follow professional advice on vaccination for travel.",
        ],
        "monitoring": [
            "Track fever duration and abdominal symptoms.",
            "Seek emergency review for sudden severe abdominal pain.",
        ],
        "red_flags": [
            ("severe abdominal pain", "abdominal tenderness, fainting, or vomiting",
             "critical", "EMERGENCY_CARE",
             "Sudden severe abdominal pain with tenderness or fainting during a febrile illness can indicate perforation and needs emergency care.",
             "cdc_typhoid"),
        ],
        "guideline": {"title": "CDC typhoid fever guidance", "source_key": "cdc_typhoid",
                      "version": "current", "jurisdiction": JURISDICTION_US},
        "evidence": [
            ("overview", "Culture-confirmed diagnosis is required; complications can be sudden.", "cdc_typhoid"),
        ],
    },
    {
        "canonical_name": "Vitamin B12 deficiency anaemia",
        "common_name": "B12 deficiency",
        "icd11_code": None,
        "specialty_code": "HEMATOLOGY",
        "category": "Haematological",
        "source_key": "who_anaemia_fact",
        "description": (
            "Anaemia caused by insufficient vitamin B12, often producing fatigue, pallor "
            "and sometimes neurological symptoms such as tingling. The cause (diet, "
            "malabsorption or pernicious anaemia) requires professional assessment."
        ),
        "aliases": {
            "en": ["vitamin B12 deficiency", "B12 deficiency anaemia", "pernicious anaemia"],
            "hi": ["विटामिन बी12 की कमी"],
            "kn": ["ವಿಟಮಿನ್ ಬಿ12 ಕೊರತೆ"],
            "te": ["విటమిన్ బి12 లోపం"],
        },
        "symptoms": [
            ("fatigue", REL_COMMON, "who_anaemia_fact", EVID_GUIDELINE),
            ("pale skin", REL_COMMON, "who_anaemia_fact", EVID_GUIDELINE),
            ("weakness", REL_COMMON, "who_anaemia_fact", EVID_GUIDELINE),
            ("dizziness", REL_ASSOCIATED, "who_anaemia_fact", EVID_CONSENSUS),
            ("shortness of breath", REL_ASSOCIATED, "who_anaemia_fact", EVID_CONSENSUS),
            ("burning sensation", REL_POSSIBLE, "mayo_clinic_education", EVID_CONSENSUS),
            ("difficulty concentrating", REL_POSSIBLE, "mayo_clinic_education", EVID_CONSENSUS),
            ("memory loss", REL_POSSIBLE, "mayo_clinic_education", EVID_CONSENSUS),
        ],
        "risk_factors": [
            ("Plant-only diet without supplementation", "lifestyle", "who_anaemia_fact"),
            ("Malabsorption or gastrointestinal surgery", "medical_history", "who_anaemia_fact"),
            ("Long-term metformin use", "medical_history", "mayo_clinic_education"),
            ("Autoimmune gastritis", "medical_history", "mayo_clinic_education"),
        ],
        "causes": [
            "Dietary vitamin B12 deficiency.",
            "Malabsorption, including pernicious anaemia.",
            "Medication-related reduction in absorption in some patients.",
        ],
        "findings": [
            ("Macrocytic anaemia with low serum B12", "hemoglobin", "who_anaemia_fact"),
        ],
        "tests": [
            ("Complete blood count with red-cell indices", "hemoglobin", "Identifies anaemia and macrocytosis", "who_anaemia_fact"),
            ("Serum vitamin B12", None, "Confirms deficiency (assay-dependent)", "mayo_clinic_education"),
            ("Methylmalonic acid when B12 is borderline", None, "Supports the diagnosis when B12 is equivocal", "mayo_clinic_education"),
        ],
        "complications": [
            ("Neurological symptoms from prolonged deficiency", "mayo_clinic_education"),
            ("Pregnancy complications", "who_anaemia_fact"),
        ],
        "differentials": [
            ("Iron deficiency anaemia", "Fatigue and pallor overlap",
             "Red-cell indices and ferritin versus B12 testing separate the types", "who_anaemia_fact"),
            ("Hypothyroidism", "Fatigue, hair thinning and low mood overlap",
             "Thyroid testing distinguishes hypothyroidism", "who_anaemia_fact"),
        ],
        "prevention": [
            "Adequate dietary B12 or professional-guided supplementation where needed.",
            "Address the underlying cause rather than treating anaemia alone.",
        ],
        "monitoring": [
            "Track energy, diet and neurological symptoms.",
            "Repeat blood tests as advised by a professional.",
        ],
        "red_flags": [
            ("shortness of breath", "chest pain, fainting, or a racing heartbeat at rest",
             "high", "URGENT_REVIEW",
             "Breathlessness with chest pain or fainting can indicate severe anaemia and needs prompt medical review.",
             "who_anaemia_fact"),
        ],
        "guideline": {"title": "WHO anaemia guidance and haemoglobin cut-points",
                      "source_key": "who_anaemia_fact", "version": "current",
                      "jurisdiction": JURISDICTION_GLOBAL},
        "evidence": [
            ("overview", "Anaemia is defined by haemoglobin cut-points; the cause must be established.", "who_anaemia_fact"),
            ("neurological", "Prolonged B12 deficiency can cause neurological effects; early assessment matters.", "mayo_clinic_education"),
        ],
    },
]

# END_OF_SEED

# Enrichment for the ten 9.0 diseases (adds the Phase 2 fields that the
# original controlled batch did not carry: causes/prevention/monitoring).
# Dataset labels are added as aliases so an ML prediction can resolve to
# the existing curated disease without creating a duplicate entry.
EXISTING_DISEASE_ENRICHMENT: list[dict] = [
    {
        "canonical_name": "Essential hypertension",
        "aliases_append": ["Hypertension", "high BP", "raised blood pressure"],
        "causes": [
            "Primary (essential) hypertension has no single cause and reflects genetic and lifestyle factors.",
            "A minority have secondary causes such as kidney or endocrine disease.",
        ],
        "prevention": [
            "Reduce dietary salt and maintain a healthy weight.",
            "Stay physically active, limit alcohol and avoid tobacco.",
        ],
        "monitoring": [
            "Record home blood pressure readings for professional review.",
            "Keep scheduled kidney, glucose and lipid checks.",
        ],
        "red_flag_summaries": [
            "Blood pressure at or above 180/120 mmHg with chest pain, breathlessness or neurological symptoms needs emergency assessment.",
        ],
        "evidence": [("prevention", "Lifestyle measures and blood-pressure control reduce cardiovascular risk.", "who_ish_2023_hypertension")],
    },
    {
        "canonical_name": "Type 2 diabetes mellitus",
        "aliases_append": ["Diabetes", "Diabetes mellitus", "T2DM", "sugar problem"],
        "causes": [
            "Progressive insulin resistance with declining pancreatic beta-cell function.",
            "Combination of genetic susceptibility and weight-related metabolic change.",
        ],
        "prevention": [
            "Weight management and regular physical activity reduce risk.",
            "Professional screening for people with risk factors.",
        ],
        "monitoring": [
            "Track HbA1c and glucose results with a professional.",
            "Attend eye, foot, kidney and cardiovascular reviews.",
        ],
        "red_flag_summaries": [
            "Very high glucose with vomiting, deep breathing, drowsiness or confusion needs emergency care.",
        ],
        "evidence": [("monitoring", "Regular complication screening is part of structured diabetes care.", "ada_standards_diabetes")],
    },
    {
        "canonical_name": "Ischaemic heart disease",
        "aliases_append": ["Heart Attack", "coronary artery disease", "coronary heart disease", "CHD"],
        "causes": [
            "Atherosclerotic narrowing of the coronary arteries.",
            "Acute plaque rupture with thrombosis causes acute coronary syndromes.",
        ],
        "prevention": [
            "Avoid tobacco and control blood pressure, glucose and cholesterol.",
            "Stay physically active and follow professional cardiovascular advice.",
        ],
        "monitoring": [
            "Track chest symptoms, exercise tolerance and risk-factor control.",
            "Seek emergency care for new or worsening chest pain at rest.",
        ],
        "red_flag_summaries": [
            "Chest pain with sweating, nausea or breathlessness is a possible heart attack and needs emergency care.",
        ],
        "evidence": [("safety", "Acute chest pain is an emergency until a professional excludes a cardiac cause.", "esc_2023_acs")],
    },
    {
        "canonical_name": "Heart failure",
        "aliases_append": ["Heart Failure", "CHF", "congestive heart failure"],
        "causes": [
            "Ischaemic heart disease, hypertension and valve disease are common causes.",
            "Cardiomyopathy or arrhythmia in some patients.",
        ],
        "prevention": [
            "Control blood pressure and coronary risk factors.",
            "Seek early review for new breathlessness or swelling.",
        ],
        "monitoring": [
            "Track daily weight, breathlessness and swelling.",
            "Keep scheduled heart-function and medication reviews.",
        ],
        "red_flag_summaries": [
            "Breathlessness at rest, chest pain or fainting needs urgent emergency assessment.",
        ],
        "evidence": [("monitoring", "Symptom and weight tracking supports professional heart-failure review.", "acc_aha_hfsa_2022_heart_failure")],
    },
    {
        "canonical_name": "Asthma",
        "aliases_append": ["Asthma", "bronchial asthma", "reactive airway disease"],
        "causes": [
            "Chronic airway inflammation with variable airflow limitation.",
            "Genetic susceptibility plus allergen and irritant exposure.",
        ],
        "prevention": [
            "Avoid known triggers and tobacco smoke.",
            "Follow a professional-written action plan and inhaler technique review.",
        ],
        "monitoring": [
            "Track symptoms, night waking and reliever use.",
            "Review inhaler technique and peak flow if advised.",
        ],
        "red_flag_summaries": [
            "Severe breathlessness, inability to speak full sentences or bluish lips is an emergency.",
        ],
        "evidence": [("safety", "Severe exacerbations are emergencies requiring urgent care.", "gina_2024_asthma")],
    },
    {
        "canonical_name": "Pneumonia",
        "aliases_append": ["Pneumonia", "chest infection", "lower respiratory infection"],
        "causes": [
            "Bacterial or viral infection of the lung tissue.",
        ],
        "prevention": [
            "Follow professional advice on vaccination.",
            "Avoid tobacco smoke and maintain hand hygiene.",
        ],
        "monitoring": [
            "Track fever, breathing and fluid intake.",
            "Seek urgent review if breathing worsens or confusion develops.",
        ],
        "red_flag_summaries": [
            "Confusion, bluish lips or severe breathlessness with fever needs emergency care.",
        ],
        "evidence": [("safety", "Breathing difficulty with confusion is a severity warning sign.", "who_ncd_fact_sheets")],
    },
    {
        "canonical_name": "Chronic kidney disease",
        "aliases_append": ["Chronic Kidney Disease", "CKD", "kidney failure"],
        "causes": [
            "Diabetes and hypertension are the most common causes.",
            "Glomerular, inherited or drug-related kidney disease in some patients.",
        ],
        "prevention": [
            "Control blood pressure and glucose.",
            "Avoid unnecessary kidney-irritant medicines and maintain hydration as advised.",
        ],
        "monitoring": [
            "Track eGFR, urine albumin and blood pressure.",
            "Review all medicines with a professional.",
        ],
        "red_flag_summaries": [
            "Passing very little urine, severe swelling or confusion needs urgent assessment.",
        ],
        "evidence": [("staging", "CKD is staged by eGFR and albuminuria; both matter.", "kdigo_2024_ckd")],
    },
    {
        "canonical_name": "Iron deficiency anaemia",
        "aliases_append": ["Anemia", "anaemia", "iron deficiency", "low haemoglobin"],
        "causes": [
            "Blood loss, especially menstrual or gastrointestinal.",
            "Low dietary iron or impaired absorption.",
        ],
        "prevention": [
            "Adequate iron-containing diet with professional advice.",
            "Investigate the cause rather than assuming diet alone.",
        ],
        "monitoring": [
            "Track fatigue, breathlessness and follow-up blood counts.",
            "Report black stools or heavy bleeding.",
        ],
        "red_flag_summaries": [
            "Chest pain, fainting or breathlessness at rest with anaemia needs prompt review.",
        ],
        "evidence": [("cause", "The underlying cause of iron deficiency always needs assessment.", "who_anaemia_fact")],
    },
    {
        "canonical_name": "Migraine",
        "aliases_append": ["Migraine", "migraine headache"],
        "causes": [
            "Neurovascular disorder with genetic susceptibility.",
            "Triggers include stress, sleep change, hormones and certain foods.",
        ],
        "prevention": [
            "Regular sleep, meals and hydration.",
            "Identify and reduce personal triggers.",
        ],
        "monitoring": [
            "Keep a headache diary with triggers and response.",
            "Report any new neurological symptoms.",
        ],
        "red_flag_summaries": [
            "A sudden worst-ever headache, weakness, confusion or fever with headache needs urgent assessment.",
        ],
        "evidence": [("safety", "New focal deficits or thunderclap headache are not typical migraine and need urgent review.", "ihs_ichd3_migraine")],
    },
    {
        "canonical_name": "Pulmonary tuberculosis",
        "aliases_append": ["Tuberculosis", "TB", "pulmonary TB"],
        "causes": [
            "Mycobacterium tuberculosis infection spread by airborne droplets.",
        ],
        "prevention": [
            "Early diagnosis and completion of professional treatment.",
            "Contact tracing and infection control as directed by public health.",
        ],
        "monitoring": [
            "Track cough, fever, weight and treatment adherence.",
            "Attend scheduled sputum and clinical reviews.",
        ],
        "red_flag_summaries": [
            "Coughing up blood or severe breathlessness needs prompt professional assessment.",
        ],
        "evidence": [("treatment", "Treatment must be completed as prescribed; adherence is a public-health priority.", "who_tb_guidelines")],
    },
]

# Curated symptom concept metadata (Phase 3). Canonical names are the
# dataset vocabulary; common names / misspellings / variants are search and
# recognition aids, not new clinical concepts. NULL is left where a value
# has not been curated rather than being invented.
SYMPTOM_METADATA: dict[str, dict] = {
    "chest pain": {
        "common_names": ["pain in the chest", "chest ache", "pain in chest"],
        "medical_term": "thoracic pain",
        "misspellings": ["chest pane", "chestpain", "cheast pain"],
        "body_system": "Cardiovascular", "body_location": "Chest",
        "severity_hint": "can be severe", "duration_hint": "sudden or gradual",
        "frequency_hint": "episodic or constant",
        "related": ["chest discomfort", "chest tightness", "shortness of breath", "cold sweat"],
        "red_flag": True,
    },
    "chest discomfort": {
        "common_names": ["discomfort in the chest", "chest heaviness", "pressure in chest"],
        "medical_term": "thoracic discomfort",
        "misspellings": ["chest discomfortt"],
        "body_system": "Cardiovascular", "body_location": "Chest",
        "severity_hint": "variable", "duration_hint": "minutes to persistent",
        "related": ["chest pain", "chest tightness", "heartburn"],
        "red_flag": True,
    },
    "chest tightness": {
        "common_names": ["tightness in chest", "tight chest", "chest pressure"],
        "medical_term": "thoracic constriction",
        "misspellings": ["chest tightnes"],
        "body_system": "Respiratory", "body_location": "Chest",
        "severity_hint": "variable", "duration_hint": "minutes to hours",
        "related": ["wheezing", "shortness of breath", "chest pain"],
        "red_flag": True,
    },
    "shortness of breath": {
        "common_names": ["breathlessness", "cannot catch breath", "short of breath"],
        "medical_term": "dyspnoea",
        "misspellings": ["shortnes of breath", "shortness of breathe"],
        "body_system": "Respiratory", "body_location": "Chest/Lungs",
        "severity_hint": "can be severe", "duration_hint": "sudden or progressive",
        "frequency_hint": "on exertion or at rest",
        "related": ["difficulty breathing", "wheezing", "swollen legs"],
        "red_flag": True,
    },
    "difficulty breathing": {
        "common_names": ["trouble breathing", "hard to breathe", "breathing difficulty"],
        "medical_term": "dyspnoea",
        "misspellings": ["diffculty breathing", "difficulty breatheing"],
        "body_system": "Respiratory", "body_location": "Chest/Lungs",
        "severity_hint": "can be severe", "duration_hint": "sudden or progressive",
        "related": ["shortness of breath", "wheezing", "rapid breathing"],
        "red_flag": True,
    },
    "cough": {
        "common_names": ["coughing", "dry cough", "hacking cough"],
        "medical_term": "tussis",
        "misspellings": ["coughh", "coff", "coughingg"],
        "body_system": "Respiratory", "body_location": "Throat/Chest",
        "severity_hint": "variable", "duration_hint": "acute or chronic (weeks)",
        "frequency_hint": "intermittent or persistent",
        "related": ["sore throat", "fever", "wheezing", "productive cough"],
        "red_flag": True,
    },
    "fever": {
        "common_names": ["temperature", "high temperature", "pyrexia"],
        "medical_term": "pyrexia",
        "misspellings": ["fevr", "feaver", "feverr"],
        "body_system": "General", "body_location": "Whole body",
        "severity_hint": "measure with a thermometer", "duration_hint": "days",
        "frequency_hint": "continuous or intermittent",
        "related": ["chills", "night sweats", "fatigue"],
    },
    "high fever": {
        "common_names": ["very high temperature", "burning fever"],
        "medical_term": "hyperpyrexia (context-dependent)",
        "misspellings": ["hight fever"],
        "body_system": "General", "body_location": "Whole body",
        "severity_hint": "severe", "duration_hint": "hours to days",
        "related": ["fever", "chills", "confusion"],
        "red_flag": True,
    },
    "headache": {
        "common_names": ["head pain", "head ache"],
        "medical_term": "cephalalgia",
        "misspellings": ["headach", "headake", "headachhe"],
        "body_system": "Neurological", "body_location": "Head",
        "severity_hint": "mild to severe", "duration_hint": "hours to days",
        "related": ["severe headache", "nausea", "light sensitivity"],
    },
    "severe headache": {
        "common_names": ["worst headache", "unbearable headache", "migraine"],
        "medical_term": "severe cephalalgia",
        "misspellings": ["sever headache"],
        "body_system": "Neurological", "body_location": "Head",
        "severity_hint": "severe", "duration_hint": "sudden or prolonged",
        "related": ["headache", "vomiting", "light sensitivity", "confusion"],
        "red_flag": True,
    },
    "dizziness": {
        "common_names": ["dizzy", "light headed", "giddiness"],
        "medical_term": "dizziness / presyncope",
        "misspellings": ["dizines", "dizzines"],
        "body_system": "Neurological", "body_location": "Head/Whole body",
        "severity_hint": "variable", "duration_hint": "seconds to persistent",
        "related": ["spinning sensation", "balance problems", "fainting"],
    },
    "nausea": {
        "common_names": ["feel sick", "queasy", "nauseous"],
        "medical_term": "nausea",
        "misspellings": ["nausia", "nauseaah"],
        "body_system": "Gastrointestinal", "body_location": "Upper abdomen",
        "severity_hint": "mild to severe", "duration_hint": "minutes to days",
        "related": ["vomiting", "abdominal pain", "loss of appetite"],
    },
    "vomiting": {
        "common_names": ["throwing up", "puking", "being sick"],
        "medical_term": "emesis",
        "misspellings": ["vomitng", "vommiting", "vomitting"],
        "body_system": "Gastrointestinal", "body_location": "Upper abdomen",
        "severity_hint": "can cause dehydration", "duration_hint": "hours to days",
        "related": ["nausea", "abdominal pain", "diarrhea"],
        "red_flag": True,
    },
    "diarrhea": {
        "common_names": ["loose motions", "loose stool", "watery stool"],
        "medical_term": "diarrhoea",
        "misspellings": ["diahrea", "diarhea", "diarrhoea"],
        "body_system": "Gastrointestinal", "body_location": "Abdomen",
        "severity_hint": "can cause dehydration", "duration_hint": "acute or chronic",
        "frequency_hint": "frequent",
        "related": ["abdominal pain", "vomiting", "dehydration"],
    },
    "constipation": {
        "common_names": ["hard stools", "cannot pass stool"],
        "medical_term": "constipation",
        "misspellings": ["constpation", "constipaton"],
        "body_system": "Gastrointestinal", "body_location": "Lower abdomen",
        "severity_hint": "variable", "duration_hint": "days to chronic",
        "related": ["abdominal pain", "bloating", "straining"],
    },
    "abdominal pain": {
        "common_names": ["tummy pain", "belly pain", "stomach pain"],
        "medical_term": "abdominal pain",
        "misspellings": ["abdomnal pain", "abdomen pain"],
        "body_system": "Gastrointestinal", "body_location": "Abdomen",
        "severity_hint": "mild to severe", "duration_hint": "acute or chronic",
        "related": ["nausea", "bloating", "changes in bowel habits"],
    },
    "severe abdominal pain": {
        "common_names": ["unbearable stomach pain", "worst abdominal pain"],
        "medical_term": "severe abdominal pain",
        "misspellings": ["sever abdominal pain"],
        "body_system": "Gastrointestinal", "body_location": "Abdomen",
        "severity_hint": "severe", "duration_hint": "sudden or worsening",
        "related": ["abdominal tenderness", "vomiting", "fever"],
        "red_flag": True,
    },
    "upper abdominal pain": {
        "common_names": ["pain in upper stomach", "epigastric pain"],
        "medical_term": "epigastric pain",
        "misspellings": ["upper abd pain"],
        "body_system": "Gastrointestinal", "body_location": "Upper abdomen",
        "severity_hint": "variable", "duration_hint": "meal-related or persistent",
        "related": ["heartburn", "nausea", "bloating"],
    },
    "heartburn": {
        "common_names": ["acidity", "burning in chest"],
        "medical_term": "pyrosis",
        "misspellings": ["heart burn", "hartburn"],
        "body_system": "Gastrointestinal", "body_location": "Lower chest",
        "severity_hint": "variable", "duration_hint": "meal-related",
        "related": ["acid reflux", "regurgitation", "chest discomfort"],
    },
    "fatigue": {
        "common_names": ["tiredness", "low energy", "exhaustion"],
        "medical_term": "fatigue",
        "misspellings": ["fatige", "fatiguee", "tirdness"],
        "body_system": "General", "body_location": "Whole body",
        "severity_hint": "mild to disabling", "duration_hint": "weeks or longer",
        "related": ["weakness", "difficulty concentrating", "daytime fatigue"],
    },
    "weakness": {
        "common_names": ["feeling weak", "loss of strength"],
        "medical_term": "asthenia",
        "misspellings": ["weaknes", "weakeness"],
        "body_system": "General", "body_location": "Whole body",
        "severity_hint": "variable", "duration_hint": "variable",
        "related": ["fatigue", "dizziness", "pale skin"],
    },
    "weight loss": {
        "common_names": ["losing weight", "unintended weight loss"],
        "medical_term": "weight loss",
        "misspellings": ["wieght loss", "weight lost"],
        "body_system": "General", "body_location": "Whole body",
        "severity_hint": "unintended loss is significant", "duration_hint": "weeks to months",
        "related": ["loss of appetite", "fatigue", "night sweats"],
        "red_flag": True,
    },
    "increased thirst": {
        "common_names": ["very thirsty", "excessive thirst"],
        "medical_term": "polydipsia",
        "misspellings": ["increased thrist"],
        "body_system": "Endocrine", "body_location": "Whole body",
        "severity_hint": "variable", "duration_hint": "days to weeks",
        "related": ["frequent urination", "increased hunger", "weight loss"],
    },
    "frequent urination": {
        "common_names": ["peeing a lot", "urinating often", "frequency"],
        "medical_term": "urinary frequency",
        "misspellings": ["frequent urinaton", "freqent urination"],
        "body_system": "Renal", "body_location": "Bladder/Urethra",
        "severity_hint": "variable", "duration_hint": "days to chronic",
        "frequency_hint": "frequent",
        "related": ["increased thirst", "burning urination", "cloudy urine"],
    },
    "burning urination": {
        "common_names": ["burning when i pee", "stinging urination"],
        "medical_term": "dysuria",
        "misspellings": ["burning urinaton"],
        "body_system": "Renal", "body_location": "Urethra/Bladder",
        "severity_hint": "variable", "duration_hint": "days",
        "related": ["painful urination", "frequent urination", "cloudy urine"],
    },
    "blood in urine": {
        "common_names": ["blood in pee", "pink urine", "red urine"],
        "medical_term": "haematuria",
        "misspellings": ["blood in urin"],
        "body_system": "Renal", "body_location": "Urinary tract",
        "severity_hint": "needs assessment", "duration_hint": "variable",
        "related": ["severe flank pain", "painful urination"],
        "red_flag": True,
    },
    "joint pain": {
        "common_names": ["painful joints", "aching joints"],
        "medical_term": "arthralgia",
        "misspellings": ["joint pane", "joints pain"],
        "body_system": "Musculoskeletal", "body_location": "Joints",
        "severity_hint": "variable", "duration_hint": "acute or chronic",
        "related": ["joint stiffness", "tender joints", "reduced mobility"],
    },
    "back pain": {
        "common_names": ["pain in the back", "backache"],
        "medical_term": "dorsalgia",
        "misspellings": ["back pane", "backpain"],
        "body_system": "Musculoskeletal", "body_location": "Back",
        "severity_hint": "variable", "duration_hint": "acute or chronic",
        "related": ["lower back pain", "muscle stiffness", "loss of height"],
    },
    "skin rash": {
        "common_names": ["rash", "red spots", "skin eruption"],
        "medical_term": "exanthem / dermatitis",
        "misspellings": ["skin rashh", "rashh"],
        "body_system": "Dermatological", "body_location": "Skin",
        "severity_hint": "variable", "duration_hint": "hours to weeks",
        "related": ["itching", "red rash", "skin inflammation"],
    },
    "red skin patches": {
        "common_names": ["red patches", "red plaques"],
        "medical_term": "erythematous plaques",
        "misspellings": ["red skin patchs"],
        "body_system": "Dermatological", "body_location": "Skin (extensor surfaces, scalp)",
        "severity_hint": "variable", "duration_hint": "chronic, relapsing",
        "related": ["silvery scales", "scaly skin", "itching"],
    },
    "persistent sadness": {
        "common_names": ["feeling low", "constant sadness", "low mood"],
        "medical_term": "depressed mood",
        "misspellings": ["persistant sadness"],
        "body_system": "Mental health", "body_location": "Not localised",
        "severity_hint": "needs professional assessment", "duration_hint": "most of the day, for weeks",
        "related": ["loss of interest", "fatigue", "feelings of worthlessness"],
        "red_flag": True,
    },
    "loss of interest": {
        "common_names": ["no interest", "nothing feels enjoyable"],
        "medical_term": "anhedonia",
        "misspellings": ["loss of intrest"],
        "body_system": "Mental health", "body_location": "Not localised",
        "duration_hint": "weeks or longer",
        "related": ["persistent sadness", "fatigue", "social withdrawal"],
    },
    "excessive worry": {
        "common_names": ["constant worrying", "cannot stop worrying"],
        "medical_term": "generalised anxiety",
        "misspellings": ["excesive worry"],
        "body_system": "Mental health", "body_location": "Not localised",
        "duration_hint": "more days than not, for months",
        "related": ["restlessness", "difficulty concentrating", "sleep problems"],
    },
    "difficulty sleeping": {
        "common_names": ["cannot sleep", "insomnia", "trouble sleeping"],
        "medical_term": "insomnia",
        "misspellings": ["difficulty sleepng", "insomia"],
        "body_system": "Mental health", "body_location": "Not localised",
        "severity_hint": "variable", "duration_hint": "weeks or longer",
        "frequency_hint": "nightly or intermittent",
        "related": ["frequent waking", "daytime fatigue", "anxiety"],
    },
    "seizures": {
        "common_names": ["fits", "convulsions"],
        "medical_term": "epileptic seizure",
        "misspellings": ["seizurs", "seziures"],
        "body_system": "Neurological", "body_location": "Brain/Whole body",
        "severity_hint": "needs urgent assessment", "duration_hint": "seconds to minutes",
        "related": ["loss of consciousness", "muscle jerking", "staring spells"],
        "red_flag": True,
    },
    "sudden weakness": {
        "common_names": ["weakness on one side", "sudden loss of strength"],
        "medical_term": "acute focal weakness",
        "misspellings": ["suden weakness"],
        "body_system": "Neurological", "body_location": "One side of body",
        "severity_hint": "emergency until assessed", "duration_hint": "sudden",
        "related": ["facial drooping", "speech difficulty", "balance problems"],
        "red_flag": True,
    },
    "facial drooping": {
        "common_names": ["face drooping", "crooked smile"],
        "medical_term": "facial palsy / paresis",
        "misspellings": ["facial droping"],
        "body_system": "Neurological", "body_location": "Face",
        "severity_hint": "emergency until assessed", "duration_hint": "sudden",
        "related": ["sudden weakness", "speech difficulty"],
        "red_flag": True,
    },
    "speech difficulty": {
        "common_names": ["slurred speech", "cannot speak clearly"],
        "medical_term": "dysarthria / aphasia",
        "misspellings": ["speach difficulty"],
        "body_system": "Neurological", "body_location": "Brain/Head",
        "severity_hint": "emergency until assessed", "duration_hint": "sudden",
        "related": ["facial drooping", "sudden weakness", "confusion"],
        "red_flag": True,
    },
    "loss of consciousness": {
        "common_names": ["fainting", "passed out", "blacked out"],
        "medical_term": "syncope / loss of consciousness",
        "misspellings": ["loss of conciousness"],
        "body_system": "Neurological", "body_location": "Whole body",
        "severity_hint": "needs urgent assessment", "duration_hint": "seconds to minutes",
        "related": ["seizures", "dizziness", "sudden weakness"],
        "red_flag": True,
    },
    "swelling": {
        "common_names": ["swollen area", "puffiness", "oedema"],
        "medical_term": "oedema",
        "misspellings": ["sweling"],
        "body_system": "General", "body_location": "Variable",
        "severity_hint": "variable", "duration_hint": "days to chronic",
        "related": ["swollen legs", "swollen eyes", "abdominal swelling"],
    },
    "jaundice": {
        "common_names": ["yellow eyes", "yellow skin", "yellowish skin"],
        "medical_term": "jaundice / icterus",
        "misspellings": ["jaundise", "jandice"],
        "body_system": "Hepatic", "body_location": "Skin/Eyes",
        "severity_hint": "needs assessment", "duration_hint": "days to weeks",
        "related": ["dark urine", "fatigue", "upper abdominal pain"],
        "red_flag": True,
    },
    "rapid heartbeat": {
        "common_names": ["fast heartbeat", "racing heart", "palpitations"],
        "medical_term": "tachycardia / palpitations",
        "misspellings": ["rapid heart beat"],
        "body_system": "Cardiovascular", "body_location": "Chest",
        "severity_hint": "variable", "duration_hint": "seconds to persistent",
        "related": ["chest pain", "shortness of breath", "anxiety"],
        "red_flag": True,
    },
    "pale skin": {
        "common_names": ["pallor", "pale looking"],
        "medical_term": "pallor",
        "misspellings": ["palor"],
        "body_system": "Haematological", "body_location": "Skin",
        "severity_hint": "variable", "duration_hint": "gradual",
        "related": ["fatigue", "weakness", "dizziness"],
    },
    "bone pain": {
        "common_names": ["aching bones", "sore bones"],
        "medical_term": "ostalgia",
        "misspellings": ["bone pane"],
        "body_system": "Musculoskeletal", "body_location": "Bones",
        "severity_hint": "variable", "duration_hint": "variable",
        "related": ["fracture", "back pain", "joint pain"],
    },
}

# Laboratory parameters required by Phase 9 report integration. Only
# definitions (name/units/context) are stored; reference ranges are added
# separately and ONLY where a cited source defines them.
EXTRA_PARAMETERS: list[dict] = [
    {"code": "fev1_fvc_ratio", "name": "FEV1/FVC ratio", "specialty": "RESPIRATORY",
     "category": "SPIROMETRY", "default_unit": "ratio",
     "description": "Post-bronchodilator ratio used in airflow-obstruction assessment.",
     "allowed_units": ["ratio", "%"],
     "reference_context": "Interpreted with spirometry technique and clinical context; a ratio below 0.70 supports obstruction.",
     "source_key": "gold_2024_copd"},
    {"code": "creatinine", "name": "Serum creatinine", "specialty": "RENAL",
     "category": "RENAL_LABS", "default_unit": "mg/dL",
     "description": "Kidney function marker; ranges are assay- and lab-specific.",
     "allowed_units": ["mg/dL", "umol/L"],
     "reference_context": "Assay-dependent; use the reporting laboratory's own reference range and eGFR.",
     "source_key": "kdigo_2024_ckd"},
    {"code": "egfr", "name": "Estimated glomerular filtration rate", "specialty": "RENAL",
     "category": "RENAL_LABS", "default_unit": "mL/min/1.73m2",
     "description": "Estimated kidney filtration, reported by the laboratory.",
     "allowed_units": ["mL/min/1.73m2"],
     "reference_context": "CKD is staged using eGFR together with albuminuria; the equation used matters.",
     "source_key": "kdigo_2024_ckd"},
    {"code": "urine_acr", "name": "Urine albumin-to-creatinine ratio", "specialty": "RENAL",
     "category": "RENAL_LABS", "default_unit": "mg/g",
     "description": "Marker of kidney damage (albuminuria).",
     "allowed_units": ["mg/g", "mg/mmol"],
     "reference_context": "Albuminiuria categories are guideline-defined; use the reporting laboratory's units.",
     "source_key": "kdigo_2024_ckd"},
    {"code": "alt", "name": "Alanine aminotransferase", "specialty": "LIVER",
     "category": "LIVER_LABS", "default_unit": "U/L",
     "description": "Liver enzyme; upper limits are assay- and laboratory-specific.",
     "allowed_units": ["U/L"],
     "reference_context": "No universal reference range; interpret with the reporting laboratory's range.",
     "source_key": "who_hepatitis"},
    {"code": "ast", "name": "Aspartate aminotransferase", "specialty": "LIVER",
     "category": "LIVER_LABS", "default_unit": "U/L",
     "description": "Liver enzyme; upper limits are assay- and laboratory-specific.",
     "allowed_units": ["U/L"],
     "reference_context": "No universal reference range; interpret with the reporting laboratory's range.",
     "source_key": "who_hepatitis"},
    {"code": "total_bilirubin", "name": "Total bilirubin", "specialty": "LIVER",
     "category": "LIVER_LABS", "default_unit": "mg/dL",
     "description": "Bilirubin concentration used in liver assessment.",
     "allowed_units": ["mg/dL", "umol/L"],
     "reference_context": "Assay-dependent; jaundice becomes visible at different concentrations by context.",
     "source_key": "who_hepatitis"},
    {"code": "albumin", "name": "Serum albumin", "specialty": "LIVER",
     "category": "LIVER_LABS", "default_unit": "g/dL",
     "description": "Synthetic liver function marker.",
     "allowed_units": ["g/dL", "g/L"],
     "reference_context": "Assay-dependent; low values have many causes beyond liver disease.",
     "source_key": "aasld_practice_guidance"},
    {"code": "hemoglobin", "name": "Haemoglobin", "specialty": "CBC",
     "category": "HAEMATOLOGY", "default_unit": "g/dL",
     "description": "Oxygen-carrying protein concentration, used to define anaemia.",
     "allowed_units": ["g/dL", "g/L"],
     "reference_context": "WHO haemoglobin cut-points differ by age, sex and pregnancy.",
     "source_key": "who_anaemia_fact"},
    {"code": "wbc", "name": "White blood cell count", "specialty": "CBC",
     "category": "HAEMATOLOGY", "default_unit": "10^3/uL",
     "description": "Leukocyte count.",
     "allowed_units": ["10^3/uL", "10^9/L"],
     "reference_context": "Assay- and age-dependent; interpret with differential and clinical context.",
     "source_key": "who_anaemia_fact"},
    {"code": "platelets", "name": "Platelet count", "specialty": "CBC",
     "category": "HAEMATOLOGY", "default_unit": "10^3/uL",
     "description": "Platelet count, relevant to bleeding and infection assessment.",
     "allowed_units": ["10^3/uL", "10^9/L"],
     "reference_context": "Laboratory-specific range; trends matter more than a single borderline value.",
     "source_key": "who_dengue_guidelines"},
    {"code": "tsh", "name": "Thyroid-stimulating hormone", "specialty": "THYROID",
     "category": "THYROID_LABS", "default_unit": "mIU/L",
     "description": "Primary thyroid screening test.",
     "allowed_units": ["mIU/L", "uIU/mL"],
     "reference_context": "Assay- and pregnancy-dependent; use the reporting laboratory's range.",
     "source_key": "ata_thyroid_guidelines"},
    {"code": "free_t4", "name": "Free thyroxine", "specialty": "THYROID",
     "category": "THYROID_LABS", "default_unit": "ng/dL",
     "description": "Free T4 concentration.",
     "allowed_units": ["ng/dL", "pmol/L"],
     "reference_context": "Assay-dependent; interpret with TSH.",
     "source_key": "ata_thyroid_guidelines"},
    {"code": "vitamin_b12", "name": "Serum vitamin B12", "specialty": "GENERAL_LAB",
     "category": "VITAMINS", "default_unit": "pg/mL",
     "description": "Vitamin B12 concentration.",
     "allowed_units": ["pg/mL", "pmol/L"],
     "reference_context": "Assay-dependent; borderline values may need methylmalonic acid testing.",
     "source_key": "mayo_clinic_education"},
    {"code": "post_meal_glucose", "name": "Post-meal glucose", "specialty": "DIABETES",
     "category": "DIABETES", "default_unit": "mg/dL",
     "description": "Glucose measured after a meal; timing affects interpretation.",
     "allowed_units": ["mg/dL", "mmol/L"],
     "reference_context": "Interpretation depends on the interval after eating; not interchangeable with fasting glucose.",
     "source_key": "ada_standards_diabetes"},
    {"code": "random_glucose", "name": "Random glucose", "specialty": "DIABETES",
     "category": "DIABETES", "default_unit": "mg/dL",
     "description": "Glucose measured without a fasting requirement.",
     "allowed_units": ["mg/dL", "mmol/L"],
     "reference_context": "Diagnostic interpretation requires the appropriate clinical context.",
     "source_key": "ada_standards_diabetes"},
]

# Reference bands that a cited source actually defines. Assay-dependent
# parameters deliberately have NO seeded range.
EXTRA_REFERENCE_RANGES: list[dict] = [
    {"parameter_code": "hemoglobin", "population": "adult_male", "age_min": 15,
     "age_max": None, "sex": "MALE", "unit": "g/dL", "low": 13.0, "high": None,
     "source_key": "who_anaemia_fact", "jurisdiction": JURISDICTION_GLOBAL},
    {"parameter_code": "hemoglobin", "population": "non_pregnant_adult_female", "age_min": 15,
     "age_max": None, "sex": "FEMALE", "unit": "g/dL", "low": 12.0, "high": None,
     "source_key": "who_anaemia_fact", "jurisdiction": JURISDICTION_GLOBAL},
]

# END_OF_SEED


def _json(value) -> str | None:
    if value is None:
        return None
    return json.dumps(value, ensure_ascii=False)


def _parse_date(value: str | None):
    if not value:
        return None
    try:
        return datetime.fromisoformat(value).replace(tzinfo=_UTC)
    except ValueError:
        return None


def _merge_aliases(existing_json: str | None, extra: dict[str, list[str]]) -> str:
    """Merge new aliases into an existing {lang: [alias]} JSON object."""
    try:
        merged = json.loads(existing_json) if existing_json else {}
    except (TypeError, ValueError):
        merged = {}
    if not isinstance(merged, dict):
        merged = {}
    for language, values in (extra or {}).items():
        current = merged.setdefault(language, [])
        for value in values or []:
            if value and value not in current:
                current.append(value)
    return json.dumps(merged, ensure_ascii=False)


def _fill(row, field: str, value) -> bool:
    """Set a seed-owned field only when it is still empty (never overwrite
    a curated owner edit). Returns True when a value was written."""
    if value in (None, "", [], {}):
        return False
    if getattr(row, field, None) in (None, "", [], {}):
        setattr(row, field, value)
        return True
    return False


def _seed_sources(db: Session, sources: dict, counts: dict) -> None:
    from backend.services.source_governance import compute_quality_components

    for entry in EXPANSION_SOURCES:
        row = sources.get(entry["source_key"])
        if row is not None:
            continue
        row = ClinicalSource(source_key=entry["source_key"])
        db.add(row)
        row.name = entry["name"]
        row.organization = entry["organization"]
        row.country = entry.get("country")
        row.source_type = entry["source_type"]
        row.authority_tier = entry["authority_tier"]
        row.specialty = entry.get("specialty", "GENERAL")
        row.official_url = entry.get("official_url")
        row.license_note = entry.get("license_note")
        row.jurisdiction = entry.get("jurisdiction", JURISDICTION_GLOBAL)
        row.priority = entry.get("priority", 50)
        row.version = entry.get("version")
        row.publication_date = _parse_date(entry.get("publication_date"))
        row.status = entry.get("status", SOURCE_STATUS_ACTIVE)
        components = compute_quality_components(entry, now=datetime.now(_UTC))
        row.source_quality = components["source_quality"]
        row.evidence_completeness = components["evidence_completeness"]
        row.freshness = components["freshness"]
        row.applicability = components["applicability"]
        row.verification_status = components["verification_status"]
        row.last_checked = datetime.now(_UTC)
        db.flush()
        sources[row.source_key] = row
        counts["sources"] += 1


def _seed_disease(db: Session, seed: dict, sources: dict, counts: dict) -> Disease:
    disease = db.query(Disease).filter(
        Disease.canonical_name == seed["canonical_name"]).first()
    is_new = disease is None
    if is_new:
        disease = Disease(canonical_name=seed["canonical_name"])
        db.add(disease)
        counts["diseases"] += 1

    for field in ("common_name", "icd11_code", "specialty_code", "category", "description"):
        _fill(disease, field, seed.get(field))
    disease.status = disease.status or "ACTIVE"
    source = sources.get(seed.get("source_key"))
    if disease.source_id is None and source is not None:
        disease.source_id = source.id
    disease.aliases_json = _merge_aliases(disease.aliases_json, seed.get("aliases", {}))
    if _fill(disease, "causes_json", _json(seed.get("causes"))):
        counts["causes"] += 1
    if _fill(disease, "prevention_json", _json(seed.get("prevention"))):
        counts["prevention"] += 1
    if _fill(disease, "monitoring_json", _json(seed.get("monitoring"))):
        counts["monitoring"] += 1
    # Red-flag summaries are derived from the SAME curated, sourced tuples
    # that populate clinical_red_flags - never separately generated facts.
    summaries = [
        {"symptom": symptom, "finding": finding, "severity": severity,
         "action": action, "message": message, "source_key": source_key}
        for (symptom, finding, severity, action, message, source_key)
        in (seed.get("red_flags") or [])
    ]
    if summaries and _fill(disease, "red_flags_json", _json(summaries)):
        counts["red_flag_summaries"] = counts.get("red_flag_summaries", 0) + 1
    db.flush()

    if seed.get("icd11_code"):
        existing_code = db.query(DiseaseCode).filter(
            DiseaseCode.code_system == ICD11_CODE_SYSTEM,
            DiseaseCode.code == seed["icd11_code"],
        ).first()
        if existing_code is None:
            db.add(DiseaseCode(
                code_system=ICD11_CODE_SYSTEM,
                code=seed["icd11_code"],
                disease_id=disease.id,
                display_name=seed.get("common_name") or seed["canonical_name"],
                language="en",
                active=True,
            ))
            counts["disease_codes"] += 1

    for item in seed.get("symptoms", []):
        name, rel_type, source_key = item[0], item[1], item[2]
        evidence_level = item[3] if len(item) > 3 else None
        notes = item[4] if len(item) > 4 else None
        if not disease.id:
            db.flush()
        exists = db.query(DiseaseSymptom).filter(
            DiseaseSymptom.disease_id == disease.id,
            DiseaseSymptom.symptom_name == name,
            DiseaseSymptom.relationship_type == rel_type,
        ).first()
        if exists is not None:
            continue
        src = sources.get(source_key)
        db.add(DiseaseSymptom(
            disease_id=disease.id,
            symptom_name=name,
            relationship_type=rel_type,
            evidence_level=evidence_level,
            source_id=src.id if src is not None else None,
            source_version=src.version if src is not None else None,
            notes=notes,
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

    for finding, parameter_code, source_key in seed.get("findings", []):
        exists = db.query(DiseaseFinding).filter(
            DiseaseFinding.disease_id == disease.id,
            DiseaseFinding.finding == finding,
        ).first()
        if exists is not None:
            continue
        src = sources.get(source_key)
        db.add(DiseaseFinding(
            disease_id=disease.id, finding=finding, parameter_code=parameter_code,
            source_id=src.id if src is not None else None,
            source_version=src.version if src is not None else None,
        ))
        counts["findings"] += 1

    for test_name, parameter_code, purpose, source_key in seed.get("tests", []):
        exists = db.query(DiseaseTest).filter(
            DiseaseTest.disease_id == disease.id,
            DiseaseTest.test_name == test_name,
        ).first()
        if exists is not None:
            continue
        src = sources.get(source_key)
        db.add(DiseaseTest(
            disease_id=disease.id, test_name=test_name, parameter_code=parameter_code,
            purpose=purpose,
            source_id=src.id if src is not None else None,
            source_version=src.version if src is not None else None,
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
                jurisdiction=guideline.get("jurisdiction", JURISDICTION_GLOBAL),
                publication_date=src.publication_date if src is not None else None,
                summary=seed.get("description"),
                url=src.official_url if src is not None else None,
                status=SOURCE_STATUS_ACTIVE,
            ))
            counts["guidelines"] += 1

    if seed.get("specialty_code"):
        exists = db.query(DiseaseSpecialtyLink).filter(
            DiseaseSpecialtyLink.disease_id == disease.id,
            DiseaseSpecialtyLink.specialty_code == seed["specialty_code"],
            DiseaseSpecialtyLink.role == "primary",
        ).first()
        if exists is None:
            db.add(DiseaseSpecialtyLink(
                disease_id=disease.id,
                specialty_code=seed["specialty_code"], role="primary"))

    for topic, note, source_key in seed.get("evidence", []):
        src = sources.get(source_key)
        exists = db.query(DiseaseEvidenceLink).filter(
            DiseaseEvidenceLink.disease_id == disease.id,
            DiseaseEvidenceLink.topic == topic,
            DiseaseEvidenceLink.source_id == (src.id if src is not None else None),
        ).first()
        if exists is not None:
            continue
        db.add(DiseaseEvidenceLink(
            disease_id=disease.id, source_id=src.id if src is not None else None,
            topic=topic, note=note,
        ))
        counts["evidence"] += 1

    for flag in seed.get("red_flags", []):
        symptom, finding, severity, action, message, source_key = flag
        exists = db.query(ClinicalRedFlag).filter(
            ClinicalRedFlag.condition_context == disease.canonical_name,
            ClinicalRedFlag.symptom == symptom,
            ClinicalRedFlag.action == action,
        ).first()
        if exists is not None:
            continue
        src = sources.get(source_key)
        db.add(ClinicalRedFlag(
            condition_context=disease.canonical_name,
            symptom=symptom, finding=finding, severity=severity, action=action,
            message=message,
            source_id=src.id if src is not None else None,
            source_version=src.version if src is not None else None,
            jurisdiction=src.jurisdiction if src is not None else JURISDICTION_GLOBAL,
            active=True,
        ))
        counts["red_flags"] += 1

    db.flush()
    return disease


# Phase 5: curated parameter->finding links that let CBC / glucose / lipid /
# renal / liver / thyroid / cardiac report values link to provenanced
# knowledge. Each entry restates its cited source and adds no new claim.
REPORT_FINDINGS: list[tuple[str, str, str, str]] = [
    ("Chronic kidney disease",
     "Raised serum creatinine supports reduced kidney function",
     "creatinine", "kdigo_2024_ckd"),
    ("Chronic kidney disease",
     "eGFR below 60 mL/min/1.73 m2 for 3 months or more defines CKD",
     "egfr", "kdigo_2024_ckd"),
    ("Chronic kidney disease",
     "Raised urine albumin-to-creatinine ratio indicates kidney damage",
     "urine_acr", "kdigo_2024_ckd"),
    ("Cirrhosis",
     "Raised total bilirubin reflects impaired hepatic excretion",
     "total_bilirubin", "aasld_practice_guidance"),
    ("Cirrhosis",
     "Low serum albumin reflects impaired synthetic liver function",
     "albumin", "aasld_practice_guidance"),
    ("Viral hepatitis",
     "Raised AST alongside ALT supports hepatocellular injury",
     "ast", "who_hepatitis"),
    ("Viral hepatitis",
     "Raised total bilirubin may accompany acute hepatitis",
     "total_bilirubin", "who_hepatitis"),
    ("Ischaemic heart disease",
     "Elevated LDL cholesterol is a major modifiable cardiovascular risk factor",
     "ldl_mg_dl", "nhlbi_atp3_lipids"),
    ("Type 2 diabetes mellitus",
     "Random plasma glucose of 200 mg/dL or more with symptoms supports diabetes",
     "random_glucose", "ada_standards_diabetes"),
    ("Hypothyroidism",
     "Low free T4 with raised TSH indicates overt hypothyroidism",
     "free_t4", "ata_thyroid_guidelines"),
    ("Hyperthyroidism",
     "Raised free T4 with suppressed TSH indicates thyrotoxicosis",
     "free_t4", "ata_thyroid_guidelines"),
    ("Dengue",
     "Leucopenia is a common laboratory finding in dengue",
     "wbc", "who_dengue_guidelines"),
]


def seed_clinical_expansion(db: Session) -> dict:
    """Seed the 9.1 expansion (idempotent). Returns insertion counters."""
    counts = {
        "specialties": 0, "sources": 0, "diseases": 0, "disease_codes": 0,
        "symptoms": 0, "risk_factors": 0, "findings": 0, "tests": 0,
        "complications": 0, "differentials": 0, "guidelines": 0,
        "red_flags": 0, "evidence": 0, "causes": 0, "prevention": 0,
        "monitoring": 0, "symptom_metadata": 0, "parameters": 0,
        "ranges": 0,
    }

    # 0. Specialties referenced by the expanded knowledge (PLANNED: no
    # analyzer exists, so the activation rule is respected).
    for entry in SPECIALTY_EXTENSION:
        if db.query(Specialty).filter(Specialty.code == entry["code"]).first():
            continue
        db.add(Specialty(
            code=entry["code"], name=entry["name"], status="PLANNED",
            description="Registered for structured disease knowledge; no analyzer implemented.",
        ))
        counts["specialties"] += 1
    db.flush()

    # 1. Sources (existing rows are never overwritten)
    sources = {s.source_key: s for s in db.query(ClinicalSource).all()}
    _seed_sources(db, sources, counts)

    # 2. New diseases + relationships
    for seed in DISEASE_EXTENSION:
        _seed_disease(db, seed, sources, counts)
    db.flush()

    # 3. Differentials post-pass (all diseases now exist)
    for seed in DISEASE_EXTENSION:
        if not seed.get("differentials"):
            continue
        disease = db.query(Disease).filter(
            Disease.canonical_name == seed["canonical_name"]).first()
        if disease is None:
            continue
        for alt_name, supporting, distinguishing, source_key in seed["differentials"]:
            alt = db.query(Disease).filter(
                Disease.canonical_name == alt_name).first()
            if alt is None or alt.id == disease.id:
                continue
            exists = db.query(DiseaseDifferential).filter(
                DiseaseDifferential.disease_id == disease.id,
                DiseaseDifferential.alternative_disease_id == alt.id,
            ).first()
            if exists is not None:
                continue
            src = sources.get(source_key)
            db.add(DiseaseDifferential(
                disease_id=disease.id, alternative_disease_id=alt.id,
                supporting_features=supporting,
                distinguishing_features=distinguishing,
                source_id=src.id if src is not None else None,
                source_version=src.version if src is not None else None,
            ))
            counts["differentials"] += 1
    db.flush()

    # 4. Enrichment of the original ten diseases (new fields only)
    for entry in EXISTING_DISEASE_ENRICHMENT:
        disease = db.query(Disease).filter(
            Disease.canonical_name == entry["canonical_name"]).first()
        if disease is None:
            continue
        disease.aliases_json = _merge_aliases(
            disease.aliases_json,
            {"en": entry.get("aliases_append", [])},
        )
        if _fill(disease, "causes_json", _json(entry.get("causes"))):
            counts["causes"] += 1
        if _fill(disease, "prevention_json", _json(entry.get("prevention"))):
            counts["prevention"] += 1
        if _fill(disease, "monitoring_json", _json(entry.get("monitoring"))):
            counts["monitoring"] += 1
        if _fill(disease, "red_flags_json", _json(entry.get("red_flag_summaries"))):
            counts["red_flags"] += 1
        for topic, note, source_key in entry.get("evidence", []):
            src = sources.get(source_key)
            exists = db.query(DiseaseEvidenceLink).filter(
                DiseaseEvidenceLink.disease_id == disease.id,
                DiseaseEvidenceLink.topic == topic,
                DiseaseEvidenceLink.source_id == (src.id if src is not None else None),
            ).first()
            if exists is not None:
                continue
            db.add(DiseaseEvidenceLink(
                disease_id=disease.id,
                source_id=src.id if src is not None else None,
                topic=topic, note=note,
            ))
            counts["evidence"] += 1

    # 5. Symptom concept metadata
    for canonical, meta in SYMPTOM_METADATA.items():
        row = db.query(SymptomDictionary).filter(
            SymptomDictionary.canonical_name == canonical,
            SymptomDictionary.language == "en",
        ).first()
        if row is None:
            continue
        changed = False
        for field, value in (
            ("medical_term", meta.get("medical_term")),
            ("body_system", meta.get("body_system")),
            ("body_location", meta.get("body_location")),
            ("severity_hint", meta.get("severity_hint")),
            ("duration_hint", meta.get("duration_hint")),
            ("frequency_hint", meta.get("frequency_hint")),
            ("common_names_json", _json(meta.get("common_names"))),
            ("misspellings_json", _json(meta.get("misspellings"))),
            ("related_json", _json(meta.get("related"))),
        ):
            if _fill(row, field, value):
                changed = True
        if meta.get("red_flag") and not row.red_flag:
            row.red_flag = True
            changed = True
        variants = list(meta.get("common_names", [])) + list(meta.get("misspellings", []))
        if variants:
            before = row.aliases_json
            row.aliases_json = _merge_aliases(row.aliases_json, {"en": variants})
            if row.aliases_json != before:
                changed = True
        if changed:
            counts["symptom_metadata"] += 1
    db.flush()

    # 6. Parameter definitions for report integration
    for entry in EXTRA_PARAMETERS:
        code = entry["code"]
        if db.query(ClinicalParameter).filter(ClinicalParameter.code == code).first():
            continue
        src = sources.get(entry.get("source_key"))
        db.add(ClinicalParameter(
            code=code,
            name=entry["name"],
            specialty_code=entry["specialty"],
            category=entry.get("category"),
            default_unit=entry.get("default_unit"),
            description=entry.get("description"),
            active=True,
            allowed_units_json=_json(entry.get("allowed_units")),
            reference_context=entry.get("reference_context"),
            source_id=src.id if src is not None else None,
            source_version=src.version if src is not None else None,
        ))
        counts["parameters"] += 1
    db.flush()

    # 7. Reference bands explicitly defined by a cited source
    params = {p.code: p for p in db.query(ClinicalParameter).all()}
    for rng in EXTRA_REFERENCE_RANGES:
        param = params.get(rng["parameter_code"])
        if param is None:
            continue
        exists = db.query(ClinicalReferenceRange).filter(
            ClinicalReferenceRange.parameter_id == param.id,
            ClinicalReferenceRange.population == rng["population"],
            ClinicalReferenceRange.sex == rng.get("sex", "ANY"),
            ClinicalReferenceRange.age_min == rng.get("age_min"),
        ).first()
        if exists is not None:
            continue
        src = sources.get(rng.get("source_key"))
        db.add(ClinicalReferenceRange(
            parameter_id=param.id,
            population=rng["population"],
            age_min=rng.get("age_min"),
            age_max=rng.get("age_max"),
            sex=rng.get("sex", "ANY"),
            pregnancy_context=rng.get("pregnancy_context"),
            unit=rng["unit"],
            low=rng.get("low"),
            high=rng.get("high"),
            source_id=src.id if src is not None else None,
            source_version=src.version if src is not None else None,
            jurisdiction=rng.get("jurisdiction", JURISDICTION_GLOBAL),
            effective_date=datetime.now(_UTC),
        ))
        counts["ranges"] += 1
    db.flush()

    # 8. Phase 5: curated report-parameter -> disease finding links
    for disease_name, finding, parameter_code, source_key in REPORT_FINDINGS:
        disease = db.query(Disease).filter(
            Disease.canonical_name == disease_name).first()
        if disease is None:
            continue
        exists = db.query(DiseaseFinding).filter(
            DiseaseFinding.disease_id == disease.id,
            DiseaseFinding.finding == finding,
        ).first()
        if exists is not None:
            continue
        src = sources.get(source_key)
        db.add(DiseaseFinding(
            disease_id=disease.id,
            finding=finding,
            parameter_code=parameter_code,
            source_id=src.id if src is not None else None,
            source_version=src.version if src is not None else None,
        ))
        counts["findings"] += 1

    db.commit()
    return counts


__all__ = [
    "EXPANSION_SOURCES", "SPECIALTY_EXTENSION", "DISEASE_EXTENSION",
    "EXISTING_DISEASE_ENRICHMENT", "SYMPTOM_METADATA", "EXTRA_PARAMETERS",
    "EXTRA_REFERENCE_RANGES", "REPORT_FINDINGS", "seed_clinical_expansion",
]
