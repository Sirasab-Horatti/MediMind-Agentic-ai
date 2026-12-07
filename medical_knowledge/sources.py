"""
MediMind 7.0 - curated knowledge sources + patient-education topics.

`KNOWLEDGE_SOURCES` seeds the ``knowledge_sources`` registry (admin
manageable). Each entry pairs the guideline METADATA with short
patient-education explanations WRITTEN FROM that source. Education
content is stored verbatim and served as-is - never generated at answer
time - so what the user reads is exactly what the curator wrote.

`EDUCATION_TOPICS` map patient-facing topic ids to the parameter keys
the cardiac analyzer extracts, so `/cardiac/knowledge` pages are driven
by real extracted field names (no fake analyzers - spec section 25).

Safety: no diagnoses, no medication start/stop advice. Explanations
describe WHAT a measurement is and WHY professionals look at it.
"""

from __future__ import annotations

# ----------------------------------------------------------------------
# Curated knowledge sources. `explanations` maps cardiac parameter keys
# to short education texts authored from the cited document. These are
# the ONLY texts the knowledge service will serve for term explanations.
# ----------------------------------------------------------------------

KNOWLEDGE_SOURCES: list[dict] = [
    {
        "source_key": "aha_acc_2007_ecg_standardization",
        "source_name": "AHA/ACC/HRS ECG Standardization and Interpretation",
        "organization": "American Heart Association / American College of Cardiology / Heart Rhythm Society",
        "title": "Recommendations for the Standardization and Interpretation of the Electrocardiogram",
        "version": "2007",
        "specialty": "CARDIAC",
        "url": "https://www.ahajournals.org/doi/10.1161/circulationaha.106.180200",
        "status": "ACTIVE",
        "explanations": {
            "heart_rate": (
                "Heart rate is the number of times your heart beats in one minute. "
                "For most adults at rest it is commonly between 60 and 100 beats per minute, "
                "which is why ECG reports print that range beside the value. Trained athletes "
                "can have lower resting rates, and fever, stress, medicines and activity can "
                "raise it. Doctors read your rate together with your rhythm and symptoms."
            ),
            "rhythm": (
                "Rhythm describes where each heartbeat starts and how regularly it follows. "
                "In 'sinus rhythm' every beat starts in the heart's natural pacemaker - the "
                "usual, orderly pattern. Reports also describe rhythms that start elsewhere, "
                "such as atrial fibrillation. The rhythm line on your ECG is the report's own "
                "description, and doctors interpret it together with the rest of the tracing."
            ),
            "pr_interval_ms": (
                "The PR interval measures, in milliseconds, how long the electrical impulse "
                "takes to travel from the heart's upper chambers to the lower chambers. "
                "ECG reports commonly print a range of about 120 to 200 ms. Longer or shorter "
                "values can describe how the electrical pathway conducts, which your doctor "
                "interprets in the context of the whole tracing."
            ),
            "qrs_duration_ms": (
                "QRS duration measures, in milliseconds, how quickly the heart's lower "
                "chambers (ventricles) activate electrically. A common printed range is "
                "below about 120 ms. A wider QRS can describe several different conduction "
                "patterns, and cardiologists read it alongside the other ECG findings."
            ),
            "qt_ms": (
                "The QT interval measures how long the lower chambers take to contract and "
                "electrically reset. Because this time naturally varies with heart rate, "
                "reports also print a rate-corrected value (QTc), which is what doctors "
                "usually review."
            ),
            "axis": (
                "The cardiac axis describes the overall direction of the heart's electrical "
                "activity as seen from the ECG leads. Reports may describe it as normal, "
                "left or right deviated, or indeterminate. Axis is one of many ECG features "
                "and is interpreted together with the rest of the tracing."
            ),
            "ecg_basics": (
                "An electrocardiogram (ECG or EKG) records the heart's electrical activity "
                "from electrodes on the skin. It reports your heart rate and rhythm, and "
                "measures intervals such as PR, QRS and QT that describe how the impulse "
                "travels. An ECG is one piece of information - doctors combine it with your "
                "history, examination and other tests."
            ),
        },
    },
    {
        "source_key": "ehra_2020_qtc_interpretation",
        "source_name": "EHRA Position Paper - QTc Interval Interpretation",
        "organization": "European Heart Rhythm Association",
        "title": "QTc interval prolongation: thresholds and interpretation (position paper)",
        "version": "2020",
        "specialty": "CARDIAC",
        "url": "https://www.escardio.org/working-groups/ehra",
        "status": "ACTIVE",
        "explanations": {
            "qtc_ms": (
                "QTc is the QT interval corrected for heart rate, so it can be compared "
                "between people with different pulse rates. Many laboratories consider values "
                "up to about 460 ms in women and 450 ms in men within common limits, and mark "
                "longer values - especially above 500 ms - for review. Some necessary "
                "medicines can lengthen the QTc, which is why doctors relate it to your "
                "medicine list."
            ),
        },
    },
    {
        "source_key": "acc_aha_hfsa_2022_heart_failure",
        "source_name": "AHA/ACC/HFSA Guideline for the Management of Heart Failure",
        "organization": "American Heart Association / American College of Cardiology / Heart Failure Society of America",
        "title": "2022 AHA/ACC/HFSA Guideline for the Management of Heart Failure",
        "version": "2022",
        "specialty": "CARDIAC",
        "url": "https://www.ahajournals.org/doi/10.1161/CIR.0000000000001063",
        "status": "ACTIVE",
        "explanations": {
            "ejection_fraction": (
                "Ejection fraction (EF) is the percentage of blood the heart's main pumping "
                "chamber pushes out with each beat. A healthy heart typically ejects about "
                "half or more; guideline texts commonly describe roughly 40-49% as mildly "
                "reduced and below 40% as reduced. EF guides how doctors classify and monitor "
                "heart-muscle function, and it is always interpreted together with your "
                "symptoms and other test results."
            ),
            "echocardiogram_basics": (
                "An echocardiogram (echo) is an ultrasound of the heart. It shows the pumping "
                "chambers' size and motion, the heart valves opening and closing, and it "
                "measures ejection fraction. It does not use radiation. Cardiologists read "
                "the echo images together with your history and examination."
            ),
            "wall_motion_findings": (
                "Wall-motion describes how uniformly the heart muscle contracts. Some parts "
                "moving less than others can reflect areas supplied by narrowed arteries or "
                "prior injury. The echo report describes what was seen; a cardiologist "
                "interprets what it means for you."
            ),
        },
    },
    {
        "source_key": "esc_2023_acs_troponin",
        "source_name": "ESC Guidelines for the Management of Acute Coronary Syndromes",
        "organization": "European Society of Cardiology",
        "title": "2023 ESC Guidelines for the management of acute coronary syndromes",
        "version": "2023",
        "specialty": "CARDIAC",
        "url": "https://academic.oup.com/eurheartj/article/44/38/3720/7259740",
        "status": "ACTIVE",
        "explanations": {
            "troponin": (
                "Troponin is a protein inside heart-muscle cells. When heart muscle is "
                "injured, troponin enters the blood, so emergency departments measure it when "
                "a heart attack is possible. Modern high-sensitivity assays detect very small "
                "amounts, and each laboratory prints its own reference limit - which is why "
                "the value must be read against the limit on your report, the timing of the "
                "blood test, and your symptoms, by a healthcare professional."
            ),
        },
    },
    {
        "source_key": "nhlbi_atp3_lipids",
        "source_name": "NHLBI ATP III Cholesterol Classification",
        "organization": "National Heart, Lung, and Blood Institute (National Cholesterol Education Program)",
        "title": "Third Report of the Expert Panel on Detection, Evaluation, and Treatment of High Blood Cholesterol in Adults (Adult Treatment Panel III)",
        "version": "2002 (update 2004)",
        "specialty": "CARDIAC",
        "url": "https://www.nhlbi.nih.gov/files/docs/resources/heart/atp-3-cholesterol-full-report.pdf",
        "status": "ACTIVE",
        "explanations": {
            "ldl_mg_dl": (
                "LDL cholesterol is often called 'bad' cholesterol because higher levels are "
                "associated with fatty build-up inside artery walls. Common lab reporting "
                "describes below 100 mg/dL as optimal, 100-129 as near optimal, 130-159 as "
                "borderline high, 160-189 as high, and 190 and above as very high. Your "
                "personal goal can differ depending on your overall cardiovascular risk, so "
                "doctors set it individually."
            ),
            "hdl_mg_dl": (
                "HDL cholesterol is often called 'good' cholesterol because it helps carry "
                "cholesterol away from the arteries. Common lab reporting describes below "
                "40 mg/dL in men or below 50 mg/dL in women as low. HDL is one part of the "
                "full lipid picture, read together with LDL, triglycerides and total cholesterol."
            ),
            "total_cholesterol_mg_dl": (
                "Total cholesterol is the overall amount of cholesterol in your blood, made "
                "up mostly of LDL and HDL. Common lab reporting describes below 200 mg/dL as "
                "desirable, 200-239 as borderline high, and 240 and above as high. It is "
                "interpreted as part of the complete lipid profile."
            ),
            "triglycerides_mg_dl": (
                "Triglycerides are the most common type of fat in the blood, and they rise "
                "after meals - which is why lipid panels ask you to fast. Common reporting "
                "describes below 150 mg/dL as normal, 150-199 as borderline high, 200-499 as "
                "high, and 500 and above as very high."
            ),
            "lipid_profile": (
                "A lipid profile is a blood test group: total cholesterol, LDL, HDL and "
                "triglycerides. Together they describe the fats circulating in your blood "
                "that relate to long-term cardiovascular risk. Results are interpreted as a "
                "set, alongside blood pressure, smoking, diabetes and family history."
            ),
        },
    },
    {
        "source_key": "acc_aha_2017_hypertension",
        "source_name": "ACC/AHA Guideline for High Blood Pressure in Adults",
        "organization": "American College of Cardiology / American Heart Association",
        "title": "2017 Guideline for the Prevention, Detection, Evaluation, and Management of High Blood Pressure in Adults",
        "version": "2017",
        "specialty": "CARDIAC",
        "url": "https://www.ahajournals.org/doi/10.1161/HYP.0000000000000065",
        "status": "ACTIVE",
        "explanations": {
            "systolic_bp": (
                "Systolic blood pressure is the pressure in your arteries while the heart "
                "beats. The 2017 ACC/AHA guideline categories describe below 120 mm Hg as "
                "normal, 120-129 as elevated, and 130-139 or above as stage 1 and stage 2 "
                "hypertension. Blood pressure varies through the day and between readings, "
                "so diagnosis relies on several properly measured readings over time."
            ),
            "diastolic_bp": (
                "Diastolic blood pressure is the pressure between heartbeats, when the heart "
                "relaxes. In the guideline categories it is read together with the systolic "
                "value to classify blood pressure. Both numbers are reported in mm Hg."
            ),
            "blood_pressure": (
                "Blood pressure is written as two numbers: systolic over diastolic, in "
                "mm Hg. It naturally rises with activity and falls at rest, and it is one of "
                "the most important routinely measured health numbers. Doctors diagnose "
                "hypertension using a series of readings, not a single value."
            ),
        },
    },
    {
        "source_key": "esc_2024_atrial_fibrillation",
        "source_name": "ESC Guidelines for the Management of Atrial Fibrillation",
        "organization": "European Society of Cardiology",
        "title": "2024 ESC Guidelines for the management of atrial fibrillation",
        "version": "2024",
        "specialty": "CARDIAC",
        "url": "https://academic.oup.com/eurheartj/article/45/36/3314/7741372",
        "status": "ACTIVE",
        "explanations": {
            "atrial_fibrillation": (
                "Atrial fibrillation is a rhythm in which the heart's upper chambers beat "
                "in a fast, disorganized way, so the pulse can feel irregular. ECG reports "
                "may note it in their impression. It is an important finding that doctors "
                "manage deliberately - if your report mentions it, share the report with "
                "your healthcare professional promptly."
            ),
        },
    },
    {
        "source_key": "esc_eacts_2021_valve_disease",
        "source_name": "ESC/EACTS Guidelines for the Management of Valvular Heart Disease",
        "organization": "European Society of Cardiology / European Association for Cardio-Thoracic Surgery",
        "title": "2021 ESC/EACTS Guidelines for the management of valvular heart disease",
        "version": "2021",
        "specialty": "CARDIAC",
        "url": "https://academic.oup.com/eurheartj/article/43/7/561/6273580",
        "status": "ACTIVE",
        "explanations": {
            "valve_findings": (
                "The heart's four one-way valves keep blood moving forward. Echo reports "
                "describe valves as opening normally, or with narrowing (stenosis) or "
                "leaking (regurgitation), often graded as mild, moderate or severe. Grading "
                "and decisions belong to a cardiologist, who weighs the grade together with "
                "your symptoms."
            ),
        },
    },
    {
        "source_key": "ada_standards_diabetes",
        "source_name": "ADA Standards of Care in Diabetes - Diagnostic Criteria",
        "organization": "American Diabetes Association",
        "title": "Standards of Care in Diabetes (current edition)",
        "version": "annual edition",
        "specialty": "DIABETES",
        "url": "https://diabetesjournals.org/care",
        "status": "ACTIVE",
        "explanations": {
            "glucose_mg_dl": (
                "Glucose is the sugar in your blood, your body's main fuel. Fasting values "
                "below 100 mg/dL are commonly reported as normal, 100-125 as increased risk, "
                "and 126 or above on a separate occasion as a level doctors investigate "
                "further for diabetes. Values also depend on when you last ate, so labs "
                "print whether the test was fasting."
            ),
            "hba1c": (
                "HbA1c reflects your average blood sugar over roughly the past two to three "
                "months, because glucose attaches to the hemoglobin inside red blood cells "
                "over their lifespan. Unlike a fasting glucose sample, it does not change with "
                "a single meal. Many labs print a reference range around 4.0-5.6 % for people "
                "without diabetes; higher values are one of the criteria doctors use when "
                "assessing diabetes, always alongside the full clinical picture."
            ),
            "fasting_glucose": (
                "Fasting glucose is measured after at least eight hours without food, usually "
                "overnight. Common printed reference ranges are around 70-100 mg/dL; values "
                "above 126 mg/dL on more than one occasion are among the criteria doctors use "
                "when assessing diabetes. Because the result depends on the fast being genuine, "
                "labs note when the sample was taken."
            ),
            "random_glucose": (
                "Random glucose is taken at any time of day, regardless of your last meal. "
                "Because meals naturally raise blood sugar, doctors interpret random values "
                "together with symptoms and other tests rather than on their own. Very high "
                "values or very low values deserve prompt professional attention."
            ),
            "post_meal_glucose": (
                "Post-meal (post-prandial) glucose is commonly measured two hours after a meal "
                "and shows how efficiently your body clears a glucose rise. Many labs print a "
                "reference below about 140 mg/dL at the two-hour mark. It is interpreted "
                "together with fasting values and HbA1c, never alone."
            ),
            "insulin": (
                "Insulin is the hormone that moves glucose from the blood into cells. Fasting "
                "insulin assays differ between laboratories, so the same sample can give "
                "different numbers in different labs; doctors interpret insulin results "
                "together with glucose values and the clinical context."
            ),
            "urine_glucose": (
                "Urine glucose means glucose spilled into the urine. This usually happens only "
                "when blood sugar is higher than the kidneys' reabsorption threshold, so a "
                "positive finding is one more piece of information doctors consider - it is "
                "not a glucose number itself."
            ),
            "urine_ketones": (
                "Ketones are acids the body produces when it burns fat instead of glucose for "
                "energy. Small amounts can appear during fasting or illness, but larger amounts "
                "in someone with diabetes can signal a serious problem that needs prompt "
                "medical attention. If your report notes ketones, share it with a healthcare "
                "professional promptly."
            ),
        },
    },
    {
        "source_key": "ada_2023_comorbidities_lipids",
        "source_name": "ADA Standards of Care - Comorbidities (lipid management)",
        "organization": "American Diabetes Association",
        "title": "Standards of Care in Diabetes (current edition)",
        "version": "annual edition",
        "specialty": "DIABETES",
        "url": "https://diabetesjournals.org/care",
        "status": "ACTIVE",
        "explanations": {},
    },
    {
        "source_key": "aha_2022_ecg_axis",
        "source_name": "AHA ECG Interpretation - Cardiac Axis",
        "organization": "American Heart Association",
        "title": "Standardization and interpretation of the electrocardiogram: axis determination",
        "version": "2007 (reaffirmed)",
        "specialty": "CARDIAC",
        "url": "https://www.ahajournals.org/doi/10.1161/circulationaha.106.180200",
        "status": "ACTIVE",
        "explanations": {},
    },
]

