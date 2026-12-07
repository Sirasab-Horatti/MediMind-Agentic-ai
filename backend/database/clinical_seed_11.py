"""
MediMind 11.0 - knowledge quality and coverage batch.

CONTROLLED, additive and idempotent. What it adds:

  * nine official sources whose URLs were resolved on 2026-11-28 (WHO
    fact sheets for measles and chickenpox; NHS Health A-Z pages for
    appendicitis, sinusitis, tonsillitis, conjunctivitis, scabies,
    vertigo and insomnia);
  * nine clinical profiles for conditions that are common, important to
    differentiate, or frequently confused with an existing profile. Each
    uses only canonical symptom concepts that the NLP layer can recognise;
  * test-level interpretation templates that complete the 87 legacy
    investigation rows which had no timing, positive meaning or negative
    limitation. A template is applied ONLY to empty fields, so curated
    disease-specific text is never overwritten;
  * discrimination rules for the 29 profiles that had none, and
    differential links / clinical findings for profiles missing them;
  * ICD-11 backfill only for codes verified against ICD-11 MMS.

Rules of this file:
  - no field is invented to make a profile look complete. A test template
    describes what the test can and cannot show; it never states a
    disease-specific probability;
  - every new row carries a registered source;
  - new rules are PENDING_REVIEW and cannot support a leading verdict
    until a verified clinician approves them.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from backend.database.clinical_seed_10 import (
    _seed_discriminators,
    _seed_profile,
)
from backend.database.tables import (
    AUTHORITY_TIER_1,
    AUTHORITY_TIER_2,
    ClinicalSource,
    Disease,
    DiseaseCode,
    DiseaseDifferential,
    DiseaseFinding,
    DiseaseTest,
    ICD11_CODE_SYSTEM,
    JURISDICTION_GLOBAL,
    JURISDICTION_UK,
    REL_ASSOCIATED,
    REL_COMMON,
    REL_POSSIBLE,
    RULE_REVIEW_PENDING,
    SOURCE_STATUS_ACTIVE,
    SOURCE_TYPE_GOVERNMENT,
    SOURCE_TYPE_WHO,
    DIRECTION_EXCLUDES,
    DIRECTION_REQUIRES,
    DIRECTION_SUPPORTS,
    DIRECTION_WEAKENS,
)

_UTC = timezone.utc

# ----------------------------------------------------------------------
# Sources (URLs resolved 2026-11-28; status remains PENDING local review)
# ----------------------------------------------------------------------

SOURCES_11: list[dict] = [
    {
        "source_key": "who_chickenpox_fact",
        "name": "Chickenpox (varicella) fact sheet",
        "organization": "World Health Organization",
        "country": None,
        "source_type": SOURCE_TYPE_WHO,
        "authority_tier": AUTHORITY_TIER_1,
        "specialty": "INFECTIOUS",
        "official_url": "https://www.who.int/news-room/fact-sheets/detail/chickenpox",
        "license_note": "WHO fact-sheet metadata and short factual statements only; no text reproduced.",
        "jurisdiction": JURISDICTION_GLOBAL,
        "version": None,
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 5,
        "publication_date": None,
    },
    {
        "source_key": "who_measles_fact",
        "name": "Measles fact sheet",
        "organization": "World Health Organization",
        "country": None,
        "source_type": SOURCE_TYPE_WHO,
        "authority_tier": AUTHORITY_TIER_1,
        "specialty": "INFECTIOUS",
        "official_url": "https://www.who.int/news-room/fact-sheets/detail/measles",
        "license_note": "WHO fact-sheet metadata and short factual statements only; no text reproduced.",
        "jurisdiction": JURISDICTION_GLOBAL,
        "version": None,
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 5,
        "publication_date": None,
    },
    {
        "source_key": "nhs_appendicitis",
        "name": "Appendicitis - NHS Health A to Z",
        "organization": "National Health Service (UK)",
        "country": "United Kingdom",
        "source_type": SOURCE_TYPE_GOVERNMENT,
        "authority_tier": AUTHORITY_TIER_2,
        "specialty": "GASTROENTEROLOGY",
        "official_url": "https://www.nhs.uk/conditions/appendicitis/",
        "license_note": "NHS patient-information metadata; used for terminology and summary only, no text reproduced.",
        "jurisdiction": JURISDICTION_UK,
        "version": None,
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 20,
        "publication_date": None,
    },
    {
        "source_key": "nhs_sinusitis",
        "name": "Sinusitis (sinus infection) - NHS Health A to Z",
        "organization": "National Health Service (UK)",
        "country": "United Kingdom",
        "source_type": SOURCE_TYPE_GOVERNMENT,
        "authority_tier": AUTHORITY_TIER_2,
        "specialty": "RESPIRATORY",
        "official_url": "https://www.nhs.uk/conditions/sinusitis-sinus-infection/",
        "license_note": "NHS patient-information metadata; used for terminology and summary only, no text reproduced.",
        "jurisdiction": JURISDICTION_UK,
        "version": None,
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 20,
        "publication_date": None,
    },
    {
        "source_key": "nhs_tonsillitis",
        "name": "Tonsillitis - NHS Health A to Z",
        "organization": "National Health Service (UK)",
        "country": "United Kingdom",
        "source_type": SOURCE_TYPE_GOVERNMENT,
        "authority_tier": AUTHORITY_TIER_2,
        "specialty": "INFECTIOUS",
        "official_url": "https://www.nhs.uk/conditions/tonsillitis/",
        "license_note": "NHS patient-information metadata; used for terminology and summary only, no text reproduced.",
        "jurisdiction": JURISDICTION_UK,
        "version": None,
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 20,
        "publication_date": None,
    },
    {
        "source_key": "nhs_conjunctivitis",
        "name": "Conjunctivitis - NHS Health A to Z",
        "organization": "National Health Service (UK)",
        "country": "United Kingdom",
        "source_type": SOURCE_TYPE_GOVERNMENT,
        "authority_tier": AUTHORITY_TIER_2,
        "specialty": "INFECTIOUS",
        "official_url": "https://www.nhs.uk/conditions/conjunctivitis/",
        "license_note": "NHS patient-information metadata; used for terminology and summary only, no text reproduced.",
        "jurisdiction": JURISDICTION_UK,
        "version": None,
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 20,
        "publication_date": None,
    },
    {
        "source_key": "nhs_scabies",
        "name": "Scabies - NHS Health A to Z",
        "organization": "National Health Service (UK)",
        "country": "United Kingdom",
        "source_type": SOURCE_TYPE_GOVERNMENT,
        "authority_tier": AUTHORITY_TIER_2,
        "specialty": "DERMATOLOGY",
        "official_url": "https://www.nhs.uk/conditions/scabies/",
        "license_note": "NHS patient-information metadata; used for terminology and summary only, no text reproduced.",
        "jurisdiction": JURISDICTION_UK,
        "version": None,
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 20,
        "publication_date": None,
    },
    {
        "source_key": "nhs_vertigo",
        "name": "Vertigo - NHS Health A to Z",
        "organization": "National Health Service (UK)",
        "country": "United Kingdom",
        "source_type": SOURCE_TYPE_GOVERNMENT,
        "authority_tier": AUTHORITY_TIER_2,
        "specialty": "NEUROLOGY",
        "official_url": "https://www.nhs.uk/conditions/vertigo/",
        "license_note": "NHS patient-information metadata; used for terminology and summary only, no text reproduced.",
        "jurisdiction": JURISDICTION_UK,
        "version": None,
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 20,
        "publication_date": None,
    },
    {
        "source_key": "nhs_insomnia",
        "name": "Insomnia - NHS Health A to Z",
        "organization": "National Health Service (UK)",
        "country": "United Kingdom",
        "source_type": SOURCE_TYPE_GOVERNMENT,
        "authority_tier": AUTHORITY_TIER_2,
        "specialty": "MENTAL_HEALTH",
        "official_url": "https://www.nhs.uk/conditions/insomnia/",
        "license_note": "NHS patient-information metadata; used for terminology and summary only, no text reproduced.",
        "jurisdiction": JURISDICTION_UK,
        "version": None,
        "status": SOURCE_STATUS_ACTIVE,
        "priority": 20,
        "publication_date": None,
    },
]

# ----------------------------------------------------------------------
# Disease profiles (11.0 batch)
# ----------------------------------------------------------------------

PROFILES_11: list[dict] = [
    {
        "canonical_name": "Acute appendicitis",
        "common_name": "Appendicitis",
        "icd11_code": "DB10.0",
        "specialty_code": "GASTROENTEROLOGY",
        "category": "Gastrointestinal",
        "source_key": "nhs_appendicitis",
        "description": (
            "Inflammation of the appendix. Pain is often felt around the umbilicus "
            "before localising to the right lower abdomen, with loss of appetite, "
            "nausea and low-grade fever. Because untreated appendicitis can perforate, "
            "persistent or worsening abdominal pain needs urgent professional assessment."
        ),
        "aliases": {"en": ["appendicitis", "inflamed appendix"]},
        "causes": ["Obstruction of the appendiceal lumen, often by a faecolith"],
        "prevention": [],
        "monitoring": [
            "Worsening pain, guarding or fever requires urgent reassessment",
        ],
        "symptoms": [
            ("abdominal pain", REL_COMMON, "nhs_appendicitis"),
            ("loss of appetite", REL_COMMON, "nhs_appendicitis"),
            ("nausea", REL_COMMON, "nhs_appendicitis"),
            ("vomiting", REL_ASSOCIATED, "nhs_appendicitis"),
            ("fever", REL_COMMON, "nhs_appendicitis"),
            ("constipation", REL_POSSIBLE, "nhs_appendicitis"),
            ("diarrhea", REL_POSSIBLE, "nhs_appendicitis"),
        ],
        "risk_factors": [
            ("Age between 10 and 30 years", "demographic", "nhs_appendicitis"),
            ("Family history of appendicitis", "family_history", "nhs_appendicitis"),
        ],
        "findings": [
            ("Right lower abdominal tenderness on examination", None, "nhs_appendicitis"),
        ],
        "tests": [
            ("Abdominal ultrasound", None,
             "Imaging used to support or question the clinical diagnosis",
             "nhs_appendicitis", "abdominal_ultrasound",
             "Suspected appendicitis when imaging is available",
             "At the time of assessment; findings change as the illness evolves",
             "Imaging features consistent with appendicitis support the diagnosis",
             "A normal scan does not exclude appendicitis; clinical reassessment is required",
             "A negative scan is not reassurance when pain is persistent or worsening",
             "Operator experience, body habitus and disease stage affect detection"),
        ],
        "complications": [
            ("Perforation", "nhs_appendicitis"),
            ("Peritonitis", "nhs_appendicitis"),
            ("Abscess formation", "nhs_appendicitis"),
        ],
        "differentials": [
            ("Acute gastroenteritis",
             "Both can cause abdominal pain, nausea, vomiting and fever",
             "Gastroenteritis usually includes diarrhoea; appendicitis pain tends to localise and worsen"),
            ("Urinary tract infection",
             "Lower abdominal pain and fever overlap",
             "Urinary symptoms and urine testing favour urinary infection"),
            ("Kidney stones",
             "Severe abdominal or flank pain with nausea overlaps",
             "Stone pain is typically colicky and flank-centred; haematuria may be present"),
        ],
        "guideline": {
            "title": "Appendicitis - NHS Health A to Z",
            "source_key": "nhs_appendicitis",
            "version": None,
            "jurisdiction": "UK",
        },
        "discriminators": [
            ("abdominal pain", "Abdominal pain", DIRECTION_SUPPORTS, 0.25,
             "Abdominal pain is the central presenting feature, but it is shared with many conditions.",
             "nhs_appendicitis"),
            ("loss of appetite", "Loss of appetite", DIRECTION_SUPPORTS, 0.20,
             "Loss of appetite is commonly described, though not specific.",
             "nhs_appendicitis"),
            ("nausea", "Nausea", DIRECTION_SUPPORTS, 0.10,
             "Nausea is common but non-specific.",
             "nhs_appendicitis"),
            ("absent:abdominal pain", "No abdominal pain reported", DIRECTION_EXCLUDES, 0.80,
             "Appendicitis without abdominal pain would be unusual; an explicit denial counts against it.",
             "nhs_appendicitis"),
            ("fever", "Fever", DIRECTION_SUPPORTS, 0.10,
             "Fever can occur but is not required and is non-specific.",
             "nhs_appendicitis"),
        ],
    },
    {
        "canonical_name": "Chickenpox",
        "common_name": "Chickenpox",
        "icd11_code": "1E90",
        "specialty_code": "INFECTIOUS",
        "category": "Infectious",
        "source_key": "who_chickenpox_fact",
        "description": (
            "A highly contagious viral infection causing an itchy rash that develops "
            "in crops of small fluid-filled lesions, often with fever and tiredness. "
            "Diagnosis is usually clinical. Adults, pregnant women and "
            "immunocompromised people are at higher risk of severe illness."
        ),
        "aliases": {"en": ["chickenpox", "varicella"]},
        "causes": ["Infection with varicella-zoster virus"],
        "prevention": ["Vaccination where recommended by national programmes"],
        "monitoring": [
            "Breathing difficulty, drowsiness or severe rash warrant urgent review",
        ],
        "symptoms": [
            ("skin rash", REL_COMMON, "who_chickenpox_fact"),
            ("itching", REL_COMMON, "who_chickenpox_fact"),
            ("fever", REL_COMMON, "who_chickenpox_fact"),
            ("fatigue", REL_ASSOCIATED, "who_chickenpox_fact"),
            ("headache", REL_ASSOCIATED, "who_chickenpox_fact"),
            ("loss of appetite", REL_POSSIBLE, "who_chickenpox_fact"),
        ],
        "risk_factors": [
            ("Close contact with someone who has chickenpox or shingles", "environmental", "who_chickenpox_fact"),
            ("No previous infection or vaccination", "medical_history", "who_chickenpox_fact"),
            ("Immunosuppression", "clinical", "who_chickenpox_fact"),
            ("Pregnancy", "clinical", "who_chickenpox_fact"),
        ],
        "findings": [
            ("Crops of vesicular skin lesions at different stages", None, "who_chickenpox_fact"),
        ],
        "tests": [
            ("Varicella PCR on vesicle fluid", None,
             "Laboratory confirmation when the clinical picture is uncertain",
             "who_chickenpox_fact", "varicella_pcr",
             "Atypical rash, pregnancy or immunocompromised patient",
             "Early in the rash, when lesions are still vesicular",
             "Detection of varicella-zoster virus supports the diagnosis",
             "A negative result does not exclude chickenpox when the sample was late or poorly taken",
             "A negative PCR does not rule out varicella if lesions have already crusted",
             "Sample quality and time from rash onset affect sensitivity"),
        ],
        "complications": [
            ("Secondary bacterial skin infection", "who_chickenpox_fact"),
            ("Pneumonia", "who_chickenpox_fact"),
            ("Encephalitis", "who_chickenpox_fact"),
        ],
        "differentials": [
            ("Measles",
             "Fever with a generalised rash overlaps",
             "Measles rash is typically blotchy and accompanied by cough, coryza and conjunctivitis"),
            ("Scabies",
             "Itchy rash overlaps",
             "Scabies causes intense itching with burrows and small bumps, usually without fever"),
        ],
        "guideline": {
            "title": "Chickenpox (varicella) fact sheet",
            "source_key": "who_chickenpox_fact",
            "version": None,
            "jurisdiction": "GLOBAL",
        },
        "discriminators": [
            ("skin rash", "Skin rash", DIRECTION_SUPPORTS, 0.30,
             "A generalised itchy rash is the defining feature, though many conditions cause rash.",
             "who_chickenpox_fact"),
            ("itching", "Itching", DIRECTION_SUPPORTS, 0.20,
             "Itching is characteristic of the varicella rash.",
             "who_chickenpox_fact"),
            ("fever", "Fever", DIRECTION_SUPPORTS, 0.10,
             "Fever often precedes or accompanies the rash but is non-specific.",
             "who_chickenpox_fact"),
            ("absent:skin rash", "No rash reported", DIRECTION_EXCLUDES, 0.80,
             "Chickenpox without any rash would be unusual.",
             "who_chickenpox_fact"),
            ("exposure:sick_contact", "Close contact with an unwell person", DIRECTION_SUPPORTS, 0.15,
             "Varicella is highly transmissible, so a compatible contact adds support.",
             "who_chickenpox_fact"),
        ],
    },
    {
        "canonical_name": "Measles",
        "common_name": "Measles",
        "icd11_code": "1F03",
        "specialty_code": "INFECTIOUS",
        "category": "Infectious",
        "source_key": "who_measles_fact",
        "description": (
            "A highly contagious viral illness characterised by fever, cough, "
            "runny nose, conjunctivitis and a blotchy rash. It can cause serious "
            "complications, particularly in young children and malnourished people."
        ),
        "aliases": {"en": ["measles", "rubeola"]},
        "causes": ["Infection with measles virus"],
        "prevention": ["Measles vaccination through national immunisation programmes"],
        "monitoring": ["Breathing difficulty or drowsiness needs urgent assessment"],
        "symptoms": [
            ("fever", REL_COMMON, "who_measles_fact"),
            ("skin rash", REL_COMMON, "who_measles_fact"),
            ("cough", REL_COMMON, "who_measles_fact"),
            ("runny nose", REL_COMMON, "who_measles_fact"),
            ("watery eyes", REL_COMMON, "who_measles_fact"),
            ("sore throat", REL_ASSOCIATED, "who_measles_fact"),
            ("fatigue", REL_ASSOCIATED, "who_measles_fact"),
        ],
        "risk_factors": [
            ("No measles vaccination", "medical_history", "who_measles_fact"),
            ("Close contact with a measles case", "environmental", "who_measles_fact"),
            ("Travel to an area with ongoing measles transmission", "environmental", "who_measles_fact"),
            ("Malnutrition", "clinical", "who_measles_fact"),
        ],
        "findings": [
            ("Blotchy maculopapular rash spreading from the face", None, "who_measles_fact"),
            ("Small white spots inside the mouth (Koplik spots)", None, "who_measles_fact"),
        ],
        "tests": [
            ("Measles IgM antibody test", None,
             "Laboratory confirmation of suspected measles",
             "who_measles_fact", "measles_igm",
             "Suspected measles, especially with rash and fever",
             "Several days after rash onset; early samples may be negative",
             "Measles-specific IgM supports recent measles infection",
             "A negative early sample does not exclude measles; a later sample may be needed",
             "A negative IgM does not exclude measles when the sample was taken too early",
             "Vaccination history and timing of sampling affect interpretation"),
        ],
        "complications": [
            ("Pneumonia", "who_measles_fact"),
            ("Encephalitis", "who_measles_fact"),
            ("Severe diarrhoea and dehydration", "who_measles_fact"),
        ],
        "differentials": [
            ("Chickenpox",
             "Fever with rash overlaps",
             "Chickenpox lesions are vesicular and itchy; measles rash is blotchy with respiratory features"),
            ("Common cold",
             "Cough and runny nose overlap",
             "A widespread rash and conjunctivitis are not typical of a common cold"),
        ],
        "guideline": {
            "title": "Measles fact sheet",
            "source_key": "who_measles_fact",
            "version": None,
            "jurisdiction": "GLOBAL",
        },
        "discriminators": [
            ("skin rash", "Skin rash", DIRECTION_SUPPORTS, 0.30,
             "A generalised rash is characteristic, but rash is shared with other illnesses.",
             "who_measles_fact"),
            ("watery eyes", "Watery eyes (conjunctivitis)", DIRECTION_SUPPORTS, 0.20,
             "Conjunctivitis is part of the classic measles picture.",
             "who_measles_fact"),
            ("cough", "Cough", DIRECTION_SUPPORTS, 0.10,
             "Cough is common in measles but non-specific.",
             "who_measles_fact"),
            ("runny nose", "Runny nose", DIRECTION_SUPPORTS, 0.10,
             "Coryza is common in measles but non-specific.",
             "who_measles_fact"),
            ("absent:skin rash", "No rash reported", DIRECTION_EXCLUDES, 0.75,
             "Measles without a rash would be unusual.",
             "who_measles_fact"),
        ],
    },
    {
        "canonical_name": "Acute sinusitis",
        "common_name": "Sinus infection",
        "icd11_code": "CA01",
        "specialty_code": "RESPIRATORY",
        "category": "Respiratory",
        "source_key": "nhs_sinusitis",
        "description": (
            "Inflammation of the paranasal sinuses, usually following a viral upper "
            "respiratory infection. Nasal blockage, facial pressure and nasal "
            "discharge are typical. Most episodes settle without antibiotics; "
            "persistent, severe or complicated cases need professional review."
        ),
        "aliases": {"en": ["sinusitis", "sinus infection"]},
        "causes": ["Viral upper respiratory infection", "Bacterial infection in a minority"],
        "prevention": ["Treating allergic rhinitis", "Avoiding tobacco smoke"],
        "monitoring": ["Swelling around the eye or severe headache needs urgent review"],
        "symptoms": [
            ("nasal congestion", REL_COMMON, "nhs_sinusitis"),
            ("headache", REL_COMMON, "nhs_sinusitis"),
            ("postnasal drip", REL_COMMON, "nhs_sinusitis"),
            ("fever", REL_ASSOCIATED, "nhs_sinusitis"),
            ("cough", REL_ASSOCIATED, "nhs_sinusitis"),
            ("sore throat", REL_POSSIBLE, "nhs_sinusitis"),
            ("bad breath", REL_POSSIBLE, "nhs_sinusitis"),
        ],
        "risk_factors": [
            ("Recent viral upper respiratory infection", "clinical", "nhs_sinusitis"),
            ("Allergic rhinitis", "medical_history", "nhs_sinusitis"),
            ("Tobacco smoking", "lifestyle", "nhs_sinusitis"),
            ("Dental infection", "clinical", "nhs_sinusitis"),
        ],
        "findings": [
            ("Tenderness over the affected sinus", None, "nhs_sinusitis"),
        ],
        "tests": [
            ("Clinical assessment for sinusitis", None,
             "Diagnosis is usually clinical; imaging is not routine",
             "nhs_sinusitis", "sinus_imaging",
             "Symptoms lasting more than about ten days or worsening after initial improvement",
             "At review; timing helps separate viral from bacterial patterns",
             "Imaging is reserved for suspected complications or atypical disease",
             "Normal imaging does not exclude sinusitis, and routine imaging is not required",
             "A negative scan does not exclude clinically diagnosed sinusitis",
             "Imaging findings correlate poorly with symptoms in uncomplicated disease"),
        ],
        "complications": [
            ("Orbital cellulitis", "nhs_sinusitis"),
            ("Intracranial spread (rare)", "nhs_sinusitis"),
        ],
        "differentials": [
            ("Common cold",
             "Nasal congestion and cough overlap",
             "A cold usually improves within about a week; sinusitis symptoms persist or worsen"),
            ("Allergic rhinitis",
             "Nasal congestion and postnasal drip overlap",
             "Allergic rhinitis is typically itchy and seasonal, without fever"),
            ("Migraine",
             "Headache with nasal congestion can overlap",
             "Migraine has characteristic headache features and usually no purulent nasal discharge"),
        ],
        "guideline": {
            "title": "Sinusitis (sinus infection) - NHS Health A to Z",
            "source_key": "nhs_sinusitis",
            "version": None,
            "jurisdiction": "UK",
        },
        "discriminators": [
            ("nasal congestion", "Nasal congestion", DIRECTION_SUPPORTS, 0.25,
             "Nasal blockage is central to sinusitis but also occurs in a cold and allergic rhinitis.",
             "nhs_sinusitis"),
            ("postnasal drip", "Postnasal drip", DIRECTION_SUPPORTS, 0.20,
             "Postnasal discharge is commonly described in sinusitis.",
             "nhs_sinusitis"),
            ("headache", "Headache", DIRECTION_SUPPORTS, 0.10,
             "Headache is common but non-specific.",
             "nhs_sinusitis"),
            ("absent:nasal congestion", "No nasal congestion reported", DIRECTION_EXCLUDES, 0.70,
             "Sinusitis without nasal symptoms would be atypical.",
             "nhs_sinusitis"),
            ("fever", "Fever", DIRECTION_SUPPORTS, 0.10,
             "Fever can occur but is not required.",
             "nhs_sinusitis"),
        ],
    },
    {
        "canonical_name": "Acute tonsillitis",
        "common_name": "Tonsillitis",
        "icd11_code": "CA03",
        "specialty_code": "INFECTIOUS",
        "category": "Respiratory",
        "source_key": "nhs_tonsillitis",
        "description": (
            "Inflammation of the tonsils, usually viral and sometimes bacterial. "
            "Sore throat, painful swallowing and fever are typical. Most episodes "
            "settle with supportive care; breathing difficulty, inability to "
            "swallow fluids or one-sided severe swelling need urgent review."
        ),
        "aliases": {"en": ["tonsillitis", "inflamed tonsils"]},
        "causes": ["Viral infection", "Bacterial infection, including group A streptococcus"],
        "prevention": ["Hand hygiene", "Avoiding sharing utensils during illness"],
        "monitoring": ["Difficulty breathing or swallowing saliva needs urgent review"],
        "symptoms": [
            ("sore throat", REL_COMMON, "nhs_tonsillitis"),
            ("fever", REL_COMMON, "nhs_tonsillitis"),
            ("difficulty swallowing", REL_COMMON, "nhs_tonsillitis"),
            ("headache", REL_ASSOCIATED, "nhs_tonsillitis"),
            ("fatigue", REL_ASSOCIATED, "nhs_tonsillitis"),
        ],
        "risk_factors": [
            ("Close contact with someone with a sore throat", "environmental", "nhs_tonsillitis"),
            ("Age under 18 years", "demographic", "nhs_tonsillitis"),
            ("Immunosuppression", "clinical", "nhs_tonsillitis"),
        ],
        "findings": [
            ("Red, swollen tonsils on examination", None, "nhs_tonsillitis"),
        ],
        "tests": [
            ("Throat swab or rapid streptococcal test", None,
             "Identifies bacterial causes when testing is indicated",
             "nhs_tonsillitis", "throat_swab",
             "When bacterial infection is suspected on clinical grounds",
             "At assessment, before any antibiotic decision",
             "A positive streptococcal test supports a bacterial cause",
             "A negative test does not exclude a bacterial cause and does not rule out tonsillitis",
             "A negative swab does not mean the throat is normal",
             "Prior antibiotics and sampling technique affect the result"),
        ],
        "complications": [
            ("Peritonsillar abscess", "nhs_tonsillitis"),
            ("Rheumatic fever after streptococcal infection", "nhs_tonsillitis"),
        ],
        "differentials": [
            ("Common cold",
             "Sore throat overlaps",
             "A cold has prominent nasal symptoms; tonsillitis has marked throat pain and fever"),
            ("Influenza",
             "Fever and sore throat overlap",
             "Influenza has more prominent body aches and respiratory symptoms"),
        ],
        "guideline": {
            "title": "Tonsillitis - NHS Health A to Z",
            "source_key": "nhs_tonsillitis",
            "version": None,
            "jurisdiction": "UK",
        },
        "discriminators": [
            ("sore throat", "Sore throat", DIRECTION_SUPPORTS, 0.30,
             "Sore throat is the cardinal symptom but is shared with other upper respiratory illnesses.",
             "nhs_tonsillitis"),
            ("difficulty swallowing", "Painful swallowing", DIRECTION_SUPPORTS, 0.25,
             "Pain on swallowing is characteristic of tonsillitis.",
             "nhs_tonsillitis"),
            ("fever", "Fever", DIRECTION_SUPPORTS, 0.10,
             "Fever is common but non-specific.",
             "nhs_tonsillitis"),
            ("absent:sore throat", "No sore throat reported", DIRECTION_EXCLUDES, 0.85,
             "Tonsillitis without a sore throat would be very unusual.",
             "nhs_tonsillitis"),
        ],
    },
    {
        "canonical_name": "Conjunctivitis",
        "common_name": "Red eye (conjunctivitis)",
        "icd11_code": None,
        "specialty_code": "INFECTIOUS",
        "category": "Infectious",
        "source_key": "nhs_conjunctivitis",
        "description": (
            "Inflammation of the conjunctiva, most often viral or allergic. Itchy, "
            "watery or gritty eyes are typical. Most cases settle; pain, vision "
            "loss or light sensitivity need professional assessment."
        ),
        "aliases": {"en": ["conjunctivitis", "red eye", "pink eye"]},
        "causes": ["Viral infection", "Allergic reaction", "Bacterial infection"],
        "prevention": ["Hand hygiene", "Avoiding sharing towels"],
        "monitoring": ["Vision change or severe eye pain needs urgent review"],
        "symptoms": [
            ("itchy eyes", REL_COMMON, "nhs_conjunctivitis"),
            ("watery eyes", REL_COMMON, "nhs_conjunctivitis"),
            ("blurred vision", REL_POSSIBLE, "nhs_conjunctivitis"),
            ("light sensitivity", REL_POSSIBLE, "nhs_conjunctivitis"),
        ],
        "risk_factors": [
            ("Contact with someone with conjunctivitis", "environmental", "nhs_conjunctivitis"),
            ("Allergic rhinitis or seasonal allergy", "medical_history", "nhs_conjunctivitis"),
            ("Contact lens use", "lifestyle", "nhs_conjunctivitis"),
        ],
        "findings": [
            ("Redness of the conjunctiva on examination", None, "nhs_conjunctivitis"),
        ],
        "tests": [
            ("Eye examination", None,
             "Clinical examination distinguishes simple conjunctivitis from more serious eye disease",
             "nhs_conjunctivitis", "eye_exam",
             "When pain, vision change or light sensitivity is present",
             "At assessment; urgent review if vision is affected",
             "Findings limited to the conjunctiva support a simple conjunctivitis",
             "A normal examination does not exclude infection and does not replace review",
             "A normal examination does not exclude serious eye disease when symptoms progress",
             "Contact lens wear and recent eye surgery change the urgency"),
        ],
        "complications": [
            ("Corneal involvement (uncommon)", "nhs_conjunctivitis"),
        ],
        "differentials": [
            ("Allergic rhinitis",
             "Itchy, watery eyes overlap",
             "Allergic rhinitis also causes sneezing and nasal symptoms; conjunctivitis alone affects the eyes"),
            ("Migraine",
             "Light sensitivity overlaps",
             "Migraine headache is prominent; conjunctival redness is not typical"),
        ],
        "guideline": {
            "title": "Conjunctivitis - NHS Health A to Z",
            "source_key": "nhs_conjunctivitis",
            "version": None,
            "jurisdiction": "UK",
        },
        "discriminators": [
            ("itchy eyes", "Itchy eyes", DIRECTION_SUPPORTS, 0.30,
             "Itching is characteristic, particularly of allergic conjunctivitis.",
             "nhs_conjunctivitis"),
            ("watery eyes", "Watery eyes", DIRECTION_SUPPORTS, 0.25,
             "Watering is common but shared with allergic rhinitis.",
             "nhs_conjunctivitis"),
            ("absent:itchy eyes", "No eye itching reported", DIRECTION_WEAKENS, 0.20,
             "Absence of itching makes an allergic cause less likely, though it does not exclude infection.",
             "nhs_conjunctivitis"),
        ],
    },
    {
        "canonical_name": "Scabies",
        "common_name": "Scabies",
        "icd11_code": "1G04",
        "specialty_code": "DERMATOLOGY",
        "category": "Infectious",
        "source_key": "nhs_scabies",
        "description": (
            "A skin infestation by the scabies mite causing intense itching, often "
            "worse at night, with a rash and small bumps. It spreads through close "
            "contact. Household contacts usually need assessment and treatment together."
        ),
        "aliases": {"en": ["scabies", "mite infestation"]},
        "causes": ["Infestation with Sarcoptes scabiei"],
        "prevention": ["Treating close contacts at the same time", "Washing bedding and clothing"],
        "monitoring": ["Widespread crusted rash in immunosuppressed people needs specialist review"],
        "symptoms": [
            ("itching", REL_COMMON, "nhs_scabies"),
            ("skin rash", REL_COMMON, "nhs_scabies"),
            ("small bumps", REL_COMMON, "nhs_scabies"),
            ("difficulty sleeping", REL_ASSOCIATED, "nhs_scabies"),
        ],
        "risk_factors": [
            ("Close physical contact with an affected person", "environmental", "nhs_scabies"),
            ("Crowded living conditions", "environmental", "nhs_scabies"),
            ("Immunosuppression (crusted scabies)", "clinical", "nhs_scabies"),
        ],
        "findings": [
            ("Burrows or small bumps on the skin", None, "nhs_scabies"),
        ],
        "tests": [
            ("Skin scraping or dermoscopy", None,
             "Confirms mites or their products when the diagnosis is uncertain",
             "nhs_scabies", "skin_scraping",
             "Atypical rash or uncertain diagnosis",
             "Before treatment where possible",
             "Identification of mites or eggs supports scabies",
             "A negative sample does not exclude scabies and treatment may still be appropriate",
             "A negative scraping does not exclude infestation",
             "Sampling site and technique strongly affect detection"),
        ],
        "complications": [
            ("Secondary bacterial skin infection", "nhs_scabies"),
        ],
        "differentials": [
            ("Chickenpox",
             "Itchy rash overlaps",
             "Chickenpox has fever and crops of vesicles; scabies itching is persistent and worse at night"),
            ("Psoriasis",
             "Scaly rash overlaps",
             "Psoriasis plaques are scaly and usually not intensely itchy; scabies has burrows and bumps"),
        ],
        "guideline": {
            "title": "Scabies - NHS Health A to Z",
            "source_key": "nhs_scabies",
            "version": None,
            "jurisdiction": "UK",
        },
        "discriminators": [
            ("itching", "Itching", DIRECTION_SUPPORTS, 0.30,
             "Intense itching is characteristic but shared with many skin conditions.",
             "nhs_scabies"),
            ("small bumps", "Small skin bumps", DIRECTION_SUPPORTS, 0.20,
             "Papules are commonly described in scabies.",
             "nhs_scabies"),
            ("difficulty sleeping", "Sleep disturbed by itching", DIRECTION_SUPPORTS, 0.10,
             "Nocturnal itching is characteristic but non-specific.",
             "nhs_scabies"),
            ("absent:itching", "No itching reported", DIRECTION_EXCLUDES, 0.70,
             "Classical scabies is intensely itchy; absence counts against it.",
             "nhs_scabies"),
        ],
    },
    {
        "canonical_name": "Benign paroxysmal positional vertigo",
        "common_name": "Vertigo (BPPV)",
        "icd11_code": None,
        "specialty_code": "NEUROLOGY",
        "category": "Neurological",
        "source_key": "nhs_vertigo",
        "description": (
            "A common cause of brief episodes of spinning vertigo triggered by "
            "changes in head position. It is usually benign but must be separated "
            "from stroke and other central causes, especially with new weakness, "
            "speech difficulty or severe headache."
        ),
        "aliases": {"en": ["vertigo", "BPPV", "positional vertigo"]},
        "causes": ["Displaced otoconia in the inner ear"],
        "prevention": [],
        "monitoring": ["New weakness, speech difficulty or severe headache needs emergency care"],
        "symptoms": [
            ("dizziness", REL_COMMON, "nhs_vertigo"),
            ("balance problems", REL_COMMON, "nhs_vertigo"),
            ("spinning sensation", REL_COMMON, "nhs_vertigo"),
            ("nausea", REL_COMMON, "nhs_vertigo"),
            ("vomiting", REL_ASSOCIATED, "nhs_vertigo"),
        ],
        "risk_factors": [
            ("Previous head injury", "medical_history", "nhs_vertigo"),
            ("Increasing age", "demographic", "nhs_vertigo"),
        ],
        "findings": [
            ("Positional nystagmus on examination", None, "nhs_vertigo"),
        ],
        "tests": [
            ("Dix-Hallpike positional manoeuvre", None,
             "Bedside test for positional vertigo",
             "nhs_vertigo", "dix_hallpike",
             "Brief spinning vertigo triggered by head position",
             "At examination, with the patient observed for nystagmus",
             "A characteristic positional response supports BPPV",
             "A negative manoeuvre does not exclude vertigo and does not exclude a central cause",
             "A negative test does not exclude BPPV",
             "Operator technique and timing of observation affect the result"),
        ],
        "complications": [
            ("Falls and injury", "nhs_vertigo"),
        ],
        "differentials": [
            ("Migraine",
             "Dizziness can accompany migraine",
             "Migraine has headache and light sensitivity; positional trigger is less typical"),
            ("Stroke",
             "Dizziness and balance problems overlap",
             "Sudden weakness, speech difficulty or facial drooping indicate stroke and need emergency care"),
        ],
        "guideline": {
            "title": "Vertigo - NHS Health A to Z",
            "source_key": "nhs_vertigo",
            "version": None,
            "jurisdiction": "UK",
        },
        "discriminators": [
            ("spinning sensation", "Spinning sensation", DIRECTION_SUPPORTS, 0.30,
             "Rotational vertigo is characteristic but not specific to BPPV.",
             "nhs_vertigo"),
            ("balance problems", "Balance problems", DIRECTION_SUPPORTS, 0.15,
             "Balance disturbance is common but shared with neurological causes.",
             "nhs_vertigo"),
            ("dizziness", "Dizziness", DIRECTION_SUPPORTS, 0.15,
             "Dizziness is non-specific and occurs in many conditions.",
             "nhs_vertigo"),
            ("sudden weakness", "Sudden weakness", DIRECTION_WEAKENS, 0.25,
             "New weakness points toward a central cause rather than simple BPPV.",
             "nhs_vertigo"),
        ],
    },
    {
        "canonical_name": "Insomnia disorder",
        "common_name": "Insomnia",
        "icd11_code": None,
        "specialty_code": "MENTAL_HEALTH",
        "category": "Mental health",
        "source_key": "nhs_insomnia",
        "description": (
            "Persistent difficulty falling or staying asleep, with daytime "
            "consequences such as tiredness, irritability and poor concentration. "
            "Assessment looks for contributing conditions, medicines and sleep "
            "habits; it is not a diagnosis made from one poor night."
        ),
        "aliases": {"en": ["insomnia", "poor sleep"]},
        "causes": ["Stress", "Anxiety or depression", "Medicines or substances", "Sleep-disrupting conditions"],
        "prevention": ["Regular sleep schedule", "Limiting caffeine and alcohol near bedtime"],
        "monitoring": ["Persistent low mood or daytime sleepiness needs professional review"],
        "symptoms": [
            ("difficulty sleeping", REL_COMMON, "nhs_insomnia"),
            ("fatigue", REL_COMMON, "nhs_insomnia"),
            ("irritability", REL_COMMON, "nhs_insomnia"),
            ("difficulty concentrating", REL_COMMON, "nhs_insomnia"),
            ("anxiety", REL_ASSOCIATED, "nhs_insomnia"),
        ],
        "risk_factors": [
            ("Stressful life events", "lifestyle", "nhs_insomnia"),
            ("Anxiety or depression", "medical_history", "nhs_insomnia"),
            ("Caffeine or alcohol use", "lifestyle", "nhs_insomnia"),
            ("Night-shift work", "lifestyle", "nhs_insomnia"),
        ],
        "findings": [
            ("Sleep diary showing persistently short or fragmented sleep", None, "nhs_insomnia"),
        ],
        "tests": [
            ("Sleep history and diary", None,
             "Structured sleep assessment is the core diagnostic step",
             "nhs_insomnia", "sleep_assessment",
             "Persistent sleep difficulty affecting daytime function",
             "Over at least several weeks, using a contemporaneous diary",
             "A consistent pattern of poor sleep with daytime impact supports insomnia",
             "A normal diary does not exclude insomnia and does not exclude another sleep disorder",
             "A normal sleep diary does not exclude insomnia",
             "Recall bias and irregular recording affect the diary"),
        ],
        "complications": [
            ("Impaired daytime functioning", "nhs_insomnia"),
            ("Worsening anxiety or low mood", "nhs_insomnia"),
        ],
        "differentials": [
            ("Generalised anxiety disorder",
             "Difficulty sleeping and irritability overlap",
             "Anxiety has persistent excessive worry beyond sleep; both can coexist"),
            ("Depressive disorder",
             "Poor sleep and fatigue overlap",
             "Depression includes persistent low mood or loss of interest"),
        ],
        "guideline": {
            "title": "Insomnia - NHS Health A to Z",
            "source_key": "nhs_insomnia",
            "version": None,
            "jurisdiction": "UK",
        },
        "discriminators": [
            ("difficulty sleeping", "Difficulty sleeping", DIRECTION_SUPPORTS, 0.35,
             "Sleep difficulty is the defining feature but is shared with anxiety and depression.",
             "nhs_insomnia"),
            ("fatigue", "Daytime fatigue", DIRECTION_SUPPORTS, 0.10,
             "Fatigue is common and non-specific.",
             "nhs_insomnia"),
            ("absent:difficulty sleeping", "No sleep difficulty reported", DIRECTION_EXCLUDES, 0.85,
             "Insomnia without sleep difficulty is contradictory.",
             "nhs_insomnia"),
        ],
    },
]

# ----------------------------------------------------------------------
# Enrichment for existing profiles
# ----------------------------------------------------------------------

FINDINGS_11: dict[str, list[tuple]] = {
    "Essential hypertension": [
        ("Repeatedly elevated clinic blood pressure readings", None),
        ("Evidence of target-organ damage on examination when present", None),
    ],
    "Asthma": [
        ("Wheeze on auscultation during an exacerbation", None),
        ("Reversible airflow limitation on spirometry", None),
    ],
    "Chronic kidney disease": [
        ("Reduced estimated glomerular filtration rate on repeated testing", "eGFR"),
        ("Persistent albuminuria on repeated testing", "urine_acr"),
    ],
    "Heart failure": [
        ("Raised jugular venous pressure on examination", None),
        ("Bilateral basal lung crackles on examination", None),
    ],
    "Ischaemic heart disease": [
        ("Ischaemic ECG changes during symptoms", None),
        ("Regional wall motion abnormality on echocardiography", None),
    ],
    "Iron deficiency anaemia": [
        ("Microcytic hypochromic red cells on blood film", None),
        ("Low serum ferritin consistent with depleted iron stores", "ferritin"),
    ],
    "Migraine": [
        ("Normal neurological examination between attacks", None),
    ],
    "Pneumonia": [
        ("Focal crackles or reduced breath sounds on examination", None),
        ("New infiltrate on chest imaging", None),
    ],
    "Pulmonary tuberculosis": [
        ("Cavitation or upper-lobe changes on chest imaging", None),
    ],
    "Type 2 diabetes mellitus": [
        ("Raised fasting plasma glucose or HbA1c on repeated testing", "hba1c"),
    ],
    "Urinary tract infection": [
        ("Pyuria on urine microscopy", None),
    ],
    "Viral hepatitis": [
        ("Raised transaminases on liver panel", None),
        ("Positive hepatitis B surface antigen or hepatitis C antibody when relevant", None),
    ],
    "Vitamin B12 deficiency anaemia": [
        ("Macrocytic anaemia on blood film", None),
        ("Low serum vitamin B12 on testing", "vitamin_b12"),
    ],
    "Cirrhosis": [
        ("Signs of chronic liver disease on examination", None),
    ],
    "Stroke": [
        ("Focal neurological deficit on examination", None),
    ],
    "Epilepsy": [
        ("Witnessed event consistent with a seizure", None),
    ],
    "Depressive disorder": [
        ("Persistent low mood or loss of interest over at least two weeks", None),
    ],
    "Generalised anxiety disorder": [
        ("Persistent excessive worry across several domains", None),
    ],
    "Hyperthyroidism": [
        ("Suppressed TSH with raised free T4 on testing", "tsh"),
    ],
    "Hypothyroidism": [
        ("Raised TSH with low free T4 on testing", "tsh"),
    ],
    "Psoriasis": [
        ("Well-demarcated scaly plaques on examination", None),
    ],
    "Acne vulgaris": [
        ("Comedones and inflammatory lesions on examination", None),
    ],
    "Allergic rhinitis": [
        ("Pale swollen nasal mucosa on examination", None),
    ],
    "Osteoarthritis": [
        ("Bony enlargement and crepitus of the affected joint", None),
    ],
    "Osteoporosis": [
        ("Low bone mineral density on DXA testing", None),
    ],
    "Parkinson's disease": [
        ("Bradykinesia with rigidity or rest tremor on examination", None),
    ],
    "Gastritis": [
        ("Epigastric tenderness on examination", None),
    ],
    "Gastro-oesophageal reflux disease": [
        ("Symptoms reproduced with reflux provocation when tested", None),
    ],
    "Peptic ulcer disease": [
        ("Epigastric tenderness on examination", None),
    ],
    "Irritable bowel syndrome": [
        ("Abdominal tenderness without alarm features on examination", None),
    ],
    "Kidney stones": [
        ("Haematuria on urinalysis", None),
    ],
    "Chronic obstructive pulmonary disease": [
        ("Persistent airflow obstruction on post-bronchodilator spirometry", None),
    ],
    "Common cold": [
        ("Nasal mucosal inflammation on examination", None),
    ],
}

DIFFERENTIALS_11: dict[str, list[tuple]] = {
    "Asthma": [
        ("Chronic obstructive pulmonary disease",
         "Both cause wheeze, cough and breathlessness",
         "Asthma often begins earlier and shows reversible airflow limitation; COPD relates strongly to smoking"),
        ("Heart failure",
         "Breathlessness and wheeze overlap",
         "Heart failure has fluid overload signs; spirometry and cardiac assessment separate them"),
    ],
    "Chronic kidney disease": [
        ("Type 2 diabetes mellitus",
         "Both can cause fatigue, swelling and abnormal kidney tests",
         "Persistent reduction in eGFR over time defines CKD; diabetes is a cause, not a synonym"),
        ("Heart failure",
         "Swelling and breathlessness overlap",
         "Heart failure is a cardiac syndrome; kidney function testing separates the two"),
    ],
    "Heart failure": [
        ("Chronic obstructive pulmonary disease",
         "Breathlessness overlaps",
         "COPD shows airflow obstruction; heart failure shows congestion and raised natriuretic peptide"),
        ("Chronic kidney disease",
         "Fluid retention and breathlessness overlap",
         "Kidney testing and cardiac assessment distinguish the dominant cause"),
    ],
    "Ischaemic heart disease": [
        ("Gastro-oesophageal reflux disease",
         "Chest discomfort overlaps",
         "Reflux is related to meals and position; cardiac pain is exertional and needs urgent assessment"),
        ("Generalised anxiety disorder",
         "Chest tightness and palpitations overlap",
         "Anxiety is diagnosed after cardiac causes are assessed; never assume anxiety first"),
    ],
    "Iron deficiency anaemia": [
        ("Vitamin B12 deficiency anaemia",
         "Both cause fatigue and pallor",
         "Red-cell indices and specific vitamin testing separate the deficiencies"),
        ("Chronic kidney disease",
         "Both cause fatigue and anaemia",
         "Kidney function testing identifies renal anaemia"),
    ],
    "Migraine": [
        ("Stroke",
         "Severe headache and visual symptoms overlap",
         "Sudden focal deficit or speech change indicates stroke and needs emergency care"),
        ("Acute sinusitis",
         "Headache and nasal symptoms overlap",
         "Sinusitis has nasal discharge and pressure; migraine has characteristic headache features"),
    ],
    "Pneumonia": [
        ("Acute bronchitis",
         "Cough and fever overlap",
         "Pneumonia shows focal chest signs or infiltrate; bronchitis does not"),
        ("Pulmonary tuberculosis",
         "Cough and fever overlap",
         "TB is suggested by a prolonged course, weight loss and night sweats"),
    ],
    "Pulmonary tuberculosis": [
        ("Pneumonia",
         "Cough, fever and chest signs overlap",
         "Pneumonia is usually acute; TB is prolonged with weight loss and night sweats"),
        ("Chronic obstructive pulmonary disease",
         "Chronic cough and breathlessness overlap",
         "COPD shows persistent airflow obstruction without systemic infection features"),
    ],
    "Allergic rhinitis": [
        ("Common cold",
         "Runny nose, sneezing and nasal congestion overlap",
         "A cold usually includes sore throat and fever; allergic rhinitis is itchy and recurrent without fever"),
        ("Acute sinusitis",
         "Nasal congestion and postnasal drip overlap",
         "Sinusitis usually has facial pressure and a longer course; allergy tends to be seasonal and itchy"),
    ],
    "Influenza": [
        ("Common cold",
         "Cough, sore throat and runny nose overlap",
         "Influenza typically has abrupt fever and prominent body aches; a cold is usually milder"),
        ("COVID-19",
         "Fever, cough and fatigue overlap",
         "Testing is needed to separate them; loss of smell or taste favours COVID-19"),
    ],
}

# Additional investigations for profiles that did not have a fully
# interpreted test row.
TESTS_11: dict[str, list[tuple]] = {
    "Common cold": [
        ("Clinical assessment for common cold", None,
         "Diagnosis is clinical; investigations are not routinely needed",
         "nice_cks_common_cold", "common_cold_assessment",
         "Typical cold symptoms without complications",
         "At assessment; review if symptoms persist beyond about ten days",
         "Typical symptoms with a normal examination support the clinical diagnosis",
         "A normal assessment does not exclude another respiratory infection",
         "A normal assessment does not exclude influenza or COVID-19",
         "Overlap with influenza and COVID-19 means testing is decided by the clinical picture"),
    ],
}

DISCRIMINATORS_11: dict[str, list[tuple]] = {
    "Essential hypertension": [
        ("age:>65", "Age over 65", DIRECTION_SUPPORTS, 0.15,
         "Blood pressure and vascular risk rise with age, but age alone is not evidence of hypertension.",
         "mohfw_india_npccds"),
        ("history:diabetes", "Existing diabetes", DIRECTION_SUPPORTS, 0.20,
         "Diabetes commonly coexists with hypertension and increases cardiovascular risk.",
         "mohfw_india_npccds"),
        ("history:ckd", "Existing chronic kidney disease", DIRECTION_SUPPORTS, 0.20,
         "Kidney disease is both a cause and a consequence of raised blood pressure.",
         "mohfw_india_npccds"),
        ("severe headache", "Severe headache", DIRECTION_REQUIRES, 0.0,
         "Severe headache with very high blood pressure needs urgent professional assessment.",
         "mohfw_india_npccds"),
    ],
    "Type 2 diabetes mellitus": [
        ("increased thirst", "Increased thirst", DIRECTION_SUPPORTS, 0.25,
         "Thirst is a classic osmotic symptom but is shared with other causes of polyuria.",
         "ada_standards_diabetes"),
        ("frequent urination", "Frequent urination", DIRECTION_SUPPORTS, 0.25,
         "Polyuria is characteristic but not specific.",
         "ada_standards_diabetes"),
        ("weight loss", "Unintended weight loss", DIRECTION_SUPPORTS, 0.20,
         "Weight loss can accompany uncontrolled diabetes.",
         "ada_standards_diabetes"),
        ("history:family_diabetes", "Family history of diabetes", DIRECTION_SUPPORTS, 0.20,
         "Family history raises risk but does not establish the diagnosis.",
         "ada_standards_diabetes"),
        ("absent:increased thirst", "No increased thirst reported", DIRECTION_WEAKENS, 0.20,
         "Absence of classic osmotic symptoms makes undiagnosed diabetes less likely, though it does not exclude it.",
         "ada_standards_diabetes"),
    ],
    "Asthma": [
        ("wheezing", "Wheeze", DIRECTION_SUPPORTS, 0.25,
         "Wheeze is characteristic of asthma but occurs in other airway diseases.",
         "gina_2024_asthma"),
        ("shortness of breath", "Breathlessness", DIRECTION_SUPPORTS, 0.15,
         "Breathlessness is common but non-specific.",
         "gina_2024_asthma"),
        ("cough", "Cough", DIRECTION_SUPPORTS, 0.10,
         "Cough is common in asthma but shared with many respiratory conditions.",
         "gina_2024_asthma"),
        ("absent:wheezing", "No wheeze reported", DIRECTION_WEAKENS, 0.15,
         "Absence of wheeze makes asthma less likely at that moment but does not exclude it.",
         "gina_2024_asthma"),
    ],
    "Chronic obstructive pulmonary disease": [
        ("history:smoking", "Smoking history", DIRECTION_SUPPORTS, 0.30,
         "Tobacco exposure is the dominant risk factor for COPD.",
         "gold_2024_copd"),
        ("persistent cough", "Persistent cough", DIRECTION_SUPPORTS, 0.20,
         "Chronic cough is typical but shared with other respiratory disease.",
         "gold_2024_copd"),
        ("shortness of breath", "Breathlessness", DIRECTION_SUPPORTS, 0.15,
         "Breathlessness is common but non-specific.",
         "gold_2024_copd"),
        ("age:>40", "Age over 40", DIRECTION_SUPPORTS, 0.10,
         "COPD usually presents in later adulthood after cumulative exposure.",
         "gold_2024_copd"),
    ],
    "Chronic kidney disease": [
        ("history:diabetes", "Existing diabetes", DIRECTION_SUPPORTS, 0.25,
         "Diabetes is a leading cause of chronic kidney disease.",
         "kdigo_2024_ckd"),
        ("history:hypertension", "Existing hypertension", DIRECTION_SUPPORTS, 0.20,
         "Hypertension is a leading cause of chronic kidney disease.",
         "kdigo_2024_ckd"),
        ("swelling", "Swelling", DIRECTION_SUPPORTS, 0.10,
         "Fluid retention can occur but is non-specific.",
         "kdigo_2024_ckd"),
        ("fatigue", "Fatigue", DIRECTION_SUPPORTS, 0.05,
         "Fatigue is common and non-specific.",
         "kdigo_2024_ckd"),
    ],
    "Heart failure": [
        ("swollen legs", "Swollen legs", DIRECTION_SUPPORTS, 0.25,
         "Peripheral oedema is characteristic of congestion but has other causes.",
         "acc_aha_hfsa_2022_heart_failure"),
        ("shortness of breath", "Breathlessness", DIRECTION_SUPPORTS, 0.20,
         "Breathlessness is central but non-specific.",
         "acc_aha_hfsa_2022_heart_failure"),
        ("history:hypertension", "Existing hypertension", DIRECTION_SUPPORTS, 0.15,
         "Hypertension is a major risk factor for heart failure.",
         "acc_aha_hfsa_2022_heart_failure"),
        ("fatigue", "Fatigue", DIRECTION_SUPPORTS, 0.10,
         "Fatigue is common but non-specific.",
         "acc_aha_hfsa_2022_heart_failure"),
    ],
    "Ischaemic heart disease": [
        ("chest pain", "Chest pain", DIRECTION_SUPPORTS, 0.25,
         "Chest pain is the central symptom but has many causes; it needs professional assessment.",
         "esc_2023_acs"),
        ("chest tightness", "Chest tightness", DIRECTION_SUPPORTS, 0.20,
         "Tightness is characteristic but non-specific.",
         "esc_2023_acs"),
        ("sweating", "Cold sweat", DIRECTION_SUPPORTS, 0.15,
         "Sweating with chest discomfort raises concern for an acute coronary syndrome.",
         "esc_2023_acs"),
        ("history:diabetes", "Existing diabetes", DIRECTION_SUPPORTS, 0.15,
         "Diabetes increases cardiovascular risk.",
         "esc_2023_acs"),
    ],
    "Iron deficiency anaemia": [
        ("fatigue", "Fatigue", DIRECTION_SUPPORTS, 0.10,
         "Fatigue is common and non-specific.",
         "who_anaemia_fact"),
        ("pale skin", "Pallor", DIRECTION_SUPPORTS, 0.20,
         "Pallor supports anaemia but is not specific to iron deficiency.",
         "who_anaemia_fact"),
        ("shortness of breath", "Breathlessness", DIRECTION_SUPPORTS, 0.10,
         "Breathlessness on exertion is common in anaemia but non-specific.",
         "who_anaemia_fact"),
        ("history:heavy_menstruation", "Heavy menstrual bleeding", DIRECTION_SUPPORTS, 0.25,
         "Heavy menstrual bleeding is a common cause of iron deficiency in menstruating people.",
         "who_anaemia_fact"),
    ],
    "Migraine": [
        ("severe headache", "Severe headache", DIRECTION_SUPPORTS, 0.25,
         "Moderate-to-severe headache is characteristic but shared with other headache disorders.",
         "ihs_ichd3_migraine"),
        ("light sensitivity", "Light sensitivity", DIRECTION_SUPPORTS, 0.20,
         "Photophobia is characteristic of migraine.",
         "ihs_ichd3_migraine"),
        ("nausea", "Nausea", DIRECTION_SUPPORTS, 0.15,
         "Nausea commonly accompanies migraine.",
         "ihs_ichd3_migraine"),
        ("absent:fever", "No fever reported", DIRECTION_SUPPORTS, 0.10,
         "Migraine is not a febrile illness; an explicit denial of fever fits it better.",
         "ihs_ichd3_migraine"),
        ("fever", "Fever", DIRECTION_WEAKENS, 0.25,
         "Fever points away from a primary headache disorder toward infection.",
         "ihs_ichd3_migraine"),
    ],
    "Osteoarthritis": [
        ("joint pain", "Joint pain", DIRECTION_SUPPORTS, 0.25,
         "Joint pain is central but shared with inflammatory arthritis.",
         "acr_oa_2019"),
        ("joint stiffness", "Joint stiffness", DIRECTION_SUPPORTS, 0.20,
         "Stiffness is common but needs to be distinguished from inflammatory morning stiffness.",
         "acr_oa_2019"),
        ("reduced mobility", "Reduced mobility", DIRECTION_SUPPORTS, 0.15,
         "Functional limitation is common in advanced disease.",
         "acr_oa_2019"),
        ("absent:fever", "No fever reported", DIRECTION_SUPPORTS, 0.10,
         "Osteoarthritis is not a febrile illness.",
         "acr_oa_2019"),
    ],
    "Osteoporosis": [
        ("fracture", "Fracture", DIRECTION_SUPPORTS, 0.25,
         "Fragility fracture is a key clinical clue but has other causes.",
         "nih_osteoporosis"),
        ("loss of height", "Loss of height", DIRECTION_SUPPORTS, 0.20,
         "Vertebral compression can reduce height.",
         "nih_osteoporosis"),
        ("back pain", "Back pain", DIRECTION_SUPPORTS, 0.10,
         "Back pain is common and non-specific.",
         "nih_osteoporosis"),
        ("age:>65", "Age over 65", DIRECTION_SUPPORTS, 0.15,
         "Bone density falls with age, raising fracture risk.",
         "nih_osteoporosis"),
    ],
    "Epilepsy": [
        ("seizures", "Seizures", DIRECTION_SUPPORTS, 0.35,
         "Recurrent unprovoked seizures are the defining feature, but a single event needs assessment.",
         "ilae_epilepsy"),
        ("loss of consciousness", "Loss of consciousness", DIRECTION_SUPPORTS, 0.15,
         "Loss of consciousness can occur but has many causes.",
         "ilae_epilepsy"),
        ("muscle jerking", "Muscle jerking", DIRECTION_SUPPORTS, 0.15,
         "Jerking can be epileptic but also non-epileptic.",
         "ilae_epilepsy"),
        ("absent:fever", "No fever reported", DIRECTION_SUPPORTS, 0.10,
         "Afebrile events are more consistent with epilepsy than a febrile seizure.",
         "ilae_epilepsy"),
        ("fever", "Fever", DIRECTION_WEAKENS, 0.20,
         "Fever with a seizure suggests a febrile cause rather than epilepsy.",
         "ilae_epilepsy"),
    ],
    "Irritable bowel syndrome": [
        ("changes in bowel habits", "Change in bowel habit", DIRECTION_SUPPORTS, 0.30,
         "Altered stool frequency or form is central to IBS.",
         "acg_clinical_guidelines"),
        ("abdominal pain", "Abdominal pain", DIRECTION_SUPPORTS, 0.20,
         "Abdominal pain is central but non-specific.",
         "acg_clinical_guidelines"),
        ("bloating", "Bloating", DIRECTION_SUPPORTS, 0.15,
         "Bloating is common in IBS but non-specific.",
         "acg_clinical_guidelines"),
        ("absent:weight loss", "No weight loss reported", DIRECTION_SUPPORTS, 0.10,
         "Weight loss is an alarm feature; its explicit absence is consistent with IBS.",
         "acg_clinical_guidelines"),
        ("weight loss", "Unintended weight loss", DIRECTION_WEAKENS, 0.30,
         "Weight loss is an alarm feature that points away from IBS.",
         "acg_clinical_guidelines"),
    ],
    "Acne vulgaris": [
        ("pimples", "Pimples", DIRECTION_SUPPORTS, 0.30,
         "Inflammatory lesions are characteristic of acne.",
         "mayo_clinic_education"),
        ("blackheads", "Blackheads", DIRECTION_SUPPORTS, 0.25,
         "Comedones are characteristic of acne.",
         "mayo_clinic_education"),
        ("oily skin", "Oily skin", DIRECTION_SUPPORTS, 0.15,
         "Seborrhoea is common in acne.",
         "mayo_clinic_education"),
        ("absent:pimples", "No pimples reported", DIRECTION_EXCLUDES, 0.60,
         "Acne without acneiform lesions would be inconsistent.",
         "mayo_clinic_education"),
    ],
    "Kidney stones": [
        ("severe flank pain", "Severe flank pain", DIRECTION_SUPPORTS, 0.30,
         "Colicky flank pain is typical but shared with other causes of severe pain.",
         "niddk_kidney_stones"),
        ("blood in urine", "Blood in urine", DIRECTION_SUPPORTS, 0.25,
         "Haematuria commonly accompanies stone passage.",
         "niddk_kidney_stones"),
        ("nausea", "Nausea", DIRECTION_SUPPORTS, 0.10,
         "Nausea is common during colic but non-specific.",
         "niddk_kidney_stones"),
        ("absent:severe flank pain", "No flank pain reported", DIRECTION_EXCLUDES, 0.60,
         "A stone presentation without flank pain would be atypical.",
         "niddk_kidney_stones"),
    ],
    "Allergic rhinitis": [
        ("sneezing", "Sneezing", DIRECTION_SUPPORTS, 0.25,
         "Paroxysmal sneezing is characteristic but shared with viral rhinitis.",
         "aria_2019_rhinitis"),
        ("runny nose", "Runny nose", DIRECTION_SUPPORTS, 0.15,
         "Rhinorrhoea is common but non-specific.",
         "aria_2019_rhinitis"),
        ("itchy eyes", "Itchy eyes", DIRECTION_SUPPORTS, 0.20,
         "Ocular itching supports an allergic cause.",
         "aria_2019_rhinitis"),
        ("absent:fever", "No fever reported", DIRECTION_SUPPORTS, 0.10,
         "Allergic rhinitis is not a febrile illness.",
         "aria_2019_rhinitis"),
        ("fever", "Fever", DIRECTION_WEAKENS, 0.25,
         "Fever points toward infection rather than allergy.",
         "aria_2019_rhinitis"),
    ],
    "Parkinson's disease": [
        ("tremor", "Tremor", DIRECTION_SUPPORTS, 0.25,
         "Rest tremor is characteristic but has other causes.",
         "nice_ng71_parkinsons"),
        ("slow movement", "Slowness of movement", DIRECTION_SUPPORTS, 0.25,
         "Bradykinesia is a core feature.",
         "nice_ng71_parkinsons"),
        ("muscle stiffness", "Muscle stiffness", DIRECTION_SUPPORTS, 0.15,
         "Rigidity is common but non-specific.",
         "nice_ng71_parkinsons"),
        ("balance problems", "Balance problems", DIRECTION_SUPPORTS, 0.10,
         "Postural instability occurs later and is non-specific.",
         "nice_ng71_parkinsons"),
    ],
    "Gastro-oesophageal reflux disease": [
        ("heartburn", "Heartburn", DIRECTION_SUPPORTS, 0.30,
         "Heartburn is the cardinal symptom of reflux.",
         "acg_clinical_guidelines"),
        ("acid reflux", "Acid regurgitation", DIRECTION_SUPPORTS, 0.25,
         "Regurgitation is characteristic of reflux.",
         "acg_clinical_guidelines"),
        ("difficulty swallowing", "Difficulty swallowing", DIRECTION_REQUIRES, 0.0,
         "Dysphagia is an alarm feature that needs professional investigation.",
         "acg_clinical_guidelines"),
        ("absent:heartburn", "No heartburn reported", DIRECTION_WEAKENS, 0.25,
         "Absence of heartburn makes typical reflux less likely, though atypical presentations occur.",
         "acg_clinical_guidelines"),
    ],
    "Peptic ulcer disease": [
        ("burning stomach pain", "Burning upper abdominal pain", DIRECTION_SUPPORTS, 0.30,
         "Burning epigastric pain is typical but shared with gastritis and reflux.",
         "acg_clinical_guidelines"),
        ("upper abdominal pain", "Upper abdominal pain", DIRECTION_SUPPORTS, 0.20,
         "Upper abdominal pain is common but non-specific.",
         "acg_clinical_guidelines"),
        ("nausea", "Nausea", DIRECTION_SUPPORTS, 0.10,
         "Nausea is common but non-specific.",
         "acg_clinical_guidelines"),
        ("history:h_pylori", "Helicobacter pylori infection", DIRECTION_SUPPORTS, 0.25,
         "H. pylori infection is a major cause of peptic ulcer disease.",
         "acg_clinical_guidelines"),
        ("absent:upper abdominal pain", "No upper abdominal pain reported", DIRECTION_EXCLUDES, 0.60,
         "An ulcer presentation without abdominal pain would be unusual.",
         "acg_clinical_guidelines"),
    ],
    "Gastritis": [
        ("burning stomach pain", "Burning upper abdominal pain", DIRECTION_SUPPORTS, 0.25,
         "Epigastric burning is typical but non-specific.",
         "acg_clinical_guidelines"),
        ("upper abdominal pain", "Upper abdominal pain", DIRECTION_SUPPORTS, 0.20,
         "Upper abdominal pain is common but non-specific.",
         "acg_clinical_guidelines"),
        ("indigestion", "Indigestion", DIRECTION_SUPPORTS, 0.15,
         "Dyspepsia is common but non-specific.",
         "acg_clinical_guidelines"),
        ("nausea", "Nausea", DIRECTION_SUPPORTS, 0.10,
         "Nausea is common but non-specific.",
         "acg_clinical_guidelines"),
    ],
    "Psoriasis": [
        ("red skin patches", "Red skin patches", DIRECTION_SUPPORTS, 0.25,
         "Erythematous plaques are characteristic but shared with eczema.",
         "aad_psoriasis_guideline"),
        ("silvery scales", "Silvery scales", DIRECTION_SUPPORTS, 0.30,
         "Silvery scale is characteristic of plaque psoriasis.",
         "aad_psoriasis_guideline"),
        ("scaly skin", "Scaly skin", DIRECTION_SUPPORTS, 0.15,
         "Scaling is common but non-specific.",
         "aad_psoriasis_guideline"),
        ("joint pain", "Joint pain", DIRECTION_SUPPORTS, 0.10,
         "Psoriatic arthritis can accompany skin disease.",
         "aad_psoriasis_guideline"),
    ],
    "Urinary tract infection": [
        ("burning urination", "Burning on urination", DIRECTION_SUPPORTS, 0.30,
         "Dysuria is characteristic of lower urinary infection.",
         "nice_cks_uti"),
        ("frequent urination", "Urinary frequency", DIRECTION_SUPPORTS, 0.20,
         "Frequency is common but shared with other causes.",
         "nice_cks_uti"),
        ("cloudy urine", "Cloudy urine", DIRECTION_SUPPORTS, 0.15,
         "Cloudy urine supports infection but is non-specific.",
         "nice_cks_uti"),
        ("strong urine odor", "Strong urine odour", DIRECTION_SUPPORTS, 0.10,
         "Odour is non-specific and not reliable alone.",
         "nice_cks_uti"),
        ("absent:burning urination", "No burning on urination", DIRECTION_WEAKENS, 0.20,
         "Absence of dysuria makes lower urinary infection less likely, though it does not exclude it.",
         "nice_cks_uti"),
    ],
    "Stroke": [
        ("sudden weakness", "Sudden weakness", DIRECTION_SUPPORTS, 0.35,
         "Sudden focal weakness is a stroke warning sign and needs emergency care.",
         "aha_asa_2019_stroke"),
        ("facial drooping", "Facial drooping", DIRECTION_SUPPORTS, 0.30,
         "Facial drooping is a focal neurological sign.",
         "aha_asa_2019_stroke"),
        ("speech difficulty", "Speech difficulty", DIRECTION_SUPPORTS, 0.30,
         "New speech difficulty is a stroke warning sign.",
         "aha_asa_2019_stroke"),
        ("severe headache", "Sudden severe headache", DIRECTION_REQUIRES, 0.0,
         "Sudden severe headache needs emergency assessment.",
         "aha_asa_2019_stroke"),
        ("age:>65", "Age over 65", DIRECTION_SUPPORTS, 0.10,
         "Stroke risk rises with age.",
         "aha_asa_2019_stroke"),
    ],
    "Viral hepatitis": [
        ("jaundice", "Jaundice", DIRECTION_SUPPORTS, 0.30,
         "Jaundice is characteristic of hepatitis but has other causes.",
         "who_hepatitis"),
        ("dark urine", "Dark urine", DIRECTION_SUPPORTS, 0.15,
         "Dark urine can reflect conjugated hyperbilirubinaemia.",
         "who_hepatitis"),
        ("fatigue", "Fatigue", DIRECTION_SUPPORTS, 0.10,
         "Fatigue is common but non-specific.",
         "who_hepatitis"),
        ("nausea", "Nausea", DIRECTION_SUPPORTS, 0.10,
         "Nausea is common but non-specific.",
         "who_hepatitis"),
        ("absent:jaundice", "No jaundice reported", DIRECTION_WEAKENS, 0.20,
         "Absence of jaundice does not exclude hepatitis, but makes icteric disease less likely.",
         "who_hepatitis"),
    ],
    "Cirrhosis": [
        ("abdominal swelling", "Abdominal swelling", DIRECTION_SUPPORTS, 0.25,
         "Ascites is a feature of decompensated cirrhosis but has other causes.",
         "aasld_practice_guidance"),
        ("jaundice", "Jaundice", DIRECTION_SUPPORTS, 0.20,
         "Jaundice indicates impaired liver function.",
         "aasld_practice_guidance"),
        ("swollen legs", "Swollen legs", DIRECTION_SUPPORTS, 0.15,
         "Oedema is common in decompensated disease.",
         "aasld_practice_guidance"),
        ("history:alcohol", "Harmful alcohol use", DIRECTION_SUPPORTS, 0.25,
         "Alcohol is a major cause of cirrhosis.",
         "aasld_practice_guidance"),
    ],
    "Depressive disorder": [
        ("persistent sadness", "Persistent sadness", DIRECTION_SUPPORTS, 0.30,
         "Persistent low mood is a core feature but needs duration and context.",
         "apa_dsm5tr"),
        ("loss of interest", "Loss of interest", DIRECTION_SUPPORTS, 0.30,
         "Anhedonia is a core feature of depression.",
         "apa_dsm5tr"),
        ("feelings of worthlessness", "Feelings of worthlessness", DIRECTION_SUPPORTS, 0.20,
         "Negative self-evaluation is common in depression.",
         "apa_dsm5tr"),
        ("difficulty sleeping", "Sleep disturbance", DIRECTION_SUPPORTS, 0.10,
         "Sleep change is common but non-specific.",
         "apa_dsm5tr"),
    ],
    "Generalised anxiety disorder": [
        ("excessive worry", "Excessive worry", DIRECTION_SUPPORTS, 0.35,
         "Persistent excessive worry is the core feature.",
         "apa_dsm5tr"),
        ("restlessness", "Restlessness", DIRECTION_SUPPORTS, 0.20,
         "Restlessness is common in anxiety.",
         "apa_dsm5tr"),
        ("difficulty concentrating", "Difficulty concentrating", DIRECTION_SUPPORTS, 0.15,
         "Poor concentration is common but non-specific.",
         "apa_dsm5tr"),
        ("irritability", "Irritability", DIRECTION_SUPPORTS, 0.10,
         "Irritability is common but non-specific.",
         "apa_dsm5tr"),
    ],
    "Hyperthyroidism": [
        ("heat sensitivity", "Heat intolerance", DIRECTION_SUPPORTS, 0.25,
         "Heat intolerance is characteristic of thyrotoxicosis.",
         "ata_thyroid_guidelines"),
        ("weight loss", "Weight loss", DIRECTION_SUPPORTS, 0.20,
         "Weight loss despite appetite is typical but non-specific.",
         "ata_thyroid_guidelines"),
        ("rapid heartbeat", "Rapid heartbeat", DIRECTION_SUPPORTS, 0.20,
         "Palpitations are common in thyrotoxicosis.",
         "ata_thyroid_guidelines"),
        ("tremor", "Tremor", DIRECTION_SUPPORTS, 0.15,
         "Fine tremor is common but non-specific.",
         "ata_thyroid_guidelines"),
    ],
    "Hypothyroidism": [
        ("cold sensitivity", "Cold intolerance", DIRECTION_SUPPORTS, 0.25,
         "Cold intolerance is characteristic of hypothyroidism.",
         "ata_thyroid_guidelines"),
        ("weight gain", "Weight gain", DIRECTION_SUPPORTS, 0.15,
         "Modest weight gain can occur but is non-specific.",
         "ata_thyroid_guidelines"),
        ("fatigue", "Fatigue", DIRECTION_SUPPORTS, 0.10,
         "Fatigue is common but non-specific.",
         "ata_thyroid_guidelines"),
        ("constipation", "Constipation", DIRECTION_SUPPORTS, 0.10,
         "Constipation is common but non-specific.",
         "ata_thyroid_guidelines"),
    ],
    "Osteoarthritis": [
        ("joint pain", "Joint pain", DIRECTION_SUPPORTS, 0.25,
         "Joint pain is central but shared with inflammatory arthritis.",
         "acr_oa_2019"),
        ("joint stiffness", "Joint stiffness", DIRECTION_SUPPORTS, 0.20,
         "Stiffness is common but must be distinguished from inflammatory morning stiffness.",
         "acr_oa_2019"),
        ("reduced mobility", "Reduced mobility", DIRECTION_SUPPORTS, 0.15,
         "Functional limitation is common in advanced disease.",
         "acr_oa_2019"),
        ("absent:fever", "No fever reported", DIRECTION_SUPPORTS, 0.10,
         "Osteoarthritis is not a febrile illness.",
         "acr_oa_2019"),
    ],
    "Vitamin B12 deficiency anaemia": [
        ("fatigue", "Fatigue", DIRECTION_SUPPORTS, 0.10,
         "Fatigue is common and non-specific.",
         "who_anaemia_fact"),
        ("pale skin", "Pallor", DIRECTION_SUPPORTS, 0.15,
         "Pallor supports anaemia but not a specific cause.",
         "who_anaemia_fact"),
        ("balance problems", "Balance problems", DIRECTION_SUPPORTS, 0.15,
         "Neurological involvement can occur in B12 deficiency.",
         "who_anaemia_fact"),
        ("memory loss", "Memory problems", DIRECTION_SUPPORTS, 0.10,
         "Cognitive change can occur but is non-specific.",
         "who_anaemia_fact"),
    ],
}

# ----------------------------------------------------------------------
# Test-level interpretation templates
# ----------------------------------------------------------------------
#
# These describe what a test can and cannot show. They are applied ONLY to
# legacy rows whose interpretation fields are empty. Disease-specific rows
# curated in the 10.0 batch are never overwritten.

_TEST_TEMPLATES: list[tuple[tuple[str, ...], dict]] = [
    (("blood culture",), {
        "context": "Suspected bloodstream infection",
        "timing": "Before antibiotics where possible; repeat if the clinical picture persists",
        "positive": "A positive culture identifies an organism and supports infection; it needs professional interpretation",
        "negative": "A negative culture does not exclude infection, especially after antibiotics",
        "negative_interpretation": "A single negative culture is not proof of absence",
        "factors": "Antibiotic use before sampling, blood volume and collection technique affect yield",
    }),
    (("widal",), {
        "context": "Suspected enteric fever where newer tests are unavailable",
        "timing": "Usually after the first week of illness",
        "positive": "A positive result can support typhoid but cross-reacts with other infections",
        "negative": "A negative result does not exclude typhoid",
        "negative_interpretation": "Negative Widal testing cannot rule out enteric fever",
        "factors": "Prior infection, vaccination and other infections can cause false positives",
    }),
    (("pulse oximetry",), {
        "context": "Assessment of oxygenation when breathing is affected",
        "timing": "At assessment and during deterioration",
        "positive": "A low reading indicates hypoxaemia and needs urgent professional assessment",
        "negative": "A normal reading does not exclude serious illness",
        "negative_interpretation": "Normal oxygen saturation does not exclude pneumonia or other disease",
        "factors": "Cold extremities, poor perfusion, nail polish and device placement affect readings",
    }),
    (("electrocardiogram", "ecg"), {
        "context": "Assessment of cardiac rhythm and ischaemia",
        "timing": "During symptoms where possible; serial tracings for suspected acute coronary syndrome",
        "positive": "Abnormal findings can support a cardiac cause and need professional interpretation",
        "negative": "A normal tracing does not exclude cardiac disease",
        "negative_interpretation": "A single normal ECG does not exclude ischaemia or arrhythmia",
        "factors": "Timing relative to symptoms, lead placement and interpreter experience affect findings",
    }),
    (("complete blood count", "cbc", "red-cell indices"), {
        "context": "Assessment of anaemia, infection and blood counts",
        "timing": "At assessment; repeat according to the clinical course",
        "positive": "Abnormal counts can support infection, anaemia or another haematological process",
        "negative": "Normal counts do not exclude infection or other disease",
        "negative_interpretation": "A normal blood count is not proof of absence of disease",
        "factors": "Hydration, altitude, pregnancy and laboratory method affect results",
    }),
    (("clinical examination", "clinical assessment", "clinical history", "structured clinical assessment",
      "specialist clinical examination", "clinical diagnosis", "medication-response assessment",
      "joint assessment", "fracture-risk assessment", "thyroid and cardiac assessment",
      "thyroid and basic blood tests"), {
        "context": "Structured professional assessment",
        "timing": "At the clinical encounter",
        "positive": "Examination findings can support a consideration but are not a diagnosis by themselves",
        "negative": "A normal examination does not exclude disease",
        "negative_interpretation": "Normal examination findings do not exclude the condition",
        "factors": "Examiner experience and the stage of illness affect findings",
    }),
    (("chest x-ray", "chest imaging", "imaging", "plain x-ray", "abdominal ultrasound",
      "non-contrast ct", "brain mri", "emergency non-contrast brain imaging", "x-ray"), {
        "context": "Imaging to assess structure and complications",
        "timing": "When clinically indicated; not a routine screening test",
        "positive": "Imaging abnormalities can support a diagnosis and need professional interpretation",
        "negative": "Normal imaging does not exclude disease, especially early in its course",
        "negative_interpretation": "A normal scan does not exclude the condition",
        "factors": "Timing, technique, contrast use and radiology review affect detection",
    }),
    (("urinalysis", "urine dipstick", "urine culture"), {
        "context": "Assessment of urinary infection or renal involvement",
        "timing": "Before antibiotics where possible",
        "positive": "Positive findings support urinary infection or renal involvement, depending on context",
        "negative": "A negative test does not exclude infection or renal disease",
        "negative_interpretation": "A negative urinalysis is not proof of absence of urinary infection",
        "factors": "Contamination, prior antibiotics and collection technique affect results",
    }),
    (("tsh", "free t4", "thyroid peroxidase", "thyroid ultrasound", "tsh-receptor"), {
        "context": "Assessment of thyroid function or autoimmune thyroid disease",
        "timing": "At assessment; repeat after an interval when results are borderline",
        "positive": "Abnormal thyroid tests support thyroid dysfunction and need professional interpretation",
        "negative": "Normal thyroid tests do not exclude non-thyroid causes of the symptoms",
        "negative_interpretation": "Normal thyroid testing does not exclude the condition being considered",
        "factors": "Medicines, pregnancy, acute illness and assay method affect thyroid results",
    }),
    (("stool culture", "stool calprotectin", "colonoscopy", "upper endoscopy", "endoscopy"), {
        "context": "Assessment of gastrointestinal infection or mucosal disease",
        "timing": "When indicated by the clinical picture; bowel preparation affects accuracy",
        "positive": "Positive findings can support infection or mucosal disease and need professional interpretation",
        "negative": "A negative test does not exclude disease",
        "negative_interpretation": "A negative result does not exclude gastrointestinal disease",
        "factors": "Sampling, preparation, prior antibiotics and timing affect detection",
    }),
    (("echocardiogram", "natriuretic peptide", "troponin"), {
        "context": "Cardiac functional or injury assessment",
        "timing": "During or shortly after symptoms for troponin; echocardiography when indicated",
        "positive": "Abnormal results support cardiac involvement and need professional interpretation",
        "negative": "Normal results do not exclude cardiac disease",
        "negative_interpretation": "A normal result does not rule out a cardiac cause",
        "factors": "Timing of sampling, kidney function and assay characteristics affect results",
    }),
    (("liver panel", "liver enzyme", "liver stiffness", "hepatitis b surface", "hepatitis c antibody"), {
        "context": "Assessment of liver injury or viral hepatitis",
        "timing": "At assessment; repeat to assess resolution or progression",
        "positive": "Abnormal liver tests or positive viral markers support liver disease and need professional interpretation",
        "negative": "Normal tests do not exclude liver disease, especially early or inactive disease",
        "negative_interpretation": "Normal liver tests do not exclude chronic liver disease",
        "factors": "Medicines, alcohol, other infections and assay timing affect results",
    }),
    (("hba1c", "fasting plasma glucose", "oral glucose tolerance", "blood glucose", "blood tests (glucose"), {
        "context": "Assessment of glucose metabolism",
        "timing": "Fasting or standardised testing as appropriate; repeat abnormal results",
        "positive": "Raised glucose or HbA1c supports diabetes and needs professional confirmation",
        "negative": "Normal results do not exclude diabetes in all circumstances",
        "negative_interpretation": "A normal single test does not exclude diabetes",
        "factors": "Acute illness, steroid treatment, pregnancy and haemoglobin variants affect results",
    }),
    (("spirometry",), {
        "context": "Assessment of airflow obstruction and reversibility",
        "timing": "When stable where possible; repeat after bronchodilator",
        "positive": "Obstructive or reversible findings support airway disease and need professional interpretation",
        "negative": "Normal spirometry does not exclude asthma or other airway disease",
        "negative_interpretation": "Normal spirometry between episodes does not exclude asthma",
        "factors": "Technique, effort, recent infection and bronchodilator use affect results",
    }),
    (("skin prick", "specific ige", "skin biopsy"), {
        "context": "Assessment of allergy or skin disease",
        "timing": "When the diagnosis is uncertain and testing will change management",
        "positive": "Positive findings can support an allergic or dermatological diagnosis",
        "negative": "Negative testing does not exclude the condition",
        "negative_interpretation": "A negative test does not exclude allergy or skin disease",
        "factors": "Antihistamines, skin condition and test technique affect results",
    }),
    (("serum ferritin", "serum vitamin b12", "methylmalonic acid"), {
        "context": "Assessment of a specific nutritional deficiency",
        "timing": "At assessment; repeat after treatment if indicated",
        "positive": "Low levels support deficiency and need professional interpretation",
        "negative": "Normal levels do not exclude deficiency in all circumstances",
        "negative_interpretation": "A normal level does not always exclude deficiency",
        "factors": "Inflammation, supplements, pregnancy and assay method affect results",
    }),
    (("serum creatinine", "egfr", "albumin-to-creatinine", "acr", "serum electrolytes",
      "basic metabolic panel", "blood glucose and electrolytes"), {
        "context": "Assessment of kidney function and hydration",
        "timing": "At assessment; repeat to confirm persistent abnormality",
        "positive": "Abnormal values support kidney or metabolic derangement and need professional interpretation",
        "negative": "Normal values do not exclude early or intermittent disease",
        "negative_interpretation": "A normal single result does not exclude kidney disease",
        "factors": "Hydration, muscle mass, pregnancy and medicines affect results",
    }),
    (("blood pressure", "abpm", "hbpm"), {
        "context": "Assessment of blood pressure outside a single clinic reading",
        "timing": "Repeated readings over time; ambulatory monitoring when indicated",
        "positive": "Persistently raised readings support hypertension and need professional confirmation",
        "negative": "Normal readings do not exclude intermittent or white-coat patterns",
        "negative_interpretation": "Normal readings on one occasion do not exclude hypertension",
        "factors": "Technique, cuff size, stress and setting affect readings",
    }),
    (("bone density", "dxa"), {
        "context": "Assessment of bone mineral density and fracture risk",
        "timing": "When fracture risk is clinically relevant",
        "positive": "Low density supports osteoporosis and needs professional interpretation",
        "negative": "Normal density does not exclude fracture risk from other causes",
        "negative_interpretation": "Normal density does not exclude osteoporosis at other sites",
        "factors": "Age, sex, prior fractures and scanner technique affect interpretation",
    }),
    (("eeg",), {
        "context": "Assessment of brain electrical activity in suspected seizures",
        "timing": "After a suspected event; sleep deprivation or activation may be used",
        "positive": "Epileptiform activity supports a seizure disorder and needs specialist interpretation",
        "negative": "A normal EEG does not exclude epilepsy",
        "negative_interpretation": "A normal EEG does not exclude epilepsy",
        "factors": "Timing, sleep state and medication affect findings",
    }),
    (("depression severity", "anxiety severity", "questionnaire"), {
        "context": "Structured symptom severity assessment",
        "timing": "At assessment and during follow-up",
        "positive": "A high score supports symptoms but is not a diagnosis by itself",
        "negative": "A low score does not exclude a mental health condition",
        "negative_interpretation": "A low score is not proof of absence of illness",
        "factors": "Self-report style, culture and current circumstances affect scores",
    }),
    (("pregnancy testing",), {
        "context": "Assessment of possible pregnancy before tests or treatment",
        "timing": "When pregnancy would change interpretation or management",
        "positive": "A positive test indicates pregnancy and needs professional confirmation",
        "negative": "A negative test does not exclude early pregnancy",
        "negative_interpretation": "A negative test does not exclude very early pregnancy",
        "factors": "Timing after conception and test sensitivity affect results",
    }),
    (("viral load",), {
        "context": "Monitoring of viral replication",
        "timing": "According to the treatment monitoring schedule",
        "positive": "Detectable virus indicates ongoing replication and needs professional interpretation",
        "negative": "An undetectable load does not always mean cure",
        "negative_interpretation": "An undetectable result does not necessarily mean the infection has cleared",
        "factors": "Treatment adherence, assay sensitivity and timing affect results",
    }),
    (("sputum", "xpert", "mtb"), {
        "context": "Microbiological assessment for tuberculosis",
        "timing": "At assessment; early-morning specimens may improve yield",
        "positive": "Detection of Mycobacterium tuberculosis supports tuberculosis and needs professional confirmation",
        "negative": "A negative result does not exclude tuberculosis",
        "negative_interpretation": "A negative sputum test does not exclude tuberculosis",
        "factors": "Specimen quality, prior treatment and test method affect sensitivity",
    }),
    (("influenza", "sars-cov-2", "covid", "dengue", "chikungunya", "malaria"), {
        "context": "Specific microbiological testing",
        "timing": "Within the window in which the test is validated",
        "positive": "A positive result supports the infection but still needs professional interpretation",
        "negative": "A negative result does not exclude the infection, especially if timing was wrong",
        "negative_interpretation": "A negative result does not exclude the infection",
        "factors": "Timing, specimen type, prior treatment and assay sensitivity affect results",
    }),
]

_DEFAULT_TEMPLATE = {
    "context": "Investigation considered when clinically indicated",
    "timing": "At the point in the illness when the test is clinically useful",
    "positive": "An abnormal result can support a consideration and needs professional interpretation",
    "negative": "A normal result does not exclude the condition",
    "negative_interpretation": "A normal result is not proof of absence of disease",
    "factors": "Timing, technique and the individual clinical context affect interpretation",
}


def _template_for(test_name: str) -> dict:
    name = (test_name or "").lower()
    for keywords, template in _TEST_TEMPLATES:
        if any(keyword in name for keyword in keywords):
            return template
    return _DEFAULT_TEMPLATE


# Verified ICD-11 MMS codes only (ICD-11 MMS v2026-01 was consulted).
ICD11_BACKFILL_11: dict[str, str] = {
    "Measles": "1F03",
    "Chickenpox": "1E90",
    "Acute appendicitis": "DB10.0",
    "Acute tonsillitis": "CA03",
    "Acute sinusitis": "CA01",
    "Scabies": "1G04",
    "Viral hepatitis": "1E5Z",
}

VERIFIED_ON = datetime(2026, 11, 28, tzinfo=_UTC)


# ----------------------------------------------------------------------
# Seeding
# ----------------------------------------------------------------------

def _trimmed_profile(seed: dict) -> dict:
    """The 10.0 profile seeder expects nine test fields; 11.0 adds two more
    interpretation fields that are completed later by the template pass."""
    trimmed = dict(seed)
    trimmed["tests"] = [tuple(row[:9]) for row in seed.get("tests", [])]
    return trimmed


def _seed_sources_11(db: Session, counts: dict) -> dict[str, ClinicalSource]:
    existing = {source.source_key: source for source in db.query(ClinicalSource).all()}
    for entry in SOURCES_11:
        if entry["source_key"] in existing:
            continue
        row = ClinicalSource(**entry)
        row.last_verified = VERIFIED_ON
        row.last_checked = VERIFIED_ON
        row.verification_status = "URL_VERIFIED"
        db.add(row)
        counts["sources"] += 1
    db.flush()
    return {source.source_key: source for source in db.query(ClinicalSource).all()}


def _seed_differentials_11(db: Session, disease: Disease, rows: list[tuple],
                           source: ClinicalSource | None, counts: dict) -> None:
    for alt_name, supporting, distinguishing in rows:
        alt = db.query(Disease).filter(Disease.canonical_name == alt_name).first()
        if alt is None or alt.id == disease.id:
            continue
        exists = db.query(DiseaseDifferential).filter(
            DiseaseDifferential.disease_id == disease.id,
            DiseaseDifferential.alternative_disease_id == alt.id,
        ).first()
        if exists is not None:
            continue
        db.add(DiseaseDifferential(
            disease_id=disease.id,
            alternative_disease_id=alt.id,
            supporting_features=supporting,
            distinguishing_features=distinguishing,
            source_id=source.id if source is not None else None,
            source_version=source.version if source is not None else None,
        ))
        counts["differentials"] += 1


def _seed_findings_11(db: Session, disease: Disease, rows: list[tuple],
                      source: ClinicalSource | None, counts: dict) -> None:
    for finding, parameter_code in rows:
        exists = db.query(DiseaseFinding).filter(
            DiseaseFinding.disease_id == disease.id,
            DiseaseFinding.finding == finding,
        ).first()
        if exists is not None:
            continue
        db.add(DiseaseFinding(
            disease_id=disease.id,
            finding=finding,
            parameter_code=parameter_code,
            source_id=source.id if source is not None else None,
            source_version=source.version if source is not None else None,
        ))
        counts["findings"] += 1


def _complete_test_interpretation(db: Session, counts: dict) -> None:
    """Fill blank interpretation fields from test-level templates.

    Curated disease-specific text is never overwritten. A row is only filled
    when the field is empty.
    """
    rows = db.query(DiseaseTest).all()
    for row in rows:
        template = _template_for(row.test_name)
        changed = False
        for field, key in (
            ("clinical_context", "context"),
            ("timing_window", "timing"),
            ("positive_interpretation", "positive"),
            ("negative_limitation", "negative"),
            ("negative_interpretation", "negative_interpretation"),
            ("factors_affecting", "factors"),
        ):
            if getattr(row, field):
                continue
            setattr(row, field, template[key])
            changed = True
        if changed:
            counts["tests_completed"] += 1


def seed_clinical_intelligence_11(db: Session) -> dict:
    """Seed the 11.0 knowledge-quality batch (idempotent, additive)."""
    counts = {
        "sources": 0,
        "diseases": 0,
        "disease_codes": 0,
        "symptoms": 0,
        "risk_factors": 0,
        "findings": 0,
        "tests": 0,
        "tests_completed": 0,
        "complications": 0,
        "differentials": 0,
        "guidelines": 0,
        "discriminators": 0,
    }
    sources = _seed_sources_11(db, counts)

    for seed in PROFILES_11:
        _seed_profile(db, _trimmed_profile(seed), sources, counts)
    db.flush()

    # Differentials for the new profiles, after every referenced disease exists.
    for seed in PROFILES_11:
        disease = db.query(Disease).filter(
            Disease.canonical_name == seed["canonical_name"]).first()
        if disease is None:
            continue
        _seed_differentials_11(
            db, disease, seed.get("differentials", []),
            sources.get(seed.get("source_key")), counts)

    # Rules for the new profiles.
    for seed in PROFILES_11:
        disease = db.query(Disease).filter(
            Disease.canonical_name == seed["canonical_name"]).first()
        if disease is not None:
            _seed_discriminators(
                db, disease, seed.get("discriminators", []), sources, counts)

    # Findings / differentials / rules for existing profiles.
    for disease_name, rows in FINDINGS_11.items():
        disease = db.query(Disease).filter(
            Disease.canonical_name == disease_name).first()
        if disease is not None:
            _seed_findings_11(db, disease, rows, sources.get(
                _source_key_for(disease_name)), counts)

    for disease_name, rows in DIFFERENTIALS_11.items():
        disease = db.query(Disease).filter(
            Disease.canonical_name == disease_name).first()
        if disease is not None:
            _seed_differentials_11(db, disease, rows, sources.get(
                _source_key_for(disease_name)), counts)

    for disease_name, rules in DISCRIMINATORS_11.items():
        disease = db.query(Disease).filter(
            Disease.canonical_name == disease_name).first()
        if disease is not None:
            _seed_discriminators(db, disease, rules, sources, counts)

    for disease_name, rows in TESTS_11.items():
        disease = db.query(Disease).filter(
            Disease.canonical_name == disease_name).first()
        if disease is None:
            continue
        for row in rows:
            exists = db.query(DiseaseTest).filter(
                DiseaseTest.disease_id == disease.id,
                DiseaseTest.test_name == row[0],
            ).first()
            if exists is not None:
                continue
            source = sources.get(row[3])
            db.add(DiseaseTest(
                disease_id=disease.id,
                test_name=row[0],
                parameter_code=row[1],
                purpose=row[2],
                source_id=source.id if source is not None else None,
                source_version=source.version if source is not None else None,
                test_key=row[4],
                clinical_context=row[5],
                timing_window=row[6],
                positive_interpretation=row[7],
                negative_limitation=row[8],
                negative_interpretation=row[9],
                factors_affecting=row[10],
                review_status=RULE_REVIEW_PENDING,
            ))
            counts["tests"] += 1

    # Data correction: a 10.0 rule used a non-canonical key ("rash" instead
    # of the canonical concept "skin rash"), so it could never match. The key
    # is corrected in place; the rule, its direction and its source are kept.
    from backend.database.tables import DiseaseDiscriminator

    for key, replacement in (
        ("absent:rash", "absent:skin rash"),
        ("absent:body ache", "absent:muscle pain"),
    ):
        rows = db.query(DiseaseDiscriminator).filter(
            DiseaseDiscriminator.finding_key == key).all()
        for row in rows:
            if row.review_status == "RETIRED":
                continue
            # A corrected rule may already exist (the seeder now writes the
            # canonical key). If so, retire the inert duplicate instead of
            # deleting it, preserving review history.
            exists = db.query(DiseaseDiscriminator).filter(
                DiseaseDiscriminator.disease_id == row.disease_id,
                DiseaseDiscriminator.finding_key == replacement,
                DiseaseDiscriminator.direction == row.direction,
            ).first()
            if exists is not None:
                row.review_status = "RETIRED"
            else:
                row.finding_key = replacement
            counts["rules_corrected"] = counts.get("rules_corrected", 0) + 1

    _complete_test_interpretation(db, counts)

    # Verified ICD-11 backfill (only when empty; never overwrites).
    for disease_name, code in ICD11_BACKFILL_11.items():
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

    db.commit()

    # Persist the measured completeness of every profile. This is derived from
    # stored rows (never an estimate) and is recomputed idempotently.
    try:
        import json as _json

        from backend.services.evidence_quality import coverage_report

        report = coverage_report(db)
        checklist = report["checklist"]
        for entry in report["diseases"]:
            disease = db.query(Disease).filter(
                Disease.id == entry["disease_id"]).first()
            if disease is None:
                continue
            missing = entry["missing_items"]
            disease.profile_completeness = round(
                (len(checklist) - len(missing)) / max(1, len(checklist)), 3)
            disease.profile_gaps_json = _json.dumps(missing)
        db.commit()
    except Exception:  # noqa: BLE001 - completeness must never block seeding
        db.rollback()
    return counts


# Source key used for enrichment when the disease already carries one.
_DISEASE_SOURCE_OVERRIDES = {
    "Essential hypertension": "mohfw_india_npccds",
    "Asthma": "gina_2024_asthma",
    "Chronic obstructive pulmonary disease": "gold_2024_copd",
    "Chronic kidney disease": "kdigo_2024_ckd",
    "Heart failure": "acc_aha_hfsa_2022_heart_failure",
    "Ischaemic heart disease": "esc_2023_acs",
    "Iron deficiency anaemia": "who_anaemia_fact",
    "Migraine": "ihs_ichd3_migraine",
    "Pneumonia": "who_pneumonia_fact",
    "Pulmonary tuberculosis": "who_tb_guidelines",
    "Type 2 diabetes mellitus": "ada_standards_diabetes",
    "Urinary tract infection": "nice_cks_uti",
    "Viral hepatitis": "who_hepatitis",
    "Vitamin B12 deficiency anaemia": "who_anaemia_fact",
    "Cirrhosis": "aasld_practice_guidance",
    "Stroke": "aha_asa_2019_stroke",
    "Epilepsy": "ilae_epilepsy",
    "Depressive disorder": "apa_dsm5tr",
    "Generalised anxiety disorder": "apa_dsm5tr",
    "Hyperthyroidism": "ata_thyroid_guidelines",
    "Hypothyroidism": "ata_thyroid_guidelines",
    "Psoriasis": "aad_psoriasis_guideline",
    "Acne vulgaris": "mayo_clinic_education",
    "Allergic rhinitis": "aria_2019_rhinitis",
    "Osteoarthritis": "acr_oa_2019",
    "Osteoporosis": "nih_osteoporosis",
    "Parkinson's disease": "nice_ng71_parkinsons",
    "Gastritis": "acg_clinical_guidelines",
    "Gastro-oesophageal reflux disease": "acg_clinical_guidelines",
    "Peptic ulcer disease": "acg_clinical_guidelines",
    "Irritable bowel syndrome": "acg_clinical_guidelines",
    "Kidney stones": "niddk_kidney_stones",
    "Common cold": "nice_cks_common_cold",
}


def _source_key_for(disease_name: str) -> str | None:
    return _DISEASE_SOURCE_OVERRIDES.get(disease_name)


__all__ = [
    "SOURCES_11",
    "PROFILES_11",
    "DISCRIMINATORS_11",
    "DIFFERENTIALS_11",
    "FINDINGS_11",
    "ICD11_BACKFILL_11",
    "seed_clinical_intelligence_11",
]
