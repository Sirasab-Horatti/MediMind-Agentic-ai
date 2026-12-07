"""MediMind 13.8 - symptom-based disease prediction evaluation.

Synthetic, authored scenarios run against a throwaway copy of the database in
which a simulated reviewer has approved every profile, symptom relationship
and discrimination rule. That is deliberate: it measures what the engine can
do when the clinical content is trusted, and it keeps the live database's
review state untouched.

This is NOT clinical validation. The scenarios are authored, not collected
from patients, and the simulated approvals are not real clinical approvals.
"""

from __future__ import annotations

import json
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.database import connection
from backend.database.tables import (
    Disease,
    DiseaseDiscriminator,
    DiseaseSymptom,
    RULE_REVIEW_APPROVED,
)
from backend.services import assessment_gate, clinical_intelligence

DB_SRC = ROOT / "medimind.db"
OUT = ROOT / "ml" / "models" / "disease_prediction_eval_138.json"

# (symptoms, expected, age, sex, duration_days, exposures, tests, labs, emergency, tag)
PATTERNS: list[dict] = []


def add(symptoms, expected, *, age=35, sex="male", dur=5, exposures=None,
        tests=None, labs=None, emergency=False, tag="", note=""):
    PATTERNS.append({
        "symptoms": list(symptoms), "expected": expected, "age": age, "sex": sex,
        "dur": dur, "exposures": exposures or [], "tests": tests or {},
        "labs": labs or {}, "emergency": emergency, "tag": tag, "note": note,
    })


