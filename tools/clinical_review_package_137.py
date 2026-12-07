"""MediMind 13.7 - export structured evidence packages for clinical review.

Read-only. It never changes a review status and never approves anything.
Run:  python tools/clinical_review_package_137.py
Outputs docs/clinical-review-package-13.7.json and .md
"""

from __future__ import annotations

import json
import sqlite3
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "medimind.db"

# High-burden conditions for an Indian primary-care setting. Ordering is a
# review priority, not a clinical claim about prevalence in this patient.
PRIORITY = [
    "Malaria", "Dengue", "Typhoid fever", "Pneumonia", "Tuberculosis",
    "Type 2 diabetes mellitus", "Ischaemic heart disease", "Heart failure",
    "Urinary tract infection", "Acute appendicitis", "Influenza",
    "Gastro-oesophageal reflux disease", "Migraine",
]


def main() -> None:
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    diseases = con.execute(
        "select id, canonical_name, profile_status, icd11_code from diseases").fetchall()
    packages = []
    for d in diseases:
        symptoms = con.execute(
            "select relationship_type, count(*) n from disease_symptoms "
            "where disease_id=? group by relationship_type", (d["id"],)).fetchall()
        rules = con.execute(
            "select review_status, direction, count(*) n from disease_discriminators "
            "where disease_id=? group by review_status, direction", (d["id"],)).fetchall()
        sources = con.execute(
            "select distinct cs.name, cs.authority_tier from clinical_sources cs "
            "join disease_symptoms s on s.source_id=cs.id where s.disease_id=?",
            (d["id"],)).fetchall()
        labs = con.execute(
            "select finding, parameter_code from disease_findings "
            "where disease_id=? and parameter_code is not null", (d["id"],)).fetchall()
        rule_counts = Counter()
        for r in rules:
            rule_counts[f"{r['review_status']}:{r['direction']}"] += r["n"]
        approved = sum(n for k, n in rule_counts.items() if k.startswith("APPROVED"))
        pending = sum(n for k, n in rule_counts.items() if k.startswith("PENDING_REVIEW"))
        completeness = {
            "has_common_symptoms": any(s["relationship_type"] == "COMMON" for s in symptoms),
            "has_red_flag_links": any(s["relationship_type"] == "RED_FLAG" for s in symptoms),
            "has_discriminating_rules": bool(rules),
            "has_cited_sources": bool(sources),
            "has_lab_findings": bool(labs),
        }
        packages.append({
            "disease": d["canonical_name"],
            "icd11_code": d["icd11_code"],
            "profile_status": d["profile_status"],
            "priority": (PRIORITY.index(d["canonical_name"]) + 1
                         if d["canonical_name"] in PRIORITY else 999),
            "symptom_counts": {s["relationship_type"]: s["n"] for s in symptoms},
            "rule_counts": dict(rule_counts),
            "approved_rules": approved,
            "pending_rules": pending,
            "sources": [{"name": s["name"], "authority_tier": s["authority_tier"]}
                        for s in sources],
            "lab_findings": [dict(l) for l in labs],
            "completeness": completeness,
            "missing": [k for k, v in completeness.items() if not v],
            "review_action": (
                "Clinician must verify the profile, symptom relationships, "
                "discriminating rules and sources before approving. No record "
                "was changed by this export."
            ),
        })

    packages.sort(key=lambda p: (p["priority"], p["disease"]))
    summary = {
        "profiles": len(packages),
        "approved_profiles": sum(p["profile_status"] == "APPROVED" for p in packages),
        "approved_rules": sum(p["approved_rules"] for p in packages),
        "pending_rules": sum(p["pending_rules"] for p in packages),
        "profiles_missing_sources": sum(not p["completeness"]["has_cited_sources"]
                                        for p in packages),
        "profiles_missing_labs": sum(not p["completeness"]["has_lab_findings"]
                                     for p in packages),
    }
    out = {"generated_by": "clinical_review_package_137", "summary": summary,
           "packages": packages}
    (ROOT / "docs" / "clinical-review-package-13.7.json").write_text(
        json.dumps(out, indent=2))

    lines = [
        "# MediMind 13.7 - Clinical Review Evidence Package",
        "",
        "Read-only export. No profile or rule was approved or changed.",
        "",
        f"- Disease profiles: {summary['profiles']}",
        f"- Approved profiles: {summary['approved_profiles']}",
        f"- Approved rules: {summary['approved_rules']}",
        f"- Pending rules: {summary['pending_rules']}",
        f"- Profiles without cited sources: {summary['profiles_missing_sources']}",
        f"- Profiles without laboratory findings: {summary['profiles_missing_labs']}",
        "",
        "## Priority queue",
        "",
        "| # | Condition | Profile | Rules (approved / pending) | Missing |",
        "|---|---|---|---|---|",
    ]
    for i, p in enumerate(packages[:20], 1):
        lines.append(
            f"| {i} | {p['disease']} | {p['profile_status']} | "
            f"{p['approved_rules']} / {p['pending_rules']} | "
            f"{', '.join(p['missing']) or 'none'} |")
    lines += [
        "",
        "## Review requirement",
        "",
        "A qualified clinician must confirm each profile, symptom relationship,",
        "discriminating rule and cited source before approval. Until then the",
        "assessment gate keeps these conditions out of patient-facing evidence.",
    ]
    (ROOT / "docs" / "clinical-review-package-13.7.md").write_text("\n".join(lines))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
