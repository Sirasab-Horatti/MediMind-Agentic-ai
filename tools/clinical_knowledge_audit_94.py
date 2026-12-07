"""
MediMind 9.4 - run the clinical knowledge audit against the configured DB.

Usage (project root):
    venv/Scripts/python.exe tools/clinical_knowledge_audit_94.py

Writes:
    ml/models/clinical_knowledge_audit_94.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.database.connection import SessionLocal  # noqa: E402
from backend.services import clinical_knowledge_audit  # noqa: E402

OUTPUT_PATH = PROJECT_ROOT / "ml" / "models" / "clinical_knowledge_audit_94.json"


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    with SessionLocal() as db:
        report = clinical_knowledge_audit.run(db)

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(OUTPUT_PATH, "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)

    print(f"sources={report['sources']['total']} "
          f"diseases={report['disease_mappings']['diseases']} "
          f"medicines={report['medicines']['total']}")
    print(f"findings: HIGH={report['high_severity_count']} "
          f"MEDIUM={report['medium_severity_count']} "
          f"LOW={report['low_severity_count']}")
    for finding in report["findings"]:
        print(f"  [{finding['severity']}] {finding['category']}: "
              f"{finding['affected_count']} - {finding['detail']}")
    print(f"wrote {OUTPUT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