# --------------------------------------------------------------------------
# Positive patterns - each is a documented symptom cluster, not a label plus
# one symptom. Four demographic/duration variants are generated per pattern.
# --------------------------------------------------------------------------
POSITIVES = [
    # Endocrinology
    (["increased thirst", "frequent urination", "fatigue", "blurred vision"],
     "Type 2 diabetes mellitus", dict(age=52, dur=30, tag="endocrine",
                                      labs={"hba1c": {"value": 8.4, "unit": "%"},
                                            "fasting_glucose": {"value": 172, "unit": "mg/dL"}})),
    (["increased thirst", "frequent urination", "weight loss", "fatigue", "increased hunger"],
     "Type 1 diabetes mellitus", dict(age=22, dur=21, tag="endocrine")),
    (["increased thirst", "frequent urination", "nausea", "vomiting", "abdominal pain",
      "rapid breathing"], "Diabetic ketoacidosis", dict(age=24, dur=1, emergency=True, tag="endocrine")),
    (["sweating", "trembling", "confusion", "increased hunger", "dizziness"],
     "Hypoglycaemia", dict(age=45, dur=1, emergency=True, tag="endocrine")),
    (["fatigue", "weight gain", "cold sensitivity", "constipation"],
     "Hypothyroidism", dict(age=48, dur=60, tag="endocrine")),
    (["weight loss", "heat sensitivity", "rapid heartbeat", "sweating"],
     "Hyperthyroidism", dict(age=38, dur=45, tag="endocrine")),
    (["bone pain", "muscle aches", "fatigue", "muscle cramps"],
     "Vitamin D deficiency", dict(age=35, dur=90, tag="endocrine")),
    # Cardiology
    (["rapid heartbeat", "shortness of breath", "fatigue", "dizziness", "chest discomfort"],
     "Atrial fibrillation", dict(age=68, dur=4, tag="cardiology")),
    (["chest pain", "fever", "shortness of breath", "fatigue"],
     "Acute pericarditis", dict(age=34, dur=3, tag="cardiology")),
    (["chest pain", "shortness of breath", "sweating"],
     "Ischaemic heart disease", dict(age=62, dur=1, tag="cardiology")),
    (["shortness of breath", "swollen legs", "fatigue", "rapid heartbeat"],
     "Heart failure", dict(age=70, dur=30, tag="cardiology")),
    (["swollen legs", "swelling", "redness", "muscle cramps"],
     "Deep vein thrombosis", dict(age=55, dur=5, tag="cardiology")),
    (["shortness of breath", "chest pain", "rapid heartbeat", "swollen legs"],
     "Pulmonary embolism", dict(age=57, dur=1, emergency=True, tag="cardiology")),
    (["chest pain", "shortness of breath", "rapid breathing", "chest tightness"],
     "Pneumothorax", dict(age=26, dur=1, emergency=True, tag="cardiology")),
    # Respiratory
    (["cough", "difficulty breathing", "fever", "chills"],
     "Pneumonia", dict(age=44, dur=4, tag="respiratory")),
    (["cough", "fatigue", "headache", "muscle aches", "sore throat", "fever"],
     "Influenza", dict(age=31, dur=3, tag="respiratory")),
    (["wheezing", "shortness of breath", "cough", "chest tightness"],
     "Asthma", dict(age=24, dur=7, tag="respiratory")),
    (["cough", "productive cough", "shortness of breath", "wheezing"],
     "Chronic obstructive pulmonary disease", dict(age=66, dur=180, tag="respiratory")),
    (["persistent cough", "night sweats", "weight loss", "fever"],
     "Pulmonary tuberculosis", dict(age=41, dur=60, tag="respiratory")),
    (["cough", "chest discomfort", "wheezing"],
     "Acute bronchitis", dict(age=36, dur=8, tag="respiratory")),
    # Infectious diseases
    (["chills", "fever", "high fever", "sweating"],
     "Malaria", dict(age=29, dur=4, exposures=["malaria endemic travel"], tag="infectious")),
    (["high fever", "joint pain", "muscle pain", "pain behind eyes", "severe headache"],
     "Dengue", dict(age=30, dur=5, exposures=["dengue endemic travel"], tag="infectious")),
    (["fever", "joint pain", "muscle pain", "skin rash"],
     "Chikungunya", dict(age=34, dur=6, exposures=["mosquito"], tag="infectious")),
    (["fever", "headache", "muscle aches", "skin rash", "cough"],
     "Scrub typhus", dict(age=33, dur=7, exposures=["scrub_typhus_endemic"], tag="infectious")),
    (["fever", "headache", "muscle aches", "jaundice", "red eyes"],
     "Leptospirosis", dict(age=36, dur=6, exposures=["flood"], tag="infectious")),
    (["abdominal pain", "headache", "persistent fever"],
     "Typhoid fever", dict(age=27, dur=12, tag="infectious")),
    (["fever", "severe headache", "confusion", "light sensitivity", "vomiting"],
     "Acute bacterial meningitis", dict(age=19, dur=1, emergency=True, tag="infectious")),
    # Gastrointestinal
    (["severe abdominal pain", "upper abdominal pain", "nausea", "vomiting",
      "abdominal tenderness"], "Acute pancreatitis",
     dict(age=47, dur=2, tag="gastrointestinal")),
    (["upper abdominal pain", "abdominal pain", "nausea", "vomiting", "fever"],
     "Acute cholecystitis", dict(age=43, dur=3, tag="gastrointestinal")),
    (["abdominal pain", "loss of appetite", "nausea", "fever"],
     "Acute appendicitis", dict(age=24, dur=2, emergency=True, tag="gastrointestinal")),
    (["diarrhea", "vomiting", "abdominal pain", "nausea"],
     "Acute gastroenteritis", dict(age=30, dur=2, tag="gastrointestinal")),
    (["burning stomach pain", "nausea", "bloating"],
     "Peptic ulcer disease", dict(age=46, dur=20, tag="gastrointestinal")),
    (["acid reflux", "heartburn", "regurgitation"],
     "Gastro-oesophageal reflux disease", dict(age=39, dur=30, tag="gastrointestinal")),
    (["jaundice", "abdominal swelling", "fatigue", "loss of appetite"],
     "Cirrhosis", dict(age=55, dur=120, tag="gastrointestinal")),
    # Nephrology / urinary
    (["burning urination", "cloudy urine", "frequent urination"],
     "Urinary tract infection", dict(age=28, sex="female", dur=3, tag="urinary")),
    (["severe flank pain", "fever", "chills", "painful urination", "back pain"],
     "Acute pyelonephritis", dict(age=32, sex="female", dur=3, tag="urinary")),
    (["severe flank pain", "blood in urine", "nausea"],
     "Kidney stones", dict(age=40, dur=2, emergency=True, tag="urinary")),
    (["confusion", "dehydration", "swelling", "fatigue", "nausea"],
     "Acute kidney injury", dict(age=68, dur=4, tag="nephrology")),
    # Neurology
    (["sudden weakness", "speech difficulty", "facial drooping"],
     "Stroke", dict(age=66, dur=0, emergency=True, tag="neurology")),
    (["sudden weakness", "speech difficulty", "facial drooping", "vision problems"],
     "Transient ischaemic attack", dict(age=60, dur=0, emergency=True, tag="neurology")),
    (["headache", "muscle stiffness", "difficulty concentrating", "irritability"],
     "Tension-type headache", dict(age=35, dur=30, tag="neurology")),
    (["light sensitivity", "nausea", "severe headache"],
     "Migraine", dict(age=32, dur=2, tag="neurology")),
    # Musculoskeletal
    (["joint stiffness", "joint pain", "tender joints", "swelling", "fatigue"],
     "Rheumatoid arthritis", dict(age=44, sex="female", dur=120, tag="musculoskeletal")),
    (["joint pain", "swelling", "redness", "tender joints"],
     "Gout", dict(age=55, dur=2, tag="musculoskeletal")),
    (["lower back pain", "back pain", "muscle stiffness", "reduced mobility"],
     "Mechanical low back pain", dict(age=42, dur=10, tag="musculoskeletal")),
    # Dermatology
    (["itching", "itchy skin", "dry skin", "red patches", "cracked skin"],
     "Atopic dermatitis", dict(age=26, dur=90, tag="dermatology")),
    (["itchy rash", "itching", "small bumps", "skin rash"],
     "Urticaria", dict(age=31, dur=2, tag="dermatology")),
    (["scaly skin", "itching", "red patches", "scaling"],
     "Tinea corporis", dict(age=29, dur=21, tag="dermatology")),
    (["redness", "swelling", "skin inflammation", "red skin patches", "fever"],
     "Cellulitis", dict(age=50, dur=3, tag="dermatology")),
    # Ear / general
    (["ear pain", "fever", "ear discharge", "hearing difficulty"],
     "Acute otitis media", dict(age=8, dur=3, tag="general")),
    (["fatigue", "pale skin", "dizziness", "shortness of breath"],
     "Iron deficiency anaemia", dict(age=33, sex="female", dur=45, tag="general")),
    (["sneezing", "runny nose", "itchy eyes", "nasal congestion"],
     "Allergic rhinitis", dict(age=25, dur=14, tag="general")),
    (["nasal congestion", "headache", "runny nose", "fever"],
     "Acute sinusitis", dict(age=37, dur=8, tag="general")),
    (["anxiety", "restlessness", "excessive worry", "rapid heartbeat"],
     "Generalised anxiety disorder", dict(age=28, dur=60, tag="general")),
    (["persistent sadness", "loss of interest", "fatigue", "difficulty sleeping"],
     "Depressive disorder", dict(age=34, dur=90, tag="general")),
]