# ----------------------------------------------------------------------
# Patient-education topics for /cardiac/knowledge. `parameters` lists the
# cardiac analyzer keys each topic explains (drives real report links).
# ----------------------------------------------------------------------

EDUCATION_TOPICS: list[dict] = [
    {
        "topic_id": "ecg_basics",
        "title": "ECG basics",
        "summary": "What an electrocardiogram records and what the printed values mean.",
        "specialty": "CARDIAC",
        "source_key": "aha_acc_2007_ecg_standardization",
        "parameters": ["heart_rate", "rhythm", "pr_interval_ms", "qrs_duration_ms", "qt_ms", "qtc_ms", "axis"],
    },
    {
        "topic_id": "echocardiogram_basics",
        "title": "Echocardiogram basics",
        "summary": "The ultrasound test that shows pumping chambers, valves and ejection fraction.",
        "specialty": "CARDIAC",
        "source_key": "acc_aha_hfsa_2022_heart_failure",
        "parameters": ["ejection_fraction", "chamber_measurements", "valve_findings", "wall_motion_findings"],
    },
    {
        "topic_id": "ejection_fraction",
        "title": "Ejection fraction",
        "summary": "The percentage of blood pumped out with each beat, and how it is classified.",
        "specialty": "CARDIAC",
        "source_key": "acc_aha_hfsa_2022_heart_failure",
        "parameters": ["ejection_fraction"],
    },
    {
        "topic_id": "heart_rhythm",
        "title": "Heart rhythm terminology",
        "summary": "Sinus rhythm, atrial fibrillation and other rhythm words on ECG reports.",
        "specialty": "CARDIAC",
        "source_key": "esc_2024_atrial_fibrillation",
        "parameters": ["rhythm", "heart_rate"],
    },
    {
        "topic_id": "cardiac_biomarkers",
        "title": "Cardiac biomarkers",
        "summary": "Troponin and how laboratory reference limits are used.",
        "specialty": "CARDIAC",
        "source_key": "esc_2023_acs_troponin",
        "parameters": ["troponin"],
    },
    {
        "topic_id": "lipid_profile",
        "title": "Lipid profile",
        "summary": "Total cholesterol, LDL, HDL and triglycerides as one picture.",
        "specialty": "CARDIAC",
        "source_key": "nhlbi_atp3_lipids",
        "parameters": ["total_cholesterol_mg_dl", "ldl_mg_dl", "hdl_mg_dl", "triglycerides_mg_dl"],
    },
    {
        "topic_id": "blood_pressure",
        "title": "Blood pressure",
        "summary": "Systolic and diastolic values and the guideline categories.",
        "specialty": "CARDIAC",
        "source_key": "acc_aha_2017_hypertension",
        "parameters": ["systolic_bp", "diastolic_bp"],
    },
    # ------------------------------------------------------------------
    # 8.5: diabetes education topics (§14) - evidence-supported material
    # only; education is kept separate from patient-specific assessment.
    # ------------------------------------------------------------------
    {
        "topic_id": "hba1c",
        "title": "HbA1c",
        "summary": "The three-month average blood-sugar measure and what the printed value means.",
        "specialty": "DIABETES",
        "source_key": "ada_standards_diabetes",
        "parameters": ["hba1c"],
    },
    {
        "topic_id": "blood_glucose_measurements",
        "title": "Blood glucose measurements",
        "summary": "Fasting, random and post-meal glucose - why the timing of the sample matters.",
        "specialty": "DIABETES",
        "source_key": "ada_standards_diabetes",
        "parameters": ["fasting_glucose", "random_glucose", "post_meal_glucose", "glucose_mg_dl"],
    },
    {
        "topic_id": "diabetes_report_terminology",
        "title": "Diabetes report terminology",
        "summary": "Common words on diabetes reports: glycemic control, impaired fasting glucose and more.",
        "specialty": "DIABETES",
        "source_key": "ada_standards_diabetes",
        "parameters": ["hba1c", "fasting_glucose"],
    },
    {
        "topic_id": "insulin",
        "title": "Insulin",
        "summary": "The hormone behind glucose control and why assay results vary between labs.",
        "specialty": "DIABETES",
        "source_key": "ada_standards_diabetes",
        "parameters": ["insulin"],
    },
    {
        "topic_id": "urine_glucose_ketones",
        "title": "Urine glucose and ketones",
        "summary": "What spilled glucose and detected ketones in urine can mean.",
        "specialty": "DIABETES",
        "source_key": "ada_standards_diabetes",
        "parameters": ["urine_glucose", "urine_ketones"],
    },
    {
        "topic_id": "lipid_measurements_diabetes",
        "title": "Lipid measurements in diabetes reports",
        "summary": "Cholesterol and triglyceride values that often appear alongside glucose results.",
        "specialty": "DIABETES",
        "source_key": "ada_2023_comorbidities_lipids",
        "parameters": ["ldl_mg_dl", "hdl_mg_dl", "total_cholesterol_mg_dl", "triglycerides_mg_dl"],
    },
]

__all__ = ["KNOWLEDGE_SOURCES", "EDUCATION_TOPICS"]
