"""Diagnostic: why does the gate authorize (or not) for a given pattern?"""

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
from backend.database.tables import Disease, DiseaseDiscriminator, DiseaseSymptom
from backend.services import assessment_gate, clinical_intelligence

CASES = [
    ("IHD", ["chest pain", "shortness of breath", "sweating"], 62, "male", 1),
    ("AF", ["rapid heartbeat", "shortness of breath", "fatigue", "dizziness", "chest discomfort"], 68, "male", 4),
    ("Gout", ["joint pain", "swelling", "redness", "tender joints"], 55, "male", 2),
    ("RA", ["joint stiffness", "joint pain", "tender joints", "swelling", "fatigue"], 44, "female", 120),
    ("Pancreatitis", ["severe abdominal pain", "upper abdominal pain", "nausea", "vomiting", "abdominal tenderness"], 47, "male", 2),
    ("Meningitis", ["fever", "severe headache", "confusion", "light sensitivity", "vomiting"], 19, "male", 1),
    ("Scrub", ["fever", "headache", "muscle aches", "skin rash", "cough"], 33, "male", 7),
    ("UTI", ["burning urination", "cloudy urine", "frequent urination"], 28, "female", 3),
    ("T2DM", ["increased thirst", "frequent urination", "fatigue", "blurred vision"], 52, "male", 30),
]

tmp = Path(tempfile.mkdtemp()) / "diag.db"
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

for name, symptoms, age, sex, dur in CASES:
    clinical = clinical_intelligence.assess(
        db, canonical_symptoms=symptoms, age=age, sex=sex, duration_days=dur)
    evidence = clinical["evidence_assessment"]
    gate = assessment_gate.evaluate(clinical, final=True)
    print(f"\n=== {name}: {symptoms}")
    print(" evidence:", evidence["status"], "| gate:", gate["status"],
          "| named:", (gate.get("condition") or {}).get("name"))
    rows = evidence.get("possible_conditions", [])
    if rows:
        print("  fields:", sorted(rows[0].keys()))
    for row in rows[:4]:
        print("  ", row.get("canonical_name"), "| support", row.get("support_level"),
              "| char", row.get("characteristic_findings_count"),
              "| findings", row.get("supporting_finding_count"),
              "| conflicts", bool(row.get("evidence_conflicts")),
              "| test", row.get("test_supported"))
db.close()
