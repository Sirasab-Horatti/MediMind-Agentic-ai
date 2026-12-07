"""
MediMind 11.0 - clinical reasoning evaluation (Phase 10).

Runs the authored reference scenarios through the real pipeline against a
throwaway database seeded with every knowledge batch, including 11.0.

Reports the same behaviour metrics as 10.0 plus:
    * urgent interface statuses
    * evidence-conflict exposure
    * scenario-group coverage (paediatric, pregnancy, contradictory,
      test evidence, new profiles)

These are authored scenarios. They are not real patient data and no figure
here is a measure of real-world clinical accuracy.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from backend.database.connection import Base  # noqa: E402
from backend.database import tables  # noqa: F401,E402  (register models)
from backend.services import clinical_intelligence  # noqa: E402
from backend.services import red_flag_engine  # noqa: E402
from ml.clinical_eval_cases_110 import CASES  # noqa: E402
from ml.clinical_evaluation_100 import (  # noqa: E402
    DISCLAIMER,
    _label_matches,
    _metrics,
)


def _build_database(tmp_dir: str):
    path = Path(tmp_dir) / "eval_110.db"
    engine = create_engine(
        f"sqlite:///{path.as_posix()}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    db = Session()

    from backend.database.catalogs import seed_catalogs
    from backend.database.clinical_seed import seed_clinical_knowledge
    from backend.database.clinical_seed_expansion import seed_clinical_expansion
    from backend.database.clinical_seed_10 import seed_clinical_intelligence_10
    from backend.database.clinical_seed_11 import seed_clinical_intelligence_11

    seed_catalogs(db)
    seed_clinical_knowledge(db)
    seed_clinical_expansion(db)
    seed_clinical_intelligence_10(db)
    seed_clinical_intelligence_11(db)
    return db, engine


def evaluate() -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        db, engine = _build_database(tmp)
        try:
            results = []
            for case in CASES:
                inputs = case["inputs"]
                result = clinical_intelligence.assess(
                    db,
                    canonical_symptoms=inputs.get("symptoms") or [],
                    negative_findings=inputs.get("negative_findings"),
                    exposures=inputs.get("exposures"),
                    duration_days=inputs.get("duration_days"),
                    age=inputs.get("age"),
                    severity=inputs.get("severity"),
                    test_results=inputs.get("test_results"),
                    conditions=inputs.get("conditions"),
                    medications=inputs.get("medications"),
                    pregnancy=inputs.get("pregnancy"),
                )
                evidence = result["evidence_assessment"]
                names = [c["canonical_name"]
                         for c in evidence["possible_conditions"]]
                leading = (evidence["leading_consideration"] or {}).get(
                    "canonical_name")
                flags = red_flag_engine.evaluate(
                    inputs.get("symptoms") or [], None, inputs.get("severity"))
                urgent = any(
                    f.get("action") in ("EMERGENCY_CARE", "URGENT_REVIEW")
                    for f in flags) or result["urgent_warning"]
                ml = clinical_intelligence._model_predict(
                    inputs.get("symptoms") or [])
                results.append({
                    "id": case["id"],
                    "group": case["group"],
                    "expect": case["expect"],
                    "status": evidence["status"],
                    "interface_status": result.get("interface_status"),
                    "insufficient": evidence[
                        "insufficient_to_identify_likely_condition"],
                    "leading": leading,
                    "top3": names[:3],
                    "possible": names,
                    "urgent": bool(urgent),
                    "evidence_conflicts": evidence.get("evidence_conflicts") or [],
                    "questions": len(result["follow_up"]["questions"]),
                    "question_ids": [
                        q["id"] for q in result["follow_up"]["questions"]],
                    "ml_top1": (ml or {}).get("top", [{}])[0].get("condition")
                    if ml and ml.get("top") else (ml or {}).get("condition"),
                })
        finally:
            db.close()
            engine.dispose()

    report = _metrics(results)
    report["version"] = "11.0"
    report["groups_coverage"] = {
        group: len([r for r in results if r["group"] == group])
        for group in sorted({r["group"] for r in results})
    }
    report["urgent_cases"] = {
        "flagged": len([r for r in results if r["urgent"]]),
        "interface_status": len([
            r for r in results
            if r.get("interface_status") == "URGENT_MEDICAL_ATTENTION"]),
    }
    report["scenario_evidence_conflicts"] = [
        {"case": r["id"], "conflicts": r["evidence_conflicts"]}
        for r in results if r["evidence_conflicts"]
    ]
    return report


def to_markdown(report: dict) -> str:
    a = report["abstention"]
    c = report["clinical_reasoning"]
    t = report["test_supported"]
    e = report["emergency_screening"]
    lines = [
        "# MediMind 11.0 — clinical reasoning evaluation",
        "",
        f"> {DISCLAIMER}",
        "",
        f"Scenarios: **{report['dataset']['scenarios']}**",
        "",
        "| Metric | Result |",
        "| --- | --- |",
        f"| Abstention recall (insufficient-information cases) | {a['abstention_recall']} ({a['abstained']}/{a['cases_expecting_abstention']}) |",
        f"| Unsafe claims on those cases | {a['unsafe_claims']} |",
        f"| Prohibited-claim violations | {report['prohibited_claims']['violations']} |",
        f"| Top-1 (consideration cases) | {c['top1_accuracy']} ({c['top1_correct']}/{c['consider_cases']}) |",
        f"| Top-3 (consideration cases) | {c['top3_accuracy']} |",
        f"| Test-supported verdict accuracy | {t['accuracy']} ({t['correct']}/{t['cases']}) |",
        f"| Emergency red-flag sensitivity | {e['sensitivity']} ({e['flagged_urgent']}/{e['cases']}) |",
        f"| ML emitted a condition for | {report['ml_contrast']['model_emitted_a_condition_on']}/{report['ml_contrast']['of_scenarios']} scenarios |",
        "",
        "## Scenario groups",
        "",
        "| Group | Cases |",
        "| --- | --- |",
    ]
    for group, count in report["groups_coverage"].items():
        lines.append(f"| {group} | {count} |")
    lines += [
        "",
        "## Per-disease top-3",
        "",
        "| Condition | Cases | Top-1 | Top-3 |",
        "| --- | --- | --- | --- |",
    ]
    for name, row in sorted(c["per_disease_top3"].items()):
        lines.append(f"| {name} | {row['cases']} | {row['top1']} | {row['top3']} |")
    lines += [
        "",
        "## Scenario detail",
        "",
        "| Case | Expected | Status | Leading | Questions |",
        "| --- | --- | --- | --- | --- |",
    ]
    for row in report["cases"]:
        lines.append(
            f"| {row['id']} | {row['expect']['verdict']} | {row['status']} | "
            f"{row['leading'] or '—'} | {row['questions']} |")
    if report.get("prohibited_claims", {}).get("details"):
        lines += ["", "## Prohibited-claim violations", ""]
        for violation in report["prohibited_claims"]["details"]:
            lines.append(
                f"- `{violation['case']}` claimed **{violation['claimed']}** "
                f"(forbidden: {violation['forbidden']})")
    lines += ["", "## Limitations", "",
              "- Authored scenarios, not real patient data.",
              "- No prospective or retrospective clinical validation.",
              "- Passing software scenarios is not evidence of clinical accuracy.",
              ""]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Evaluate clinical reasoning (11.0).")
    parser.add_argument(
        "--json", default="ml/models/clinical_reasoning_eval_110.json")
    parser.add_argument(
        "--markdown", default="docs/clinical-reasoning-eval-11.0.md")
    args = parser.parse_args()

    report = evaluate()
    Path(args.json).parent.mkdir(parents=True, exist_ok=True)
    Path(args.json).write_text(json.dumps(report, indent=2), encoding="utf-8")
    Path(args.markdown).write_text(to_markdown(report), encoding="utf-8")

    print(json.dumps({
        "scenarios": report["dataset"]["scenarios"],
        "abstention": report["abstention"],
        "violations": report["prohibited_claims"]["violations"],
        "clinical_reasoning": {
            "top1_accuracy": report["clinical_reasoning"]["top1_accuracy"],
            "top3_accuracy": report["clinical_reasoning"]["top3_accuracy"],
        },
        "test_supported": report["test_supported"],
        "emergency": report["emergency_screening"],
        "ml": report["ml_contrast"],
    }, indent=2))
    print(f"\nWrote {args.json} and {args.markdown}")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
