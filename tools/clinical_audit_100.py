"""
MediMind 10.0 - clinical database coverage & evidence quality audit.

Read-only. Produces the Phase 1 coverage report and the Phase 8 quality
checks from the live database, plus the ML-label vs clinical-master
comparison. Nothing is estimated and nothing is filled in.

Usage (project root):
    venv/Scripts/python.exe tools/clinical_audit_100.py
    venv/Scripts/python.exe tools/clinical_audit_100.py --json docs/clinical-audit-10.0.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from backend.database.connection import SessionLocal  # noqa: E402
from backend.services import evidence_quality  # noqa: E402


def to_markdown(report: dict) -> str:
    coverage = report["coverage"]
    quality = report["quality"]
    ml = report["ml_coverage"]
    totals = coverage["totals"]
    lines = [
        "# MediMind 10.0 — clinical database audit",
        "",
        "Read-only counts from the live database. No value is estimated.",
        "",
        "## Coverage",
        "",
        "| Metric | Count |",
        "| --- | --- |",
    ]
    for key, value in totals.items():
        lines.append(f"| {key.replace('_', ' ')} | {value} |")
    lines += [
        "",
        f"Checklist: {', '.join(coverage['checklist'])}.",
        "",
        "### Diseases requiring additional evidence",
        "",
        "| Disease | Missing |",
        "| --- | --- |",
    ]
    for row in coverage["incomplete"]:
        lines.append(f"| {row['canonical_name']} | {', '.join(row['missing'])} |")

    lines += [
        "",
        "## Evidence quality",
        "",
        "| Metric | Count |",
        "| --- | --- |",
    ]
    for key, value in quality["totals"].items():
        lines.append(f"| {key.replace('_', ' ')} | {value} |")

    lines += ["", "### Findings", ""]
    if not quality["findings"]:
        lines.append("No quality findings.")
    for finding in quality["findings"]:
        lines.append(
            f"- **{finding['severity']} · {finding['category']}** — {finding['detail']} "
            f"({finding['affected_count']})")

    lines += [
        "",
        "## ML label coverage",
        "",
    ]
    if not ml.get("available"):
        lines.append(f"ML artifact unavailable: {ml.get('note')}")
    else:
        lines += [
            f"- ML classes: **{ml['ml_classes']}**",
            f"- Labels resolving to a clinical profile: **{ml['labels_with_profile']}**",
            f"- Labels without a profile: **{ml['labels_without_profile']}**",
            "",
            "| ML label without a clinical profile |",
            "| --- |",
        ]
        for label in ml["missing_labels"]:
            lines.append(f"| {label} |")

    lines += ["", f"> {report['policy']}", ""]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit clinical coverage (10.0).")
    parser.add_argument("--json", default="docs/clinical-audit-10.0.json")
    parser.add_argument("--markdown", default="docs/clinical-audit-10.0.md")
    args = parser.parse_args()

    with SessionLocal() as db:
        report = evidence_quality.run(db)

    Path(args.json).write_text(json.dumps(report, indent=2), encoding="utf-8")
    Path(args.markdown).write_text(to_markdown(report), encoding="utf-8")

    print(json.dumps({
        "coverage": report["coverage"]["totals"],
        "quality": report["quality"]["totals"],
        "ml": {
            "classes": report["ml_coverage"].get("ml_classes"),
            "with_profile": report["ml_coverage"].get("labels_with_profile"),
            "without_profile": report["ml_coverage"].get("labels_without_profile"),
            "missing": report["ml_coverage"].get("missing_labels"),
        },
    }, indent=2))
    print(f"\nWrote {args.json} and {args.markdown}")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
