"""
MediMind 9.4 - red-flag audit runner (Phase 2).

Usage (project root):
    venv/Scripts/python.exe ml/red_flag_audit.py

Writes:
    ml/models/red_flag_audit_94.json
"""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.services.red_flag_evaluation import run  # noqa: E402

OUTPUT_PATH = PROJECT_ROOT / "ml" / "models" / "red_flag_audit_94.json"


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    report = run(OUTPUT_PATH)
    print(f"scenarios={report['scenario_count']}")
    print(f"sensitivity={report['sensitivity']} "
          f"specificity={report['specificity']}")
    print(f"emergency_sensitivity={report['emergency_sensitivity']} "
          f"undertriage={report['emergency_undertriage_rate']}")
    print(f"FPR={report['false_positive_rate']} FNR={report['false_negative_rate']}")
    print(f"missed positives={len(report['missed_positives'])}")
    for row in report["missed_positives"]:
        print(f"  MISS {row['id']} expected={row['expected']} actual={row['actual']}")
    print(f"wrote {OUTPUT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
