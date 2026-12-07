"""Diagnostic for regression cases D and the negative-dengue scenario."""

from __future__ import annotations

import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.database import connection
from backend.database.tables import Disease, DiseaseDiscriminator, DiseaseSymptom
from backend.services import assessment_gate, clinical_intelligence

CASES = [
    ("case_d", ["fever", "joint pain"], 30, "male", 4, ["mosquito"], {}),
    ("dengue_negative", ["high fever", "joint pain", "muscle pain", "severe headache"],
     33, "male", 5, ["dengue endemic travel"], {"dengue_ns1": "negative"}),
]

tmp = Path(tempfile.mkdtemp()) / "diag_d.db"
with sqlite3.connect(ROOT / "medimind.db") as source:
    source.execute("PRAGMA wal_checkpoint(FULL)")
shutil.copy(ROOT / "medimind.db", tmp)
engine = connection.create_engine(
    f"sqlite:///{tmp.as_posix()}", connect_args={"check_same_thread": False})
connection.engine = engine
connection.SessionLocal = connection.sessionmaker(
    bind=engine, autoflush=False, autocommit=False)
db = connection.SessionLocal()
for disease in db.query(Disease).all():
    disease.profile_status = "APPROVED"
for relationship in db.query(DiseaseSymptom).all():
    relationship.review_status = "APPROVED"
for rule in db.query(DiseaseDiscriminator).all():
    if rule.review_status != "RETIRED":
        rule.review_status = "APPROVED"
db.commit()

for name, symptoms, age, sex, dur, exposures, tests in CASES:
    clinical = clinical_intelligence.assess(
        db, canonical_symptoms=symptoms, age=age, sex=sex, duration_days=dur,
        exposures=exposures, test_results=tests)
    gate = assessment_gate.evaluate(clinical, final=True)
    print(f"\n=== {name}: {gate['status']} -> {(gate.get('condition') or {}).get('name')}")
    print(" routes:", gate.get("authorized_by"), "| blocked:", gate.get("blocked_reasons"))
    for row in clinical["evidence_assessment"].get("possible_conditions", [])[:4]:
        print("  ", row["canonical_name"], row["support_level"],
              "char", row["characteristic_findings_count"],
              "conflicts", row.get("evidence_conflicts"))
db.close()
