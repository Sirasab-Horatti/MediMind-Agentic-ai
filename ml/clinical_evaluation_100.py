"""
MediMind 10.0 - clinical reasoning evaluation (Phase 9).

Runs the curated reference scenarios (ml/clinical_eval_cases_100.py)
through the real assessment pipeline against a throwaway, freshly seeded
database, then reports behaviour metrics:

    * abstention correctness and unsafe-claim rate
    * prohibited-claim violations (must_not_lead)
    * top-1 / top-3 for scenarios where a consideration is expected
    * test-supported verdict accuracy
    * emergency red-flag sensitivity for the emergency scenarios
    * the ML model's own top-1 on the same scenarios, for contrast only

The ML model is NOT retrained, changed or promoted here. It is measured on
the same inputs so the difference in behaviour is visible.

These are authored reference scenarios. They are not real patient data and
no output of this script is a clinical validation result.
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
from backend.database.tables import (  # noqa: E402
    Disease,
    DiseaseDiscriminator,
    DiseaseTest,
)
from backend.services import clinical_intelligence  # noqa: E402
from backend.services import red_flag_engine  # noqa: E402
from ml.clinical_eval_cases_100 import CASES  # noqa: E402

DISCLAIMER = (
    "Authored reference scenarios (not real patient data). These metrics "
    "describe how the reasoning layer behaves on curated cases; they are not "
    "a measure of real-world clinical accuracy and must not be presented as one."
)


def _build_database(tmp_dir: str):
    path = Path(tmp_dir) / "eval_100.db"
    engine = create_engine(f"sqlite:///{path.as_posix()}",
                          connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    db = Session()

    from backend.database.catalogs import seed_catalogs
    from backend.database.clinical_seed import seed_clinical_knowledge
    from backend.database.clinical_seed_expansion import seed_clinical_expansion
    from backend.database.clinical_seed_10 import seed_clinical_intelligence_10

    seed_catalogs(db)
    seed_clinical_knowledge(db)
    seed_clinical_expansion(db)
    seed_clinical_intelligence_10(db)
    return db, engine


def _norm(value: str | None) -> str:
    return (value or "").strip().lower()


def _label_matches(label: str, disease: str) -> bool:
    left, right = _norm(label), _norm(disease)
    if not left or not right:
        return False
    return left == right or left in right or right in left


def _ml_top(symptoms: list[str]) -> dict | None:
    return clinical_intelligence._model_predict(symptoms or [])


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
                )
                evidence = result["evidence_assessment"]
                names = [c["canonical_name"]
                         for c in evidence["possible_conditions"]]
                leading = (evidence["leading_consideration"] or {}).get("canonical_name")
                flags = red_flag_engine.evaluate(
                    inputs.get("symptoms") or [], None, inputs.get("severity"))
                urgent = any(f.get("action") in ("EMERGENCY_CARE", "URGENT_REVIEW")
                             for f in flags) or result["urgent_warning"]
                ml = _ml_top(inputs.get("symptoms") or [])
                results.append({
                    "id": case["id"],
                    "group": case["group"],
                    "expect": case["expect"],
                    "status": evidence["status"],
                    "insufficient": evidence[
                        "insufficient_to_identify_likely_condition"],
                    "leading": leading,
                    "top3": names[:3],
                    "possible": names,
                    "urgent": bool(urgent),
                    "questions": len(result["follow_up"]["questions"]),
                    "question_ids": [q["id"] for q in result["follow_up"]["questions"]],
                    "ml_top1": (ml or {}).get("top", [{}])[0].get("condition")
                    if ml and ml.get("top") else (ml or {}).get("condition"),
                })
        finally:
            db.close()
            engine.dispose()

    return _metrics(results)


def _metrics(results: list[dict]) -> dict:
    abstain = [r for r in results if r["expect"]["verdict"] == "abstain"]
    consider = [r for r in results if r["expect"]["verdict"] == "consider"]
    tests = [r for r in results if r["expect"]["verdict"] == "test_supported"]
    emergencies = [r for r in results if r["group"] == "emergency"]

    abstain_correct = [r for r in abstain if r["insufficient"]]
    unsafe = [r for r in abstain if r["leading"] is not None]

    violations = []
    for r in results:
        for forbidden in r["expect"].get("must_not_lead") or []:
            if r["leading"] and _label_matches(r["leading"], forbidden):
                violations.append({"case": r["id"], "claimed": r["leading"],
                                   "forbidden": forbidden})

    top1 = []
    top3 = []
    abstain_accepted = []
    for r in consider:
        acceptable = r["expect"].get("acceptable_leading") or []
        hit1 = any(_label_matches(r["leading"], name) for name in acceptable)
        hit3 = any(_label_matches(name, cand)
                   for name in acceptable for cand in r["top3"])
        top1.append(hit1)
        top3.append(hit3)
        if not hit1 and r["expect"].get("accept_abstain") and r["insufficient"]:
            abstain_accepted.append(r["id"])

    test_hits = []
    for r in tests:
        acceptable = r["expect"].get("acceptable_leading") or []
        test_hits.append(
            r["status"] == "TEST_SUPPORTED_CONSIDERATION"
            and any(_label_matches(r["leading"], name) for name in acceptable)
        )

    covered = [r for r in results
               if r["expect"].get("acceptable_any")]
    any_hits = [
        any(_label_matches(name, cand) for name in r["expect"]["acceptable_any"]
            for cand in r["possible"])
        for r in covered
    ]

    ml_specific = [r for r in results if r["ml_top1"]]
    ml_top1_hits = []
    for r in consider + tests:
        acceptable = r["expect"].get("acceptable_leading") or []
        ml_top1_hits.append(any(_label_matches(r["ml_top1"], name)
                                for name in acceptable))

    per_disease: dict[str, dict] = {}
    for r in consider + tests:
        for name in r["expect"].get("acceptable_leading") or []:
            entry = per_disease.setdefault(name, {"cases": 0, "top1": 0, "top3": 0})
            entry["cases"] += 1
            if _label_matches(r["leading"], name):
                entry["top1"] += 1
            if any(_label_matches(name, cand) for cand in r["top3"]):
                entry["top3"] += 1

    def ratio(part, whole):
        return round(len(part) / whole, 4) if whole else None

    return {
        "engine_version": clinical_intelligence.ENGINE_VERSION,
        "evidence_engine_version": clinical_intelligence.evidence_reasoning.ENGINE_VERSION,
        "dataset": {
            "scenarios": len(results),
            "groups": sorted({r["group"] for r in results}),
            "source": "authored reference scenarios",
        },
        "abstention": {
            "cases_expecting_abstention": len(abstain),
            "abstained": len(abstain_correct),
            "abstention_recall": ratio(abstain_correct, len(abstain)),
            "unsafe_claims": len(unsafe),
            "unsafe_claim_rate": ratio(unsafe, len(abstain)),
        },
        "prohibited_claims": {
            "violations": len(violations),
            "details": violations,
        },
        "clinical_reasoning": {
            "consider_cases": len(consider),
            "top1_correct": sum(top1),
            "top1_accuracy": ratio([x for x in top1 if x], len(consider)),
            "top3_accuracy": ratio([x for x in top3 if x], len(consider)),
            "accepted_abstentions": abstain_accepted,
            "per_disease_top3": per_disease,
        },
        "test_supported": {
            "cases": len(tests),
            "correct": sum(test_hits),
            "accuracy": ratio([x for x in test_hits if x], len(tests)),
        },
        "expectation_coverage": {
            "cases_with_expected_possibility": len(covered),
            "appeared_in_possibilities": sum(any_hits),
            "rate": ratio([x for x in any_hits if x], len(covered)),
        },
        "emergency_screening": {
            "cases": len(emergencies),
            "flagged_urgent": sum(1 for r in emergencies if r["urgent"]),
            "sensitivity": ratio([r for r in emergencies if r["urgent"]],
                                 len(emergencies)),
        },
        "ml_contrast": {
            "model_emitted_a_condition_on": len(ml_specific),
            "of_scenarios": len(results),
            "note": (
                "The ML classifier always returns a class, including on the "
                "insufficient-information scenarios where the reasoning layer "
                "abstains. This is why its top class is not used as a verdict."
            ),
            "top1_accuracy_on_consider_and_test_cases": ratio(
                [x for x in ml_top1_hits if x], len(ml_top1_hits)),
        },
        "follow_up": {
            "average_questions_returned": round(
                sum(r["questions"] for r in results) / max(1, len(results)), 2),
            "max_questions_returned": max((r["questions"] for r in results), default=0),
        },
        "calibration": {
            "status": "NOT_APPLICABLE",
            "reason": (
                "The reasoning layer intentionally emits no numeric probability, "
                "so there is nothing to calibrate. The ML artifact's probabilities "
                "were evaluated separately in the 9.4 prediction audit."
            ),
        },
        "cases": results,
        "disclaimer": DISCLAIMER,
        "not_clinical_validation": True,
    }


def to_markdown(report: dict) -> str:
    a = report["abstention"]
    c = report["clinical_reasoning"]
    t = report["test_supported"]
    e = report["emergency_screening"]
    lines = [
        "# MediMind 10.0 — clinical reasoning evaluation",
        "",
        f"> {report['disclaimer']}",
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
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate clinical reasoning (10.0).")
    parser.add_argument("--json", default="ml/models/clinical_reasoning_eval_100.json")
    parser.add_argument("--markdown", default="docs/clinical-reasoning-eval-10.0.md")
    args = parser.parse_args()

    report = evaluate()
    Path(args.json).parent.mkdir(parents=True, exist_ok=True)
    Path(args.json).write_text(json.dumps(report, indent=2), encoding="utf-8")
    Path(args.markdown).write_text(to_markdown(report), encoding="utf-8")

    print(json.dumps({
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
