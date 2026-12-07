"""Why does the malaria reviewed-profile pattern no longer lead?"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.database.connection import SessionLocal
from backend.database.tables import Disease, DiseaseDiscriminator
from backend.services import clinical_intelligence, evidence_reasoning

db = SessionLocal()
malaria = db.query(Disease).filter(Disease.canonical_name == "Malaria").first()
rule = db.query(DiseaseDiscriminator).filter(
    DiseaseDiscriminator.disease_id == malaria.id,
    DiseaseDiscriminator.finding_key == "chills").first()
result = evidence_reasoning.reason(
    db, symptoms=["fever", "headache", "chills"],
    exposures=["malaria_endemic_travel"], duration_days=4)
print("status:", result["status"])
print("indistinguishable:", result.get("indistinguishable_candidates"))
candidates = (result.get("_internal") or {}).get("candidates", [])
if candidates:
    print(" internal keys:", sorted(candidates[0].keys()))
for item in candidates[:5]:
    print(" internal:", item)
for row in result["possible_conditions"][:5]:
    print(row["canonical_name"], "|", row["support_level"],
          "| char", row["characteristic_findings_count"],
          "| spec", row["specificity_index"],
          "| cats", row["evidence_categories"],
          "| conflicts", row["evidence_conflicts"])
db.close()
