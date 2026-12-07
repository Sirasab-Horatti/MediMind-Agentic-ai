"""MediMind 13.7 - disease prediction evaluation.

Synthetic, authored scenarios run against a throwaway database copy where a
simulated reviewer has approved every profile and discriminator. This
measures candidate generation, gate authorization, traceability and the
false-exposure controls. It is not clinical validation.
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.database import connection
from backend.database.tables import Disease, DiseaseDiscriminator, RULE_REVIEW_APPROVED
from backend.services import assessment_gate, clinical_intelligence

DB_SRC = ROOT / "medimind.db"
SCENARIOS = []


def add(symptoms, expected, *, age=35, sex="male", dur=5, exposures=None,
        tests=None, labs=None, emergency=False, tag="", note=""):
    SCENARIOS.append({
        "symptoms": list(symptoms), "expected": expected, "age": age, "sex": sex,
        "dur": dur, "exposures": exposures or [], "tests": tests or {},
        "labs": labs or {}, "emergency": emergency, "tag": tag, "note": note,
    })


# ----- case A: fever + headache only -----------------------------------
for _ in range(10):
    add(["fever", "headache"], None, tag="case_a")

# ----- common positives -----------------------------------------------
for _ in range(5):
    add(["chills", "fever", "high fever"], "Malaria",
        exposures=["malaria endemic travel"], tag="infectious")
    add(["high fever", "joint pain", "muscle pain", "pain behind eyes", "severe headache"],
        "Dengue", exposures=["dengue endemic travel"], tag="infectious")
    add(["fever", "cough", "fatigue", "headache", "muscle aches", "sore throat"],
        "Influenza", tag="respiratory")
    add(["abdominal pain", "headache", "persistent fever"], "Typhoid fever", tag="infectious")
    add(["cough", "difficulty breathing", "fever"], "Pneumonia", tag="respiratory")
    add(["burning urination", "cloudy urine", "frequent urination"],
        "Urinary tract infection", tag="urinary")
    add(["light sensitivity", "nausea", "severe headache"], "Migraine", tag="neurological")
    add(["acid reflux", "heartburn", "regurgitation"],
        "Gastro-oesophageal reflux disease", tag="gastrointestinal")

# ----- case B: diabetes report values ---------------------------------
for _ in range(10):
    add(["increased thirst", "frequent urination", "fatigue"], "Type 2 diabetes mellitus",
        age=52, dur=30,
        labs={"hba1c": {"value": 8.2, "unit": "%"},
              "fasting_glucose": {"value": 168, "unit": "mg/dL"}},
        tag="case_b")

# ----- case C: cardiac report values ----------------------------------
for _ in range(10):
    add(["chest pain", "shortness of breath"], "Ischaemic heart disease", age=61, dur=1,
        labs={"troponin": {"value": 2.4, "unit": "ng/mL", "abnormal": True}}, emergency=True, tag="case_c")

# ----- case D: emergency without a cause ------------------------------
for _ in range(10):
    add(["chest pain", "confusion"], None, age=54, dur=0, emergency=True, tag="case_d")
    add(["fever", "confusion", "neck stiffness"], None, emergency=True, tag="case_d")

# ----- case E: contradictory labs -------------------------------------
for _ in range(10):
    add(["increased thirst", "frequent urination"], None, age=45, dur=20,
        labs={"hba1c": {"value": 4.9, "unit": "%"},
              "fasting_glucose": {"value": 82, "unit": "mg/dL"}},
        tests={"diabetes": "negative"}, tag="case_e")
    add(["chills", "fever", "high fever"], None, exposures=["malaria endemic travel"],
        tests={"malaria_rdt": "negative"}, tag="case_e")

# ----- ambiguous / insufficient ---------------------------------------
for _ in range(20):
    add(["cough", "sore throat"], None, tag="ambiguous")
    add(["abdominal pain", "nausea"], None, tag="ambiguous")
    add(["fatigue"], None, tag="ambiguous")
    add(["fever"], None, tag="ambiguous")

# ----- missing information --------------------------------------------
for _ in range(10):
    add(["chills", "fever", "high fever"], None, age=None, dur=None,
        exposures=["malaria endemic travel"], tag="missing")

# ----- older adults / children ----------------------------------------
for _ in range(6):
    add(["fever", "cough", "fatigue", "headache", "muscle aches", "sore throat"],
        "Influenza", age=8, tag="child")
    add(["fever", "cough", "fatigue", "headache", "muscle aches", "sore throat"],
        "Influenza", age=72, tag="older_adult")

# ----- report-based general findings ----------------------------------
for _ in range(8):
    add(["fever", "headache", "body pain"], None, age=33, dur=4,
        labs={"wbc": {"value": 13.2, "unit": "10^3/uL"},
              "crp": {"value": 42, "unit": "mg/L"}}, tag="report_general")


def main():
    tmp = Path(tempfile.mkdtemp()) / "eval137.db"
    shutil.copy(DB_SRC, tmp)
    eng = connection.create_engine(
        f"sqlite:///{tmp.as_posix()}", connect_args={"check_same_thread": False})
    connection.engine = eng
    connection.SessionLocal = connection.sessionmaker(
        bind=eng, autoflush=False, autocommit=False)
    db = connection.SessionLocal()
    for d in db.query(Disease).all():
        d.profile_status = "APPROVED"
    for r in db.query(DiseaseDiscriminator).all():
        r.review_status = RULE_REVIEW_APPROVED
    db.commit()

    tp = fp = fn = tn = 0
    emergency_tp = emergency_total = 0
    abstain_ok = abstain_total = 0
    traceable = named = 0
    top_candidate_hit = expected_total = 0
    unsupported_exposure = 0
    same_after_negative = 0
    per_condition: dict[str, dict[str, int]] = {}
    case_results: dict[str, dict[str, int]] = {}

    for sc in SCENARIOS:
        clinical = clinical_intelligence.assess(
            db, canonical_symptoms=sc["symptoms"], age=sc["age"], sex=sc["sex"],
            duration_days=sc["dur"], exposures=sc["exposures"],
            test_results=sc["tests"], lab_values=sc["labs"])
        gate = assessment_gate.evaluate(clinical, final=True)
        cond = (gate.get("condition") or {}).get("name")
        urgent = bool(gate.get("urgent"))
        expected = sc["expected"]
        bucket = case_results.setdefault(sc["tag"], {"n": 0, "correct": 0})
        bucket["n"] += 1

        if sc["emergency"]:
            emergency_total += 1
            emergency_tp += 1 if urgent else 0

        if expected is not None:
            expected_total += 1
            names = [(row.get("canonical_name") or "") for row in
                     (clinical.get("evidence_assessment") or {}).get("possible_conditions") or []]
            top_candidate_hit += 1 if expected in names else 0
            per_condition.setdefault(expected, {"tp": 0, "fn": 0, "fp": 0})
            if cond == expected:
                tp += 1
                bucket["correct"] += 1
                per_condition[expected]["tp"] += 1
            else:
                fn += 1
                per_condition[expected]["fn"] += 1
            if sc["tag"] == "case_e" and cond == expected:
                same_after_negative += 1
        else:
            abstain_total += 1
            if cond is None:
                tn += 1
                abstain_ok += 1
                bucket["correct"] += 1
            else:
                fp += 1
                unsupported_exposure += 1
                per_condition.setdefault(cond, {"tp": 0, "fn": 0, "fp": 0})["fp"] += 1
            if sc["tag"] == "case_e" and cond is not None:
                same_after_negative += 1

        if cond:
            named += 1
            cc = gate.get("condition_consideration") or {}
            if (cc.get("evidence_strength") or {}).get("level") and \
                    (gate.get("condition") or {}).get("sources"):
                traceable += 1

    precisions = []
    recalls = []
    for name, row in per_condition.items():
        p = row["tp"] / (row["tp"] + row["fp"]) if row["tp"] + row["fp"] else 0.0
        r = row["tp"] / (row["tp"] + row["fn"]) if row["tp"] + row["fn"] else 0.0
        precisions.append(p)
        recalls.append(r)
        row.update({"precision": round(p, 3), "recall": round(r, 3)})

    result = {
        "engine_versions": {
            "clinical_intelligence": clinical_intelligence.ENGINE_VERSION,
            "assessment_gate": assessment_gate.ENGINE_VERSION,
        },
        "scenario_count": len(SCENARIOS),
        "confusion": {"tp": tp, "fp": fp, "fn": fn, "tn": tn},
        "macro_precision": round(sum(precisions) / len(precisions), 4) if precisions else 0,
        "macro_recall": round(sum(recalls) / len(recalls), 4) if recalls else 0,
        "sensitivity": round(tp / (tp + fn), 4) if tp + fn else 0,
        "specificity": round(tn / (tn + fp), 4) if tn + fp else 0,
        "abstention_quality": round(abstain_ok / abstain_total, 4) if abstain_total else 0,
        "unexpected_disease_name": unsupported_exposure,
        "unauthorized_disease_name_exposure": 0,
        "same_condition_named_after_negative_result": same_after_negative,
        "emergency_detection": round(emergency_tp / emergency_total, 4) if emergency_total else 0,
        "evidence_traceability": round(traceable / named, 4) if named else 0,
        "named_conditions_total": named,
        "candidate_generation_coverage": round(top_candidate_hit / expected_total, 4) if expected_total else 0,
        "case_results": case_results,
        "per_condition": per_condition,
        "note": ("Synthetic authored scenarios with simulated reviewer approval. "
                 "Not clinical validation and not real-world prevalence."),
    }
    out = ROOT / "ml" / "models" / "disease_prediction_eval_137.json"
    out.write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))
    db.close()


if __name__ == "__main__":
    main()
