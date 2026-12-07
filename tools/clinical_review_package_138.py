"""Export the 13.8 clinician review package (read-only).

Writes a JSON file with every package and a Markdown worklist ordered by the
proposed review priority. It never approves, edits or deletes anything.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.database.connection import SessionLocal
from backend.database.tables import Disease
from backend.services import clinical_review

OUT_DIR = ROOT / "docs"
JSON_OUT = OUT_DIR / "clinical-review-package-13.8.json"
MD_OUT = OUT_DIR / "clinical-review-package-13.8.md"


def main() -> None:
    db = SessionLocal()
    try:
        diseases = db.query(Disease).filter(Disease.status == "ACTIVE").all()
        packages = [clinical_review.profile_review_package(db, row) for row in diseases]
    finally:
        db.close()

    packages.sort(key=lambda item: (
        0 if item["condition"]["profile_status"] == "PENDING_REVIEW" else 1,
        -float((item["review_priority"] or {}).get("score") or 0),
        item["condition"]["canonical_name"],
    ))
    JSON_OUT.write_text(json.dumps({
        "version": "13.8",
        "profile_count": len(packages),
        "note": (
            "Read-only review packages. Nothing here is approved. Approval "
            "requires a verified DOCTOR account and at least one approved, "
            "sourced discrimination rule per profile."
        ),
        "packages": packages,
    }, indent=2), encoding="utf-8")

    lines = [
        "# MediMind 13.8 - clinician review worklist",
        "",
        "Read-only export. No profile or rule is approved by this package.",
        "",
        f"Profiles: **{len(packages)}**  ",
        "Approved: **0** (live database)  ",
        "",
        "| # | Condition | ICD-11 | Completeness | Pending rules | Priority | Blockers |",
        "| - | --------- | ------ | ------------ | ------------- | -------- | -------- |",
    ]
    for index, package in enumerate(packages, start=1):
        condition = package["condition"]
        priority = package["review_priority"] or {}
        lines.append(
            f"| {index} | {condition['canonical_name']} | "
            f"{condition['icd11_code'] or 'gap'} | "
            f"{condition['profile_completeness'] or 0:.2f} | "
            f"{package['checklist']['rules_pending']} | "
            f"{priority.get('band', 'routine')} ({priority.get('score', 0)}) | "
            f"{len(package['approval_blockers'])} |"
        )
    lines += [
        "",
        "## How to review one profile",
        "",
        "1. Open `GET /admin/clinical-knowledge/profiles/{id}/review-package`.",
        "2. Check every symptom relationship's significance, direction and source.",
        "3. Check the discrimination rules and their rationale and source.",
        "4. Confirm the contradictory findings and the listed investigations.",
        "5. Approve the sourced rules first; a profile cannot be approved while",
        "   it has no approved rule.",
        "",
        "The full content of every package is in "
        f"`{JSON_OUT.name}`.",
    ]
    MD_OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {JSON_OUT}")
    print(f"wrote {MD_OUT}")
    print(f"profiles: {len(packages)}")


if __name__ == "__main__":
    main()
