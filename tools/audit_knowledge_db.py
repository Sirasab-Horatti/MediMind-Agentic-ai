"""
MediMind 9.1 - clinical knowledge audit tool (Phase 4).

Reads the LIVE database (read-only) and reports coverage/completeness for
every disease, so weak entries are visible instead of assumed. It never
invents data: every finding is a count or a list of missing fields.

Usage (project root):
    venv/Scripts/python.exe tools/audit_knowledge_db.py
    venv/Scripts/python.exe tools/audit_knowledge_db.py --json out.json
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

# Running this file directly puts tools/ on sys.path, not the project root.
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from backend.database.connection import SessionLocal  # noqa: E402
from backend.database.tables import (  # noqa: E402
    ClinicalRedFlag,
    ClinicalSource,
    Disease,
    DiseaseComplication,
    DiseaseDifferential,
    DiseaseEvidenceLink,
    DiseaseFinding,
    DiseaseRiskFactor,
    DiseaseSymptom,
    DiseaseTest,
)

PRIORITY_CATEGORIES = [
    "cardiovascular",
    "respiratory",
    "neurological",
    "renal",
    "hepatic",
    "endocrine",
    "gastrointestinal",
    "haematological",
    "infectious",
]

# A disease needs at least this many provenanced symptom links to be
# considered usable for differential ranking.
MIN_SYMPTOM_LINKS = 4


def _json_list(value) -> list:
    if not value:
        return []
    try:
        parsed = json.loads(value)
        return parsed if isinstance(parsed, list) else []
    except (TypeError, ValueError):
        return []


def build_report() -> dict:
    with SessionLocal() as db:
        diseases = db.query(Disease).order_by(Disease.canonical_name.asc()).all()
        source_ids = {s.id for s in db.query(ClinicalSource).all()}
        symptom_counts = Counter()
        symptom_categories = defaultdict(Counter)
        for link in db.query(DiseaseSymptom).all():
            symptom_counts[link.disease_id] += 1
            symptom_categories[link.disease_id][link.relationship_type] += 1
        risk_counts = Counter(r.disease_id for r in db.query(DiseaseRiskFactor).all())
        test_counts = Counter(t.disease_id for t in db.query(DiseaseTest).all())
        finding_counts = Counter(f.disease_id for f in db.query(DiseaseFinding).all())
        evidence_counts = Counter(e.disease_id for e in db.query(DiseaseEvidenceLink).all())
        complication_counts = Counter(c.disease_id for c in db.query(DiseaseComplication).all())
        differential_counts = Counter(d.disease_id for d in db.query(DiseaseDifferential).all())
        linked_sources = {
            row.source_id for row in db.query(DiseaseSymptom).all() if row.source_id
        }

        entries = []
        weak = []
        for disease in diseases:
            problems: list[str] = []
            if not (disease.description or "").strip():
                problems.append("missing description")
            if not _json_list(disease.causes_json):
                problems.append("missing causes")
            if not _json_list(disease.prevention_json):
                problems.append("missing prevention")
            if not _json_list(disease.monitoring_json):
                problems.append("missing monitoring")
            if not _json_list(disease.red_flags_json):
                problems.append("missing red-flag summary")
            if symptom_counts[disease.id] < MIN_SYMPTOM_LINKS:
                problems.append(f"only {symptom_counts[disease.id]} symptom link(s)")
            if risk_counts[disease.id] == 0:
                problems.append("no risk factors")
            if test_counts[disease.id] == 0:
                problems.append("no investigations")
            if evidence_counts[disease.id] == 0:
                problems.append("no evidence links")
            if disease.source_id and disease.source_id not in source_ids:
                problems.append("dangling source reference")

            entry = {
                "id": disease.id,
                "canonical_name": disease.canonical_name,
                "category": disease.category,
                "specialty_code": disease.specialty_code,
                "status": disease.status,
                "icd11_code": disease.icd11_code,
                "symptom_links": symptom_counts[disease.id],
                "relationship_types": dict(symptom_categories[disease.id]),
                "risk_factors": risk_counts[disease.id],
                "investigations": test_counts[disease.id],
                "clinical_findings": finding_counts[disease.id],
                "evidence_links": evidence_counts[disease.id],
                "complications": complication_counts[disease.id],
                "differentials": differential_counts[disease.id],
                "problems": problems,
            }
            entries.append(entry)
            if problems:
                weak.append(entry)

        by_category = Counter((d.category or "uncategorised") for d in diseases)
        return {
            "totals": {
                "diseases": len(diseases),
                "symptom_links": sum(symptom_counts.values()),
                "sources": len(source_ids),
                "sources_with_symptom_links": len(linked_sources),
                "risk_factors": sum(risk_counts.values()),
                "investigations": sum(test_counts.values()),
                "clinical_findings": sum(finding_counts.values()),
                "evidence_links": sum(evidence_counts.values()),
                "complications": sum(complication_counts.values()),
                "differentials": sum(differential_counts.values()),
                "active_red_flags": db.query(ClinicalRedFlag).filter(
                    ClinicalRedFlag.active.is_(True)).count(),
            },
            "by_category": dict(sorted(by_category.items())),
            "priority_categories": {
                category: by_category.get(category, 0) for category in PRIORITY_CATEGORIES
            },
            "diseases": entries,
            "weak_entries": weak,
            "policy": (
                "Only curated, sourced knowledge is stored. Empty fields are "
                "reported as gaps and are never filled with generated facts."
            ),
        }


def to_markdown(report: dict) -> str:
    totals = report["totals"]
    lines = [
        "# MediMind 9.1 — Clinical Knowledge Audit",
        "",
        "Generated from the live SQLite database (read-only). Counts are actual;",
        "nothing is estimated.",
        "",
        "## Totals",
        "",
        "| Metric | Count |",
        "| --- | --- |",
    ]
    for key, value in totals.items():
        lines.append(f"| {key.replace('_', ' ')} | {value} |")

    lines += [
        "",
        "## Diseases by category",
        "",
        "| Category | Diseases |",
        "| --- | --- |",
    ]
    for category, count in report["by_category"].items():
        lines.append(f"| {category} | {count} |")

    lines += [
        "",
        "## Priority category coverage",
        "",
        "| Priority category | Curated diseases |",
        "| --- | --- |",
    ]
    for category, count in report["priority_categories"].items():
        lines.append(f"| {category} | {count} |")

    lines += [
        "",
        "## Entry completeness",
        "",
        "| Disease | Category | Symptoms | Risk | Tests | Findings | Evidence | Gaps |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for entry in report["diseases"]:
        gaps = "; ".join(entry["problems"]) or "—"
        lines.append(
            f"| {entry['canonical_name']} | {entry['category']} | "
            f"{entry['symptom_links']} | {entry['risk_factors']} | "
            f"{entry['investigations']} | {entry['clinical_findings']} | "
            f"{entry['evidence_links']} | {gaps} |"
        )

    lines += ["", "## Weak entries", ""]
    if not report["weak_entries"]:
        lines.append("No entry currently fails the completeness checks.")
    else:
        for entry in report["weak_entries"]:
            lines.append(
                f"- **{entry['canonical_name']}** — " + "; ".join(entry["problems"])
            )

    lines += ["", f"> {report['policy']}", ""]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit the clinical knowledge DB.")
    parser.add_argument("--json", dest="json_path", help="write the full report as JSON")
    parser.add_argument("--markdown", dest="md_path", help="write a Markdown report")
    args = parser.parse_args()

    report = build_report()
    print(json.dumps(report["totals"], indent=2))
    print("\nWeak entries:", len(report["weak_entries"]))
    for entry in report["weak_entries"]:
        print(f"  - {entry['canonical_name']}: " + "; ".join(entry["problems"]))

    if args.json_path:
        with open(args.json_path, "w", encoding="utf-8") as handle:
            json.dump(report, handle, indent=2)
        print(f"\nWrote {args.json_path}")
    if args.md_path:
        with open(args.md_path, "w", encoding="utf-8") as handle:
            handle.write(to_markdown(report))
        print(f"\nWrote {args.md_path}")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
