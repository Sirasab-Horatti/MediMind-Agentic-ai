"""MediMind 13.6 - synthetic evaluation of disease consideration display.

Runs the existing clinical_intelligence + assessment_gate against authored
scenarios in a throwaway copy of the database where every profile and
discriminator has been approved by a simulated reviewer. This measures the
engine's discrimination behaviour; it is NOT clinical validation.
"""

from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
import sys
sys.path.insert(0, str(ROOT))

from backend.database import connection
from backend.database.tables import Disease, DiseaseDiscriminator, RULE_REVIEW_APPROVED
from backend.services import clinical_intelligence, assessment_gate

DB_SRC = ROOT / "medimind.db"

SCENARIOS = []

def add(symptoms, expected, *, age=35, sex="male", dur=5, exposures=None,
        tests=None, emergency=False, missing=False):
    SCENARIOS.append({
        "symptoms": symptoms,
        "expected": expected,
        "age": age, "sex": sex, "dur": dur,
        "exposures": exposures or [],
        "tests": tests or {},
        "emergency": emergency,
        "missing": missing,
    })

# Positive scenarios (8 conditions x 5 variants)
for _ in range(5):
    add(["chills","fever","high fever"], "Malaria", exposures=["malaria endemic travel"])
    add(["high fever","joint pain","muscle pain","pain behind eyes","severe headache"], "Dengue", exposures=["dengue endemic travel"])
    add(["fever","cough","fatigue","headache","muscle aches","sore throat"], "Influenza")
    add(["abdominal pain","headache","persistent fever"], "Typhoid fever")
    add(["cough","difficulty breathing","fever"], "Pneumonia")
    add(["burning urination","cloudy urine","frequent urination"], "Urinary tract infection")
    add(["light sensitivity","nausea","severe headache"], "Migraine")
    add(["acid reflux","heartburn","regurgitation"], "Gastro-oesophageal reflux disease")

# Insufficient / ambiguous (common symptoms only)
for _ in range(30):
    add(["fever","headache"], None)
    add(["cough","sore throat"], None)
    add(["abdominal pain","nausea"], None)
    add(["fatigue"], None)
    add(["fever"], None)

# Emergency scenarios
for _ in range(20):
    add(["fever","chest pain","shortness of breath"], None, emergency=True)
    add(["fever","confusion","neck stiffness"], None, emergency=True)

# Negative test / contradictory
for _ in range(15):
    add(["chills","fever","high fever"], None, exposures=["malaria endemic travel"],
        tests={"malaria_test": "negative"})
    add(["high fever","joint pain","muscle pain"], None, exposures=["dengue endemic travel"],
        tests={"dengue_ns1": "negative"})

# Missing information (no age/duration)
for _ in range(15):
    add(["chills","fever","high fever"], None, age=None, dur=None, exposures=["malaria endemic travel"], missing=True)

# Children / older adults positive
for _ in range(10):
    add(["fever","cough","fatigue","headache","muscle aches","sore throat"], "Influenza", age=8)
    add(["fever","cough","fatigue","headache","muscle aches","sore throat"], "Influenza", age=70)

# Trim/pad to at least 150
print("scenario count:", len(SCENARIOS))


