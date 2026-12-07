"""Generate the MediMind 13.1 clinical dataset audit and store derived metadata.

Usage (from the project root):
    venv/Scripts/python.exe tools/clinical_dataset_audit_131.py

This command never approves content, never edits clinical facts and never
verifies an ICD-11 code or source. It measures what is stored, writes the
reviewer-facing report and updates each profile's measured completeness.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.database.connection import SessionLocal  # noqa: E402
from backend.services import dataset_audit  # noqa: E402


def main() -> None:
    with SessionLocal() as db:
        report = dataset_audit.build(db)
        stored = dataset_audit.apply_profile_metadata(db, report)

    docs = ROOT / "docs"
    docs.mkdir(exist_ok=True)
    markdown = docs / "clinical-dataset-audit-13.1.md"
    payload = docs / "clinical-dataset-audit-13.1.json"
    dataset_audit.write_markdown(report, str(markdown))
    payload.write_text(json.dumps(report, indent=2), encoding="utf-8")

    summary = report["summary"]
    print(f"conditions={summary['conditions']} "
          f"complete={summary['conditions_complete']} "
          f"incomplete={summary['conditions_incomplete']} "
          f"average={summary['average_completeness']}")
    print(f"rules_pending={summary['rules_pending_review']} "
          f"rules_approved={summary['rules_approved']} "
          f"sources={summary['sources']} "
          f"source_problems={summary['sources_with_problems']}")
    print(f"profiles_updated={stored['updated']} -> {markdown}")


if __name__ == "__main__":
    main()
