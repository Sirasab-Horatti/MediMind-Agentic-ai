"""
MediMind 13.8 - comprehensive symptom-disease knowledge expansion (batch A).

CONTROLLED, additive and idempotent. This module does NOT approve anything:
every new profile, relationship, discriminator and profile section starts in
PENDING_REVIEW and can only become authoritative through the existing
reviewer-qualified approval route (backend/routes/evidence_review.py).

What this batch adds
--------------------
  * official, publicly documented sources for the new conditions (guideline
    landing pages / organisation URLs; only short factual summaries are
    written here, never copied guideline text);
  * 26 additional disease profiles across endocrinology, cardiology,
    respiratory medicine, infectious diseases, gastroenterology, neurology,
    dermatology, nephrology, musculoskeletal medicine and general medicine;
  * structured symptom-disease relationships carrying clinical significance,
    evidence category, direction, evidence quality, stage and review state;
  * the six narrative profile sections the 20-field model needs (early and
    advanced presentation, duration/progression, age considerations,
    exposures, documented contradictory findings);
  * discrimination rules with the same weight policy as the existing engine.

What this batch deliberately does NOT do
----------------------------------------
  * it does not invent an ICD-11 code. Codes are written only where they were
    checked against the WHO ICD-11 MMS listing during this release; every
    other profile records the missing code in its gap list instead.
  * it does not claim clinical validation. The profiles are curated reference
    knowledge awaiting local clinical review.
  * it does not add symptoms outside the canonical NLP vocabulary, because a
    relationship the recogniser can never produce would be decorative.

Weight policy (documented, not arbitrary)
-----------------------------------------
Discriminator weights are an ORDINAL strength of evidence, not a probability:

    0.85-0.90  a positive result of a test whose documented purpose is to
               detect this condition (direct diagnostic evidence)
    0.45-0.60  a highly discriminating documented feature
    0.30-0.40  a characteristic documented feature
    0.15-0.25  an associated / supporting documented feature
    0.15-0.40  WEAKENS: a documented feature that argues against the condition
    0.40-0.60  EXCLUDES: a documented feature that strongly argues against it

The tier follows the clinical significance stored on the relationship and the
authority tier of its source; it is reviewed with the rule. The engine's own
symptom specificity is empirical (inverse document frequency across the
curated profiles), so no numeric weight is presented to patients as a risk.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from backend.database.clinical_seed_10 import _seed_discriminators
from backend.database.tables import (
    AUTHORITY_TIER_1,
    AUTHORITY_TIER_2,
    AUTHORITY_TIER_3,
    ClinicalSource,
    Specialty,
    Disease,
    DiseaseCode,
    DiseaseComplication,
    DiseaseDifferential,
    DiseaseDiscriminator,
    DiseaseFinding,
    DiseaseGuideline,
    DiseaseProfileSection,
    DiseaseRiskFactor,
    DiseaseSymptom,
    DiseaseTest,
    DIRECTION_EXCLUDES,
    DIRECTION_SUPPORTS,
    DIRECTION_WEAKENS,
    EVIDENCE_QUALITY_CONSENSUS,
    EVIDENCE_QUALITY_GUIDELINE,
    EVIDENCE_QUALITY_OBSERVATIONAL,
    EVIDENCE_QUALITY_REVIEW,
    ICD11_CODE_SYSTEM,
    JURISDICTION_GLOBAL,
    JURISDICTION_INDIA,
    JURISDICTION_UK,
    JURISDICTION_US,
    REL_ASSOCIATED,
    REL_COMMON,
    REL_POSSIBLE,
    REL_RED_FLAG,
    RULE_REVIEW_PENDING,
    SIGNIFICANCE_ASSOCIATED,
    SIGNIFICANCE_CHARACTERISTIC,
    SIGNIFICANCE_COMMON,
    SIGNIFICANCE_CONTRADICTING,
    SIGNIFICANCE_HIGHLY_DISCRIMINATING,
    SIGNIFICANCE_POSSIBLE,
    SOURCE_STATUS_ACTIVE,
    SOURCE_TYPE_ACADEMIC_HOSPITAL,
    SOURCE_TYPE_GOVERNMENT,
    SOURCE_TYPE_NATIONAL_GUIDELINE,
    SOURCE_TYPE_PEER_REVIEWED,
    SOURCE_TYPE_SPECIALTY_SOCIETY,
    SOURCE_TYPE_WHO,
    STAGE_ADVANCED,
    STAGE_ANY,
    STAGE_EARLY,
    STAGE_ESTABLISHED,
    SymptomDictionary,
)

_UTC = timezone.utc

ENGINE_VERSION = "knowledge-seed-13.8"

SOURCE_TYPE_ACADEMIC = SOURCE_TYPE_ACADEMIC_HOSPITAL


def _source(
    key: str, name: str, organization: str, *, tier: int, source_type: str,
    url: str, specialty: str = "GENERAL", jurisdiction: str = JURISDICTION_GLOBAL,
    version: str = "current", published: str | None = None, priority: int = 30,
    license_note: str = "Guideline/organisation metadata only; no source text reproduced.",
) -> dict:
    return {
        "source_key": key,
        "name": name,
        "organization": organization,
        "country": None,
        "source_type": source_type,
        "authority_tier": tier,
        "specialty": specialty,
        "official_url": url,
        "license_note": license_note,
        "jurisdiction": jurisdiction,
        "version": version,
        "status": SOURCE_STATUS_ACTIVE,
        "priority": priority,
        "publication_date": published,
    }


# ----------------------------------------------------------------------
# Sources added in 13.8. Real organisations and real guideline documents;
# metadata only. A URL being registered is not a claim that its content was
# copied, nor that a clinician has reviewed this project's summary.
# ----------------------------------------------------------------------

SOURCES_13_8: list[dict] = [
    _source(
        "who_meningitis_fact", "Meningitis fact sheet", "World Health Organization",
        tier=AUTHORITY_TIER_1, source_type=SOURCE_TYPE_WHO,
        url="https://www.who.int/news-room/fact-sheets/detail/meningitis",
        specialty="NEUROLOGY", published="2023-04-01", priority=10),
    _source(
        "who_leptospirosis_fact", "Leptospirosis fact sheet", "World Health Organization",
        tier=AUTHORITY_TIER_1, source_type=SOURCE_TYPE_WHO,
        url="https://www.who.int/news-room/fact-sheets/detail/leptospirosis",
        specialty="INFECTIOUS", published="2023-06-01", priority=10),
    _source(
        "ncdc_india_vector_borne", "National Centre for Disease Control - vector-borne and zoonotic disease guidance",
        "National Centre for Disease Control, Government of India",
        tier=AUTHORITY_TIER_1, source_type=SOURCE_TYPE_NATIONAL_GUIDELINE,
        url="https://ncdc.mohfw.gov.in", specialty="INFECTIOUS",
        jurisdiction=JURISDICTION_INDIA, priority=8),
    _source(
        "esc_2019_pulmonary_embolism", "2019 ESC Guidelines for the diagnosis and management of acute pulmonary embolism",
        "European Society of Cardiology", tier=AUTHORITY_TIER_2,
        source_type=SOURCE_TYPE_SPECIALTY_SOCIETY,
        url="https://academic.oup.com/eurheartj/article/41/4/543/5556136",
        specialty="RESPIRATORY", published="2019-08-31"),
    _source(
        "esc_2020_atrial_fibrillation", "2020 ESC Guidelines for the diagnosis and management of atrial fibrillation",
        "European Society of Cardiology", tier=AUTHORITY_TIER_2,
        source_type=SOURCE_TYPE_SPECIALTY_SOCIETY,
        url="https://academic.oup.com/eurheartj/article/42/5/373/5899003",
        specialty="CARDIAC", published="2020-08-29"),
    _source(
        "esc_2015_pericarditis", "2015 ESC Guidelines for the diagnosis and management of pericardial diseases",
        "European Society of Cardiology", tier=AUTHORITY_TIER_2,
        source_type=SOURCE_TYPE_SPECIALTY_SOCIETY,
        url="https://academic.oup.com/eurheartj/article/36/42/2921/2293375",
        specialty="CARDIAC", published="2015-08-29"),
    _source(
        "bts_2023_pneumothorax", "BTS/ACPRC guideline for pleural disease - pneumothorax",
        "British Thoracic Society", tier=AUTHORITY_TIER_2,
        source_type=SOURCE_TYPE_SPECIALTY_SOCIETY,
        url="https://thorax.bmj.com/content/78/Suppl_3/s1",
        specialty="RESPIRATORY", jurisdiction=JURISDICTION_UK, published="2023-07-01"),
    _source(
        "aha_asa_2021_tia", "2021 AHA/ASA Guideline for the Prevention of Stroke in Patients With Stroke and Transient Ischemic Attack",
        "American Heart Association / American Stroke Association",
        tier=AUTHORITY_TIER_2, source_type=SOURCE_TYPE_SPECIALTY_SOCIETY,
        url="https://www.ahajournals.org/doi/10.1161/STR.0000000000000375",
        specialty="NEUROLOGY", published="2021-05-24"),
    _source(
        "acr_2020_gout", "2020 American College of Rheumatology Guideline for the Management of Gout",
        "American College of Rheumatology", tier=AUTHORITY_TIER_2,
        source_type=SOURCE_TYPE_SPECIALTY_SOCIETY,
        url="https://rheumatology.org/gout-guideline",
        specialty="MUSCULOSKELETAL", published="2020-05-11"),
    _source(
        "acr_2021_rheumatoid_arthritis", "2021 American College of Rheumatology Guideline for the Treatment of Rheumatoid Arthritis",
        "American College of Rheumatology", tier=AUTHORITY_TIER_2,
        source_type=SOURCE_TYPE_SPECIALTY_SOCIETY,
        url="https://rheumatology.org/rheumatoid-arthritis-guideline",
        specialty="MUSCULOSKELETAL", published="2021-06-01"),
    _source(
        "aad_atopic_dermatitis", "Atopic dermatitis clinical guidelines",
        "American Academy of Dermatology", tier=AUTHORITY_TIER_2,
        source_type=SOURCE_TYPE_SPECIALTY_SOCIETY,
        url="https://www.aad.org/member/clinical-quality/guidelines/atopic-dermatitis",
        specialty="DERMATOLOGY", published="2023-01-01"),
    _source(
        "eaaci_urticaria_2017", "EAACI/GA2LEN/EDF/WAO guideline for the definition, classification, diagnosis and management of urticaria",
        "European Academy of Allergy and Clinical Immunology", tier=AUTHORITY_TIER_2,
        source_type=SOURCE_TYPE_SPECIALTY_SOCIETY,
        url="https://onlinelibrary.wiley.com/doi/10.1111/all.13397",
        specialty="DERMATOLOGY", published="2017-10-01"),
    _source(
        "nice_ng59_low_back_pain", "NICE NG59 - Low back pain and sciatica in over 16s",
        "National Institute for Health and Care Excellence", tier=AUTHORITY_TIER_1,
        source_type=SOURCE_TYPE_NATIONAL_GUIDELINE,
        url="https://www.nice.org.uk/guidance/ng59",
        specialty="MUSCULOSKELETAL", jurisdiction=JURISDICTION_UK, published="2020-12-11",
        priority=20),
    _source(
        "kdigo_aki_2012", "KDIGO Clinical Practice Guideline for Acute Kidney Injury",
        "Kidney Disease: Improving Global Outcomes", tier=AUTHORITY_TIER_2,
        source_type=SOURCE_TYPE_SPECIALTY_SOCIETY,
        url="https://kdigo.org/guidelines/acute-kidney-injury/",
        specialty="RENAL", published="2012-03-01"),
    _source(
        "nice_ng111_pyelonephritis", "NICE NG111 - Pyelonephritis (acute): antimicrobial prescribing",
        "National Institute for Health and Care Excellence", tier=AUTHORITY_TIER_1,
        source_type=SOURCE_TYPE_NATIONAL_GUIDELINE,
        url="https://www.nice.org.uk/guidance/ng111",
        specialty="RENAL", jurisdiction=JURISDICTION_UK, published="2018-10-31",
        priority=20),
    _source(
        "tokyo_2018_cholecystitis", "Tokyo Guidelines 2018 - acute cholecystitis",
        "Japanese Society of Hepato-Biliary-Pancreatic Surgery", tier=AUTHORITY_TIER_2,
        source_type=SOURCE_TYPE_SPECIALTY_SOCIETY,
        url="https://www.jshbps.jp/en/guideline/tg18.html",
        specialty="GASTROINTESTINAL", published="2018-01-01"),
    _source(
        "nice_ng104_pancreatitis", "NICE NG104 - Pancreatitis",
        "National Institute for Health and Care Excellence", tier=AUTHORITY_TIER_1,
        source_type=SOURCE_TYPE_NATIONAL_GUIDELINE,
        url="https://www.nice.org.uk/guidance/ng104",
        specialty="GASTROINTESTINAL", jurisdiction=JURISDICTION_UK,
        published="2018-09-05", priority=20),
    _source(
        "aap_otitis_media_2013", "AAP clinical practice guideline - acute otitis media",
        "American Academy of Pediatrics", tier=AUTHORITY_TIER_2,
        source_type=SOURCE_TYPE_SPECIALTY_SOCIETY,
        url="https://publications.aap.org/pediatrics/article/131/3/e964/30912/",
        specialty="ENT", published="2013-03-01"),
    _source(
        "endocrine_society_vitamin_d", "Endocrine Society clinical practice guideline - vitamin D",
        "Endocrine Society", tier=AUTHORITY_TIER_2,
        source_type=SOURCE_TYPE_SPECIALTY_SOCIETY,
        url="https://www.endocrine.org/clinical-practice-guidelines/vitamin-d-for-prevention-and-treatment-of-disease",
        specialty="ENDOCRINE", published="2024-06-01"),
    _source(
        "nice_cks_cellulitis", "NICE CKS - Cellulitis and erysipelas",
        "National Institute for Health and Care Excellence", tier=AUTHORITY_TIER_1,
        source_type=SOURCE_TYPE_NATIONAL_GUIDELINE,
        url="https://cks.nice.org.uk/topics/cellulitis/",
        specialty="DERMATOLOGY", jurisdiction=JURISDICTION_UK, priority=20),
    _source(
        "nice_cks_fungal_skin", "NICE CKS - Fungal skin infection",
        "National Institute for Health and Care Excellence", tier=AUTHORITY_TIER_1,
        source_type=SOURCE_TYPE_NATIONAL_GUIDELINE,
        url="https://cks.nice.org.uk/topics/fungal-skin-infection/",
        specialty="DERMATOLOGY", jurisdiction=JURISDICTION_UK, priority=20),
    _source(
        "ada_type1_diabetes", "ADA Standards of Care in Diabetes - Type 1 diabetes and diabetic ketoacidosis",
        "American Diabetes Association", tier=AUTHORITY_TIER_2,
        source_type=SOURCE_TYPE_SPECIALTY_SOCIETY,
        url="https://diabetesjournals.org/care",
        specialty="DIABETES", published="2024-01-01"),
    _source(
        "who_fever_assessment", "WHO integrated management of fever and infection guidance",
        "World Health Organization", tier=AUTHORITY_TIER_1,
        source_type=SOURCE_TYPE_WHO,
        url="https://www.who.int/health-topics/fever",
        specialty="GENERAL", published="2023-01-01", priority=10),
    _source(
        "nice_cks_headache", "NICE CKS - Headache assessment",
        "National Institute for Health and Care Excellence", tier=AUTHORITY_TIER_1,
        source_type=SOURCE_TYPE_NATIONAL_GUIDELINE,
        url="https://cks.nice.org.uk/topics/headache-assessment/",
        specialty="NEUROLOGY", jurisdiction=JURISDICTION_UK, priority=20),
    _source(
        "acr_2019_gout_imaging", "ACR appropriateness criteria and clinical guidance on crystal arthropathy",
        "American College of Rheumatology", tier=AUTHORITY_TIER_3,
        source_type=SOURCE_TYPE_PEER_REVIEWED,
        url="https://www.rheumatology.org",
        specialty="MUSCULOSKELETAL", published="2019-01-01", priority=50),
    _source(
        "who_diabetes_fact", "Diabetes fact sheet", "World Health Organization",
        tier=AUTHORITY_TIER_1, source_type=SOURCE_TYPE_WHO,
        url="https://www.who.int/news-room/fact-sheets/detail/diabetes",
        specialty="DIABETES", published="2023-04-05", priority=10),
    _source(
        "icmr_amr_guidance", "ICMR treatment guidelines for antimicrobial use in common syndromes",
        "Indian Council of Medical Research", tier=AUTHORITY_TIER_1,
        source_type=SOURCE_TYPE_GOVERNMENT,
        url="https://www.icmr.gov.in", specialty="INFECTIOUS",
        jurisdiction=JURISDICTION_INDIA, priority=8),
]


# ----------------------------------------------------------------------
# Profile data - batch A (13 conditions)
# ----------------------------------------------------------------------

PROFILES_13_8_A: list[dict] = [
    {
        "canonical_name": "Type 1 diabetes mellitus",
        "common_name": "Type 1 diabetes",
        "icd11_code": "5A10",
        "icd11_verification": "Verified against WHO ICD-11 MMS listing (5A10).",
        "specialty_code": "DIABETES",
        "category": "Endocrine",
        "source_key": "ada_type1_diabetes",
        "description": (
            "Diabetes caused by destruction of insulin-producing beta cells, usually "
            "autoimmune, leading to absolute insulin deficiency. It commonly presents "
            "with thirst, frequent urination, weight loss and fatigue, and can progress "
            "to diabetic ketoacidosis, which is an emergency."
        ),
        "aliases": {"en": ["type 1 diabetes", "T1DM", "insulin dependent diabetes", "juvenile diabetes"]},
        "causes": ["Autoimmune destruction of pancreatic beta cells", "Absolute insulin deficiency"],
        "prevention": ["No established prevention for type 1 diabetes"],
        "monitoring": ["Blood glucose monitoring", "Watch for vomiting, abdominal pain and rapid breathing (possible ketoacidosis)"],
        # Thirst and polyuria are characteristic of diabetes as a whole, not of
        # type 1 over type 2. Weight loss is the feature that separates them and
        # is the only highly discriminating symptom here.
        "update_symptoms": {
            "increased thirst": SIGNIFICANCE_COMMON,
            "frequent urination": SIGNIFICANCE_COMMON,
        },
        "symptoms": [
            ("increased thirst", SIGNIFICANCE_COMMON, "ada_type1_diabetes", STAGE_EARLY),
            ("frequent urination", SIGNIFICANCE_COMMON, "ada_type1_diabetes", STAGE_EARLY),
            ("increased hunger", SIGNIFICANCE_COMMON, "ada_type1_diabetes", STAGE_EARLY),
            ("weight loss", SIGNIFICANCE_HIGHLY_DISCRIMINATING, "ada_type1_diabetes", STAGE_EARLY),
            ("fatigue", SIGNIFICANCE_COMMON, "ada_type1_diabetes", STAGE_ANY),
            ("blurred vision", SIGNIFICANCE_ASSOCIATED, "ada_type1_diabetes", STAGE_ESTABLISHED),
            ("nausea", SIGNIFICANCE_ASSOCIATED, "ada_type1_diabetes", STAGE_ADVANCED),
            ("vomiting", SIGNIFICANCE_ASSOCIATED, "ada_type1_diabetes", STAGE_ADVANCED),
            ("abdominal pain", SIGNIFICANCE_ASSOCIATED, "ada_type1_diabetes", STAGE_ADVANCED),
        ],
        "risk_factors": [
            ("Family history of type 1 diabetes", "family_history", "ada_type1_diabetes"),
            ("Age under 20 at onset", "demographic", "ada_type1_diabetes"),
            ("Other autoimmune condition", "medical_history", "ada_type1_diabetes"),
        ],
        # The glucose criteria diagnose diabetes, not its type. They must not
        # make type 1 look test-supported when the same values equally fit type
        # 2; classification needs ketosis/autoantibody evidence, which stays an
        # investigation to discuss.
        "findings": [],
        "retire_findings": ["hba1c", "fasting_glucose"],
        "tests": [
            ("HbA1c", "hba1c", "Reflects average glucose over about three months",
             "ada_type1_diabetes", "hba1c",
             "Suspected diabetes", "At assessment",
             "A value at or above the diagnostic threshold supports diabetes",
             "A normal value does not exclude early or recently treated disease"),
            ("Fasting plasma glucose", "fasting_glucose", "One diagnostic criterion",
             "ada_type1_diabetes", "fasting_glucose",
             "Suspected diabetes", "After an adequate fast",
             "A value at or above the diagnostic threshold supports diabetes",
             "A single value is interpreted by a professional, not by this tool"),
            ("Diabetes autoantibody testing", None, "Supports classification once diabetes is confirmed",
             "ada_type1_diabetes", None,
             "Confirmed diabetes where the type is uncertain", "At specialist assessment",
             "Positive autoantibodies support type 1 classification",
             "Negative autoantibodies do not exclude type 1 diabetes"),
        ],
        "complications": [
            ("Diabetic ketoacidosis", "ada_type1_diabetes"),
            ("Diabetic retinopathy", "ada_type1_diabetes"),
            ("Diabetic kidney disease", "ada_type1_diabetes"),
            ("Hypoglycaemia related to treatment", "ada_type1_diabetes"),
        ],
        "differentials": [
            ("Type 2 diabetes mellitus", "Thirst, urination and fatigue overlap",
             "Younger onset, lean body habitus, rapid progression and ketosis favour type 1; antibody testing classifies"),
            ("Diabetic ketoacidosis", "Both occur in type 1 diabetes",
             "Ketoacidosis adds vomiting, abdominal pain, rapid breathing and dehydration"),
        ],
        "discriminators": [
            ("weight loss", "Unexplained weight loss", DIRECTION_SUPPORTS, 0.45,
             "Weight loss with thirst and urination is characteristic of absolute insulin deficiency.",
             "ada_type1_diabetes"),
            ("increased thirst", "Increased thirst", DIRECTION_SUPPORTS, 0.35,
             "Thirst is a cardinal feature of hyperglycaemia.", "ada_type1_diabetes"),
            ("frequent urination", "Frequent urination", DIRECTION_SUPPORTS, 0.35,
             "Osmotic diuresis from hyperglycaemia causes frequent urination.", "ada_type1_diabetes"),
            ("test:hba1c:positive", "HbA1c at or above the diagnostic threshold", DIRECTION_SUPPORTS, 0.85,
             "A confirmed HbA1c at the diagnostic threshold is direct evidence for diabetes.",
             "ada_type1_diabetes"),
            ("age:<18", "Onset in childhood or adolescence", DIRECTION_SUPPORTS, 0.25,
             "Type 1 diabetes most often presents in younger people, though it can occur at any age.",
             "ada_type1_diabetes"),
            ("increased hunger", "Increased hunger", DIRECTION_WEAKENS, 0.10,
             "Increased hunger is shared with several conditions and adds little discrimination.",
             "ada_type1_diabetes"),
        ],
        "sections": {
            "EARLY_SYMPTOMS": {
                "items": ["increased thirst", "frequent urination", "weight loss", "fatigue"],
                "summary": "Thirst, frequent urination and weight loss are the usual early features.",
            },
            "ADVANCED_SYMPTOMS": {
                "items": ["nausea", "vomiting", "abdominal pain", "rapid breathing", "confusion"],
                "summary": "Vomiting, abdominal pain and rapid breathing suggest ketoacidosis and need emergency care.",
            },
            "DURATION_PROGRESSION": {
                "summary": "Symptoms often develop over days to weeks; ketoacidosis can develop within hours.",
                "typical_duration_days": None,
            },
            "AGE_CONSIDERATIONS": {
                "summary": "Commonest in children and young adults, but can present at any age.",
                "groups": ["children", "adolescents", "young adults"],
            },
            "EXPOSURES": {"items": [], "summary": "No environmental exposure is required."},
            "CONTRADICTORY_FINDINGS": {
                "items": [
                    "A confirmed normal HbA1c and fasting glucose while symptomatic",
                    "Long-standing symptoms with no weight loss or ketosis (type 2 is more likely)",
                ],
                "summary": "Normal confirmed glucose testing argues against untreated diabetes.",
            },
        },
        "guideline": {
            "title": "ADA Standards of Care in Diabetes - classification and diagnosis",
            "source_key": "ada_type1_diabetes",
            "version": "annual edition",
            "jurisdiction": "GLOBAL",
        },
    },
    {
        "canonical_name": "Diabetic ketoacidosis",
        "common_name": "DKA (diabetic emergency)",
        "icd11_code": None,
        "specialty_code": "DIABETES",
        "category": "Endocrine",
        "source_key": "ada_type1_diabetes",
        "description": (
            "A life-threatening complication of diabetes in which insulin deficiency "
            "causes high glucose, ketone accumulation and metabolic acidosis. It needs "
            "emergency hospital treatment."
        ),
        "aliases": {"en": ["DKA", "ketoacidosis", "diabetic coma"]},
        "causes": ["Absolute insulin deficiency", "Missed insulin, infection or severe illness"],
        "prevention": ["Sick-day rules and continued insulin during illness"],
        "monitoring": ["Emergency assessment for vomiting, abdominal pain, deep rapid breathing or drowsiness"],
        # Nausea, vomiting and abdominal pain are common in many acute
        # illnesses; dehydration, deep rapid breathing and confusion are what
        # point at ketoacidosis.
        "update_symptoms": {
            "nausea": SIGNIFICANCE_COMMON,
            "vomiting": SIGNIFICANCE_COMMON,
            "abdominal pain": SIGNIFICANCE_COMMON,
        },
        "symptoms": [
            ("increased thirst", SIGNIFICANCE_COMMON, "ada_type1_diabetes", STAGE_EARLY),
            ("frequent urination", SIGNIFICANCE_COMMON, "ada_type1_diabetes", STAGE_EARLY),
            ("nausea", SIGNIFICANCE_COMMON, "ada_type1_diabetes", STAGE_ESTABLISHED),
            ("vomiting", SIGNIFICANCE_COMMON, "ada_type1_diabetes", STAGE_ESTABLISHED),
            ("abdominal pain", SIGNIFICANCE_COMMON, "ada_type1_diabetes", STAGE_ESTABLISHED),
            ("rapid breathing", SIGNIFICANCE_HIGHLY_DISCRIMINATING, "ada_type1_diabetes", STAGE_ADVANCED),
            ("confusion", SIGNIFICANCE_HIGHLY_DISCRIMINATING, "ada_type1_diabetes", STAGE_ADVANCED),
            ("dehydration", SIGNIFICANCE_CHARACTERISTIC, "ada_type1_diabetes", STAGE_ESTABLISHED),
            ("fatigue", SIGNIFICANCE_COMMON, "ada_type1_diabetes", STAGE_EARLY),
        ],
        "risk_factors": [
            ("Known type 1 diabetes", "medical_history", "ada_type1_diabetes"),
            ("Missed insulin doses", "medical_history", "ada_type1_diabetes"),
            ("Current infection or severe illness", "medical_history", "ada_type1_diabetes"),
        ],
        # A glucose value alone cannot establish ketoacidosis: ketones and
        # acidosis are required and are not reportable parameters here. Keeping
        # this empty prevents a diabetes report from authorizing "DKA".
        "findings": [],
        "retire_findings": ["glucose_mg_dl", "hba1c"],
        "tests": [
            ("Blood glucose", "glucose_mg_dl", "Shows the degree of hyperglycaemia",
             "ada_type1_diabetes", None,
             "Acute illness in a person with diabetes", "Immediately at assessment",
             "Marked hyperglycaemia supports the diagnosis in context",
             "A normal glucose makes ketoacidosis very unlikely"),
            ("Blood or urine ketones", None, "Detects ketone accumulation",
             "ada_type1_diabetes", None,
             "Vomiting and abdominal pain in diabetes", "Immediately",
             "Ketones support ketoacidosis", "Ketone testing technique affects the result"),
            ("Venous blood gas", None, "Identifies metabolic acidosis",
             "ada_type1_diabetes", None,
             "Suspected ketoacidosis", "Immediately",
             "Acidosis confirms severity", "This is a hospital assessment, not a home test"),
        ],
        "complications": [
            ("Cerebral oedema (especially in children)", "ada_type1_diabetes"),
            ("Severe dehydration and shock", "ada_type1_diabetes"),
            ("Electrolyte disturbance", "ada_type1_diabetes"),
        ],
        "differentials": [
            ("Acute gastroenteritis", "Vomiting and abdominal pain overlap",
             "Rapid deep breathing, dehydration and hyperglycaemia favour ketoacidosis"),
            ("Type 1 diabetes mellitus", "Both share thirst and urination",
             "Ketoacidosis adds vomiting, abdominal pain, rapid breathing and acidosis"),
        ],
        "discriminators": [
            ("rapid breathing", "Deep, rapid breathing", DIRECTION_SUPPORTS, 0.55,
             "Deep rapid breathing is a compensatory response to metabolic acidosis.", "ada_type1_diabetes"),
            ("vomiting", "Vomiting", DIRECTION_SUPPORTS, 0.35,
             "Vomiting is common in ketoacidosis and contributes to dehydration.", "ada_type1_diabetes"),
            ("abdominal pain", "Abdominal pain", DIRECTION_SUPPORTS, 0.30,
             "Abdominal pain frequently accompanies ketoacidosis and can mimic an acute abdomen.",
             "ada_type1_diabetes"),
            ("dehydration", "Dehydration", DIRECTION_SUPPORTS, 0.30,
             "Osmotic diuresis and vomiting cause dehydration.", "ada_type1_diabetes"),
            ("history:diabetes", "Known diabetes", DIRECTION_SUPPORTS, 0.30,
             "Ketoacidosis occurs in people with diabetes, most often type 1.", "ada_type1_diabetes"),
            ("absent:vomiting", "No vomiting or abdominal pain", DIRECTION_WEAKENS, 0.20,
             "Without vomiting or abdominal pain, ketoacidosis is a less likely explanation.",
             "ada_type1_diabetes"),
        ],
        "sections": {
            "EARLY_SYMPTOMS": {
                "items": ["increased thirst", "frequent urination", "fatigue", "nausea"],
                "summary": "Worsening thirst, urination and nausea precede frank ketoacidosis.",
            },
            "ADVANCED_SYMPTOMS": {
                "items": ["rapid breathing", "confusion", "dehydration", "loss of consciousness"],
                "summary": "Rapid breathing, drowsiness and confusion are emergency features.",
            },
            "DURATION_PROGRESSION": {
                "summary": "Typically evolves over hours to a few days and requires emergency treatment.",
                "typical_duration_days": None,
            },
            "AGE_CONSIDERATIONS": {
                "summary": "Children and young adults with type 1 diabetes are at highest risk; older adults may present atypically.",
                "groups": ["children", "young adults", "older adults"],
            },
            "EXPOSURES": {"items": [], "summary": "No exposure is required; infection can precipitate it."},
            "CONTRADICTORY_FINDINGS": {
                "items": ["A normal blood glucose with no ketones", "No polyuria or polydipsia"],
                "summary": "Normal glucose and absent ketones argue strongly against ketoacidosis.",
            },
        },
        "guideline": {
            "title": "ADA Standards of Care - hyperglycaemic crises",
            "source_key": "ada_type1_diabetes",
            "version": "annual edition",
            "jurisdiction": "GLOBAL",
        },
    },
    {
        "canonical_name": "Hypoglycaemia",
        "common_name": "Low blood sugar",
        "icd11_code": None,
        "specialty_code": "DIABETES",
        "category": "Endocrine",
        "source_key": "ada_type1_diabetes",
        "description": (
            "Abnormally low blood glucose, most often a complication of insulin or "
            "sulfonylurea treatment. It causes sweating, tremor, hunger, confusion and, "
            "if severe, loss of consciousness."
        ),
        "aliases": {"en": ["low blood sugar", "hypo", "hypoglycemic episode"]},
        "causes": ["Insulin or sulfonylurea treatment", "Missed meals", "Alcohol", "Strenuous exercise without adjustment"],
        "prevention": ["Consistent meals and individualised treatment plans"],
        "monitoring": ["Treat promptly and seek help if consciousness is affected"],
        "symptoms": [
            ("sweating", SIGNIFICANCE_CHARACTERISTIC, "ada_type1_diabetes", STAGE_EARLY),
            ("trembling", SIGNIFICANCE_CHARACTERISTIC, "ada_type1_diabetes", STAGE_EARLY),
            ("increased hunger", SIGNIFICANCE_COMMON, "ada_type1_diabetes", STAGE_EARLY),
            ("rapid heartbeat", SIGNIFICANCE_ASSOCIATED, "ada_type1_diabetes", STAGE_EARLY),
            ("dizziness", SIGNIFICANCE_ASSOCIATED, "ada_type1_diabetes", STAGE_ESTABLISHED),
            ("confusion", SIGNIFICANCE_HIGHLY_DISCRIMINATING, "ada_type1_diabetes", STAGE_ADVANCED),
            ("irritability", SIGNIFICANCE_ASSOCIATED, "ada_type1_diabetes", STAGE_ESTABLISHED),
            ("blurred vision", SIGNIFICANCE_ASSOCIATED, "ada_type1_diabetes", STAGE_ESTABLISHED),
            ("loss of consciousness", SIGNIFICANCE_HIGHLY_DISCRIMINATING, "ada_type1_diabetes", STAGE_ADVANCED),
        ],
        "risk_factors": [
            ("Insulin treatment", "medical_history", "ada_type1_diabetes"),
            ("Sulfonylurea treatment", "medical_history", "ada_type1_diabetes"),
            ("Missed meals", "lifestyle", "ada_type1_diabetes"),
            ("Alcohol use", "lifestyle", "ada_type1_diabetes"),
        ],
        "findings": [
            ("Low blood glucose confirmed by meter or laboratory", "glucose_mg_dl", "ada_type1_diabetes"),
        ],
        "tests": [
            ("Capillary blood glucose", "glucose_mg_dl", "Confirms low glucose at the time of symptoms",
             "ada_type1_diabetes", None,
             "Symptoms suggesting hypoglycaemia", "Immediately, during symptoms",
             "A low value during symptoms supports hypoglycaemia",
             "A value measured after eating can miss the episode"),
        ],
        "complications": [
            ("Loss of consciousness", "ada_type1_diabetes"),
            ("Seizures", "ada_type1_diabetes"),
            ("Injury from a fall", "ada_type1_diabetes"),
        ],
        "differentials": [
            ("Generalised anxiety disorder", "Sweating, tremor and palpitations overlap",
             "A low measured glucose during symptoms favours hypoglycaemia"),
            ("Diabetic ketoacidosis", "Both occur in diabetes",
             "Ketoacidosis causes high glucose, vomiting and rapid breathing; hypoglycaemia causes low glucose"),
        ],
        "discriminators": [
            ("sweating", "Sweating", DIRECTION_SUPPORTS, 0.30,
             "Sweating is an adrenergic warning symptom of hypoglycaemia.", "ada_type1_diabetes"),
            ("trembling", "Tremor", DIRECTION_SUPPORTS, 0.30,
             "Tremor is a typical adrenergic warning symptom.", "ada_type1_diabetes"),
            ("history:diabetes", "Known diabetes on glucose-lowering treatment", DIRECTION_SUPPORTS, 0.30,
             "Hypoglycaemia is a treatment complication of diabetes.", "ada_type1_diabetes"),
            ("confusion", "Confusion", DIRECTION_SUPPORTS, 0.30,
             "Confusion indicates neuroglycopenia and makes the episode more serious.", "ada_type1_diabetes"),
            ("rapid heartbeat", "Palpitations", DIRECTION_SUPPORTS, 0.15,
             "Palpitations accompany the adrenergic response but are non-specific.", "ada_type1_diabetes"),
        ],
        "sections": {
            "EARLY_SYMPTOMS": {
                "items": ["sweating", "trembling", "increased hunger", "rapid heartbeat"],
                "summary": "Adrenergic warning symptoms usually come first.",
            },
            "ADVANCED_SYMPTOMS": {
                "items": ["confusion", "irritability", "loss of consciousness", "seizures"],
                "summary": "Confusion, abnormal behaviour and loss of consciousness indicate severe hypoglycaemia.",
            },
            "DURATION_PROGRESSION": {
                "summary": "Episodes are usually minutes to hours and resolve with glucose; recurrent episodes need treatment review.",
                "typical_duration_days": None,
            },
            "AGE_CONSIDERATIONS": {
                "summary": "Older adults and young children may have fewer warning symptoms and present with confusion.",
                "groups": ["children", "older adults"],
            },
            "EXPOSURES": {"items": [], "summary": "No exposure is required."},
            "CONTRADICTORY_FINDINGS": {
                "items": ["A normal or high glucose measured during symptoms", "No glucose-lowering treatment"],
                "summary": "A normal glucose during symptoms argues against hypoglycaemia.",
            },
        },
        "guideline": {
            "title": "ADA Standards of Care - hypoglycaemia",
            "source_key": "ada_type1_diabetes",
            "version": "annual edition",
            "jurisdiction": "GLOBAL",
        },
    },
    {
        "canonical_name": "Atrial fibrillation",
        "common_name": "Irregular heartbeat (AF)",
        "icd11_code": "BC81.3",
        "icd11_verification": "Verified against WHO ICD-11 MMS listing (BC81.3).",
        "specialty_code": "CARDIAC",
        "category": "Cardiovascular",
        "source_key": "esc_2020_atrial_fibrillation",
        "description": (
            "An irregular, often rapid atrial rhythm that raises the risk of stroke and "
            "heart failure. Some people notice palpitations, breathlessness or fatigue; "
            "others have no symptoms until a complication occurs."
        ),
        "aliases": {"en": ["AF", "AFib", "irregular heartbeat"]},
        "causes": ["Hypertension", "Ischaemic heart disease", "Valvular heart disease", "Hyperthyroidism", "Age-related atrial changes"],
        "prevention": ["Blood pressure control", "Limiting excess alcohol", "Treating contributing conditions"],
        "monitoring": ["Seek urgent care for fainting, chest pain or breathlessness at rest"],
        "symptoms": [
            ("rapid heartbeat", SIGNIFICANCE_CHARACTERISTIC, "esc_2020_atrial_fibrillation", STAGE_ANY),
            ("chest discomfort", SIGNIFICANCE_ASSOCIATED, "esc_2020_atrial_fibrillation", STAGE_ANY),
            ("shortness of breath", SIGNIFICANCE_COMMON, "esc_2020_atrial_fibrillation", STAGE_ESTABLISHED),
            ("fatigue", SIGNIFICANCE_COMMON, "esc_2020_atrial_fibrillation", STAGE_ANY),
            ("dizziness", SIGNIFICANCE_ASSOCIATED, "esc_2020_atrial_fibrillation", STAGE_ESTABLISHED),
            ("loss of consciousness", SIGNIFICANCE_HIGHLY_DISCRIMINATING, "esc_2020_atrial_fibrillation", STAGE_ADVANCED),
            ("swelling", SIGNIFICANCE_ASSOCIATED, "esc_2020_atrial_fibrillation", STAGE_ADVANCED),
        ],
        "risk_factors": [
            ("Age over 65", "demographic", "esc_2020_atrial_fibrillation"),
            ("Hypertension", "medical_history", "esc_2020_atrial_fibrillation"),
            ("Heart failure", "medical_history", "esc_2020_atrial_fibrillation"),
            ("Hyperthyroidism", "medical_history", "esc_2020_atrial_fibrillation"),
            ("Excess alcohol use", "lifestyle", "esc_2020_atrial_fibrillation"),
        ],
        "findings": [
            ("ECG showing irregularly irregular rhythm without distinct P waves", "rhythm", "esc_2020_atrial_fibrillation"),
            ("Heart rate outside the usual resting range", "heart_rate", "esc_2020_atrial_fibrillation"),
        ],
        "tests": [
            ("12-lead ECG", "rhythm", "Confirms the rhythm",
             "esc_2020_atrial_fibrillation", "ecg",
             "Palpitations or an irregular pulse", "During or soon after symptoms",
             "An irregularly irregular rhythm without P waves supports atrial fibrillation",
             "Paroxysmal episodes can be missed on a single ECG"),
            ("Ambulatory ECG monitoring", None, "Detects intermittent episodes",
             "esc_2020_atrial_fibrillation", None,
             "Suspected paroxysmal atrial fibrillation", "Over 24 hours to several days",
             "Documented episodes confirm the diagnosis", "A normal recording does not exclude paroxysmal disease"),
        ],
        "complications": [
            ("Stroke", "esc_2020_atrial_fibrillation"),
            ("Heart failure", "esc_2020_atrial_fibrillation"),
        ],
        "differentials": [
            ("Generalised anxiety disorder", "Palpitations and breathlessness overlap",
             "An irregular rhythm on ECG distinguishes atrial fibrillation"),
            ("Hyperthyroidism", "Both cause palpitations and fatigue",
             "Thyroid tests and ECG rhythm distinguish them"),
        ],
        "discriminators": [
            ("rapid heartbeat", "Palpitations or rapid heartbeat", DIRECTION_SUPPORTS, 0.35,
             "Palpitations are the commonest presenting symptom.", "esc_2020_atrial_fibrillation"),
            ("age:>65", "Age over 65", DIRECTION_SUPPORTS, 0.25,
             "Prevalence rises steeply with age.", "esc_2020_atrial_fibrillation"),
            ("history:hypertension", "Known hypertension", DIRECTION_SUPPORTS, 0.20,
             "Hypertension is a major associated condition.", "esc_2020_atrial_fibrillation"),
            ("loss of consciousness", "Fainting", DIRECTION_SUPPORTS, 0.25,
             "Fainting with palpitations needs urgent assessment.", "esc_2020_atrial_fibrillation"),
            ("test:ecg:positive", "ECG showing atrial fibrillation", DIRECTION_SUPPORTS, 0.85,
             "ECG documentation is diagnostic evidence.", "esc_2020_atrial_fibrillation"),
            ("slow heartbeat", "Slow regular heartbeat", DIRECTION_WEAKENS, 0.20,
             "A slow regular rhythm points away from atrial fibrillation.", "esc_2020_atrial_fibrillation"),
        ],
        "sections": {
            "EARLY_SYMPTOMS": {
                "items": ["rapid heartbeat", "chest discomfort", "fatigue"],
                "summary": "Palpitations and fatigue are common early complaints; many episodes are silent.",
            },
            "ADVANCED_SYMPTOMS": {
                "items": ["shortness of breath", "swelling", "dizziness", "loss of consciousness"],
                "summary": "Breathlessness, fluid retention and fainting suggest a complication or rapid rate.",
            },
            "DURATION_PROGRESSION": {
                "summary": "May be paroxysmal, persistent or permanent; stroke risk accumulates over time.",
                "typical_duration_days": None,
            },
            "AGE_CONSIDERATIONS": {
                "summary": "Uncommon before middle age; prevalence rises with age and coexisting heart disease.",
                "groups": ["older adults"],
            },
            "EXPOSURES": {"items": [], "summary": "No exposure is required."},
            "CONTRADICTORY_FINDINGS": {
                "items": ["A documented regular sinus rhythm during symptoms", "Symptoms explained by another rhythm on ECG"],
                "summary": "A documented regular rhythm argues against atrial fibrillation.",
            },
        },
        "guideline": {
            "title": "2020 ESC Guidelines for atrial fibrillation",
            "source_key": "esc_2020_atrial_fibrillation",
            "version": "2020",
            "jurisdiction": "GLOBAL",
        },
    },
    {
        "canonical_name": "Acute pericarditis",
        "common_name": "Pericarditis (heart lining inflammation)",
        "icd11_code": None,
        "specialty_code": "CARDIAC",
        "category": "Cardiovascular",
        "source_key": "esc_2015_pericarditis",
        "description": (
            "Inflammation of the pericardium causing sharp chest pain that is often worse "
            "on breathing or lying flat and better on sitting forward, sometimes with fever."
        ),
        "aliases": {"en": ["pericarditis", "inflammation of the pericardium"]},
        "causes": ["Viral infection (most common)", "Other infections", "Inflammatory disease", "After a heart procedure"],
        "prevention": ["No specific prevention"],
        "monitoring": ["Seek emergency care for severe breathlessness, fainting or a rapid worsening"],
        # Positional/pleuritic character distinguishes pericarditis from
        # ischaemic pain, and that character is not captured by the generic
        # "chest pain" concept. It is therefore characteristic, not highly
        # discriminating.
        "update_symptoms": {"chest pain": SIGNIFICANCE_CHARACTERISTIC},
        "symptoms": [
            ("chest pain", SIGNIFICANCE_CHARACTERISTIC, "esc_2015_pericarditis", STAGE_EARLY),
            ("fever", SIGNIFICANCE_CHARACTERISTIC, "esc_2015_pericarditis", STAGE_EARLY),
            ("shortness of breath", SIGNIFICANCE_ASSOCIATED, "esc_2015_pericarditis", STAGE_ESTABLISHED),
            ("chest discomfort", SIGNIFICANCE_COMMON, "esc_2015_pericarditis", STAGE_EARLY),
            ("cough", SIGNIFICANCE_POSSIBLE, "esc_2015_pericarditis", STAGE_ESTABLISHED),
            ("fatigue", SIGNIFICANCE_ASSOCIATED, "esc_2015_pericarditis", STAGE_ANY),
        ],
        "risk_factors": [
            ("Recent viral infection", "medical_history", "esc_2015_pericarditis"),
            ("Inflammatory or autoimmune disease", "medical_history", "esc_2015_pericarditis"),
            ("Recent cardiac procedure", "medical_history", "esc_2015_pericarditis"),
        ],
        # Troponin is a test to discuss, not a finding of pericarditis: a raised
        # value must never make pericarditis look test-supported.
        "findings": [
            ("ECG changes compatible with pericarditis", None, "esc_2015_pericarditis"),
        ],
        "tests": [
            ("12-lead ECG", None, "Looks for characteristic ST and PR changes",
             "esc_2015_pericarditis", None,
             "Chest pain suggesting pericarditis", "At assessment",
             "Characteristic changes support pericarditis",
             "A normal ECG does not exclude it"),
            ("Echocardiogram", None, "Looks for pericardial effusion",
             "esc_2015_pericarditis", None,
             "Suspected pericarditis with breathlessness", "At assessment",
             "An effusion supports the diagnosis", "Absence of an effusion does not exclude pericarditis"),
            ("Troponin", "troponin", "Detects associated heart muscle involvement",
             "esc_2015_pericarditis", None,
             "Chest pain where heart injury must be excluded", "At presentation",
             "A raised troponin can occur with pericarditis but needs professional interpretation",
             "A normal troponin does not exclude pericarditis"),
        ],
        "complications": [
            ("Pericardial effusion", "esc_2015_pericarditis"),
            ("Cardiac tamponade (rare)", "esc_2015_pericarditis"),
            ("Recurrence", "esc_2015_pericarditis"),
        ],
        "differentials": [
            ("Ischaemic heart disease", "Chest pain overlaps",
             "Pain worse on breathing or lying flat, and diffuse ECG changes, favour pericarditis"),
            ("Pneumonia", "Fever and chest pain overlap",
             "Pleuritic pain with fever and focal lung signs favours pneumonia"),
        ],
        "discriminators": [
            ("chest pain", "Chest pain", DIRECTION_SUPPORTS, 0.30,
             "Chest pain is the dominant symptom of acute pericarditis.", "esc_2015_pericarditis"),
            ("fever", "Fever", DIRECTION_SUPPORTS, 0.25,
             "Fever supports an inflammatory or infectious cause.", "esc_2015_pericarditis"),
            ("exposure:sick_contact", "Recent viral illness contact", DIRECTION_SUPPORTS, 0.15,
             "A recent viral illness is a common trigger.", "esc_2015_pericarditis"),
            ("cough", "Cough", DIRECTION_WEAKENS, 0.15,
             "Prominent cough with sputum favours a respiratory infection.", "esc_2015_pericarditis"),
        ],
        "sections": {
            "EARLY_SYMPTOMS": {
                "items": ["chest pain", "fever", "chest discomfort"],
                "summary": "Sharp chest pain and fever are typical at onset.",
            },
            "ADVANCED_SYMPTOMS": {
                "items": ["shortness of breath", "swelling", "dizziness"],
                "summary": "Breathlessness or swelling may indicate a significant effusion.",
            },
            "DURATION_PROGRESSION": {
                "summary": "Usually evolves over hours to days; recurrence is common after an initial episode.",
                "typical_duration_days": None,
            },
            "AGE_CONSIDERATIONS": {
                "summary": "Occurs at any age; older adults more often have other cardiac disease.",
                "groups": ["young adults", "older adults"],
            },
            "EXPOSURES": {"items": [], "summary": "Recent viral illness is the usual trigger; no specific exposure is required."},
            "CONTRADICTORY_FINDINGS": {
                "items": ["Pain that is clearly exertional and relieved by rest", "A documented alternative cause of the chest pain"],
                "summary": "Exertional, rest-relieved pain points more to ischaemic heart disease.",
            },
        },
        "guideline": {
            "title": "2015 ESC Guidelines for pericardial diseases",
            "source_key": "esc_2015_pericarditis",
            "version": "2015",
            "jurisdiction": "GLOBAL",
        },
    },
    {
        "canonical_name": "Deep vein thrombosis",
        "common_name": "DVT (leg clot)",
        "icd11_code": "BD71.4",
        "icd11_verification": "Verified against WHO ICD-11 MMS listing (BD71.4, lower limb DVT).",
        "specialty_code": "CARDIAC",
        "category": "Cardiovascular",
        "source_key": "esc_2019_pulmonary_embolism",
        "description": (
            "A blood clot in a deep vein, usually of the leg, causing painful swelling. "
            "Part of the clot can travel to the lungs as a pulmonary embolism, which is "
            "an emergency."
        ),
        "aliases": {"en": ["DVT", "venous thrombosis", "blood clot in the leg"]},
        "causes": ["Immobility", "Recent surgery", "Cancer", "Clotting disorders", "Hormonal treatment"],
        "prevention": ["Movement and graduated compression during immobility", "Individualised clot prophylaxis after surgery"],
        "monitoring": ["Seek urgent care for breathlessness or chest pain"],
        # Breathlessness belongs to pulmonary embolism, not to an isolated DVT;
        # listing it here would let dyspnoea alone point at a leg vein.
        "remove_symptoms": ["shortness of breath"],
        "symptoms": [
            ("swelling", SIGNIFICANCE_CHARACTERISTIC, "esc_2019_pulmonary_embolism", STAGE_ANY),
            ("swollen legs", SIGNIFICANCE_CHARACTERISTIC, "esc_2019_pulmonary_embolism", STAGE_ANY),
            ("redness", SIGNIFICANCE_ASSOCIATED, "esc_2019_pulmonary_embolism", STAGE_ESTABLISHED),
            ("muscle cramps", SIGNIFICANCE_POSSIBLE, "esc_2019_pulmonary_embolism", STAGE_EARLY),
        ],
        "risk_factors": [
            ("Recent surgery", "medical_history", "esc_2019_pulmonary_embolism"),
            ("Prolonged immobility", "lifestyle", "esc_2019_pulmonary_embolism"),
            ("Active cancer", "medical_history", "esc_2019_pulmonary_embolism"),
            ("Previous venous thromboembolism", "medical_history", "esc_2019_pulmonary_embolism"),
            ("Oestrogen-containing hormonal treatment", "medication", "esc_2019_pulmonary_embolism"),
        ],
        "findings": [
            ("Ultrasound showing a non-compressible deep vein", None, "esc_2019_pulmonary_embolism"),
        ],
        "tests": [
            ("Compression ultrasound of the leg", None, "Confirms or excludes a proximal clot",
             "esc_2019_pulmonary_embolism", None,
             "Suspected DVT", "At assessment",
             "A non-compressible vein supports DVT", "A negative scan may need repeating if suspicion remains"),
            ("D-dimer", None, "Supports exclusion in low-risk patients",
             "esc_2019_pulmonary_embolism", None,
             "Low pre-test probability", "At assessment",
             "A raised D-dimer is non-specific and needs imaging",
             "A negative D-dimer in a low-risk patient helps exclude DVT"),
        ],
        "complications": [
            ("Pulmonary embolism", "esc_2019_pulmonary_embolism"),
            ("Post-thrombotic syndrome", "esc_2019_pulmonary_embolism"),
        ],
        "differentials": [
            ("Cellulitis", "Leg swelling and redness overlap",
             "Fever and spreading skin redness favour cellulitis; a clot is confirmed by ultrasound"),
            ("Muscle strain", "Leg pain overlaps",
             "Persistent swelling and risk factors favour DVT, which needs imaging"),
        ],
        "discriminators": [
            ("swollen legs", "Unilateral leg swelling", DIRECTION_SUPPORTS, 0.45,
             "Unilateral swelling is the cardinal feature.", "esc_2019_pulmonary_embolism"),
            ("swelling", "Leg swelling", DIRECTION_SUPPORTS, 0.30,
             "Swelling of the affected limb is typical.", "esc_2019_pulmonary_embolism"),
            ("shortness of breath", "New breathlessness", DIRECTION_SUPPORTS, 0.30,
             "Breathlessness with leg swelling raises concern for pulmonary embolism.",
             "esc_2019_pulmonary_embolism"),
            ("fever", "Fever", DIRECTION_WEAKENS, 0.20,
             "Fever points more towards infection such as cellulitis.", "esc_2019_pulmonary_embolism"),
            ("redness", "Widespread redness and warmth", DIRECTION_WEAKENS, 0.15,
             "Spread of skin redness favours cellulitis over DVT.", "esc_2019_pulmonary_embolism"),
        ],
        "sections": {
            "EARLY_SYMPTOMS": {
                "items": ["muscle cramps", "swelling", "pain in left arm"],
                "summary": "Aching or cramping with mild swelling often comes first.",
            },
            "ADVANCED_SYMPTOMS": {
                "items": ["swollen legs", "redness", "shortness of breath", "chest pain"],
                "summary": "Marked swelling and breathlessness suggest extension or embolism.",
            },
            "DURATION_PROGRESSION": {
                "summary": "Develops over hours to days; breathlessness can signal embolism at any point.",
                "typical_duration_days": None,
            },
            "AGE_CONSIDERATIONS": {
                "summary": "Risk rises with age and with cancer, surgery or immobility.",
                "groups": ["older adults", "postoperative patients"],
            },
            "EXPOSURES": {"items": ["prolonged immobility", "long-haul travel"], "summary": "Immobility, including long travel, is a recognised trigger."},
            "CONTRADICTORY_FINDINGS": {
                "items": ["A negative compression ultrasound", "Bilateral symmetrical swelling without risk factors"],
                "summary": "A confirmed negative ultrasound argues against DVT in that limb.",
            },
        },
        "guideline": {
            "title": "2019 ESC Guidelines for acute pulmonary embolism (venous thromboembolism)",
            "source_key": "esc_2019_pulmonary_embolism",
            "version": "2019",
            "jurisdiction": "GLOBAL",
        },
    },
    {
        "canonical_name": "Pulmonary embolism",
        "common_name": "PE (clot in the lung)",
        "icd11_code": "BB00.0",
        "icd11_verification": "Verified against WHO ICD-11 MMS listing (BB00.0).",
        "specialty_code": "RESPIRATORY",
        "category": "Respiratory",
        "source_key": "esc_2019_pulmonary_embolism",
        "description": (
            "A clot blocking a pulmonary artery, usually travelling from a leg vein. It "
            "causes sudden breathlessness, chest pain and sometimes fainting, and can be "
            "fatal without emergency treatment."
        ),
        "aliases": {"en": ["PE", "lung clot", "pulmonary thromboembolism"]},
        "causes": ["Deep vein thrombosis", "Immobility", "Surgery", "Cancer", "Clotting disorders"],
        "prevention": ["Clot prophylaxis when indicated", "Early mobilisation after surgery"],
        "monitoring": ["This is an emergency: sudden breathlessness or chest pain needs immediate care"],
        "symptoms": [
            ("shortness of breath", SIGNIFICANCE_HIGHLY_DISCRIMINATING, "esc_2019_pulmonary_embolism", STAGE_EARLY),
            ("chest pain", SIGNIFICANCE_CHARACTERISTIC, "esc_2019_pulmonary_embolism", STAGE_EARLY),
            ("rapid heartbeat", SIGNIFICANCE_CHARACTERISTIC, "esc_2019_pulmonary_embolism", STAGE_EARLY),
            ("cough", SIGNIFICANCE_ASSOCIATED, "esc_2019_pulmonary_embolism", STAGE_ESTABLISHED),
            ("cold sweat", SIGNIFICANCE_ASSOCIATED, "esc_2019_pulmonary_embolism", STAGE_ESTABLISHED),
            ("dizziness", SIGNIFICANCE_ASSOCIATED, "esc_2019_pulmonary_embolism", STAGE_ESTABLISHED),
            ("loss of consciousness", SIGNIFICANCE_HIGHLY_DISCRIMINATING, "esc_2019_pulmonary_embolism", STAGE_ADVANCED),
            ("swollen legs", SIGNIFICANCE_CHARACTERISTIC, "esc_2019_pulmonary_embolism", STAGE_ESTABLISHED),
        ],
        "risk_factors": [
            ("Recent surgery", "medical_history", "esc_2019_pulmonary_embolism"),
            ("Prolonged immobility", "lifestyle", "esc_2019_pulmonary_embolism"),
            ("Active cancer", "medical_history", "esc_2019_pulmonary_embolism"),
            ("Previous venous thromboembolism", "medical_history", "esc_2019_pulmonary_embolism"),
        ],
        "findings": [
            ("CT pulmonary angiography showing a filling defect", None, "esc_2019_pulmonary_embolism"),
            ("Low oxygen saturation", None, "esc_2019_pulmonary_embolism"),
        ],
        "tests": [
            ("CT pulmonary angiography", None, "Confirms or excludes pulmonary embolism",
             "esc_2019_pulmonary_embolism", None,
             "Suspected pulmonary embolism in a stable patient", "At emergency assessment",
             "A filling defect confirms pulmonary embolism", "A negative scan in an appropriately selected patient helps exclude it"),
            ("D-dimer", None, "Supports exclusion in low-risk patients",
             "esc_2019_pulmonary_embolism", None,
             "Low pre-test probability", "At assessment",
             "A raised D-dimer is non-specific", "A negative D-dimer in a low-risk patient helps exclude embolism"),
            ("Electrocardiogram (ECG)", None, "Looks for strain patterns and alternative diagnoses",
             "esc_2019_pulmonary_embolism", None,
             "Chest pain or breathlessness", "At assessment",
             "Some patterns support right heart strain", "A normal ECG does not exclude embolism"),
        ],
        "complications": [
            ("Cardiogenic shock", "esc_2019_pulmonary_embolism"),
            ("Sudden cardiac death", "esc_2019_pulmonary_embolism"),
            ("Chronic thromboembolic pulmonary hypertension", "esc_2019_pulmonary_embolism"),
        ],
        "differentials": [
            ("Ischaemic heart disease", "Chest pain and breathlessness overlap",
             "Sudden breathlessness with leg swelling and risk factors favours embolism; ECG and troponin help"),
            ("Pneumonia", "Breathlessness, cough and chest pain overlap",
             "Fever and focal lung signs favour pneumonia; imaging distinguishes"),
            ("Pneumothorax", "Sudden breathlessness and chest pain overlap",
             "Chest imaging distinguishes a collapsed lung from a clot"),
        ],
        "discriminators": [
            ("shortness of breath", "Sudden breathlessness", DIRECTION_SUPPORTS, 0.40,
             "Sudden unexplained breathlessness is the commonest presentation.", "esc_2019_pulmonary_embolism"),
            ("rapid heartbeat", "Rapid heartbeat", DIRECTION_SUPPORTS, 0.30,
             "Tachycardia is a common sign.", "esc_2019_pulmonary_embolism"),
            ("swollen legs", "Leg swelling suggesting DVT", DIRECTION_SUPPORTS, 0.35,
             "A probable source clot raises the probability of embolism.", "esc_2019_pulmonary_embolism"),
            ("loss of consciousness", "Fainting", DIRECTION_SUPPORTS, 0.35,
             "Fainting suggests a large embolism with haemodynamic compromise.", "esc_2019_pulmonary_embolism"),
            ("fever", "High fever", DIRECTION_WEAKENS, 0.20,
             "High fever points more towards infection.", "esc_2019_pulmonary_embolism"),
            ("productive cough", "Productive cough", DIRECTION_WEAKENS, 0.15,
             "Purulent sputum favours a respiratory infection.", "esc_2019_pulmonary_embolism"),
        ],
        "sections": {
            "EARLY_SYMPTOMS": {
                "items": ["shortness of breath", "chest pain", "rapid heartbeat"],
                "summary": "Sudden breathlessness with chest pain or palpitations is typical.",
            },
            "ADVANCED_SYMPTOMS": {
                "items": ["loss of consciousness", "cold sweat", "confusion", "low blood pressure"],
                "summary": "Fainting, sweating and confusion indicate a haemodynamically significant embolism.",
            },
            "DURATION_PROGRESSION": {
                "summary": "Usually abrupt onset; deterioration can be rapid.",
                "typical_duration_days": None,
            },
            "AGE_CONSIDERATIONS": {
                "summary": "Risk increases with age, cancer, surgery and immobility.",
                "groups": ["older adults", "postoperative patients"],
            },
            "EXPOSURES": {"items": ["prolonged immobility", "long-haul travel"], "summary": "Immobility is a recognised trigger."},
            "CONTRADICTORY_FINDINGS": {
                "items": ["A negative CT pulmonary angiogram", "Symptoms fully explained by another confirmed diagnosis"],
                "summary": "Appropriate imaging that is negative argues against pulmonary embolism.",
            },
        },
        "guideline": {
            "title": "2019 ESC Guidelines for acute pulmonary embolism",
            "source_key": "esc_2019_pulmonary_embolism",
            "version": "2019",
            "jurisdiction": "GLOBAL",
        },
    },
    {
        "canonical_name": "Pneumothorax",
        "common_name": "Collapsed lung",
        "icd11_code": None,
        "specialty_code": "RESPIRATORY",
        "category": "Respiratory",
        "source_key": "bts_2023_pneumothorax",
        "description": (
            "Air in the pleural space that partially or completely collapses a lung, "
            "causing sudden chest pain and breathlessness. A tension pneumothorax is a "
            "life-threatening emergency."
        ),
        "aliases": {"en": ["collapsed lung", "air around the lung"]},
        "causes": ["Spontaneous rupture of a lung bleb", "Chest injury", "Underlying lung disease"],
        "prevention": ["Avoid tobacco smoking", "Care with procedures that can injure the lung"],
        "monitoring": ["Seek emergency care for rapidly worsening breathlessness"],
        "symptoms": [
            ("chest pain", SIGNIFICANCE_HIGHLY_DISCRIMINATING, "bts_2023_pneumothorax", STAGE_EARLY),
            ("shortness of breath", SIGNIFICANCE_CHARACTERISTIC, "bts_2023_pneumothorax", STAGE_EARLY),
            ("rapid breathing", SIGNIFICANCE_CHARACTERISTIC, "bts_2023_pneumothorax", STAGE_ESTABLISHED),
            ("cough", SIGNIFICANCE_ASSOCIATED, "bts_2023_pneumothorax", STAGE_ESTABLISHED),
            ("rapid heartbeat", SIGNIFICANCE_ASSOCIATED, "bts_2023_pneumothorax", STAGE_ESTABLISHED),
            ("chest tightness", SIGNIFICANCE_ASSOCIATED, "bts_2023_pneumothorax", STAGE_EARLY),
        ],
        "risk_factors": [
            ("Tobacco smoking", "lifestyle", "bts_2023_pneumothorax"),
            ("Tall, thin body habitus in young adults", "demographic", "bts_2023_pneumothorax"),
            ("Underlying lung disease such as COPD", "medical_history", "bts_2023_pneumothorax"),
            ("Recent chest injury or procedure", "medical_history", "bts_2023_pneumothorax"),
        ],
        "findings": [
            ("Chest X-ray showing air in the pleural space", None, "bts_2023_pneumothorax"),
            ("Reduced breath sounds on the affected side", None, "bts_2023_pneumothorax"),
        ],
        "tests": [
            ("Chest X-ray", None, "Confirms a collapsed lung",
             "bts_2023_pneumothorax", "chest_xray",
             "Sudden chest pain or breathlessness", "At assessment",
             "Visible pleural air confirms pneumothorax", "Small pneumothoraces can be subtle on a plain film"),
            ("Ultrasound of the chest", None, "Detects pneumothorax at the bedside",
             "bts_2023_pneumothorax", None,
             "Acute breathlessness in emergency care", "At assessment",
             "Absent lung sliding supports pneumothorax", "Operator experience affects accuracy"),
        ],
        "complications": [
            ("Tension pneumothorax", "bts_2023_pneumothorax"),
            ("Recurrence", "bts_2023_pneumothorax"),
        ],
        "differentials": [
            ("Pulmonary embolism", "Sudden breathlessness and chest pain overlap",
             "Chest imaging distinguishes a collapsed lung from a clot"),
            ("Pneumonia", "Chest pain and breathlessness overlap",
             "Fever and focal consolidation favour pneumonia"),
            ("Ischaemic heart disease", "Chest pain overlaps",
             "Pleuritic pain with reduced breath sounds favours pneumothorax"),
        ],
        "discriminators": [
            ("shortness of breath", "Sudden breathlessness", DIRECTION_SUPPORTS, 0.30,
             "Sudden breathlessness is typical.", "bts_2023_pneumothorax"),
            ("chest pain", "Pleuritic chest pain", DIRECTION_SUPPORTS, 0.30,
             "Sharp chest pain is a common presenting feature.", "bts_2023_pneumothorax"),
            ("rapid breathing", "Rapid breathing", DIRECTION_SUPPORTS, 0.25,
             "Rapid breathing reflects respiratory compromise.", "bts_2023_pneumothorax"),
            ("test:chest_xray:positive", "Chest X-ray showing pneumothorax", DIRECTION_SUPPORTS, 0.85,
             "Imaging evidence is diagnostic.", "bts_2023_pneumothorax"),
            ("fever", "Fever", DIRECTION_WEAKENS, 0.25,
             "Fever points towards infection rather than a simple pneumothorax.", "bts_2023_pneumothorax"),
            ("productive cough", "Productive cough", DIRECTION_WEAKENS, 0.15,
             "Purulent sputum favours infection.", "bts_2023_pneumothorax"),
        ],
        "sections": {
            "EARLY_SYMPTOMS": {
                "items": ["chest pain", "chest tightness", "shortness of breath"],
                "summary": "Sudden sharp chest pain with breathlessness is the usual onset.",
            },
            "ADVANCED_SYMPTOMS": {
                "items": ["rapid breathing", "rapid heartbeat", "low blood pressure", "confusion"],
                "summary": "Deteriorating breathing and circulation suggest tension pneumothorax.",
            },
            "DURATION_PROGRESSION": {
                "summary": "Abrupt onset; a tension pneumothorax deteriorates within minutes.",
                "typical_duration_days": None,
            },
            "AGE_CONSIDERATIONS": {
                "summary": "Primary spontaneous pneumothorax is commonest in tall thin young adults; secondary cases occur with lung disease in older adults.",
                "groups": ["young adults", "older adults with lung disease"],
            },
            "EXPOSURES": {"items": ["tobacco smoke"], "summary": "Smoking is the main modifiable risk factor."},
            "CONTRADICTORY_FINDINGS": {
                "items": ["A chest X-ray showing fully expanded lungs", "Fever with focal consolidation"],
                "summary": "Normal imaging and fever with consolidation argue against pneumothorax.",
            },
        },
        "guideline": {
            "title": "BTS guideline for pleural disease - pneumothorax",
            "source_key": "bts_2023_pneumothorax",
            "version": "2023",
            "jurisdiction": "UK",
        },
    },
    {
        "canonical_name": "Acute bacterial meningitis",
        "common_name": "Meningitis",
        "icd11_code": None,
        "specialty_code": "NEUROLOGY",
        "category": "Neurological",
        "source_key": "who_meningitis_fact",
        "description": (
            "Infection of the membranes around the brain and spinal cord. It causes "
            "fever, severe headache, neck stiffness, vomiting and sometimes confusion or "
            "seizures, and it is a medical emergency."
        ),
        "aliases": {"en": ["meningitis", "bacterial meningitis", "brain membrane infection"]},
        "causes": ["Bacterial infection, including pneumococcus and meningococcus", "Spread from another infection"],
        "prevention": ["Recommended vaccination", "Prompt treatment of close contacts when advised"],
        "monitoring": ["This is an emergency: fever with neck stiffness or confusion needs immediate care"],
        "symptoms": [
            ("fever", SIGNIFICANCE_CHARACTERISTIC, "who_meningitis_fact", STAGE_EARLY),
            ("severe headache", SIGNIFICANCE_CHARACTERISTIC, "who_meningitis_fact", STAGE_EARLY),
            ("vomiting", SIGNIFICANCE_CHARACTERISTIC, "who_meningitis_fact", STAGE_EARLY),
            ("light sensitivity", SIGNIFICANCE_HIGHLY_DISCRIMINATING, "who_meningitis_fact", STAGE_ESTABLISHED),
            ("confusion", SIGNIFICANCE_HIGHLY_DISCRIMINATING, "who_meningitis_fact", STAGE_ESTABLISHED),
            ("seizures", SIGNIFICANCE_HIGHLY_DISCRIMINATING, "who_meningitis_fact", STAGE_ADVANCED),
            ("irritability", SIGNIFICANCE_ASSOCIATED, "who_meningitis_fact", STAGE_EARLY),
            ("difficulty concentrating", SIGNIFICANCE_ASSOCIATED, "who_meningitis_fact", STAGE_EARLY),
            ("loss of consciousness", SIGNIFICANCE_HIGHLY_DISCRIMINATING, "who_meningitis_fact", STAGE_ADVANCED),
            ("skin rash", SIGNIFICANCE_CHARACTERISTIC, "who_meningitis_fact", STAGE_ESTABLISHED),
        ],
        "risk_factors": [
            ("Age under 5 or over 65", "demographic", "who_meningitis_fact"),
            ("Close contact with someone who has meningitis", "exposure", "who_meningitis_fact"),
            ("Immunocompromised state", "clinical", "who_meningitis_fact"),
            ("No vaccination against meningococcal disease", "medical_history", "who_meningitis_fact"),
        ],
        "findings": [
            ("Cerebrospinal fluid showing bacterial infection", "wbc", "who_meningitis_fact"),
            ("Neck stiffness on examination", None, "who_meningitis_fact"),
        ],
        "tests": [
            ("Lumbar puncture with cerebrospinal fluid analysis", "wbc", "Confirms meningitis and identifies the organism",
             "who_meningitis_fact", None,
             "Suspected meningitis once it is safe to perform", "At emergency assessment",
             "Raised white cells and organisms in cerebrospinal fluid confirm meningitis",
             "Antibiotics before the test can reduce culture yield"),
            ("Blood cultures", None, "Identifies the organism",
             "who_meningitis_fact", "blood_culture",
             "Suspected bacterial meningitis", "Before antibiotics where possible",
             "A positive culture supports the diagnosis", "A negative culture does not exclude meningitis"),
        ],
        "complications": [
            ("Hearing loss", "who_meningitis_fact"),
            ("Neurological disability", "who_meningitis_fact"),
            ("Sepsis", "who_meningitis_fact"),
        ],
        "differentials": [
            ("Migraine", "Severe headache and light sensitivity overlap",
             "Fever, confusion and neck stiffness favour meningitis"),
            ("Influenza", "Fever, headache and muscle aches overlap",
             "Light sensitivity, confusion and neck stiffness favour meningitis"),
            ("Dengue", "Fever, headache and rash overlap",
             "Neurological signs and neck stiffness favour meningitis; testing distinguishes"),
        ],
        "discriminators": [
            ("fever", "Fever", DIRECTION_SUPPORTS, 0.25,
             "Fever is usually present.", "who_meningitis_fact"),
            ("severe headache", "Severe headache", DIRECTION_SUPPORTS, 0.30,
             "Severe headache is a core feature.", "who_meningitis_fact"),
            ("light sensitivity", "Light sensitivity", DIRECTION_SUPPORTS, 0.30,
             "Photophobia supports meningeal irritation.", "who_meningitis_fact"),
            ("confusion", "Confusion", DIRECTION_SUPPORTS, 0.35,
             "Confusion indicates brain involvement and demands emergency care.", "who_meningitis_fact"),
            ("seizures", "Seizure", DIRECTION_SUPPORTS, 0.35,
             "Seizures are a serious feature of meningitis.", "who_meningitis_fact"),
            ("test:blood_culture:positive", "Positive blood culture", DIRECTION_SUPPORTS, 0.80,
             "A positive blood culture supports bacterial infection.", "who_meningitis_fact"),
            ("sneezing", "Prominent sneezing", DIRECTION_WEAKENS, 0.20,
             "Sneezing points to a simple upper respiratory illness.", "who_meningitis_fact"),
        ],
        "sections": {
            "EARLY_SYMPTOMS": {
                "items": ["fever", "severe headache", "vomiting", "irritability"],
                "summary": "Fever, severe headache and vomiting are usual early features.",
            },
            "ADVANCED_SYMPTOMS": {
                "items": ["confusion", "seizures", "loss of consciousness", "skin rash"],
                "summary": "Confusion, seizures and a non-blanching rash indicate severe disease.",
            },
            "DURATION_PROGRESSION": {
                "summary": "Usually evolves over hours to a few days and can deteriorate rapidly.",
                "typical_duration_days": None,
            },
            "AGE_CONSIDERATIONS": {
                "summary": "Young children and older adults are at highest risk; infants may present with irritability and poor feeding.",
                "groups": ["infants", "children", "older adults"],
            },
            "EXPOSURES": {"items": ["close contact with meningitis"], "summary": "Close contact with a case is a recognised risk."},
            "CONTRADICTORY_FINDINGS": {
                "items": ["A clear cerebrospinal fluid result with no infection", "Symptoms fully explained by a confirmed alternative"],
                "summary": "Normal cerebrospinal fluid analysis argues against bacterial meningitis.",
            },
        },
        "guideline": {
            "title": "WHO meningitis fact sheet and guidance",
            "source_key": "who_meningitis_fact",
            "version": "current",
            "jurisdiction": "GLOBAL",
        },
    },
    {
        "canonical_name": "Transient ischaemic attack",
        "common_name": "TIA (mini-stroke)",
        "icd11_code": None,
        "specialty_code": "NEUROLOGY",
        "category": "Neurological",
        "source_key": "aha_asa_2021_tia",
        "description": (
            "A temporary episode of neurological dysfunction caused by reduced blood flow "
            "to part of the brain, with symptoms that resolve. It is a warning sign and "
            "needs urgent assessment."
        ),
        "aliases": {"en": ["TIA", "mini stroke", "transient stroke"]},
        "causes": ["Carotid artery disease", "Atrial fibrillation", "Small vessel disease", "Clotting disorders"],
        "prevention": ["Blood pressure control", "Treating atrial fibrillation", "Stopping smoking"],
        "monitoring": ["Seek emergency care if symptoms return or do not fully resolve"],
        "symptoms": [
            ("sudden weakness", SIGNIFICANCE_HIGHLY_DISCRIMINATING, "aha_asa_2021_tia", STAGE_EARLY),
            ("speech difficulty", SIGNIFICANCE_HIGHLY_DISCRIMINATING, "aha_asa_2021_tia", STAGE_EARLY),
            ("facial drooping", SIGNIFICANCE_HIGHLY_DISCRIMINATING, "aha_asa_2021_tia", STAGE_EARLY),
            ("vision problems", SIGNIFICANCE_CHARACTERISTIC, "aha_asa_2021_tia", STAGE_EARLY),
            ("dizziness", SIGNIFICANCE_ASSOCIATED, "aha_asa_2021_tia", STAGE_EARLY),
            ("balance problems", SIGNIFICANCE_ASSOCIATED, "aha_asa_2021_tia", STAGE_EARLY),
            ("confusion", SIGNIFICANCE_ASSOCIATED, "aha_asa_2021_tia", STAGE_ESTABLISHED),
        ],
        "risk_factors": [
            ("Hypertension", "medical_history", "aha_asa_2021_tia"),
            ("Atrial fibrillation", "medical_history", "aha_asa_2021_tia"),
            ("Tobacco smoking", "lifestyle", "aha_asa_2021_tia"),
            ("Diabetes", "medical_history", "aha_asa_2021_tia"),
            ("Age over 60", "demographic", "aha_asa_2021_tia"),
        ],
        "findings": [
            ("Focal neurological deficit that resolves", None, "aha_asa_2021_tia"),
            ("Carotid imaging showing narrowing", None, "aha_asa_2021_tia"),
        ],
        "tests": [
            ("Brain imaging", None, "Excludes haemorrhage and stroke",
             "aha_asa_2021_tia", None,
             "Any suspected TIA or stroke", "Urgently",
             "Imaging helps distinguish TIA from stroke and other causes",
             "Normal imaging does not exclude a TIA"),
            ("Carotid ultrasound", None, "Looks for narrowing of the neck arteries",
             "aha_asa_2021_tia", None,
             "Anterior circulation symptoms", "Urgent specialist assessment",
             "Significant narrowing supports a carotid cause", "A normal scan does not exclude other mechanisms"),
            ("ECG and rhythm monitoring", None, "Looks for atrial fibrillation",
             "aha_asa_2021_tia", None,
             "All suspected TIA", "Urgent assessment",
             "Atrial fibrillation identifies a treatable cause", "A single normal ECG does not exclude paroxysmal atrial fibrillation"),
        ],
        "complications": [
            ("Stroke", "aha_asa_2021_tia"),
        ],
        "differentials": [
            ("Stroke", "Identical symptoms overlap",
             "Symptoms that resolve completely within 24 hours favour TIA, but urgent imaging is needed"),
            ("Migraine", "Visual and sensory symptoms overlap",
             "Sudden focal weakness or speech change favours TIA"),
            ("Benign paroxysmal positional vertigo", "Dizziness overlaps",
             "Positional spinning without focal weakness favours vertigo"),
        ],
        "discriminators": [
            ("sudden weakness", "Sudden one-sided weakness", DIRECTION_SUPPORTS, 0.50,
             "Sudden focal weakness is a cardinal feature.", "aha_asa_2021_tia"),
            ("speech difficulty", "Speech difficulty", DIRECTION_SUPPORTS, 0.50,
             "Sudden speech disturbance is a cardinal feature.", "aha_asa_2021_tia"),
            ("facial drooping", "Facial drooping", DIRECTION_SUPPORTS, 0.50,
             "Facial drooping is a cardinal feature.", "aha_asa_2021_tia"),
            ("vision problems", "Sudden visual loss", DIRECTION_SUPPORTS, 0.30,
             "Transient visual loss can reflect retinal ischaemia.", "aha_asa_2021_tia"),
            ("history:hypertension", "Known hypertension", DIRECTION_SUPPORTS, 0.20,
             "Hypertension is a major modifiable risk factor.", "aha_asa_2021_tia"),
            ("spinning sensation", "Positional spinning sensation", DIRECTION_WEAKENS, 0.20,
             "Isolated positional vertigo points towards a vestibular cause.", "aha_asa_2021_tia"),
        ],
        "sections": {
            "EARLY_SYMPTOMS": {
                "items": ["sudden weakness", "speech difficulty", "facial drooping", "vision problems"],
                "summary": "Sudden focal neurological symptoms that then resolve.",
            },
            "ADVANCED_SYMPTOMS": {
                "items": ["confusion", "balance problems"],
                "summary": "Persisting symptoms suggest stroke rather than TIA.",
            },
            "DURATION_PROGRESSION": {
                "summary": "Typically minutes to under 24 hours; symptoms that persist need stroke assessment.",
                "typical_duration_days": None,
            },
            "AGE_CONSIDERATIONS": {
                "summary": "Risk rises with age and vascular risk factors.",
                "groups": ["older adults"],
            },
            "EXPOSURES": {"items": [], "summary": "No exposure is required."},
            "CONTRADICTORY_FINDINGS": {
                "items": ["Symptoms that persist beyond 24 hours (stroke, not TIA)", "A confirmed alternative cause such as hypoglycaemia"],
                "summary": "Persisting deficits or another confirmed cause argue against TIA.",
            },
        },
        "guideline": {
            "title": "2021 AHA/ASA secondary stroke prevention guideline",
            "source_key": "aha_asa_2021_tia",
            "version": "2021",
            "jurisdiction": "GLOBAL",
        },
    },
    {
        "canonical_name": "Tension-type headache",
        "common_name": "Tension headache",
        "icd11_code": "8A81.Z",
        "icd11_verification": "Verified against WHO ICD-11 MMS listing (8A81.Z).",
        "specialty_code": "NEUROLOGY",
        "category": "Neurological",
        "source_key": "nice_cks_headache",
        "description": (
            "A common primary headache, usually mild to moderate, pressing or tightening "
            "on both sides, without the nausea and light sensitivity typical of migraine."
        ),
        "aliases": {"en": ["tension headache", "stress headache"]},
        "causes": ["Not fully established", "Stress and muscle tension are commonly reported triggers"],
        "prevention": ["Regular sleep, meals and activity", "Managing stress"],
        "monitoring": ["Seek urgent review for a sudden worst-ever headache or new neurological signs"],
        "symptoms": [
            ("headache", SIGNIFICANCE_CHARACTERISTIC, "nice_cks_headache", STAGE_ANY),
            ("muscle stiffness", SIGNIFICANCE_ASSOCIATED, "nice_cks_headache", STAGE_ANY),
            ("difficulty concentrating", SIGNIFICANCE_ASSOCIATED, "nice_cks_headache", STAGE_ANY),
            ("irritability", SIGNIFICANCE_POSSIBLE, "nice_cks_headache", STAGE_ANY),
            ("sleep problems", SIGNIFICANCE_POSSIBLE, "nice_cks_headache", STAGE_ANY),
        ],
        "risk_factors": [
            ("Psychological stress", "lifestyle", "nice_cks_headache"),
            ("Irregular sleep", "lifestyle", "nice_cks_headache"),
            ("Prolonged screen or desk work", "lifestyle", "nice_cks_headache"),
        ],
        "findings": [],
        "tests": [
            ("Clinical headache assessment", None, "Diagnosis is clinical; imaging is reserved for red flags",
             "nice_cks_headache", None,
             "Recurrent headache without red flags", "At assessment",
             "A typical pattern supports the diagnosis", "Atypical features need further assessment"),
        ],
        "complications": [
            ("Medication-overuse headache", "nice_cks_headache"),
        ],
        "differentials": [
            ("Migraine", "Headache overlaps",
             "Nausea, light sensitivity and pulsating one-sided pain favour migraine"),
            ("Acute sinusitis", "Facial pain and headache overlap",
             "Nasal discharge and facial tenderness favour sinusitis"),
            ("Acute bacterial meningitis", "Headache and fever overlap",
             "Fever, neck stiffness and confusion favour meningitis"),
        ],
        "discriminators": [
            ("headache", "Headache", DIRECTION_SUPPORTS, 0.25,
             "Headache is the defining feature but is shared by many conditions.", "nice_cks_headache"),
            ("muscle stiffness", "Neck or shoulder muscle tightness", DIRECTION_SUPPORTS, 0.20,
             "Pericranial muscle tenderness is commonly described.", "nice_cks_headache"),
            ("difficulty concentrating", "Difficulty concentrating", DIRECTION_SUPPORTS, 0.15,
             "Concentration difficulty is commonly reported but non-specific.", "nice_cks_headache"),
            ("nausea", "Nausea", DIRECTION_WEAKENS, 0.25,
             "Nausea with headache favours migraine.", "nice_cks_headache"),
            ("light sensitivity", "Light sensitivity", DIRECTION_WEAKENS, 0.25,
             "Photophobia favours migraine.", "nice_cks_headache"),
            ("fever", "Fever", DIRECTION_EXCLUDES, 0.45,
             "Fever with headache requires urgent assessment for infection.", "nice_cks_headache"),
        ],
        "sections": {
            "EARLY_SYMPTOMS": {
                "items": ["headache", "muscle stiffness"],
                "summary": "A gradual, pressing headache is typical.",
            },
            "ADVANCED_SYMPTOMS": {
                "items": ["difficulty concentrating", "irritability", "sleep problems"],
                "summary": "Frequent headaches can affect sleep, mood and concentration.",
            },
            "DURATION_PROGRESSION": {
                "summary": "Episodes last from 30 minutes to several days; frequent episodes can become chronic.",
                "typical_duration_days": None,
            },
            "AGE_CONSIDERATIONS": {
                "summary": "Common at all adult ages; new headache in older adults needs more careful assessment.",
                "groups": ["adults", "older adults"],
            },
            "EXPOSURES": {"items": [], "summary": "No exposure is required."},
            "CONTRADICTORY_FINDINGS": {
                "items": ["Fever with headache", "Sudden worst-ever headache", "New focal neurological signs"],
                "summary": "These features point away from tension-type headache and need urgent assessment.",
            },
        },
        "guideline": {
            "title": "NICE CKS headache assessment",
            "source_key": "nice_cks_headache",
            "version": "current",
            "jurisdiction": "UK",
        },
    },
    {
        "canonical_name": "Vitamin D deficiency",
        "common_name": "Low vitamin D",
        "icd11_code": None,
        "specialty_code": "ENDOCRINE",
        "category": "Endocrine",
        "source_key": "endocrine_society_vitamin_d",
        "description": (
            "Insufficient vitamin D, usually from limited sun exposure or low intake. It "
            "can cause bone pain, muscle aches and weakness; severe deficiency causes "
            "rickets in children and osteomalacia in adults."
        ),
        "aliases": {"en": ["low vitamin D", "vitamin D insufficiency"]},
        "causes": ["Limited sun exposure", "Low dietary intake", "Malabsorption", "Kidney or liver disease"],
        "prevention": ["Safe sun exposure", "Dietary sources or supplements as advised"],
        "monitoring": ["Professional testing decides whether supplementation is needed"],
        "symptoms": [
            ("bone pain", SIGNIFICANCE_CHARACTERISTIC, "endocrine_society_vitamin_d", STAGE_ESTABLISHED),
            ("muscle aches", SIGNIFICANCE_CHARACTERISTIC, "endocrine_society_vitamin_d", STAGE_ESTABLISHED),
            ("muscle cramps", SIGNIFICANCE_ASSOCIATED, "endocrine_society_vitamin_d", STAGE_ESTABLISHED),
            ("fatigue", SIGNIFICANCE_ASSOCIATED, "endocrine_society_vitamin_d", STAGE_EARLY),
            ("weakness", SIGNIFICANCE_ASSOCIATED, "endocrine_society_vitamin_d", STAGE_ESTABLISHED),
            ("muscle pain", SIGNIFICANCE_COMMON, "endocrine_society_vitamin_d", STAGE_ESTABLISHED),
            ("depression", SIGNIFICANCE_POSSIBLE, "endocrine_society_vitamin_d", STAGE_ANY),
        ],
        "risk_factors": [
            ("Limited sun exposure", "lifestyle", "endocrine_society_vitamin_d"),
            ("Dark skin with limited sun exposure", "demographic", "endocrine_society_vitamin_d"),
            ("Older age", "demographic", "endocrine_society_vitamin_d"),
            ("Malabsorption or bariatric surgery", "medical_history", "endocrine_society_vitamin_d"),
            ("Exclusive breastfeeding without supplementation", "medical_history", "endocrine_society_vitamin_d"),
        ],
        "findings": [
            ("Low serum 25-hydroxyvitamin D", None, "endocrine_society_vitamin_d"),
        ],
        "tests": [
            ("Serum 25-hydroxyvitamin D", None, "Assesses vitamin D status",
             "endocrine_society_vitamin_d", None,
             "Symptoms suggesting deficiency or risk factors", "At professional assessment",
             "A low level supports deficiency", "Testing is not recommended for everyone and is interpreted by a professional"),
        ],
        "complications": [
            ("Osteomalacia in adults", "endocrine_society_vitamin_d"),
            ("Rickets in children", "endocrine_society_vitamin_d"),
            ("Falls and fractures in older adults", "endocrine_society_vitamin_d"),
        ],
        "differentials": [
            ("Hypothyroidism", "Fatigue and muscle aches overlap",
             "Thyroid testing and vitamin D levels distinguish them"),
            ("Iron deficiency anaemia", "Fatigue overlaps",
             "A blood count and iron studies distinguish them"),
            ("Osteoarthritis", "Bone and joint pain overlaps",
             "Generalised bone pain with a low vitamin D level favours deficiency"),
        ],
        "discriminators": [
            ("bone pain", "Generalised bone pain", DIRECTION_SUPPORTS, 0.30,
             "Bone pain is described in clinically significant deficiency.", "endocrine_society_vitamin_d"),
            ("muscle aches", "Muscle aches", DIRECTION_SUPPORTS, 0.25,
             "Proximal muscle aching is commonly reported.", "endocrine_society_vitamin_d"),
            ("weakness", "Muscle weakness", DIRECTION_SUPPORTS, 0.25,
             "Proximal weakness occurs in more severe deficiency.", "endocrine_society_vitamin_d"),
            ("joint pain", "Joint pain", DIRECTION_WEAKENS, 0.10,
             "Predominant joint pain points more towards arthritis.", "endocrine_society_vitamin_d"),
        ],
        "sections": {
            "EARLY_SYMPTOMS": {
                "items": ["fatigue", "muscle aches"],
                "summary": "Fatigue and vague muscle aching are common early complaints.",
            },
            "ADVANCED_SYMPTOMS": {
                "items": ["bone pain", "weakness", "muscle cramps"],
                "summary": "Bone pain and proximal weakness suggest more significant deficiency.",
            },
            "DURATION_PROGRESSION": {
                "summary": "Develops slowly over months; bone disease takes longer to appear.",
                "typical_duration_days": None,
            },
            "AGE_CONSIDERATIONS": {
                "summary": "Infants, children, older adults and people with limited sun exposure are at higher risk.",
                "groups": ["infants", "children", "older adults"],
            },
            "EXPOSURES": {"items": ["limited sun exposure"], "summary": "Limited sun exposure is the usual contributor."},
            "CONTRADICTORY_FINDINGS": {
                "items": ["A normal measured vitamin D level", "Focal joint swelling suggesting inflammatory arthritis"],
                "summary": "A normal level argues against deficiency.",
            },
        },
        "guideline": {
            "title": "Endocrine Society guideline - vitamin D",
            "source_key": "endocrine_society_vitamin_d",
            "version": "2024",
            "jurisdiction": "GLOBAL",
        },
    },
    {
        "canonical_name": "Acute pancreatitis",
        "common_name": "Pancreatitis",
        "icd11_code": "DC31.Z",
        "icd11_verification": "Verified against WHO ICD-11 MMS listing (DC31.Z).",
        "specialty_code": "GASTROINTESTINAL",
        "category": "Gastrointestinal",
        "source_key": "nice_ng104_pancreatitis",
        "description": (
            "Sudden inflammation of the pancreas causing severe upper abdominal pain, "
            "often radiating to the back, with nausea and vomiting. Severe cases need "
            "hospital care."
        ),
        "aliases": {"en": ["pancreas inflammation", "acute pancreatitis"]},
        "causes": ["Gallstones", "Alcohol", "Raised blood triglycerides", "Some medicines", "Procedures on the bile ducts"],
        "prevention": ["Limiting excess alcohol", "Treating gallstones when advised"],
        "monitoring": ["Seek emergency care for severe or worsening abdominal pain"],
        "symptoms": [
            ("severe abdominal pain", SIGNIFICANCE_HIGHLY_DISCRIMINATING, "nice_ng104_pancreatitis", STAGE_EARLY),
            ("upper abdominal pain", SIGNIFICANCE_CHARACTERISTIC, "nice_ng104_pancreatitis", STAGE_EARLY),
            ("nausea", SIGNIFICANCE_CHARACTERISTIC, "nice_ng104_pancreatitis", STAGE_EARLY),
            ("vomiting", SIGNIFICANCE_CHARACTERISTIC, "nice_ng104_pancreatitis", STAGE_EARLY),
            ("abdominal tenderness", SIGNIFICANCE_CHARACTERISTIC, "nice_ng104_pancreatitis", STAGE_ESTABLISHED),
            ("fever", SIGNIFICANCE_ASSOCIATED, "nice_ng104_pancreatitis", STAGE_ESTABLISHED),
            ("rapid heartbeat", SIGNIFICANCE_ASSOCIATED, "nice_ng104_pancreatitis", STAGE_ESTABLISHED),
            ("loss of appetite", SIGNIFICANCE_ASSOCIATED, "nice_ng104_pancreatitis", STAGE_EARLY),
        ],
        "risk_factors": [
            ("Gallstones", "medical_history", "nice_ng104_pancreatitis"),
            ("Excess alcohol use", "lifestyle", "nice_ng104_pancreatitis"),
            ("Raised blood triglycerides", "laboratory", "nice_ng104_pancreatitis"),
            ("Recent bile duct procedure", "medical_history", "nice_ng104_pancreatitis"),
        ],
        "findings": [
            ("Raised serum lipase or amylase", None, "nice_ng104_pancreatitis"),
            ("Imaging showing pancreatic inflammation", None, "nice_ng104_pancreatitis"),
        ],
        "tests": [
            ("Serum lipase or amylase", None, "Supports the diagnosis when markedly raised",
             "nice_ng104_pancreatitis", None,
             "Severe upper abdominal pain", "At assessment",
             "A marked rise supports acute pancreatitis", "Normal values do not fully exclude late presentation"),
            ("Abdominal ultrasound", None, "Looks for gallstones",
             "nice_ng104_pancreatitis", "abdominal_ultrasound",
             "Suspected gallstone pancreatitis", "At assessment",
             "Gallstones support a biliary cause", "A normal scan does not exclude pancreatitis"),
            ("CT abdomen", None, "Assesses severity and complications",
             "nice_ng104_pancreatitis", None,
             "Severe or worsening pancreatitis", "Usually after the first days",
             "Imaging changes support the diagnosis and complications",
             "Early imaging can underestimate severity"),
        ],
        "complications": [
            ("Pancreatic necrosis", "nice_ng104_pancreatitis"),
            ("Organ failure", "nice_ng104_pancreatitis"),
            ("Pseudocyst", "nice_ng104_pancreatitis"),
        ],
        "differentials": [
            ("Acute cholecystitis", "Upper abdominal pain, nausea and fever overlap",
             "Pain radiating to the back with a raised lipase favours pancreatitis"),
            ("Peptic ulcer disease", "Upper abdominal pain overlaps",
             "Severe constant pain with vomiting and a raised lipase favours pancreatitis"),
            ("Acute gastroenteritis", "Nausea, vomiting and abdominal pain overlap",
             "Severe localised pain without diarrhoea favours pancreatitis"),
        ],
        "discriminators": [
            ("severe abdominal pain", "Severe abdominal pain", DIRECTION_SUPPORTS, 0.35,
             "Severe pain is the dominant feature.", "nice_ng104_pancreatitis"),
            ("upper abdominal pain", "Upper abdominal pain radiating to the back", DIRECTION_SUPPORTS, 0.30,
             "Radiating upper abdominal pain is characteristic.", "nice_ng104_pancreatitis"),
            ("vomiting", "Vomiting", DIRECTION_SUPPORTS, 0.25,
             "Vomiting commonly accompanies pancreatitis.", "nice_ng104_pancreatitis"),
            ("abdominal tenderness", "Abdominal tenderness", DIRECTION_SUPPORTS, 0.20,
             "Tenderness supports an inflammatory abdominal process.", "nice_ng104_pancreatitis"),
            ("diarrhea", "Prominent diarrhoea", DIRECTION_WEAKENS, 0.25,
             "Prominent diarrhoea points towards gastroenteritis.", "nice_ng104_pancreatitis"),
            ("burning stomach pain", "Burning stomach pain", DIRECTION_WEAKENS, 0.15,
             "Burning pain suggests acid-related disease rather than pancreatitis.", "nice_ng104_pancreatitis"),
        ],
        "sections": {
            "EARLY_SYMPTOMS": {
                "items": ["upper abdominal pain", "nausea", "vomiting", "loss of appetite"],
                "summary": "Sudden upper abdominal pain with vomiting is typical.",
            },
            "ADVANCED_SYMPTOMS": {
                "items": ["fever", "rapid heartbeat", "dehydration", "confusion"],
                "summary": "Fever, rapid heartbeat and confusion suggest severe disease or organ failure.",
            },
            "DURATION_PROGRESSION": {
                "summary": "Pain usually peaks within hours to a day and settles over several days with treatment.",
                "typical_duration_days": None,
            },
            "AGE_CONSIDERATIONS": {
                "summary": "Occurs at any adult age; older adults have higher complication risk.",
                "groups": ["adults", "older adults"],
            },
            "EXPOSURES": {"items": [], "summary": "No exposure is required; alcohol is a dose-related trigger."},
            "CONTRADICTORY_FINDINGS": {
                "items": ["Prominent watery diarrhoea", "Pain clearly relieved by antacids"],
                "summary": "Diarrhoea or acid-related pain points away from pancreatitis.",
            },
        },
        "guideline": {
            "title": "NICE NG104 pancreatitis",
            "source_key": "nice_ng104_pancreatitis",
            "version": "2018 (updated)",
            "jurisdiction": "UK",
        },
    },
    {
        "canonical_name": "Acute cholecystitis",
        "common_name": "Gallbladder inflammation",
        "icd11_code": None,
        "specialty_code": "GASTROINTESTINAL",
        "category": "Gastrointestinal",
        "source_key": "tokyo_2018_cholecystitis",
        "description": (
            "Inflammation of the gallbladder, usually from a blocked cystic duct, causing "
            "persistent right upper abdominal pain, fever and nausea."
        ),
        "aliases": {"en": ["gallbladder infection", "cholecystitis", "gallbladder attack"]},
        "causes": ["Gallstones blocking the cystic duct", "Bile stasis", "Infection"],
        "prevention": ["Managing gallstones when advised", "Maintaining a healthy weight"],
        "monitoring": ["Seek urgent care for fever with severe right upper abdominal pain or jaundice"],
        "symptoms": [
            ("upper abdominal pain", SIGNIFICANCE_HIGHLY_DISCRIMINATING, "tokyo_2018_cholecystitis", STAGE_EARLY),
            ("abdominal pain", SIGNIFICANCE_CHARACTERISTIC, "tokyo_2018_cholecystitis", STAGE_EARLY),
            ("nausea", SIGNIFICANCE_CHARACTERISTIC, "tokyo_2018_cholecystitis", STAGE_EARLY),
            ("vomiting", SIGNIFICANCE_CHARACTERISTIC, "tokyo_2018_cholecystitis", STAGE_EARLY),
            ("fever", SIGNIFICANCE_CHARACTERISTIC, "tokyo_2018_cholecystitis", STAGE_ESTABLISHED),
            ("abdominal tenderness", SIGNIFICANCE_CHARACTERISTIC, "tokyo_2018_cholecystitis", STAGE_ESTABLISHED),
            ("loss of appetite", SIGNIFICANCE_ASSOCIATED, "tokyo_2018_cholecystitis", STAGE_EARLY),
            ("jaundice", SIGNIFICANCE_ASSOCIATED, "tokyo_2018_cholecystitis", STAGE_ADVANCED),
        ],
        "risk_factors": [
            ("Gallstones", "medical_history", "tokyo_2018_cholecystitis"),
            ("Female sex", "demographic", "tokyo_2018_cholecystitis"),
            ("Age over 40", "demographic", "tokyo_2018_cholecystitis"),
            ("Overweight or obesity", "clinical", "tokyo_2018_cholecystitis"),
            ("Rapid weight loss", "lifestyle", "tokyo_2018_cholecystitis"),
        ],
        "findings": [
            ("Ultrasound showing gallbladder wall thickening or stones", None, "tokyo_2018_cholecystitis"),
            ("Raised white cell count or bilirubin", "total_bilirubin", "tokyo_2018_cholecystitis"),
        ],
        "tests": [
            ("Abdominal ultrasound", None, "Confirms gallstones and gallbladder inflammation",
             "tokyo_2018_cholecystitis", "abdominal_ultrasound",
             "Suspected acute cholecystitis", "At assessment",
             "Wall thickening, fluid or a stone supports cholecystitis",
             "A normal scan early in the illness does not fully exclude it"),
            ("Liver and bile duct blood tests", "total_bilirubin", "Looks for bile duct obstruction",
             "tokyo_2018_cholecystitis", None,
             "Right upper abdominal pain with fever", "At assessment",
             "Raised bilirubin suggests bile duct involvement", "Normal values do not exclude cholecystitis"),
        ],
        "complications": [
            ("Gallbladder perforation", "tokyo_2018_cholecystitis"),
            ("Cholangitis", "tokyo_2018_cholecystitis"),
            ("Sepsis", "tokyo_2018_cholecystitis"),
        ],
        "differentials": [
            ("Acute pancreatitis", "Upper abdominal pain and vomiting overlap",
             "Pain localised to the right upper abdomen with gallbladder findings favours cholecystitis"),
            ("Peptic ulcer disease", "Upper abdominal pain overlaps",
             "Fever and persistent right upper abdominal pain favour cholecystitis"),
            ("Gastritis", "Nausea and upper abdominal discomfort overlap",
             "Fever and marked tenderness favour cholecystitis"),
        ],
        "discriminators": [
            ("upper abdominal pain", "Right upper abdominal pain", DIRECTION_SUPPORTS, 0.35,
             "Right upper abdominal pain is the typical location.", "tokyo_2018_cholecystitis"),
            ("fever", "Fever", DIRECTION_SUPPORTS, 0.30,
             "Fever supports an inflammatory or infective process.", "tokyo_2018_cholecystitis"),
            ("abdominal tenderness", "Right upper abdominal tenderness", DIRECTION_SUPPORTS, 0.25,
             "Focal tenderness supports gallbladder inflammation.", "tokyo_2018_cholecystitis"),
            ("jaundice", "Jaundice", DIRECTION_SUPPORTS, 0.25,
             "Jaundice suggests bile duct involvement.", "tokyo_2018_cholecystitis"),
            ("diarrhea", "Diarrhoea", DIRECTION_WEAKENS, 0.20,
             "Diarrhoea points towards gastroenteritis.", "tokyo_2018_cholecystitis"),
        ],
        "sections": {
            "EARLY_SYMPTOMS": {
                "items": ["upper abdominal pain", "nausea", "loss of appetite"],
                "summary": "Persistent right upper abdominal pain with nausea is typical.",
            },
            "ADVANCED_SYMPTOMS": {
                "items": ["fever", "jaundice", "confusion", "rapid heartbeat"],
                "summary": "Fever, jaundice and confusion suggest complications such as cholangitis.",
            },
            "DURATION_PROGRESSION": {
                "summary": "Pain usually persists for hours rather than settling quickly as biliary colic does.",
                "typical_duration_days": None,
            },
            "AGE_CONSIDERATIONS": {
                "summary": "More common with increasing age; older adults may present without fever.",
                "groups": ["adults", "older adults"],
            },
            "EXPOSURES": {"items": [], "summary": "No exposure is required."},
            "CONTRADICTORY_FINDINGS": {
                "items": ["Pain that settles within an hour (biliary colic)", "Prominent diarrhoea"],
                "summary": "Brief self-settling pain or diarrhoea argues against cholecystitis.",
            },
        },
        "guideline": {
            "title": "Tokyo Guidelines 2018 - acute cholecystitis",
            "source_key": "tokyo_2018_cholecystitis",
            "version": "2018",
            "jurisdiction": "GLOBAL",
        },
    },
]


# ----------------------------------------------------------------------
# Narrative sections for eight high-priority profiles that predate 13.8.
#
# These are curated from the same sources already attached to each profile
# (no new claim is introduced) and each section keeps that source. They are
# seeded PENDING_REVIEW like every other new row, and only fill a section
# that does not already exist.
# ----------------------------------------------------------------------

SECTIONS_13_8_EXISTING: dict[str, dict] = {
    "Essential hypertension": {
        "source_key": "who_ish_2023_hypertension",
        "sections": {
            "EARLY_SYMPTOMS": {
                "items": [],
                "summary": "Usually asymptomatic; detection is most often through blood pressure screening.",
            },
            "ADVANCED_SYMPTOMS": {
                "items": ["headache", "dizziness", "blurred vision", "chest discomfort"],
                "summary": "Headache, dizziness and visual change can accompany sustained high readings.",
            },
            "DURATION_PROGRESSION": {
                "summary": "A chronic condition developing over years; risk accumulates with duration and control.",
                "typical_duration_days": None,
            },
            "AGE_CONSIDERATIONS": {
                "summary": "More common with increasing age; isolated systolic hypertension is typical in older adults.",
                "groups": ["older adults"],
            },
            "EXPOSURES": {
                "items": ["high salt intake", "excess alcohol", "physical inactivity"],
                "summary": "Dietary and lifestyle exposures contribute to risk.",
            },
            "CONTRADICTORY_FINDINGS": {
                "items": ["Repeated normal blood pressure readings off treatment", "Headache better explained by migraine"],
                "summary": "Repeatedly normal readings argue against hypertension.",
            },
        },
    },
    "Type 2 diabetes mellitus": {
        "source_key": "ada_standards_diabetes",
        "sections": {
            "EARLY_SYMPTOMS": {
                "items": ["increased thirst", "frequent urination", "fatigue", "blurred vision"],
                "summary": "Thirst, urination and fatigue are common; many people are asymptomatic at diagnosis.",
            },
            "ADVANCED_SYMPTOMS": {
                "items": ["weight loss", "slow wound healing", "swelling", "blurred vision"],
                "summary": "Weight loss, slow healing and visual change reflect prolonged hyperglycaemia.",
            },
            "DURATION_PROGRESSION": {
                "summary": "Develops insidiously over months to years before diagnosis.",
                "typical_duration_days": None,
            },
            "AGE_CONSIDERATIONS": {
                "summary": "Screening becomes relevant from about 35 years, earlier with risk factors.",
                "groups": ["adults", "older adults"],
            },
            "EXPOSURES": {
                "items": ["physical inactivity", "energy-dense diet"],
                "summary": "Lifestyle exposures contribute to insulin resistance.",
            },
            "CONTRADICTORY_FINDINGS": {
                "items": ["Confirmed normal HbA1c and fasting glucose", "Thirst explained by another confirmed cause"],
                "summary": "Normal confirmed glucose testing argues against untreated diabetes.",
            },
        },
    },
    "Ischaemic heart disease": {
        "source_key": "esc_2023_acs",
        "sections": {
            "EARLY_SYMPTOMS": {
                "items": ["chest discomfort", "shortness of breath", "fatigue"],
                "summary": "Exertional chest discomfort or breathlessness is the usual early pattern.",
            },
            "ADVANCED_SYMPTOMS": {
                "items": ["chest pain", "cold sweat", "nausea", "loss of consciousness"],
                "summary": "Pain at rest with sweating, nausea or fainting suggests an acute coronary syndrome.",
            },
            "DURATION_PROGRESSION": {
                "summary": "Stable symptoms may precede an acute event by weeks; acute coronary syndrome evolves over minutes to hours.",
                "typical_duration_days": None,
            },
            "AGE_CONSIDERATIONS": {
                "summary": "Risk rises with age; women often present later and with atypical symptoms.",
                "groups": ["older adults", "people with diabetes"],
            },
            "EXPOSURES": {
                "items": ["tobacco smoke"],
                "summary": "Smoking is a major modifiable exposure.",
            },
            "CONTRADICTORY_FINDINGS": {
                "items": ["Pain reproduced by chest wall palpation", "A confirmed alternative cause of the chest pain"],
                "summary": "Reproducible chest wall pain points away from cardiac ischaemia.",
            },
        },
    },
    "Heart failure": {
        "source_key": "acc_aha_hfsa_2022_heart_failure",
        "sections": {
            "EARLY_SYMPTOMS": {
                "items": ["shortness of breath", "fatigue", "difficulty exercising"],
                "summary": "Exertional breathlessness and fatigue are the usual early features.",
            },
            "ADVANCED_SYMPTOMS": {
                "items": ["swelling", "swollen legs", "dry cough", "rapid heartbeat"],
                "summary": "Fluid retention, breathlessness at rest and cough indicate decompensation.",
            },
            "DURATION_PROGRESSION": {
                "summary": "Usually progressive over weeks to months, with episodes of decompensation.",
                "typical_duration_days": None,
            },
            "AGE_CONSIDERATIONS": {
                "summary": "Predominantly a condition of older adults with cardiac risk factors.",
                "groups": ["older adults"],
            },
            "EXPOSURES": {
                "items": ["excess alcohol", "high salt intake"],
                "summary": "Salt and alcohol can worsen fluid retention.",
            },
            "CONTRADICTORY_FINDINGS": {
                "items": ["Normal natriuretic peptide in an untreated patient", "A confirmed non-cardiac cause of breathlessness"],
                "summary": "A normal natriuretic peptide in an untreated patient argues against heart failure.",
            },
        },
    },
    "Asthma": {
        "source_key": "gina_2024_asthma",
        "sections": {
            "EARLY_SYMPTOMS": {
                "items": ["wheezing", "cough", "chest tightness", "difficulty sleeping"],
                "summary": "Episodic wheeze, night cough and chest tightness are typical.",
            },
            "ADVANCED_SYMPTOMS": {
                "items": ["difficulty breathing", "difficulty exercising", "rapid breathing"],
                "summary": "Breathlessness limiting activity indicates worsening control.",
            },
            "DURATION_PROGRESSION": {
                "summary": "Variable over time, with episodes triggered by allergens, infection or exercise.",
                "typical_duration_days": None,
            },
            "AGE_CONSIDERATIONS": {
                "summary": "Often begins in childhood; can persist, remit or first appear in adulthood.",
                "groups": ["children", "adults"],
            },
            "EXPOSURES": {
                "items": ["allergens", "air pollution", "tobacco smoke"],
                "summary": "Allergen and irritant exposure triggers symptoms.",
            },
            "CONTRADICTORY_FINDINGS": {
                "items": ["No variable airflow limitation on testing", "Focal consolidation on chest imaging"],
                "summary": "Fixed airflow limitation or focal consolidation points to another diagnosis.",
            },
        },
    },
    "Pneumonia": {
        "source_key": "who_pneumonia_fact",
        "sections": {
            "EARLY_SYMPTOMS": {
                "items": ["fever", "cough", "fatigue"],
                "summary": "Fever and cough are the usual early features.",
            },
            "ADVANCED_SYMPTOMS": {
                "items": ["difficulty breathing", "rapid breathing", "chest pain", "confusion"],
                "summary": "Breathlessness, rapid breathing and confusion indicate severe infection.",
            },
            "DURATION_PROGRESSION": {
                "summary": "Acute onset over hours to days; improvement is expected within days of treatment.",
                "typical_duration_days": None,
            },
            "AGE_CONSIDERATIONS": {
                "summary": "Highest risk at the extremes of age; older adults may present without fever.",
                "groups": ["children under 5", "older adults"],
            },
            "EXPOSURES": {
                "items": ["tobacco smoke", "indoor air pollution"],
                "summary": "Smoke exposure increases risk.",
            },
            "CONTRADICTORY_FINDINGS": {
                "items": ["Clear chest imaging with a confirmed alternative diagnosis", "Symptoms limited to the upper airway"],
                "summary": "Clear imaging and upper-airway-only symptoms argue against pneumonia.",
            },
        },
    },
    "Chronic kidney disease": {
        "source_key": "kdigo_2024_ckd",
        "sections": {
            "EARLY_SYMPTOMS": {
                "items": ["fatigue"],
                "summary": "Usually asymptomatic in early stages; detection is through testing.",
            },
            "ADVANCED_SYMPTOMS": {
                "items": ["swelling", "blood in urine", "nausea", "shortness of breath"],
                "summary": "Fluid retention, nausea and breathlessness indicate advanced disease.",
            },
            "DURATION_PROGRESSION": {
                "summary": "Develops over months to years; progression depends on cause and control.",
                "typical_duration_days": None,
            },
            "AGE_CONSIDERATIONS": {
                "summary": "More common with increasing age and with diabetes or hypertension.",
                "groups": ["older adults"],
            },
            "EXPOSURES": {
                "items": [],
                "summary": "No single exposure is required; diabetes and hypertension are the main contributors.",
            },
            "CONTRADICTORY_FINDINGS": {
                "items": ["Persistently normal eGFR and urine albumin", "A transient creatinine rise that resolves"],
                "summary": "Persistently normal kidney tests argue against chronic kidney disease.",
            },
        },
    },
    "Pulmonary tuberculosis": {
        "source_key": "who_tb_guidelines",
        "sections": {
            "EARLY_SYMPTOMS": {
                "items": ["cough", "fever", "night sweats"],
                "summary": "A cough lasting weeks with fever and night sweats is the usual presentation.",
            },
            "ADVANCED_SYMPTOMS": {
                "items": ["weight loss", "loss of appetite", "shortness of breath", "cough"],
                "summary": "Weight loss and breathlessness reflect progressive lung involvement.",
            },
            "DURATION_PROGRESSION": {
                "summary": "Evolves over weeks to months; a two-day history is atypical.",
                "typical_duration_days": None,
            },
            "AGE_CONSIDERATIONS": {
                "summary": "Occurs at any age; risk is higher with immunosuppression, undernutrition and diabetes.",
                "groups": ["adults", "people with immunosuppression"],
            },
            "EXPOSURES": {
                "items": ["close contact with tuberculosis"],
                "summary": "Close contact with an infectious case is the main exposure.",
            },
            "CONTRADICTORY_FINDINGS": {
                "items": ["Symptoms present for only a few days", "A confirmed alternative diagnosis"],
                "summary": "A very short history or a confirmed alternative argues against tuberculosis.",
            },
        },
    },
}


# ----------------------------------------------------------------------
# Seeding
# ----------------------------------------------------------------------

_SIGNIFICANCE_RELATION = {
    SIGNIFICANCE_HIGHLY_DISCRIMINATING: REL_COMMON,
    SIGNIFICANCE_CHARACTERISTIC: REL_COMMON,
    SIGNIFICANCE_COMMON: REL_COMMON,
    SIGNIFICANCE_ASSOCIATED: REL_ASSOCIATED,
    SIGNIFICANCE_POSSIBLE: REL_POSSIBLE,
    SIGNIFICANCE_CONTRADICTING: REL_ASSOCIATED,
}

_EXISTING_SIGNIFICANCE = {
    REL_COMMON: SIGNIFICANCE_COMMON,
    REL_RED_FLAG: SIGNIFICANCE_CHARACTERISTIC,
    REL_ASSOCIATED: SIGNIFICANCE_ASSOCIATED,
    REL_POSSIBLE: SIGNIFICANCE_POSSIBLE,
}


def _quality_for_source(source: ClinicalSource | None) -> str:
    """Evidence quality tier derived from the registered authority tier.

    Tier 1/2 documents are guidelines/WHO material; tier 3 is peer-reviewed
    evidence; tier 4 is education material and is labelled as consensus-level
    supporting context only.
    """
    if source is None:
        return EVIDENCE_QUALITY_CONSENSUS
    if source.authority_tier in (AUTHORITY_TIER_1, AUTHORITY_TIER_2):
        return EVIDENCE_QUALITY_GUIDELINE
    if source.authority_tier == AUTHORITY_TIER_3:
        return EVIDENCE_QUALITY_OBSERVATIONAL
    return EVIDENCE_QUALITY_CONSENSUS


def _seed_sources(db: Session, counts: dict) -> dict[str, ClinicalSource]:
    existing = {s.source_key: s for s in db.query(ClinicalSource).all()}
    for entry in SOURCES_13_8:
        if entry["source_key"] in existing:
            continue
        payload = dict(entry)
        published = payload.pop("publication_date", None)
        row = ClinicalSource(**payload)
        if published:
            row.publication_date = datetime.fromisoformat(published).replace(tzinfo=_UTC)
        db.add(row)
        counts["sources"] += 1
    db.flush()
    return {s.source_key: s for s in db.query(ClinicalSource).all()}


def _source_date(source: ClinicalSource | None) -> str | None:
    value = getattr(source, "publication_date", None)
    return value.date().isoformat() if value else None


def _symptom_ids(db: Session) -> dict[str, int]:
    return {
        (row.canonical_name or "").strip().lower(): row.id
        for row in db.query(SymptomDictionary).all()
    }


def _add_symptom(db: Session, disease: Disease, name: str, significance: str,
                 source: ClinicalSource | None, stage: str, symptom_ids: dict,
                 counts: dict) -> None:
    relation = _SIGNIFICANCE_RELATION.get(significance, REL_ASSOCIATED)
    exists = db.query(DiseaseSymptom).filter(
        DiseaseSymptom.disease_id == disease.id,
        DiseaseSymptom.symptom_name == name,
        DiseaseSymptom.relationship_type == relation,
    ).first()
    if exists is not None:
        return
    direction = (DIRECTION_WEAKENS if significance == SIGNIFICANCE_CONTRADICTING
                 else DIRECTION_SUPPORTS)
    db.add(DiseaseSymptom(
        disease_id=disease.id,
        symptom_name=name,
        relationship_type=relation,
        clinical_significance=significance,
        evidence_category="SYMPTOM_PATTERN",
        direction=direction,
        evidence_level=_quality_for_source(source),
        evidence_quality=_quality_for_source(source),
        review_status=RULE_REVIEW_PENDING,
        symptom_id=symptom_ids.get(name.lower()),
        stage=stage or STAGE_ANY,
        source_id=source.id if source is not None else None,
        source_version=source.version if source is not None else None,
        source_date=_source_date(source),
    ))
    counts["symptoms"] += 1


# Specialty codes used by the seed vocabulary are resolved against the
# specialties catalog. An unknown code is stored as NULL rather than invented
# or forced onto an unrelated specialty.
_SPECIALTY_ALIASES = {
    "GASTROINTESTINAL": "GASTROENTEROLOGY",
    "MUSCULOSKELETAL": "RHEUMATOLOGY",
    "ENT": None,
}


def _specialty_code(db: Session, value: str | None) -> str | None:
    if not value:
        return None
    known = {row.code for row in db.query(Specialty).all()}
    candidate = _SPECIALTY_ALIASES.get(value, value)
    return candidate if candidate in known else None


# Factors that affect how an investigation is interpreted. These are general,
# test-level statements (sampling, timing, assay), not disease claims.
_TEST_FACTORS = {
    "hba1c": (
        "Haemoglobin variants, anaemia, recent transfusion and assay method "
        "can alter the result"
    ),
    "fasting_glucose": (
        "Fasting status, acute stress and assay method affect the value"
    ),
    "glucose_mg_dl": (
        "Fasting status, acute stress and assay method affect the value"
    ),
    "troponin": (
        "Timing of sampling, kidney function and assay method affect the value"
    ),
    "ecg": (
        "Lead placement, patient movement and interpreter experience affect "
        "the tracing"
    ),
    "blood_culture": (
        "Antibiotics before sampling, blood volume and collection technique "
        "affect yield"
    ),
    "urine_culture": (
        "Contamination, prior antibiotics and collection technique affect "
        "results"
    ),
    "chest_xray": (
        "Projection, timing and radiology review affect what is visible"
    ),
}
_TEST_FACTORS_DEFAULT = (
    "Sampling technique, timing and the laboratory's own reference range "
    "affect interpretation"
)


def _test_factors(test_key: str | None, test_name: str | None) -> str:
    for key in (test_key, (test_name or "").strip().lower()):
        if key and key in _TEST_FACTORS:
            return _TEST_FACTORS[key]
    return _TEST_FACTORS_DEFAULT


def _seed_profile_13_8(db: Session, seed: dict, sources: dict, symptom_ids: dict,
                       counts: dict) -> Disease:
    disease = db.query(Disease).filter(
        Disease.canonical_name == seed["canonical_name"]).first()
    if disease is None:
        disease = Disease(canonical_name=seed["canonical_name"], status="ACTIVE")
        db.add(disease)
        db.flush()
        counts["diseases"] += 1

    for field in ("common_name", "icd11_code", "specialty_code", "category", "description"):
        value = seed.get(field)
        if field == "specialty_code":
            value = _specialty_code(db, value)
        if value and not getattr(disease, field):
            setattr(disease, field, value)
    source = sources.get(seed.get("source_key"))
    if disease.source_id is None and source is not None:
        disease.source_id = source.id
    if not disease.aliases_json:
        disease.aliases_json = json.dumps(seed.get("aliases") or {})
    if not disease.profile_status:
        disease.profile_status = RULE_REVIEW_PENDING
    for field, key in (("causes_json", "causes"), ("prevention_json", "prevention"),
                       ("monitoring_json", "monitoring")):
        if not getattr(disease, field) and seed.get(key):
            setattr(disease, field, json.dumps(seed[key]))
    # Emergency warning signs are documented from the advanced-stage features;
    # they are stored as written, not generated.
    advanced = (seed.get("sections") or {}).get("ADVANCED_SYMPTOMS") or {}
    if not disease.red_flags_json and advanced.get("items"):
        disease.red_flags_json = json.dumps(advanced["items"])
    db.flush()

    # 13.8 correction - a stored parameter that cannot distinguish this
    # condition must not remain as "test support". Retiring it is idempotent
    # and also cleans databases seeded before the correction.
    for code in seed.get("retire_findings") or []:
        for row in db.query(DiseaseFinding).filter(
                DiseaseFinding.disease_id == disease.id,
                DiseaseFinding.parameter_code == code).all():
            db.delete(row)
            counts["findings_retired"] = counts.get("findings_retired", 0) + 1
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

    for symptom, significance, source_key, stage in seed.get("symptoms", []):
        _add_symptom(db, disease, symptom, significance, sources.get(source_key),
                     stage, symptom_ids, counts)

    # 13.8 corrections - a relationship that points at another condition's
    # presentation is retired, and a documented significance can be corrected
    # in place. Both are idempotent.
    for name in seed.get("remove_symptoms") or []:
        for row in db.query(DiseaseSymptom).filter(
                DiseaseSymptom.disease_id == disease.id,
                DiseaseSymptom.symptom_name == name).all():
            db.delete(row)
            counts["symptoms_retired"] = counts.get("symptoms_retired", 0) + 1
    for name, significance in (seed.get("update_symptoms") or {}).items():
        for row in db.query(DiseaseSymptom).filter(
                DiseaseSymptom.disease_id == disease.id,
                DiseaseSymptom.symptom_name == name).all():
            row.clinical_significance = significance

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
            negative_interpretation=negative,
            factors_affecting=_test_factors(test_key, test_name),
            review_status=RULE_REVIEW_PENDING,
        ))
        counts["tests"] += 1

    # Backfill the interpretation factor and the resolvable test key for rows
    # inserted before those were set.
    seed_keys = {
        entry[0]: entry[4] for entry in seed.get("tests", [])
        if len(entry) > 4 and entry[4]
    }
    for row in db.query(DiseaseTest).filter(
            DiseaseTest.disease_id == disease.id).all():
        if not row.factors_affecting:
            row.factors_affecting = _test_factors(row.test_key, row.test_name)
        if not row.test_key and row.test_name in seed_keys:
            row.test_key = seed_keys[row.test_name]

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
                jurisdiction=guideline.get("jurisdiction", "GLOBAL"),
                url=src.official_url if src is not None else None,
                status=SOURCE_STATUS_ACTIVE,
            ))
            counts["guidelines"] += 1
    db.flush()
    return disease


def _seed_sections(db: Session, disease: Disease, sections: dict,
                   default_source: ClinicalSource | None, sources: dict,
                   counts: dict, source_key: str | None = None) -> None:
    for key, content in (sections or {}).items():
        if key not in ("EARLY_SYMPTOMS", "ADVANCED_SYMPTOMS",
                       "DURATION_PROGRESSION", "AGE_CONSIDERATIONS",
                       "EXPOSURES", "CONTRADICTORY_FINDINGS"):
            continue
        exists = db.query(DiseaseProfileSection).filter(
            DiseaseProfileSection.disease_id == disease.id,
            DiseaseProfileSection.section_key == key,
        ).first()
        if exists is not None:
            continue
        source = sources.get(source_key) if source_key else default_source
        db.add(DiseaseProfileSection(
            disease_id=disease.id,
            section_key=key,
            content_json=json.dumps(content),
            source_id=source.id if source is not None else None,
            source_version=source.version if source is not None else None,
            evidence_quality=_quality_for_source(source),
            review_status=RULE_REVIEW_PENDING,
        ))
        counts["profile_sections"] += 1


def _backfill_relationship_metadata(db: Session, sources: dict,
                                    symptom_ids: dict, counts: dict) -> None:
    """Fill the 13.8 relationship columns for pre-existing curated rows.

    The significance is mapped from the stored relationship type - a
    reclassification of existing knowledge, not new clinical information. The
    review state stays PENDING_REVIEW because no clinician has reviewed it.
    """
    source_by_id = {source.id: source for source in sources.values()}
    rows = db.query(DiseaseSymptom).filter(
        DiseaseSymptom.clinical_significance.is_(None)).all()
    for row in rows:
        source = source_by_id.get(row.source_id)
        row.clinical_significance = _EXISTING_SIGNIFICANCE.get(
            row.relationship_type, SIGNIFICANCE_ASSOCIATED)
        row.evidence_category = row.evidence_category or "SYMPTOM_PATTERN"
        row.direction = row.direction or (
            DIRECTION_WEAKENS
            if row.clinical_significance == SIGNIFICANCE_CONTRADICTING
            else DIRECTION_SUPPORTS)
        row.evidence_quality = row.evidence_quality or _quality_for_source(source)
        row.review_status = row.review_status or RULE_REVIEW_PENDING
        row.symptom_id = row.symptom_id or symptom_ids.get(
            (row.symptom_name or "").lower())
        row.stage = row.stage or STAGE_ANY
        row.source_date = row.source_date or _source_date(source)
        counts["relationship_metadata"] += 1
    db.flush()


# The 20 required fields of the disease knowledge model. Each entry is
# (label, predicate over a pre-built facts dict). Missing entries are reported
# verbatim in profile_gaps_json - never filled with generated text.
PROFILE_FIELD_LABELS = (
    "Disease name", "Alternative medical names", "ICD-11 code",
    "Common symptoms", "Characteristic symptoms", "Distinguishing symptoms",
    "Early-stage symptoms", "Advanced-stage symptoms",
    "Typical duration and progression", "Associated risk factors",
    "Age-related considerations", "Environmental and travel exposures",
    "Supporting clinical findings", "Contradictory findings",
    "Relevant laboratory investigations", "Diagnostic test interpretations",
    "Possible complications", "Emergency warning signs",
    "Differential diagnoses", "Reliable references",
)


def profile_completeness(db: Session, disease: Disease) -> tuple[float, list[str]]:
    """Measured completeness over the 20 required fields (no estimates)."""
    symptoms = db.query(DiseaseSymptom).filter(
        DiseaseSymptom.disease_id == disease.id).all()
    risk = db.query(DiseaseRiskFactor).filter(
        DiseaseRiskFactor.disease_id == disease.id).all()
    findings = db.query(DiseaseFinding).filter(
        DiseaseFinding.disease_id == disease.id).all()
    tests = db.query(DiseaseTest).filter(
        DiseaseTest.disease_id == disease.id).all()
    complications = db.query(DiseaseComplication).filter(
        DiseaseComplication.disease_id == disease.id).all()
    differentials = db.query(DiseaseDifferential).filter(
        DiseaseDifferential.disease_id == disease.id).all()
    sections = {
        row.section_key: json.loads(row.content_json or "{}")
        for row in db.query(DiseaseProfileSection).filter(
            DiseaseProfileSection.disease_id == disease.id).all()
    }
    rules = db.query(DiseaseDiscriminator).filter(
        DiseaseDiscriminator.disease_id == disease.id).all()
    try:
        aliases = json.loads(disease.aliases_json or "{}")
    except (TypeError, ValueError):
        aliases = {}
    try:
        red_flags = json.loads(disease.red_flags_json or "[]")
    except (TypeError, ValueError):
        red_flags = []

    significance = {(row.clinical_significance or "").upper() for row in symptoms}
    section_items = {
        key: bool((value or {}).get("items")) for key, value in sections.items()
    }
    duration_summary = bool(
        (sections.get("DURATION_PROGRESSION") or {}).get("summary"))
    age_summary = bool(
        (sections.get("AGE_CONSIDERATIONS") or {}).get("summary"))
    exposure_items = section_items.get("EXPOSURES") or any(
        row.category in ("exposure", "environmental") for row in risk)
    contradictions = section_items.get("CONTRADICTORY_FINDINGS") or any(
        row.direction in (DIRECTION_WEAKENS, DIRECTION_EXCLUDES) for row in rules)
    interpretations = any(
        row.positive_interpretation and (row.negative_interpretation
                                         or row.negative_limitation)
        for row in tests)
    sources = bool(disease.source_id) and any(row.source_id for row in symptoms)

    facts = [
        bool(disease.canonical_name),
        any(bool(v) for v in aliases.values()),
        bool(disease.icd11_code),
        bool(significance & {SIGNIFICANCE_COMMON, SIGNIFICANCE_CHARACTERISTIC,
                             SIGNIFICANCE_HIGHLY_DISCRIMINATING}),
        bool(significance & {SIGNIFICANCE_CHARACTERISTIC,
                             SIGNIFICANCE_HIGHLY_DISCRIMINATING}),
        bool(significance & {SIGNIFICANCE_HIGHLY_DISCRIMINATING}) or bool(differentials),
        section_items.get("EARLY_SYMPTOMS", False),
        section_items.get("ADVANCED_SYMPTOMS", False),
        duration_summary,
        bool(risk),
        age_summary,
        exposure_items,
        bool(findings) or bool(tests),
        contradictions,
        bool(tests),
        interpretations,
        bool(complications),
        bool(red_flags) or section_items.get("ADVANCED_SYMPTOMS", False),
        bool(differentials),
        sources,
    ]
    gaps = [label for label, ok in zip(PROFILE_FIELD_LABELS, facts) if not ok]
    return round(sum(1 for ok in facts if ok) / len(facts), 3), gaps


def _recompute_profiles(db: Session, counts: dict) -> None:
    for disease in db.query(Disease).filter(Disease.status == "ACTIVE").all():
        score, gaps = profile_completeness(db, disease)
        if disease.profile_completeness != score:
            disease.profile_completeness = score
            counts["completeness_updated"] += 1
        payload = json.dumps(gaps)
        if disease.profile_gaps_json != payload:
            disease.profile_gaps_json = payload
    db.flush()


def seed_clinical_intelligence_13_8(db: Session) -> dict:
    """Seed the 13.8 knowledge expansion (idempotent, additive)."""
    from backend.database.clinical_seed_13_8_b import PROFILES_13_8_B

    counts = {
        "sources": 0, "diseases": 0, "disease_codes": 0, "symptoms": 0,
        "risk_factors": 0, "findings": 0, "tests": 0, "complications": 0,
        "differentials": 0, "guidelines": 0, "discriminators": 0,
        "profile_sections": 0, "relationship_metadata": 0,
        "completeness_updated": 0,
    }
    sources = _seed_sources(db, counts)
    symptom_ids = _symptom_ids(db)
    profiles = list(PROFILES_13_8_A) + list(PROFILES_13_8_B)

    for seed in profiles:
        _seed_profile_13_8(db, seed, sources, symptom_ids, counts)
    db.flush()

    # Differentials need every referenced profile to exist first.
    for seed in profiles:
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

    for seed in profiles:
        disease = db.query(Disease).filter(
            Disease.canonical_name == seed["canonical_name"]).first()
        if disease is None:
            continue
        _seed_discriminators(db, disease, seed.get("discriminators", []),
                             sources, counts)
        _seed_sections(db, disease, seed.get("sections") or {},
                       sources.get(seed.get("source_key")), sources, counts)

    for disease_name, payload in SECTIONS_13_8_EXISTING.items():
        disease = db.query(Disease).filter(
            Disease.canonical_name == disease_name).first()
        if disease is None:
            continue
        _seed_sections(db, disease, payload["sections"],
                       sources.get(payload["source_key"]), sources, counts,
                       source_key=payload["source_key"])

    _backfill_relationship_metadata(db, sources, symptom_ids, counts)
    _recompute_profiles(db, counts)
    db.commit()
    return counts


__all__ = [
    "SOURCES_13_8",
    "PROFILES_13_8_A",
    "SECTIONS_13_8_EXISTING",
    "PROFILE_FIELD_LABELS",
    "profile_completeness",
    "seed_clinical_intelligence_13_8",
    "ENGINE_VERSION",
]