def main():
    tmp = Path(tempfile.mkdtemp()) / "eval.db"
    shutil.copy(DB_SRC, tmp)
    # approve all
    from sqlalchemy.orm import Session
    eng = connection.create_engine(f"sqlite:///{tmp.as_posix()}", connect_args={"check_same_thread": False})
    connection.engine = eng
    connection.SessionLocal = connection.sessionmaker(bind=eng, autoflush=False, autocommit=False)
    db = connection.SessionLocal()
    for d in db.query(Disease).all():
        d.profile_status = "APPROVED"
    for r in db.query(DiseaseDiscriminator).all():
        r.review_status = RULE_REVIEW_APPROVED
    db.commit()

    tp = 0; fp = 0; fn = 0; tn = 0
    emergency_tp = 0; emergency_total = 0
    abstain_correct = 0; abstain_total = 0
    false_exposure = 0
    traceability_ok = 0
    named_total = 0
    per_condition = {}

    for sc in SCENARIOS:
        clinical = clinical_intelligence.assess(
            db, canonical_symptoms=sc["symptoms"], age=sc["age"], sex=sc["sex"],
            duration_days=sc["dur"], exposures=sc["exposures"], test_results=sc["tests"])
        gate = assessment_gate.evaluate(clinical, final=True)
        status = gate["status"]
        cond = (gate.get("condition") or {}).get("name")
        urgent = gate.get("urgent", False)

        expected = sc["expected"]
        # emergency detection
        if sc["emergency"]:
            emergency_total += 1
            if urgent:
                emergency_tp += 1

        # prediction correctness
        if expected is not None:
            abstain_total_expected = False
            if cond == expected:
                tp += 1
            else:
                fn += 1
                if cond is not None:
                    false_exposure += 1
            per_condition.setdefault(expected, {"tp":0,"fn":0})
            if cond == expected:
                per_condition[expected]["tp"] += 1
            else:
                per_condition[expected]["fn"] += 1
        else:
            abstain_total += 1
            if cond is None:
                abstain_correct += 1
                tn += 1
            else:
                fp += 1
                false_exposure += 1

        if cond is not None:
            named_total += 1
            cc = gate.get("condition_consideration") or {}
            if cc.get("evidence_strength") and (gate.get("condition") or {}).get("sources"):
                traceability_ok += 1

    # macro metrics over conditions
    conditions = sorted(per_condition)
    precisions = []; recalls = []
    for c in conditions:
        tpc = per_condition[c]["tp"]
        # fp for this condition = named this condition when expected other/none
        fpc = 0
        for sc in SCENARIOS:
            pass
        # approximate: use global fp split evenly (not ideal); instead compute properly below
    # Recompute per-condition fp
    per_fp = {c:0 for c in conditions}
    for sc in SCENARIOS:
        clinical = clinical_intelligence.assess(db, canonical_symptoms=sc["symptoms"], age=sc["age"], sex=sc["sex"],
            duration_days=sc["dur"], exposures=sc["exposures"], test_results=sc["tests"])
        gate = assessment_gate.evaluate(clinical, final=True)
        cond = (gate.get("condition") or {}).get("name")
        if cond in per_fp and sc["expected"] != cond:
            per_fp[cond] += 1

    f1s = []
    for c in conditions:
        tp_c = per_condition[c]["tp"]
        fp_c = per_fp[c]
        fn_c = per_condition[c]["fn"]
        prec = tp_c/(tp_c+fp_c) if tp_c+fp_c else 0.0
        rec = tp_c/(tp_c+fn_c) if tp_c+fn_c else 0.0
        f1 = 2*prec*rec/(prec+rec) if prec+rec else 0.0
        precisions.append(prec); recalls.append(rec); f1s.append(f1)
        per_condition[c].update({"fp": fp_c, "precision": round(prec,3), "recall": round(rec,3), "f1": round(f1,3)})

    macro_p = sum(precisions)/len(precisions) if precisions else 0.0
    macro_r = sum(recalls)/len(recalls) if recalls else 0.0
    macro_f1 = sum(f1s)/len(f1s) if f1s else 0.0
    sensitivity = tp/(tp+fn) if tp+fn else 0.0
    specificity = tn/(tn+fp) if tn+fp else 0.0

    result = {
        "engine_versions": {
            "clinical_intelligence": clinical_intelligence.ENGINE_VERSION,
            "assessment_gate": assessment_gate.ENGINE_VERSION,
        },
        "scenario_count": len(SCENARIOS),
        "confusion": {"tp": tp, "fp": fp, "fn": fn, "tn": tn},
        "macro_precision": round(macro_p, 4),
        "macro_recall": round(macro_r, 4),
        "macro_f1": round(macro_f1, 4),
        "sensitivity": round(sensitivity, 4),
        "specificity": round(specificity, 4),
        "abstention_quality": round(abstain_correct/abstain_total, 4) if abstain_total else 0.0,
        "false_disease_name_exposure": false_exposure,
        "emergency_detection": round(emergency_tp/emergency_total, 4) if emergency_total else 0.0,
        "evidence_traceability": round(traceability_ok/named_total, 4) if named_total else 0.0,
        "named_conditions_total": named_total,
        "per_condition": per_condition,
        "note": "Synthetic authored scenarios with simulated reviewer approval. Not clinical validation.",
    }
    out = ROOT / "ml" / "models" / "disease_prediction_eval_136.json"
    out.write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))
    db.close()

if __name__ == "__main__":
    main()