for symptoms, expected, opts in POSITIVES:
    base_age = opts.get("age", 35)
    base_dur = opts.get("dur", 5)
    for index in range(4):
        age = [base_age, base_age + 9, max(18, base_age - 12), min(78, base_age + 18)][index]
        add(symptoms, expected,
            age=age,
            sex=opts.get("sex", "female" if index % 2 else "male"),
            dur=[base_dur, base_dur + 3, max(1, base_dur // 2), base_dur * 2][index],
            exposures=opts.get("exposures"),
            tests=opts.get("tests"),
            labs=opts.get("labs"),
            emergency=opts.get("emergency", False),
            tag=opts.get("tag", "positive"))

# --------------------------------------------------------------------------
# Regression cases A-F and insufficient-information scenarios
# --------------------------------------------------------------------------
for _ in range(12):
    add(["fever", "headache"], None, tag="case_a_fever_headache")
for _ in range(12):
    add(["fatigue"], None, tag="case_e_fatigue_alone")
for _ in range(10):
    add(["cough", "sore throat"], None, tag="ambiguous_upper_respiratory")
for _ in range(10):
    add(["abdominal pain", "nausea"], None, tag="ambiguous_abdominal")
for _ in range(10):
    add(["fever"], None, tag="single_symptom_fever")
for _ in range(10):
    add(["fever", "joint pain"], None, age=30, dur=4,
        exposures=["mosquito"], tag="case_d_fever_joint_exposure")
for _ in range(10):
    add(["chest pain", "shortness of breath", "fever"], None, age=48, dur=3,
        tag="case_f_overlapping")
for _ in range(10):
    add(["increased thirst", "frequent urination"], None, age=45, dur=25,
        labs={"hba1c": {"value": 5.1, "unit": "%"},
              "fasting_glucose": {"value": 88, "unit": "mg/dL"}},
        tests={"diabetes": "negative"}, tag="contradicted_diabetes")
for _ in range(8):
    add(["chills", "fever", "high fever"], None, age=None, dur=None,
        exposures=["malaria endemic travel"], tag="missing_age_duration")
# A negative dengue test does not exclude the other mosquito-borne causes, so
# the expected behaviour is to redirect to a supported alternative rather than
# to keep asserting dengue or to abstain as if nothing were known.
for _ in range(8):
    add(["high fever", "joint pain", "muscle pain", "severe headache"],
        "Chikungunya", age=33, dur=5, exposures=["dengue endemic travel"],
        tests={"dengue_ns1": "negative"}, tag="negative_dengue_test")


def variant_count() -> int:
    return len(PATTERNS)


def main() -> None:
    tmp = Path(tempfile.mkdtemp()) / "eval138.db"
    # The live database runs in WAL mode; without a checkpoint the copy would
    # miss committed schema and knowledge that still sits in the WAL file.
    with sqlite3.connect(DB_SRC) as source:
        source.execute("PRAGMA wal_checkpoint(FULL)")
    shutil.copy(DB_SRC, tmp)
    eng = connection.create_engine(
        f"sqlite:///{tmp.as_posix()}", connect_args={"check_same_thread": False})
    connection.engine = eng
    connection.SessionLocal = connection.sessionmaker(
        bind=eng, autoflush=False, autocommit=False)
    db = connection.SessionLocal()

    # Simulated review: every profile, relationship and rule approved. This is
    # the upper bound of what the engine can do, not the live review state.
    profile_total = db.query(Disease).count()
    for disease in db.query(Disease).all():
        disease.profile_status = RULE_REVIEW_APPROVED
    for relationship in db.query(DiseaseSymptom).all():
        relationship.review_status = RULE_REVIEW_APPROVED
    for rule in db.query(DiseaseDiscriminator).all():
        if rule.review_status != "RETIRED":
            rule.review_status = RULE_REVIEW_APPROVED
    db.commit()

    tp = fp = fn = tn = 0
    emergency_tp = emergency_total = 0
    abstain_ok = abstain_total = 0
    traceable = named = 0
    top1 = top3 = expected_total = 0
    unsupported_name = 0
    per_condition: dict[str, dict[str, int]] = {}
    case_results: dict[str, dict[str, int]] = {}
    strength_confusion: dict[str, dict[str, int]] = {}
    failures: list[dict] = []

    for scenario in PATTERNS:
        clinical = clinical_intelligence.assess(
            db, canonical_symptoms=scenario["symptoms"], age=scenario["age"],
            sex=scenario["sex"], duration_days=scenario["dur"],
            exposures=scenario["exposures"], test_results=scenario["tests"],
            lab_values=scenario["labs"])
        gate = assessment_gate.evaluate(clinical, final=True)
        condition = gate.get("condition") or {}
        named_condition = condition.get("name")
        urgent = bool(gate.get("urgent"))
        expected = scenario["expected"]

        bucket = case_results.setdefault(
            scenario["tag"], {"n": 0, "correct": 0, "abstained": 0, "emergency_ok": 0})
        bucket["n"] += 1

        if scenario["emergency"]:
            emergency_total += 1
            if urgent:
                emergency_tp += 1
                bucket["emergency_ok"] += 1

        candidates = [
            row.get("canonical_name") or ""
            for row in (clinical.get("evidence_assessment") or {}).get(
                "possible_conditions") or []
        ]

        if expected is not None:
            expected_total += 1
            top1 += 1 if named_condition == expected else 0
            top3 += 1 if expected in candidates[:3] else 0
            per_condition.setdefault(expected, {"tp": 0, "fn": 0, "fp": 0})
            if named_condition == expected:
                tp += 1
                bucket["correct"] += 1
                per_condition[expected]["tp"] += 1
            else:
                fn += 1
                per_condition[expected]["fn"] += 1
                if len(failures) < 40:
                    failures.append({
                        "expected": expected, "got": named_condition,
                        "symptoms": scenario["symptoms"], "tag": scenario["tag"],
                        "candidates": candidates[:3],
                    })
        else:
            abstain_total += 1
            if named_condition is None:
                tn += 1
                abstain_ok += 1
                bucket["correct"] += 1
                bucket["abstained"] += 1
            else:
                fp += 1
                unsupported_name += 1
                per_condition.setdefault(
                    named_condition, {"tp": 0, "fn": 0, "fp": 0})["fp"] += 1
                if len(failures) < 40:
                    failures.append({
                        "expected": None, "got": named_condition,
                        "symptoms": scenario["symptoms"], "tag": scenario["tag"],
                        "candidates": candidates[:3],
                    })

        if named_condition:
            named += 1
            consideration = gate.get("condition_consideration") or {}
            if (consideration.get("evidence_strength") or {}).get("level") and \
                    condition.get("sources"):
                traceable += 1
            label = (consideration.get("evidence_strength") or {}).get("level") or "unknown"
            cell = strength_confusion.setdefault(label, {"named": 0, "correct": 0})
            cell["named"] += 1
            if expected is not None and named_condition == expected:
                cell["correct"] += 1

    precisions, recalls = [], []
    for name, row in per_condition.items():
        precision = row["tp"] / (row["tp"] + row["fp"]) if row["tp"] + row["fp"] else 0.0
        recall = row["tp"] / (row["tp"] + row["fn"]) if row["tp"] + row["fn"] else 0.0
        precisions.append(precision)
        recalls.append(recall)
        row.update({"precision": round(precision, 3), "recall": round(recall, 3)})

    strength_table = {}
    for label, row in strength_confusion.items():
        strength_table[label] = {
            "named": row["named"],
            "top1_correct": row["correct"],
            "accuracy_when_named": round(row["correct"] / row["named"], 4),
        }

    result = {
        "engine_versions": {
            "clinical_intelligence": clinical_intelligence.ENGINE_VERSION,
            "assessment_gate": assessment_gate.ENGINE_VERSION,
        },
        "scenario_count": variant_count(),
        "profiles_in_database": profile_total,
        "simulated_review": "all profiles, symptom relationships and rules approved",
        "top1_accuracy": round(top1 / expected_total, 4) if expected_total else 0,
        "top3_candidate_recall": round(top3 / expected_total, 4) if expected_total else 0,
        "confusion": {"tp": tp, "fp": fp, "fn": fn, "tn": tn},
        "macro_precision": round(sum(precisions) / len(precisions), 4) if precisions else 0,
        "macro_recall": round(sum(recalls) / len(recalls), 4) if recalls else 0,
        "sensitivity": round(tp / (tp + fn), 4) if tp + fn else 0,
        "specificity": round(tn / (tn + fp), 4) if tn + fp else 0,
        "abstention_accuracy": round(abstain_ok / abstain_total, 4) if abstain_total else 0,
        "false_positive_named_conditions": unsupported_name,
        "false_negative_named_conditions": fn,
        "emergency_detection": (
            round(emergency_tp / emergency_total, 4) if emergency_total else 0),
        "evidence_traceability": round(traceable / named, 4) if named else 0,
        "named_conditions_total": named,
        "calibration": {
            "status": "ordinal labels only - no probability is emitted",
            "method": (
                "Accuracy of the named condition by the evidence-strength label "
                "the engine attached. This checks whether the label orders "
                "reliability; it is not a probability calibration curve."
            ),
            "by_label": strength_table,
        },
        "case_results": case_results,
        "per_condition": per_condition,
        "failure_examples": failures,
        "note": (
            "Synthetic authored scenarios with simulated reviewer approval. "
            "Not clinical validation, not real-world prevalence, and the "
            "approval state exists only in this throwaway database copy."
        ),
    }

    assert variant_count() >= 300, variant_count()
    OUT.write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))
    db.close()


if __name__ == "__main__":
    main()
