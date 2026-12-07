"""
MediMind 9.0 - Global Clinical Knowledge seed data (CONTROLLED BATCH).

Curated, small and explicit - the opposite of bulk-scraped content:

  * every source entry is REAL, publicly documented metadata (name,
    organization, tier, type, official URL). No fabricated citations
    and no wholesale copyrighted text (spec sections 47/48): only
    short curated descriptions written by the project, never copies.
  * diseases are imported in controlled batches with hand-written
    descriptions (spec section 5).
  * every disease relationship carries a source_key provenance
    (spec sections 6-10); Tier 1 guideline facts outrank lower tiers
    when the engine resolves guidance (spec section 1).
  * red flags use the safe action vocabulary and never instruct
    self-treatment (spec section 9).
  * reference ranges are context-specific rows (population/age/sex),
    never a universal range (spec section 12).
  * guideline conflicts are documented, never silently merged
    (spec section 16).

Seeding is IDEMPOTENT: re-running never duplicates (keys + unique
constraints) and never deletes historical rows (spec section 18).
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from backend.database.tables import (
    AUTHORITY_TIER_1,
    AUTHORITY_TIER_2,
    AUTHORITY_TIER_3,
    AUTHORITY_TIER_4,
    ClinicalRedFlag,
    ClinicalReferenceRange,
    ClinicalSource,
    Disease,
    DiseaseCode,
    DiseaseComplication,
    DiseaseDifferential,
    DiseaseFinding,
    DiseaseGuideline,
    DiseaseRiskFactor,
    DiseaseSpecialtyLink,
    DiseaseSymptom,
    DiseaseTest,
    GuidelineConflict,
    HospitalKnowledgeEntry,
    ICD11_CODE_SYSTEM,
    JURISDICTION_GLOBAL,
    JURISDICTION_INDIA,
    JURISDICTION_US,
    REL_ASSOCIATED,
    REL_COMMON,
    REL_POSSIBLE,
    REL_RED_FLAG,
    SOURCE_STATUS_ACTIVE,
    SOURCE_STATUS_APPROVED,
    SOURCE_STATUS_NEW,
    SOURCE_TYPE_ACADEMIC_HOSPITAL,
    SOURCE_TYPE_CLASSIFICATION,
    SOURCE_TYPE_GOVERNMENT,
    SOURCE_TYPE_NATIONAL_GUIDELINE,
    SOURCE_TYPE_PEER_REVIEWED,
    SOURCE_TYPE_SPECIALTY_SOCIETY,
    SOURCE_TYPE_STATISTICS,
    SOURCE_TYPE_WHO,
    SOURCE_PATIENT_ENTERED,
)

# ----------------------------------------------------------------------
# Source registry (sections 1-2). Tier 1 outranks Tier 4.
# ----------------------------------------------------------------------

CLINICAL_SOURCES: list[dict] = [
    # ---------------- Tier 1: WHO / national ---------------------------
    {
        "source_key": "who_icd11_mms",
        "name": "WHO ICD-11 (Mortality and Morbidity Statistics)",
        "organization": "World Health Organization",
        "country": None,
        "source_type": SOURCE_TYPE_CLASSIFICATION,
        "authority_tier": AUTHORITY_TIER_1,
        "specialty": "GENERAL",
        "official_url": "https://icd.who.int/browse11/l-m/en",
        "license_note": "ICD-11 is openly available for use with attribution per WHO ICD-11 licensing.",
        "jurisdiction": JURISDICTION_GLOBAL,
        "version": "2024-01 release",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 5,
        "publication_date": "2024-01-01",
    },
    {
        "source_key": "who_ncd_fact_sheets",
        "name": "WHO Cardiovascular diseases / Diabetes / Chronic respiratory diseases fact sheets",
        "organization": "World Health Organization",
        "country": None,
        "source_type": SOURCE_TYPE_WHO,
        "authority_tier": AUTHORITY_TIER_1,
        "specialty": "GENERAL",
        "official_url": "https://www.who.int/health-topics/cardiovascular-diseases",
        "license_note": "WHO website content under WHO copyright; metadata and short factual statements only.",
        "jurisdiction": JURISDICTION_GLOBAL,
        "version": "current online edition",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 5,
        "publication_date": "2023-06-01",
    },
    {
        "source_key": "who_gho",
        "name": "WHO Global Health Observatory (GHO) API",
        "organization": "World Health Organization",
        "country": None,
        "source_type": SOURCE_TYPE_STATISTICS,
        "authority_tier": AUTHORITY_TIER_1,
        "specialty": "GENERAL",
        "official_url": "https://www.who.int/data/gho",
        "license_note": "Population-level statistics with WHO metadata preserved; never individual-level data.",
        "jurisdiction": JURISDICTION_GLOBAL,
        "version": "live API",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 5,
    },
    {
        "source_key": "who_anaemia_fact",
        "name": "WHO Anaemia fact sheet (nutrition)",
        "organization": "World Health Organization",
        "country": None,
        "source_type": SOURCE_TYPE_WHO,
        "authority_tier": AUTHORITY_TIER_1,
        "specialty": "GENERAL",
        "official_url": "https://www.who.int/news-room/fact-sheets/detail/anaemia",
        "license_note": "Metadata and short factual statements only.",
        "jurisdiction": JURISDICTION_GLOBAL,
        "version": "current online edition",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 5,
        "publication_date": "2023-06-01",
    },
    {
        "source_key": "who_tb_guidelines",
        "name": "WHO tuberculosis guidelines and module documents",
        "organization": "World Health Organization",
        "country": None,
        "source_type": SOURCE_TYPE_WHO,
        "authority_tier": AUTHORITY_TIER_1,
        "specialty": "GENERAL",
        "official_url": "https://www.who.int/teams/global-tuberculosis-programme",
        "license_note": "Metadata and short factual statements only.",
        "jurisdiction": JURISDICTION_GLOBAL,
        "version": "consolidated guidelines",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 5,
        "publication_date": "2022-06-01",
    },
    {
        "source_key": "mohfw_india_npccds",
        "name": "National Programme for Prevention & Control of Non-Communicable Diseases (NP-NCD) - operational guidelines",
        "organization": "Ministry of Health & Family Welfare, Government of India",
        "country": "India",
        "source_type": SOURCE_TYPE_NATIONAL_GUIDELINE,
        "authority_tier": AUTHORITY_TIER_1,
        "specialty": "GENERAL",
        "official_url": "https://mohfw.gov.in",
        "license_note": "Government of India publication; metadata and short factual statements only.",
        "jurisdiction": JURISDICTION_INDIA,
        "version": "2023 revision",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 8,
        "publication_date": "2023-05-01",
    },
    {
        "source_key": "icmr_guidelines",
        "name": "Indian Council of Medical Research - clinical guidance",
        "organization": "Indian Council of Medical Research (ICMR)",
        "country": "India",
        "source_type": SOURCE_TYPE_GOVERNMENT,
        "authority_tier": AUTHORITY_TIER_1,
        "specialty": "GENERAL",
        "official_url": "https://www.icmr.gov.in",
        "license_note": "Government publication; metadata only.",
        "jurisdiction": JURISDICTION_INDIA,
        "version": "current",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 8,
    },
    # ---------------- Tier 2: specialty societies ----------------------
    {
        "source_key": "who_ish_2023_hypertension",
        "name": "2023 ESH/ISH Global Hypertension Practice Guidelines",
        "organization": "European Society of Hypertension / International Society of Hypertension",
        "country": None,
        "source_type": SOURCE_TYPE_SPECIALTY_SOCIETY,
        "authority_tier": AUTHORITY_TIER_2,
        "specialty": "CARDIAC",
        "official_url": "https://journals.lww.com/jhypertension/abstract/2023/11000/2023_esh_ish_guidelines_for_the_management_of.2.aspx",
        "license_note": "Guideline metadata only; no guideline text reproduced.",
        "jurisdiction": JURISDICTION_GLOBAL,
        "version": "2023",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 30,
        "publication_date": "2023-11-01",
    },
    {
        "source_key": "acc_aha_2017_hypertension",
        "name": "2017 ACC/AHA Guideline for High Blood Pressure in Adults",
        "organization": "American College of Cardiology / American Heart Association",
        "country": "United States",
        "source_type": SOURCE_TYPE_SPECIALTY_SOCIETY,
        "authority_tier": AUTHORITY_TIER_2,
        "specialty": "CARDIAC",
        "official_url": "https://www.ahajournals.org/doi/10.1161/HYP.0000000000000065",
        "license_note": "Guideline metadata only.",
        "jurisdiction": JURISDICTION_US,
        "version": "2017",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 30,
        "publication_date": "2017-11-01",
    },
    {
        "source_key": "ada_standards_diabetes",
        "name": "ADA Standards of Care in Diabetes",
        "organization": "American Diabetes Association",
        "country": "United States",
        "source_type": SOURCE_TYPE_SPECIALTY_SOCIETY,
        "authority_tier": AUTHORITY_TIER_2,
        "specialty": "DIABETES",
        "official_url": "https://diabetesjournals.org/care",
        "license_note": "Guideline metadata only.",
        "jurisdiction": JURISDICTION_GLOBAL,
        "version": "annual edition",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 30,
        "publication_date": "2024-01-01",
    },
    {
        "source_key": "acc_aha_hfsa_2022_heart_failure",
        "name": "2022 AHA/ACC/HFSA Guideline for the Management of Heart Failure",
        "organization": "American Heart Association / American College of Cardiology / Heart Failure Society of America",
        "country": "United States",
        "source_type": SOURCE_TYPE_SPECIALTY_SOCIETY,
        "authority_tier": AUTHORITY_TIER_2,
        "specialty": "CARDIAC",
        "official_url": "https://www.ahajournals.org/doi/10.1161/CIR.0000000000001063",
        "license_note": "Guideline metadata only.",
        "jurisdiction": JURISDICTION_GLOBAL,
        "version": "2022",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 30,
        "publication_date": "2022-04-01",
    },
    {
        "source_key": "esc_2023_acs",
        "name": "2023 ESC Guidelines for the management of acute coronary syndromes",
        "organization": "European Society of Cardiology",
        "country": None,
        "source_type": SOURCE_TYPE_SPECIALTY_SOCIETY,
        "authority_tier": AUTHORITY_TIER_2,
        "specialty": "CARDIAC",
        "official_url": "https://academic.oup.com/eurheartj/article/44/38/3720/7259740",
        "license_note": "Guideline metadata only.",
        "jurisdiction": JURISDICTION_GLOBAL,
        "version": "2023",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 30,
        "publication_date": "2023-08-01",
    },
    {
        "source_key": "gina_2024_asthma",
        "name": "Global Strategy for Asthma Management and Prevention (GINA)",
        "organization": "Global Initiative for Asthma",
        "country": None,
        "source_type": SOURCE_TYPE_SPECIALTY_SOCIETY,
        "authority_tier": AUTHORITY_TIER_2,
        "specialty": "GENERAL",
        "official_url": "https://ginasthma.org",
        "license_note": "Guideline metadata only.",
        "jurisdiction": JURISDICTION_GLOBAL,
        "version": "2024 update",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 30,
        "publication_date": "2024-05-01",
    },
    {
        "source_key": "kdigo_2024_ckd",
        "name": "KDIGO Clinical Practice Guideline for the Evaluation and Management of CKD",
        "organization": "Kidney Disease: Improving Global Outcomes",
        "country": None,
        "source_type": SOURCE_TYPE_SPECIALTY_SOCIETY,
        "authority_tier": AUTHORITY_TIER_2,
        "specialty": "RENAL",
        "official_url": "https://kdigo.org/guidelines/ckd-evaluation-and-management",
        "license_note": "Guideline metadata only.",
        "jurisdiction": JURISDICTION_GLOBAL,
        "version": "2024 update",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 30,
        "publication_date": "2024-03-01",
    },
    {
        "source_key": "ihs_ichd3_migraine",
        "name": "International Classification of Headache Disorders (ICHD-3) - Migraine criteria",
        "organization": "International Headache Society",
        "country": None,
        "source_type": SOURCE_TYPE_SPECIALTY_SOCIETY,
        "authority_tier": AUTHORITY_TIER_2,
        "specialty": "GENERAL",
        "official_url": "https://ichd-3.org",
        "license_note": "Classification metadata only.",
        "jurisdiction": JURISDICTION_GLOBAL,
        "version": "ICHD-3 (2018)",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 30,
        "publication_date": "2018-01-01",
    },
    {
        "source_key": "ehra_2020_qtc",
        "name": "EHRA position paper - QTc interval interpretation",
        "organization": "European Heart Rhythm Association",
        "country": None,
        "source_type": SOURCE_TYPE_SPECIALTY_SOCIETY,
        "authority_tier": AUTHORITY_TIER_2,
        "specialty": "CARDIAC",
        "official_url": "https://www.escardio.org/working-groups/ehra",
        "license_note": "Position paper metadata only.",
        "jurisdiction": JURISDICTION_GLOBAL,
        "version": "2020",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 30,
        "publication_date": "2020-01-01",
    },
    {
        "source_key": "aha_acc_2007_ecg",
        "name": "AHA/ACC/HRS ECG standardization and interpretation recommendations",
        "organization": "American Heart Association / American College of Cardiology / Heart Rhythm Society",
        "country": "United States",
        "source_type": SOURCE_TYPE_SPECIALTY_SOCIETY,
        "authority_tier": AUTHORITY_TIER_2,
        "specialty": "CARDIAC",
        "official_url": "https://www.ahajournals.org/doi/10.1161/circulationaha.106.180200",
        "license_note": "Recommendation metadata only.",
        "jurisdiction": JURISDICTION_GLOBAL,
        "version": "2007 (reaffirmed)",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 30,
        "publication_date": "2007-04-01",
    },
    {
        "source_key": "nhlbi_atp3_lipids",
        "name": "NHLBI ATP III cholesterol classification",
        "organization": "National Heart, Lung, and Blood Institute (US)",
        "country": "United States",
        "source_type": SOURCE_TYPE_GOVERNMENT,
        "authority_tier": AUTHORITY_TIER_2,
        "specialty": "CARDIAC",
        "official_url": "https://www.nhlbi.nih.gov/files/docs/resources/heart/atp-3-cholesterol-full-report.pdf",
        "license_note": "Report metadata only.",
        "jurisdiction": JURISDICTION_US,
        "version": "2002 (update 2004)",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 30,
        "publication_date": "2004-01-01",
    },
    # ---------------- Tier 3: peer-reviewed ----------------------------
    {
        "source_key": "ettehad_2016_bp_lowering",
        "name": "Blood pressure lowering for prevention of cardiovascular disease in adults (systematic review / meta-analysis)",
        "organization": "The Lancet (Ettehad et al.)",
        "country": None,
        "source_type": SOURCE_TYPE_PEER_REVIEWED,
        "authority_tier": AUTHORITY_TIER_3,
        "specialty": "CARDIAC",
        "official_url": "https://www.thelancet.com/journals/lancet/article/PIIS0140-6736(16)00235-7/fulltext",
        "license_note": "Citation metadata only; article text is copyrighted by the publisher.",
        "jurisdiction": JURISDICTION_GLOBAL,
        "version": "2016",
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 50,
        "publication_date": "2016-05-01",
    },
    # ---------------- Tier 4: academic centers (education only) --------
    {
        "source_key": "mayo_clinic_education",
        "name": "Mayo Clinic patient education (diseases & conditions)",
        "organization": "Mayo Clinic",
        "country": "United States",
        "source_type": SOURCE_TYPE_ACADEMIC_HOSPITAL,
        "authority_tier": AUTHORITY_TIER_4,
        "specialty": "GENERAL",
        "official_url": "https://www.mayoclinic.org/diseases-conditions",
        "license_note": ("Patient education is supplementary (terminology/practical explanation) and is NOT "
                         "treated as a formal guideline; links and short references only (spec section 48)."),
        "jurisdiction": JURISDICTION_GLOBAL,
        "version": "current online edition",
        "status": SOURCE_STATUS_APPROVED,
        "priority": 70,
        "publication_date": None,
    },
    {
        "source_key": "hopkins_medicine_education",
        "name": "Johns Hopkins Medicine health library",
        "organization": "Johns Hopkins Medicine",
        "country": "United States",
        "source_type": SOURCE_TYPE_ACADEMIC_HOSPITAL,
        "authority_tier": AUTHORITY_TIER_4,
        "specialty": "GENERAL",
        "official_url": "https://www.hopkinsmedicine.org/health",
        "license_note": ("Patient education is supplementary; links and short references only (spec section 48)."),
        "jurisdiction": JURISDICTION_GLOBAL,
        "version": "current online edition",
        "status": SOURCE_STATUS_APPROVED,
        "priority": 70,
        "publication_date": None,
    },
]


# ----------------------------------------------------------------------
# Leading Medical Center Knowledge Registry (section 40) - supplementary.
# ----------------------------------------------------------------------

HOSPITAL_KNOWLEDGE: list[dict] = [
    {
        "source_key": "mayo_clinic_education",
        "institution": "Mayo Clinic",
        "specialty": "GENERAL",
        "resource_type": "education",
        "title": "Diseases & conditions patient education index",
        "url": "https://www.mayoclinic.org/diseases-conditions",
        "license_note": "Public pages; links/short references only.",
    },
    {
        "source_key": "hopkins_medicine_education",
        "institution": "Johns Hopkins Medicine",
        "specialty": "GENERAL",
        "resource_type": "education",
        "title": "Health library (conditions and treatments)",
        "url": "https://www.hopkinsmedicine.org/health",
        "license_note": "Public pages; links/short references only.",
    },
]


# ----------------------------------------------------------------------
# Disease master - CONTROLLED batch (section 5). Hand-written, short,
# safety-worded descriptions. Symptom names MUST match the canonical NLP
# symptom vocabulary so the section 22 flow works end to end.
# ----------------------------------------------------------------------

DISEASE_SEED: list[dict] = [
    {
        "canonical_name": "Essential hypertension",
        "common_name": "High blood pressure",
        "icd11_code": "BA00",
        "display_name": "Essential hypertension",
        "specialty_code": "CARDIAC",
        "category": "Cardiovascular",
        "source_key": "who_ish_2023_hypertension",
        "description": (
            "Persistently raised blood pressure in which readings at or above 140/90 mmHg "
            "on repeated measurement support a clinical diagnosis. It often causes no "
            "symptoms, which is why professional screening is the usual route to detection."
        ),
        "aliases": {
            "en": ["hypertension", "high blood pressure", "BP problem"],
            "hi": ["उच्च रक्तचाप", "बीपी की बीमारी"],
            "kn": ["ಅಧಿಕ ರಕ್ತದೊತ್ತಡ"],
            "te": ["అధిక రక్తపోటు"],
            "ta": ["உயர் இரத்த அழுத்தம்"],
            "mr": ["उच्च रक्तदाब"],
            "bn": ["উচ্চ রক্তচাপ"],
            "ml": ["രക്തസമ്മർദ്ദം"],
            "gu": ["હાઈ બ્લડ પ્રેશર"],
            "pa": ["ਬਲੱਡ ਪ੍ਰੈਸ਼ਰ"],
            "ur": ["بلڈ پریشر"],
        },
        "symptoms": [
            ("headache", REL_POSSIBLE, "who_ncd_fact_sheets"),
            ("dizziness", REL_POSSIBLE, "who_ish_2023_hypertension"),
            ("blurred vision", REL_POSSIBLE, "who_ish_2023_hypertension"),
            ("chest discomfort", REL_POSSIBLE, "who_ish_2023_hypertension"),
        ],
        "risk_factors": [
            ("Diet high in salt", "lifestyle", "who_ish_2023_hypertension"),
            ("Physical inactivity", "lifestyle", "who_ish_2023_hypertension"),
            ("Excess alcohol use", "lifestyle", "who_ish_2023_hypertension"),
            ("Overweight or obesity", "clinical", "who_ish_2023_hypertension"),
            ("Family history of hypertension", "family_history", "who_ish_2023_hypertension"),
            ("Age over 65", "demographic", "who_ish_2023_hypertension"),
        ],
        "findings": [
            ("Clinic blood pressure >= 140/90 mmHg on repeated measurement", "systolic_bp", "who_ish_2023_hypertension"),
        ],
        "tests": [
            ("Out-of-office blood pressure measurement (ABPM/HBPM)",
             "systolic_bp", "Confirms the diagnosis outside the clinic setting",
             "who_ish_2023_hypertension"),
            ("Blood tests (glucose, lipids, kidney function)", None,
             "Looks for conditions that travel with raised blood pressure", "who_ish_2023_hypertension"),
            ("Electrocardiogram (ECG)", None, "Looks for effects on the heart", "who_ish_2023_hypertension"),
        ],
        "complications": [
            ("Stroke", "who_ish_2023_hypertension"),
            ("Ischaemic heart disease", "who_ish_2023_hypertension"),
            ("Heart failure", "who_ish_2023_hypertension"),
            ("Chronic kidney disease", "who_ish_2023_hypertension"),
        ],
        "differentials": [
            ("Chronic kidney disease",
             "Raised creatinine/eGFR change and proteinuria may point to kidney origin",
             "Ambulatory BP pattern and kidney tests distinguish secondary hypertension",
             "kdigo_2024_ckd"),
        ],
        "guideline": {
            "title": "2023 ESH/ISH Global Hypertension Practice Guidelines",
            "source_key": "who_ish_2023_hypertension",
            "version": "2023",
            "jurisdiction": "GLOBAL",
        },
    },
    {
        "canonical_name": "Type 2 diabetes mellitus",
        "common_name": "Diabetes",
        "icd11_code": "5A11",
        "display_name": "Type 2 diabetes mellitus",
        "specialty_code": "DIABETES",
        "category": "Endocrine",
        "source_key": "ada_standards_diabetes",
        "description": (
            "A disorder of glucose regulation in which diagnostic criteria include HbA1c of "
            "6.5% or more, fasting plasma glucose of 126 mg/dL (7.0 mmol/L) or more, or "
            "2-hour OGTT values of 200 mg/dL (11.1 mmol/L) or more. Diagnosis is a "
            "professional task based on confirmed testing."
        ),
        "aliases": {
            "en": ["diabetes", "diabetes mellitus", "sugar disease", "sugar"],
            "hi": ["मधुमेह"],
            "kn": ["ಮಧುಮೇಹ"],
            "te": ["మధుమేహం"],
            "ta": ["நீரிழிவு நோய்"],
            "mr": ["मधुमेह"],
            "bn": ["ডায়াবেটিস"],
            "ml": ["പ്രമേഹം"],
            "gu": ["ડાયાબિટીસ"],
            "pa": ["ਮਧੂਮੇਹ", "ਸ਼ੂਗਰ"],
            "ur": ["ذیابیطس"],
        },
        "symptoms": [
            ("increased thirst", REL_COMMON, "ada_standards_diabetes"),
            ("frequent urination", REL_COMMON, "ada_standards_diabetes"),
            ("increased hunger", REL_COMMON, "ada_standards_diabetes"),
            ("weight loss", REL_ASSOCIATED, "ada_standards_diabetes"),
            ("fatigue", REL_ASSOCIATED, "ada_standards_diabetes"),
            ("blurred vision", REL_POSSIBLE, "ada_standards_diabetes"),
        ],
        "risk_factors": [
            ("Overweight or obesity", "clinical", "ada_standards_diabetes"),
            ("Physical inactivity", "lifestyle", "ada_standards_diabetes"),
            ("Family history of diabetes", "family_history", "ada_standards_diabetes"),
            ("Age over 35 (screening relevance)", "demographic", "ada_standards_diabetes"),
            ("Previous gestational diabetes", "medical_history", "ada_standards_diabetes"),
        ],
        "findings": [
            ("HbA1c >= 6.5% (48 mmol/mol)", "hba1c", "ada_standards_diabetes"),
            ("Fasting plasma glucose >= 126 mg/dL (7.0 mmol/L)", "fasting_glucose", "ada_standards_diabetes"),
        ],
        "tests": [
            ("HbA1c test", "hba1c", "Reflects average glucose over roughly three months",
             "ada_standards_diabetes"),
            ("Fasting plasma glucose", "fasting_glucose", "One of the diagnostic criteria",
             "ada_standards_diabetes"),
            ("Oral glucose tolerance test (OGTT)", None,
             "Used when results are borderline", "ada_standards_diabetes"),
        ],
        "complications": [
            ("Diabetic retinopathy", "ada_standards_diabetes"),
            ("Diabetic nephropathy (kidney disease)", "ada_standards_diabetes"),
            ("Diabetic foot problems", "ada_standards_diabetes"),
            ("Ischaemic heart disease", "ada_standards_diabetes"),
            ("Stroke", "ada_standards_diabetes"),
        ],
        "differentials": [
            ("Essential hypertension",
             "Shared risk factors and frequent co-occurrence",
             "Glucose criteria versus blood pressure criteria distinguish the two",
             "ada_standards_diabetes"),
        ],
        "guideline": {
            "title": "ADA Standards of Care in Diabetes",
            "source_key": "ada_standards_diabetes",
            "version": "annual edition",
            "jurisdiction": "GLOBAL",
        },
    },
    {
        "canonical_name": "Ischaemic heart disease",
        "common_name": "Coronary artery disease",
        "icd11_code": "BA41",
        "display_name": "Ischaemic heart disease",
        "specialty_code": "CARDIAC",
        "category": "Cardiovascular",
        "source_key": "esc_2023_acs",
        "description": (
            "Reduced blood supply to the heart muscle, commonly from narrowed coronary "
            "arteries. It ranges from stable angina to acute coronary syndromes including "
            "heart attack, which is an emergency."
        ),
        "aliases": {
            "en": ["coronary artery disease", "coronary heart disease", "heart artery blockage"],
            "hi": ["हृदय रोग", "दिल की धमनियों की बीमारी"],
            "kn": ["ಹೃದಯದ ರಕ್ತನಾಳದ ಕಾಯಿಲೆ"],
        },
        "symptoms": [
            ("chest pain", REL_RED_FLAG, "esc_2023_acs"),
            ("chest discomfort", REL_ASSOCIATED, "who_ncd_fact_sheets"),
            ("cold sweat", REL_ASSOCIATED, "esc_2023_acs"),
            ("shortness of breath", REL_ASSOCIATED, "who_ncd_fact_sheets"),
            ("nausea", REL_POSSIBLE, "esc_2023_acs"),
        ],
        "risk_factors": [
            ("Tobacco smoking", "lifestyle", "who_ncd_fact_sheets"),
            ("Raised LDL cholesterol", "laboratory", "who_ncd_fact_sheets"),
            ("Hypertension", "medical_history", "who_ncd_fact_sheets"),
            ("Diabetes", "medical_history", "who_ncd_fact_sheets"),
            ("Family history of early coronary disease", "family_history", "esc_2023_acs"),
        ],
        "findings": [
            ("Dynamic or elevated high-sensitivity troponin pattern in acute settings", "troponin", "esc_2023_acs"),
            ("ECG ischaemic changes (e.g. ST-segment deviation)", None, "esc_2023_acs"),
        ],
        "tests": [
            ("Electrocardiogram (ECG)", None, "First-line test in suspected acute symptoms", "esc_2023_acs"),
            ("High-sensitivity troponin", "troponin",
             "Rules in or out heart muscle injury in acute care", "esc_2023_acs"),
            ("Echocardiogram", "ejection_fraction",
             "Assesses heart muscle function", "acc_aha_hfsa_2022_heart_failure"),
        ],
        "complications": [
            ("Heart attack (myocardial infarction)", "esc_2023_acs"),
            ("Heart failure", "esc_2023_acs"),
            ("Arrhythmia", "esc_2023_acs"),
        ],
        "differentials": [],
        "guideline": {
            "title": "2023 ESC Guidelines for the management of acute coronary syndromes",
            "source_key": "esc_2023_acs",
            "version": "2023",
            "jurisdiction": "GLOBAL",
        },
    },
    {
        "canonical_name": "Heart failure",
        "common_name": "Weak heart (pump failure)",
        "icd11_code": "BAD0",
        "display_name": "Heart failure",
        "specialty_code": "CARDIAC",
        "category": "Cardiovascular",
        "source_key": "acc_aha_hfsa_2022_heart_failure",
        "description": (
            "A syndrome in which the heart cannot pump enough for the body's needs. "
            "Classification by ejection fraction (reduced <= 40%, mildly reduced 41-49%, "
            "preserved >= 50%) guides professional management."
        ),
        "aliases": {
            "en": ["congestive heart failure", "CHF"],
            "hi": ["हृदय की कमज़ोरी"],
            "kn": ["ಹೃದಯ ವೈಫಲ್ಯ"],
        },
        "symptoms": [
            ("shortness of breath", REL_COMMON, "acc_aha_hfsa_2022_heart_failure"),
            ("swelling", REL_COMMON, "acc_aha_hfsa_2022_heart_failure"),
            ("fatigue", REL_COMMON, "acc_aha_hfsa_2022_heart_failure"),
            ("dry cough", REL_POSSIBLE, "acc_aha_hfsa_2022_heart_failure"),
        ],
        "risk_factors": [
            ("Hypertension", "medical_history", "acc_aha_hfsa_2022_heart_failure"),
            ("Ischaemic heart disease", "medical_history", "acc_aha_hfsa_2022_heart_failure"),
            ("Diabetes", "medical_history", "acc_aha_hfsa_2022_heart_failure"),
            ("Valvular heart disease", "medical_history", "acc_aha_hfsa_2022_heart_failure"),
        ],
        "findings": [
            ("LVEF <= 40% defines heart failure with reduced ejection fraction", "ejection_fraction",
             "acc_aha_hfsa_2022_heart_failure"),
        ],
        "tests": [
            ("Echocardiogram", "ejection_fraction", "Measures ejection fraction and structure",
             "acc_aha_hfsa_2022_heart_failure"),
            ("Electrocardiogram (ECG)", None, "Routine initial evaluation", "acc_aha_hfsa_2022_heart_failure"),
            ("Natriuretic peptide test (BNP/NT-proBNP)", None,
             "Supports rule-out in untreated patients", "acc_aha_hfsa_2022_heart_failure"),
        ],
        "complications": [
            ("Worsening heart failure and hospitalisation", "acc_aha_hfsa_2022_heart_failure"),
            ("Kidney dysfunction", "acc_aha_hfsa_2022_heart_failure"),
            ("Arrhythmia", "acc_aha_hfsa_2022_heart_failure"),
        ],
        "differentials": [],
        "guideline": {
            "title": "2022 AHA/ACC/HFSA Guideline for the Management of Heart Failure",
            "source_key": "acc_aha_hfsa_2022_heart_failure",
            "version": "2022",
            "jurisdiction": "GLOBAL",
        },
    },
    {
        "canonical_name": "Asthma",
        "common_name": "Asthma",
        "icd11_code": "CA23",
        "display_name": "Asthma",
        "specialty_code": None,
        "category": "Respiratory",
        "source_key": "gina_2024_asthma",
        "description": (
            "A chronic airway condition with variable respiratory symptoms (wheeze, "
            "shortness of breath, chest tightness, cough) and variable expiratory airflow "
            "limitation, confirmed by professional testing."
        ),
        "aliases": {
            "en": ["bronchial asthma"],
            "hi": ["दमा"],
            "kn": ["ಆಸ್ಮಾ"],
            "te": ["ఆస్త్మా"],
            "ta": ["ஆஸ்துமா"],
            "mr": ["दमा"],
        },
        "symptoms": [
            ("wheezing", REL_COMMON, "gina_2024_asthma"),
            ("difficulty breathing", REL_COMMON, "gina_2024_asthma"),
            ("cough", REL_COMMON, "gina_2024_asthma"),
            ("chest tightness", REL_COMMON, "gina_2024_asthma"),
        ],
        "risk_factors": [
            ("Family history of asthma or allergy", "family_history", "gina_2024_asthma"),
            ("Allergen exposure", "environmental", "gina_2024_asthma"),
            ("Air pollution", "environmental", "gina_2024_asthma"),
            ("Tobacco smoke exposure", "environmental", "gina_2024_asthma"),
        ],
        "findings": [],
        "tests": [
            ("Spirometry with bronchodilator reversibility", None,
             "Documents variable expiratory airflow limitation", "gina_2024_asthma"),
        ],
        "complications": [
            ("Severe asthma exacerbation", "gina_2024_asthma"),
            ("Respiratory failure (rare, severe attacks)", "gina_2024_asthma"),
        ],
        "differentials": [],
        "guideline": {
            "title": "Global Strategy for Asthma Management and Prevention",
            "source_key": "gina_2024_asthma",
            "version": "2024 update",
            "jurisdiction": "GLOBAL",
        },
    },
    {
        "canonical_name": "Pneumonia",
        "common_name": "Lung infection",
        "icd11_code": "CA40",
        "display_name": "Pneumonia",
        "specialty_code": None,
        "category": "Respiratory",
        "source_key": "who_ncd_fact_sheets",
        "description": (
            "Infection of the lung tissue, presenting with fever, cough and breathing "
            "difficulty of variable severity. Young children and older adults are at "
            "highest risk; severe forms need urgent professional care."
        ),
        "aliases": {
            "en": ["chest infection", "lower respiratory infection"],
            "hi": ["निमोनिया"],
            "kn": ["ನ್ಯುಮೋನಿಯಾ"],
        },
        "symptoms": [
            ("fever", REL_COMMON, "who_ncd_fact_sheets"),
            ("cough", REL_COMMON, "who_ncd_fact_sheets"),
            ("difficulty breathing", REL_COMMON, "who_ncd_fact_sheets"),
            ("chills", REL_ASSOCIATED, "who_ncd_fact_sheets"),
            ("chest pain", REL_POSSIBLE, "who_ncd_fact_sheets"),
        ],
        "risk_factors": [
            ("Age under 5 or over 65", "demographic", "who_ncd_fact_sheets"),
            ("Malnutrition", "clinical", "who_ncd_fact_sheets"),
            ("Smoke exposure", "environmental", "who_ncd_fact_sheets"),
        ],
        "findings": [],
        "tests": [
            ("Chest X-ray", None, "Supports the diagnosis in professional care", "who_ncd_fact_sheets"),
            ("Pulse oximetry", None, "Measures blood oxygen level", "who_ncd_fact_sheets"),
        ],
        "complications": [
            ("Sepsis", "who_ncd_fact_sheets"),
            ("Respiratory failure", "who_ncd_fact_sheets"),
            ("Pleural effusion", "who_ncd_fact_sheets"),
        ],
        "differentials": [],
        "guideline": {
            "title": "WHO fact sheets on pneumonia and respiratory infections",
            "source_key": "who_ncd_fact_sheets",
            "version": "current online edition",
            "jurisdiction": "GLOBAL",
        },
    },
    {
        "canonical_name": "Chronic kidney disease",
        "common_name": "Kidney disease",
        "icd11_code": "GB61",
        "display_name": "Chronic kidney disease",
        "specialty_code": "RENAL",
        "category": "Renal",
        "source_key": "kdigo_2024_ckd",
        "description": (
            "Abnormalities of kidney structure or function present for more than three "
            "months - commonly eGFR below 60 mL/min/1.73m2 or markers of kidney damage "
            "such as albuminuria. Often silent until advanced stages."
        ),
        "aliases": {
            "en": ["CKD", "chronic renal disease"],
            "hi": ["गुर्दे की पुरानी बीमारी"],
            "kn": ["ಮೂತ್ರಪಿಂಡ ಕಾಯಿಲೆ"],
        },
        "symptoms": [
            ("swelling", REL_POSSIBLE, "kdigo_2024_ckd"),
            ("fatigue", REL_POSSIBLE, "kdigo_2024_ckd"),
            ("blood in urine", REL_POSSIBLE, "kdigo_2024_ckd"),
            ("frequent urination", REL_ASSOCIATED, "kdigo_2024_ckd"),
        ],
        "risk_factors": [
            ("Diabetes", "medical_history", "kdigo_2024_ckd"),
            ("Hypertension", "medical_history", "kdigo_2024_ckd"),
            ("Family history of kidney disease", "family_history", "kdigo_2024_ckd"),
        ],
        "findings": [
            ("eGFR below 60 mL/min/1.73m2 persisting over 3 months", None, "kdigo_2024_ckd"),
            ("Persistent albuminuria (ACR >= 30 mg/g)", None, "kdigo_2024_ckd"),
        ],
        "tests": [
            ("Serum creatinine with eGFR calculation", None,
             "Estimates kidney filtration", "kdigo_2024_ckd"),
            ("Urine albumin-to-creatinine ratio (ACR)", None,
             "Detects kidney damage", "kdigo_2024_ckd"),
        ],
        "complications": [
            ("Cardiovascular disease", "kdigo_2024_ckd"),
            ("Anaemia of CKD", "kdigo_2024_ckd"),
            ("Chronic kidney disease mineral bone disorder", "kdigo_2024_ckd"),
            ("Kidney failure (advanced stages)", "kdigo_2024_ckd"),
        ],
        "differentials": [],
        "guideline": {
            "title": "KDIGO CKD Evaluation and Management Guideline",
            "source_key": "kdigo_2024_ckd",
            "version": "2024 update",
            "jurisdiction": "GLOBAL",
        },
    },
    {
        "canonical_name": "Iron deficiency anaemia",
        "common_name": "Anaemia",
        "icd11_code": "3A00",
        "display_name": "Iron deficiency anaemia",
        "specialty_code": None,
        "category": "Haematological",
        "source_key": "who_anaemia_fact",
        "description": (
            "Low haemoglobin from insufficient iron, the most common anaemia worldwide. "
            "WHO cut-points for anaemia are haemoglobin below 130 g/L in adult men and "
            "below 120 g/L in non-pregnant adult women; the underlying cause always needs "
            "professional assessment."
        ),
        "aliases": {
            "en": ["anaemia", "anemia", "low haemoglobin", "low hemoglobin", "iron deficiency"],
            "hi": ["खून की कमी", "एनीमिया"],
            "kn": ["ರಕ್ತಹೀನತೆ"],
        },
        "symptoms": [
            ("fatigue", REL_COMMON, "who_anaemia_fact"),
            ("pale skin", REL_COMMON, "who_anaemia_fact"),
            ("weakness", REL_COMMON, "who_anaemia_fact"),
            ("dizziness", REL_ASSOCIATED, "who_anaemia_fact"),
            ("shortness of breath", REL_ASSOCIATED, "who_anaemia_fact"),
        ],
        "risk_factors": [
            ("Diet low in iron", "lifestyle", "who_anaemia_fact"),
            ("Heavy menstrual bleeding", "medical_history", "who_anaemia_fact"),
            ("Pregnancy", "demographic", "who_anaemia_fact"),
            ("Intestinal worm burden (contextual)", "environmental", "who_anaemia_fact"),
        ],
        "findings": [
            ("Haemoglobin below WHO cut-points for age/sex", "hemoglobin", "who_anaemia_fact"),
        ],
        "tests": [
            ("Complete blood count (CBC)", None, "Measures haemoglobin and red cell indices", "who_anaemia_fact"),
            ("Serum ferritin", None, "Assesses iron stores", "who_anaemia_fact"),
        ],
        "complications": [
            ("Complications during pregnancy", "who_anaemia_fact"),
            ("Developmental effects in children", "who_anaemia_fact"),
        ],
        "differentials": [],
        "guideline": {
            "title": "WHO anaemia fact sheet and haemoglobin cut-points",
            "source_key": "who_anaemia_fact",
            "version": "current online edition",
            "jurisdiction": "GLOBAL",
        },
    },
    {
        "canonical_name": "Migraine",
        "common_name": "Migraine headache",
        "icd11_code": "8A80",
        "display_name": "Migraine",
        "specialty_code": None,
        "category": "Neurological",
        "source_key": "ihs_ichd3_migraine",
        "description": (
            "A primary headache disorder with moderate-to-severe pulsating headache, often "
            "one-sided, aggravated by routine activity and commonly accompanied by nausea "
            "or sensitivity to light and sound. Diagnosis is clinical (ICHD-3 criteria)."
        ),
        "aliases": {
            "en": ["migraine headache"],
            "hi": ["आधासीसी"],
            "kn": ["ಒಡ್ಡುತಲೆನೋವು"],
        },
        "symptoms": [
            ("severe headache", REL_COMMON, "ihs_ichd3_migraine"),
            ("nausea", REL_COMMON, "ihs_ichd3_migraine"),
            ("light sensitivity", REL_COMMON, "ihs_ichd3_migraine"),
            ("vomiting", REL_ASSOCIATED, "ihs_ichd3_migraine"),
            ("blurred vision", REL_POSSIBLE, "ihs_ichd3_migraine"),
        ],
        "risk_factors": [
            ("Family history of migraine", "family_history", "ihs_ichd3_migraine"),
            ("Female sex", "demographic", "ihs_ichd3_migraine"),
            ("Stress and irregular sleep", "lifestyle", "ihs_ichd3_migraine"),
        ],
        "findings": [],
        "tests": [
            ("Clinical diagnosis using ICHD-3 criteria", None,
             "Neuroimaging is reserved for red-flag presentations", "ihs_ichd3_migraine"),
        ],
        "complications": [
            ("Status migrainosus (prolonged attack)", "ihs_ichd3_migraine"),
            ("Medication-overuse headache", "ihs_ichd3_migraine"),
        ],
        "differentials": [],
        "guideline": {
            "title": "International Classification of Headache Disorders 3rd edition",
            "source_key": "ihs_ichd3_migraine",
            "version": "ICHD-3 (2018)",
            "jurisdiction": "GLOBAL",
        },
    },
    {
        "canonical_name": "Pulmonary tuberculosis",
        "common_name": "TB of the lungs",
        "icd11_code": "1B10",
        "display_name": "Pulmonary tuberculosis",
        "specialty_code": None,
        "category": "Infectious",
        "source_key": "who_tb_guidelines",
        "description": (
            "Bacterial lung infection caused by Mycobacterium tuberculosis, with cough of "
            "two or more weeks, fever, night sweats and weight loss among common features. "
            "Diagnosis requires professional testing; treatment is a public-health matter."
        ),
        "aliases": {
            "en": ["tuberculosis", "TB"],
            "hi": ["तपेदिक", "टीबी"],
            "kn": ["ಕ್ಷಯರೋಗ"],
            "ta": ["காசநோய்"],
            "mr": ["क्षयरोग"],
        },
        "symptoms": [
            ("cough", REL_COMMON, "who_tb_guidelines"),
            ("fever", REL_COMMON, "who_tb_guidelines"),
            ("night sweats", REL_COMMON, "who_tb_guidelines"),
            ("weight loss", REL_COMMON, "who_tb_guidelines"),
            ("loss of appetite", REL_ASSOCIATED, "who_tb_guidelines"),
        ],
        "risk_factors": [
            ("Close contact with TB", "environmental", "who_tb_guidelines"),
            ("Immunocompromised state", "clinical", "who_tb_guidelines"),
            ("Undernutrition", "clinical", "who_tb_guidelines"),
            ("Diabetes", "medical_history", "who_tb_guidelines"),
        ],
        "findings": [],
        "tests": [
            ("WHO-recommended rapid molecular test on sputum", None,
             "First diagnostic test for presumptive TB", "who_tb_guidelines"),
            ("Sputum microscopy and culture", None,
             "Supports diagnosis and monitoring", "who_tb_guidelines"),
            ("Chest X-ray", None, "Supportive investigation", "who_tb_guidelines"),
        ],
        "complications": [
            ("Drug-resistant tuberculosis", "who_tb_guidelines"),
            ("Extensive lung damage", "who_tb_guidelines"),
            ("Death if untreated", "who_tb_guidelines"),
        ],
        "differentials": [],
        "guideline": {
            "title": "WHO consolidated guidelines on tuberculosis",
            "source_key": "who_tb_guidelines",
            "version": "consolidated guidelines",
            "jurisdiction": "GLOBAL",
        },
    },
]


# ----------------------------------------------------------------------
# Red flags (section 9) - safe actions only, never self-treatment.
# ----------------------------------------------------------------------

RED_FLAGS: list[dict] = [
    {
        "condition_context": "Ischaemic heart disease",
        "symptom": "chest pain",
        "finding": "cold sweat, nausea, or shortness of breath",
        "severity": "critical",
        "action": "EMERGENCY_CARE",
        "message": (
            "Chest pain with sweating, nausea or breathlessness can signal a heart attack. "
            "Seek emergency care immediately - in India call 108 or go to the nearest "
            "emergency department."
        ),
        "source_key": "esc_2023_acs",
        "jurisdiction": JURISDICTION_GLOBAL,
    },
    {
        "condition_context": "Asthma",
        "symptom": "difficulty breathing",
        "finding": "unable to speak full sentences, lips turning blue",
        "severity": "critical",
        "action": "EMERGENCY_CARE",
        "message": (
            "Severe breathing difficulty, especially if you cannot finish a sentence or "
            "your lips look bluish, is an emergency. Seek emergency care immediately."
        ),
        "source_key": "gina_2024_asthma",
        "jurisdiction": JURISDICTION_GLOBAL,
    },
    {
        "condition_context": "Stroke",
        "symptom": "facial drooping",
        "finding": "sudden one-sided weakness or slurred speech",
        "severity": "critical",
        "action": "EMERGENCY_CARE",
        "message": (
            "Sudden face drooping, arm weakness or speech difficulty can signal a stroke. "
            "Every minute matters - seek emergency care immediately (India: call 108)."
        ),
        "source_key": "who_ncd_fact_sheets",
        "jurisdiction": JURISDICTION_GLOBAL,
    },
    {
        "condition_context": "Severe headache",
        "symptom": "severe headache",
        "finding": "sudden, worst-ever 'thunderclap' onset",
        "severity": "critical",
        "action": "EMERGENCY_CARE",
        "message": (
            "A sudden, worst-ever headache needs emergency assessment to rule out serious "
            "causes. Seek emergency care immediately."
        ),
        "source_key": "ihs_ichd3_migraine",
        "jurisdiction": JURISDICTION_GLOBAL,
    },
    {
        "condition_context": "Ischaemic heart disease",
        "symptom": "shortness of breath",
        "finding": "cold sweat, nausea",
        "severity": "high",
        "action": "PROMPT_PROFESSIONAL_REVIEW",
        "message": (
            "Breathlessness together with sweating or nausea can be heart-related. "
            "Please arrange a professional review today - and seek emergency care "
            "immediately if chest pain starts (India: emergency 108)."
        ),
        "source_key": "who_ncd_fact_sheets",
        "jurisdiction": JURISDICTION_GLOBAL,
    },
    {
        "condition_context": "Pulmonary tuberculosis",
        "symptom": "cough",
        "finding": "blood in cough, coughing up blood",
        "severity": "high",
        "action": "URGENT_REVIEW",
        "message": (
            "Coughing up blood always needs prompt professional assessment - see a doctor "
            "as soon as possible today."
        ),
        "source_key": "who_tb_guidelines",
        "jurisdiction": JURISDICTION_GLOBAL,
    },
    {
        "condition_context": "Pneumonia",
        "symptom": "confusion",
        "finding": "confusion with high fever or breathing difficulty",
        "severity": "critical",
        "action": "EMERGENCY_CARE",
        "message": (
            "Confusion together with high fever or breathing difficulty can indicate a "
            "serious infection. Seek emergency care immediately."
        ),
        "source_key": "who_ncd_fact_sheets",
        "jurisdiction": JURISDICTION_GLOBAL,
    },
    {
        "condition_context": "Essential hypertension",
        "symptom": "blurred vision",
        "finding": "blood pressure >= 180/120 mmHg with symptoms",
        "severity": "high",
        "action": "URGENT_REVIEW",
        "message": (
            "A very high blood pressure reading together with symptoms such as blurred "
            "vision, chest pain or severe headache warrants same-day medical review."
        ),
        "source_key": "who_ish_2023_hypertension",
        "jurisdiction": JURISDICTION_GLOBAL,
    },
]


# ----------------------------------------------------------------------
# Context-specific reference ranges (section 12). parameter_code is
# resolved against clinical_parameters at seed time; unknown codes are
# skipped honestly (only catalog-backed parameters get ranges).
# ----------------------------------------------------------------------

REFERENCE_RANGES: list[dict] = [
    {
        "parameter_code": "hba1c", "population": "general_adult", "age_min": 18, "age_max": 70,
        "sex": "ANY", "unit": "%", "low": 4.0, "high": 5.6,
        "source_key": "ada_standards_diabetes",
        "note": "Non-pregnant adults; diagnosis thresholds are a professional decision.",
    },
    {
        "parameter_code": "fasting_glucose", "population": "general_adult", "age_min": 18, "age_max": None,
        "sex": "ANY", "unit": "mg/dL", "low": 70, "high": 99,
        "source_key": "ada_standards_diabetes",
        "note": "Fasting plasma glucose normal band.",
    },
    {
        "parameter_code": "glucose_mg_dl", "population": "general_adult", "age_min": 18, "age_max": None,
        "sex": "ANY", "unit": "mg/dL", "low": 70, "high": 140,
        "source_key": "ada_standards_diabetes",
        "note": "Random glucose context; interpretation depends on fasting state.",
    },
    {
        "parameter_code": "systolic_bp", "population": "general_adult", "age_min": 18, "age_max": 64,
        "sex": "ANY", "unit": "mmHg", "low": 90, "high": 120,
        "source_key": "acc_aha_2017_hypertension",
        "note": "US guideline normal band; other jurisdictions differ (see conflicts).",
        "jurisdiction": JURISDICTION_US,
    },
    {
        "parameter_code": "systolic_bp", "population": "older_adult", "age_min": 65, "age_max": None,
        "sex": "ANY", "unit": "mmHg", "low": 90, "high": 139,
        "source_key": "who_ish_2023_hypertension",
        "note": "Global guideline band for older adults.",
        "jurisdiction": JURISDICTION_GLOBAL,
    },
    {
        "parameter_code": "diastolic_bp", "population": "general_adult", "age_min": 18, "age_max": 64,
        "sex": "ANY", "unit": "mmHg", "low": 60, "high": 80,
        "source_key": "acc_aha_2017_hypertension",
        "jurisdiction": JURISDICTION_US,
    },
    {
        "parameter_code": "diastolic_bp", "population": "older_adult", "age_min": 65, "age_max": None,
        "sex": "ANY", "unit": "mmHg", "low": 60, "high": 79,
        "source_key": "who_ish_2023_hypertension",
        "jurisdiction": JURISDICTION_GLOBAL,
    },
    {
        "parameter_code": "heart_rate", "population": "general_adult", "age_min": 18, "age_max": None,
        "sex": "ANY", "unit": "bpm", "low": 60, "high": 100,
        "source_key": "aha_acc_2007_ecg",
    },
    {
        "parameter_code": "ldl_mg_dl", "population": "general_adult", "age_min": 18, "age_max": None,
        "sex": "ANY", "unit": "mg/dL", "low": None, "high": 100,
        "source_key": "nhlbi_atp3_lipids",
        "note": "Optimal LDL band; targets are lower for people with diabetes or prior events.",
    },
    {
        "parameter_code": "hdl_mg_dl", "population": "general_adult", "age_min": 18, "age_max": None,
        "sex": "MALE", "unit": "mg/dL", "low": 40, "high": None,
        "source_key": "nhlbi_atp3_lipids",
    },
    {
        "parameter_code": "hdl_mg_dl", "population": "general_adult", "age_min": 18, "age_max": None,
        "sex": "FEMALE", "unit": "mg/dL", "low": 50, "high": None,
        "source_key": "nhlbi_atp3_lipids",
    },
    {
        "parameter_code": "triglycerides_mg_dl", "population": "general_adult", "age_min": 18, "age_max": None,
        "sex": "ANY", "unit": "mg/dL", "low": None, "high": 150,
        "source_key": "nhlbi_atp3_lipids",
    },
    {
        "parameter_code": "total_cholesterol_mg_dl", "population": "general_adult", "age_min": 18, "age_max": None,
        "sex": "ANY", "unit": "mg/dL", "low": None, "high": 200,
        "source_key": "nhlbi_atp3_lipids",
    },
    {
        "parameter_code": "hemoglobin", "population": "general_adult", "age_min": 18, "age_max": None,
        "sex": "MALE", "unit": "g/dL", "low": 13.0, "high": 17.0,
        "source_key": "who_anaemia_fact",
        "note": "WHO anaemia cut-point: below 13 g/dL in adult men.",
    },
    {
        "parameter_code": "hemoglobin", "population": "general_adult", "age_min": 18, "age_max": None,
        "sex": "FEMALE", "unit": "g/dL", "low": 12.0, "high": 15.0,
        "source_key": "who_anaemia_fact",
        "note": "Non-pregnant adult women; pregnancy context differs.",
        "pregnancy_context": "non_pregnant",
    },
    {
        "parameter_code": "qtc_ms", "population": "general_adult", "age_min": 18, "age_max": None,
        "sex": "MALE", "unit": "ms", "low": None, "high": 450,
        "source_key": "ehra_2020_qtc",
    },
    {
        "parameter_code": "qtc_ms", "population": "general_adult", "age_min": 18, "age_max": None,
        "sex": "FEMALE", "unit": "ms", "low": None, "high": 460,
        "source_key": "ehra_2020_qtc",
    },
    {
        "parameter_code": "ejection_fraction", "population": "general_adult", "age_min": 18, "age_max": None,
        "sex": "ANY", "unit": "%", "low": 50, "high": 70,
        "source_key": "acc_aha_hfsa_2022_heart_failure",
    },
]


# ----------------------------------------------------------------------
# Documented guideline conflicts (section 16) - real, well-known
# differences; never silently merged.
# ----------------------------------------------------------------------

GUIDELINE_CONFLICTS: list[dict] = [
    {
        "topic": "Hypertension diagnosis threshold",
        "source_a_key": "acc_aha_2017_hypertension",
        "source_b_key": "who_ish_2023_hypertension",
        "difference": (
            "ACC/AHA 2017 (US) classifies hypertension from 130/80 mmHg (stage 1), while "
            "the 2023 ESH/ISH global guideline uses 140/90 mmHg for the office diagnosis."
        ),
        "jurisdiction": JURISDICTION_INDIA,
        "resolution_status": "RESOLVED_JURISDICTION",
        "resolution_note": (
            "For the INDIA jurisdiction the 140/90 mmHg office threshold (global guideline, "
            "consistent with national programme material) is preferred for display; the US "
            "guideline remains preserved and is used for US-context queries."
        ),
    },
]


# ----------------------------------------------------------------------
# Parameter catalog enrichment (section 11): allowed units + reference
# context for parameters that are backed by implemented analyzers.
# ----------------------------------------------------------------------

PARAMETER_ENRICHMENT: dict[str, dict] = {
    "hba1c": {
        "allowed_units": ["%", "mmol/mol"],
        "reference_context": (
            "HbA1c depends on the assay method; diagnosis thresholds are a professional "
            "decision confirmed on venous testing."
        ),
        "source_key": "ada_standards_diabetes",
    },
    "fasting_glucose": {
        "allowed_units": ["mg/dL", "mmol/L"],
        "reference_context": "Fasting state required; values in mmol/L must not be compared with mg/dL cut-points.",
        "source_key": "ada_standards_diabetes",
    },
    "systolic_bp": {
        "allowed_units": ["mmHg"],
        "reference_context": "Office measurement; out-of-office confirmation recommended (ABPM/HBPM).",
        "source_key": "who_ish_2023_hypertension",
    },
    "diastolic_bp": {
        "allowed_units": ["mmHg"],
        "reference_context": "Office measurement; out-of-office confirmation recommended.",
        "source_key": "who_ish_2023_hypertension",
    },
    "heart_rate": {
        "allowed_units": ["bpm"],
        "reference_context": "Resting rate; trained athletes may run lower, illness raises it.",
        "source_key": "aha_acc_2007_ecg",
    },
    "qtc_ms": {
        "allowed_units": ["ms"],
        "reference_context": "Sex-specific common limits; prolonged values warrant professional review.",
        "source_key": "ehra_2020_qtc",
    },
    "ldl_mg_dl": {
        "allowed_units": ["mg/dL", "mmol/L"],
        "reference_context": "Targets depend on overall cardiovascular risk, not a single universal number.",
        "source_key": "nhlbi_atp3_lipids",
    },
    "hdl_mg_dl": {
        "allowed_units": ["mg/dL", "mmol/L"],
        "reference_context": "Sex-specific commonly used bands.",
        "source_key": "nhlbi_atp3_lipids",
    },
    "ejection_fraction": {
        "allowed_units": ["%"],
        "reference_context": "Measured value varies with modality and operator; classification thresholds are guideline-based.",
        "source_key": "acc_aha_hfsa_2022_heart_failure",
    },
    "troponin": {
        "allowed_units": ["ng/mL", "ng/L"],
        "reference_context": ("Highly assay- and timing-dependent: single values are NEVER interpreted "
                              "alone; acute interpretation belongs in emergency care."),
        "source_key": "esc_2023_acs",
    },
}


# ----------------------------------------------------------------------
# Idempotent seeding
# ----------------------------------------------------------------------

def _parse_date(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value).replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def seed_clinical_knowledge(db: Session) -> dict:
    """Seed all 9.0 knowledge tables (idempotent). Returns counters.

    Differentials are seeded in a POST-PASS (second loop) because they
    reference other diseases that may appear later in DISEASE_SEED.
    """
    counts = {
        "sources": 0, "diseases": 0, "disease_codes": 0, "symptoms": 0,
        "risk_factors": 0, "findings": 0, "tests": 0, "complications": 0,
        "differentials": 0, "guidelines": 0, "red_flags": 0, "ranges": 0,
        "conflicts": 0, "hospital": 0, "parameters_enriched": 0,
    }
    from backend.services.source_governance import compute_quality_components

    # 1. Sources -------------------------------------------------------
    sources_by_key: dict[str, ClinicalSource] = {}
    for entry in CLINICAL_SOURCES:
        row = db.query(ClinicalSource).filter(
            ClinicalSource.source_key == entry["source_key"]).first()
        if row is None:
            row = ClinicalSource(source_key=entry["source_key"])
            db.add(row)
            counts["sources"] += 1
        # Seed-owned metadata is refreshed; admin-only fields are preserved.
        row.name = entry["name"]
        row.organization = entry["organization"]
        row.country = entry.get("country")
        row.source_type = entry["source_type"]
        row.authority_tier = entry["authority_tier"]
        row.specialty = entry.get("specialty", "GENERAL")
        row.official_url = entry.get("official_url")
        row.license_note = entry.get("license_note")
        row.jurisdiction = entry.get("jurisdiction", JURISDICTION_INDIA)
        row.priority = entry.get("priority", 50)
        row.version = entry.get("version")
        row.publication_date = _parse_date(entry.get("publication_date"))
        if row.status in (None, "", SOURCE_STATUS_NEW):
            row.status = entry.get("status", SOURCE_STATUS_ACTIVE)
        components = compute_quality_components(entry, now=datetime.now(timezone.utc))
        for key in ("source_quality", "evidence_completeness", "freshness",
                    "applicability"):
            setattr(row, key, components[key])
        row.verification_status = components["verification_status"]
        row.last_checked = datetime.now(timezone.utc)
        sources_by_key[entry["source_key"]] = row
    db.flush()

    # 2. Hospital registry ----------------------------------------------
    for entry in HOSPITAL_KNOWLEDGE:
        exists = (
            db.query(HospitalKnowledgeEntry)
            .filter(HospitalKnowledgeEntry.institution == entry["institution"],
                    HospitalKnowledgeEntry.title == entry["title"])
            .first()
        )
        if exists is not None:
            continue
        db.add(HospitalKnowledgeEntry(
            source_id=sources_by_key.get(entry["source_key"]).id if sources_by_key.get(entry["source_key"]) else None,
            institution=entry["institution"],
            specialty=entry.get("specialty", "GENERAL"),
            resource_type=entry["resource_type"],
            title=entry["title"],
            url=entry.get("url"),
            license_note=entry.get("license_note"),
            verification_date=None,  # verification pending -> admin reviews
        ))
        counts["hospital"] += 1
    db.flush()

    # 3. Diseases + relationships ---------------------------------------
    for seed in DISEASE_SEED:
        disease = db.query(Disease).filter(
            Disease.canonical_name == seed["canonical_name"]).first()
        if disease is None:
            disease = Disease(canonical_name=seed["canonical_name"])
            db.add(disease)
            counts["diseases"] += 1
        disease.common_name = seed.get("common_name")
        disease.icd11_code = seed.get("icd11_code")
        disease.specialty_code = seed.get("specialty_code")
        disease.category = seed.get("category")
        disease.description = seed.get("description")
        disease.status = "ACTIVE"
        source = sources_by_key.get(seed.get("source_key"))
        disease.source_id = source.id if source is not None else None
        import json as _json
        disease.aliases_json = _json.dumps(seed.get("aliases", {}), ensure_ascii=False)
        db.flush()

        # ICD-11 code row (section 4) - classification backbone.
        if seed.get("icd11_code"):
            code_row = db.query(DiseaseCode).filter(
                DiseaseCode.code_system == ICD11_CODE_SYSTEM,
                DiseaseCode.code == seed["icd11_code"]).first()
            if code_row is None:
                db.add(DiseaseCode(
                    code_system=ICD11_CODE_SYSTEM,
                    code=seed["icd11_code"],
                    disease_id=disease.id,
                    display_name=seed.get("display_name") or seed["canonical_name"],
                    language="en",
                    active=True,
                ))
                counts["disease_codes"] += 1

        # Symptoms (provenanced; relation types keep output POSSIBLE).
        for symptom_name, rel_type, source_key in seed.get("symptoms", []):
            src = sources_by_key.get(source_key)
            exists = db.query(DiseaseSymptom).filter(
                DiseaseSymptom.disease_id == disease.id,
                DiseaseSymptom.symptom_name == symptom_name,
                DiseaseSymptom.relationship_type == rel_type).first()
            if exists is None:
                db.add(DiseaseSymptom(
                    disease_id=disease.id,
                    symptom_name=symptom_name,
                    relationship_type=rel_type,
                    source_id=src.id if src is not None else None,
                    source_version=src.version if src is not None else None,
                ))
                counts["symptoms"] += 1

        # Risk factors.
        for factor, category, source_key in seed.get("risk_factors", []):
            src = sources_by_key.get(source_key)
            exists = db.query(DiseaseRiskFactor).filter(
                DiseaseRiskFactor.disease_id == disease.id,
                DiseaseRiskFactor.factor == factor,
                DiseaseRiskFactor.category == category).first()
            if exists is None:
                db.add(DiseaseRiskFactor(
                    disease_id=disease.id, factor=factor, category=category,
                    source_id=src.id if src is not None else None,
                    source_version=src.version if src is not None else None,
                ))
                counts["risk_factors"] += 1

        # Findings.
        for finding, parameter_code, source_key in seed.get("findings", []):
            src = sources_by_key.get(source_key)
            exists = db.query(DiseaseFinding).filter(
                DiseaseFinding.disease_id == disease.id,
                DiseaseFinding.finding == finding).first()
            if exists is None:
                db.add(DiseaseFinding(
                    disease_id=disease.id, finding=finding,
                    parameter_code=parameter_code,
                    source_id=src.id if src is not None else None,
                    source_version=src.version if src is not None else None,
                ))
                counts["findings"] += 1

        # Tests.
        for test_name, parameter_code, purpose, source_key in seed.get("tests", []):
            src = sources_by_key.get(source_key)
            exists = db.query(DiseaseTest).filter(
                DiseaseTest.disease_id == disease.id,
                DiseaseTest.test_name == test_name).first()
            if exists is None:
                db.add(DiseaseTest(
                    disease_id=disease.id, test_name=test_name,
                    parameter_code=parameter_code, purpose=purpose,
                    source_id=src.id if src is not None else None,
                    source_version=src.version if src is not None else None,
                ))
                counts["tests"] += 1

        # Complications.
        for complication, source_key in seed.get("complications", []):
            src = sources_by_key.get(source_key)
            exists = db.query(DiseaseComplication).filter(
                DiseaseComplication.disease_id == disease.id,
                DiseaseComplication.complication == complication).first()
            if exists is None:
                db.add(DiseaseComplication(
                    disease_id=disease.id, complication=complication,
                    source_id=src.id if src is not None else None,
                    source_version=src.version if src is not None else None,
                ))
                counts["complications"] += 1

        # Guideline link.
        guideline = seed.get("guideline")
        if guideline:
            gsrc = sources_by_key.get(guideline.get("source_key"))
            exists = db.query(DiseaseGuideline).filter(
                DiseaseGuideline.disease_id == disease.id,
                DiseaseGuideline.title == guideline["title"]).first()
            if exists is None:
                db.add(DiseaseGuideline(
                    disease_id=disease.id,
                    source_id=gsrc.id if gsrc is not None else None,
                    title=guideline["title"],
                    version=guideline.get("version"),
                    jurisdiction=guideline.get("jurisdiction", JURISDICTION_INDIA),
                    publication_date=gsrc.publication_date if gsrc is not None else None,
                    summary=seed.get("description"),
                    url=gsrc.official_url if gsrc is not None else None,
                    status=SOURCE_STATUS_ACTIVE,
                ))
                counts["guidelines"] += 1

        # Specialty link (primary).
        if seed.get("specialty_code"):
            exists = db.query(DiseaseSpecialtyLink).filter(
                DiseaseSpecialtyLink.disease_id == disease.id,
                DiseaseSpecialtyLink.specialty_code == seed["specialty_code"],
                DiseaseSpecialtyLink.role == "primary").first()
            if exists is None:
                db.add(DiseaseSpecialtyLink(
                    disease_id=disease.id,
                    specialty_code=seed["specialty_code"], role="primary"))
    db.flush()

    # 3b. Differentials POST-PASS: all diseases now exist, so
    # disease-to-disease links resolve on the FIRST seeding run.
    for seed in DISEASE_SEED:
        if not seed.get("differentials"):
            continue
        disease = db.query(Disease).filter(
            Disease.canonical_name == seed["canonical_name"]).first()
        if disease is None:
            continue
        for alt_name, supporting, distinguishing, source_key in seed["differentials"]:
            alt = db.query(Disease).filter(
                Disease.canonical_name == alt_name).first()
            src = sources_by_key.get(source_key)
            if alt is None or alt.id == disease.id:
                continue
            exists = db.query(DiseaseDifferential).filter(
                DiseaseDifferential.disease_id == disease.id,
                DiseaseDifferential.alternative_disease_id == alt.id).first()
            if exists is None:
                db.add(DiseaseDifferential(
                    disease_id=disease.id, alternative_disease_id=alt.id,
                    supporting_features=supporting,
                    distinguishing_features=distinguishing,
                    source_id=src.id if src is not None else None,
                    source_version=src.version if src is not None else None,
                ))
                counts["differentials"] += 1
    db.flush()

    # 4. Red flags -------------------------------------------------------
    for flag in RED_FLAGS:
        src = sources_by_key.get(flag.get("source_key"))
        exists = db.query(ClinicalRedFlag).filter(
            ClinicalRedFlag.condition_context == flag["condition_context"],
            ClinicalRedFlag.symptom == flag["symptom"],
            ClinicalRedFlag.action == flag["action"]).first()
        if exists is None:
            db.add(ClinicalRedFlag(
                condition_context=flag["condition_context"],
                symptom=flag["symptom"],
                finding=flag.get("finding"),
                severity=flag.get("severity", "high"),
                action=flag["action"],
                message=flag.get("message"),
                source_id=src.id if src is not None else None,
                source_version=src.version if src is not None else None,
                jurisdiction=flag.get("jurisdiction", JURISDICTION_INDIA),
                active=True,
            ))
            counts["red_flags"] += 1
    db.flush()

    # 5. Reference ranges (parameter-resolved; unknown codes skipped) -----
    from backend.database.tables import ClinicalParameter
    params = {p.code: p for p in db.query(ClinicalParameter).all()}
    for rng in REFERENCE_RANGES:
        param = params.get(rng["parameter_code"])
        if param is None:
            continue  # honest skip: only catalog-backed parameters get ranges
        exists = db.query(ClinicalReferenceRange).filter(
            ClinicalReferenceRange.parameter_id == param.id,
            ClinicalReferenceRange.population == rng["population"],
            ClinicalReferenceRange.sex == rng["sex"],
            ClinicalReferenceRange.age_min == rng.get("age_min"),
        ).first()
        if exists is not None:
            continue
        src = sources_by_key.get(rng.get("source_key"))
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
            effective_date=datetime.now(timezone.utc),
        ))
        counts["ranges"] += 1
    db.flush()

    # 6. Guideline conflicts ----------------------------------------------
    for conflict in GUIDELINE_CONFLICTS:
        src_a = sources_by_key.get(conflict.get("source_a_key"))
        src_b = sources_by_key.get(conflict.get("source_b_key"))
        exists = db.query(GuidelineConflict).filter(
            GuidelineConflict.topic == conflict["topic"]).first()
        if exists is None:
            db.add(GuidelineConflict(
                topic=conflict["topic"],
                source_a_id=src_a.id if src_a is not None else None,
                source_b_id=src_b.id if src_b is not None else None,
                difference=conflict["difference"],
                date_a=src_a.publication_date if src_a is not None else None,
                date_b=src_b.publication_date if src_b is not None else None,
                jurisdiction=conflict.get("jurisdiction", JURISDICTION_INDIA),
                resolution_status=conflict.get("resolution_status", "OPEN"),
                resolution_note=conflict.get("resolution_note"),
                active=True,
            ))
            counts["conflicts"] += 1

    # 7. Parameter enrichment (section 11) ---------------------------------
    import json as _json
    for code, enrichment in PARAMETER_ENRICHMENT.items():
        param = params.get(code)
        if param is None:
            continue
        src = sources_by_key.get(enrichment.get("source_key"))
        units_json = _json.dumps(enrichment["allowed_units"])
        new_source_id = src.id if src is not None else None
        if (param.allowed_units_json == units_json
                and param.reference_context == enrichment["reference_context"]
                and param.source_id == new_source_id
                and param.source_version == (src.version if src is not None else None)):
            continue  # already enriched (idempotent)
        param.allowed_units_json = units_json
        param.reference_context = enrichment["reference_context"]
        param.source_id = new_source_id
        param.source_version = src.version if src is not None else None
        counts["parameters_enriched"] += 1

    db.commit()
    return counts


# The patient-entered provenance constant is re-exported for convenience.
__all__ = [
    "CLINICAL_SOURCES", "HOSPITAL_KNOWLEDGE", "DISEASE_SEED", "RED_FLAGS",
    "REFERENCE_RANGES", "GUIDELINE_CONFLICTS", "PARAMETER_ENRICHMENT",
    "seed_clinical_knowledge", "SOURCE_PATIENT_ENTERED",
]
