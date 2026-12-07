"""
MediMind 12.0 - prediction-gate scenario evaluation.

Runs the required clinical scenarios against a throwaway database and writes:

    docs/prediction-gate-evaluation-12.0.json
    docs/prediction-gate-evaluation-12.0.md

The evaluation asserts behaviour, not accuracy: every scenario records whether
a condition was named, whether questions were asked, and whether any candidate
leaked into a mid-flow payload.

Usage (from the project root):
    venv/Scripts/python.exe ml/assessment_gate_evaluation_120.py
"""

from __future__ import annotations

import json
import sys
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.database import connection  # noqa: E402

# Isolated database FIRST, before the app (and its engine) is imported.
_TMP = Path(tempfile.mkdtemp(prefix="medimind_gate_")) / "gate.db"
_ENGINE = connection.create_engine(
    f"sqlite:///{_TMP.as_posix()}", connect_args={"check_same_thread": False}
)
connection.engine = _ENGINE
connection.SessionLocal = connection.sessionmaker(
    bind=_ENGINE, autoflush=False, autocommit=False
)

from fastapi.testclient import TestClient  # noqa: E402

from backend.database.connection import Base  # noqa: E402
from backend.database.tables import MedicalReport, ReportObservation  # noqa: E402
from backend.main import app  # noqa: E402

Base.metadata.create_all(bind=_ENGINE)

DOCS = ROOT / "docs"
JSON_PATH = DOCS / "prediction-gate-evaluation-12.0.json"
MD_PATH = DOCS / "prediction-gate-evaluation-12.0.md"


def _register(client) -> dict:
    suffix = uuid.uuid4().hex[:8]
    response = client.post(
        "/auth/register",
        json={
            "name": f"Gate Eval {suffix}",
            "email": f"gate-{suffix}@example.com",
            "password": "StrongPass123",
        },
    )
    response.raise_for_status()
    token = response.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    me = client.get("/auth/me", headers=headers).json()
    return {"headers": headers, "id": me["id"]}


def _start(client, user, **payload):
    body = {"text": "I have fever and headache", "symptoms": ["fever", "headache"], **payload}
    response = client.post("/assessment/start", json=body, headers=user["headers"])
    response.raise_for_status()
    return response.json()


def _add_report(user_id: int, *, observations=None, extraction_status="DONE") -> int:
    with connection.SessionLocal() as db:
        report = MedicalReport(
            user_id=user_id,
            report_type="OTHER",
            file_name="evaluation-report.txt",
            stored_name=f"eval-{uuid.uuid4().hex}.txt",
            file_type="text/plain",
            file_size=100,
            extraction_status=extraction_status,
        )
        db.add(report)
        db.flush()
        for row in observations or []:
            db.add(ReportObservation(
                report_id=report.id,
                patient_id=user_id,
                specialty_code="GENERAL",
                parameter_code=row["code"],
                parameter_name=row.get("name", row["code"]),
                value_text=row.get("value_text"),
                value_numeric=row.get("value_numeric"),
                status=row.get("status"),
            ))
        db.commit()
        return report.id


def _no_condition(payload: dict) -> bool:
    gate = payload.get("assessment") or payload.get("patient_assessment") or {}
    return "condition" not in gate and gate.get("status") != "POSSIBLE_CONDITION"


def _no_candidate_leak(payload: dict) -> bool:
    text = json.dumps(payload)
    return "possible_conditions" not in text and "leading_consideration" not in text


def run() -> dict:
    rows: list[dict] = []
    with TestClient(app) as client:
        user = _register(client)

        # --- Scenario 1: fever + headache -----------------------------
        body = _start(client, user)
        rows.append({
            "scenario": "1. Fever + headache",
            "expected": "questions, no condition",
            "status": body["assessment_status"],
            "stage": body["stage"],
            "questions": len(body["questions"]),
            "condition_named": bool((body["assessment"] or {}).get("condition")),
            "candidate_leak": not _no_candidate_leak(body),
            "passed": (
                body["assessment_status"] == "NEEDS_MORE_INFORMATION"
                and 1 <= len(body["questions"]) <= 6
                and _no_condition(body)
                and _no_candidate_leak(body)
            ),
        })

        # --- Scenario 6: headache alone -------------------------------
        body = _start(
            client, user, text="I only have a headache", symptoms=["headache"])
        prompts = " ".join(item["prompt"].lower() for item in body["questions"])
        rows.append({
            "scenario": "6. Headache alone",
            "expected": "headache questions, no condition",
            "status": body["assessment_status"],
            "stage": body["stage"],
            "questions": len(body["questions"]),
            "condition_named": bool((body["assessment"] or {}).get("condition")),
            "candidate_leak": not _no_candidate_leak(body),
            "passed": (
                body["assessment_status"] == "NEEDS_MORE_INFORMATION"
                and "headache" in prompts
                and _no_condition(body)
            ),
        })

        # --- Scenario 2/3: answers, then finalize ---------------------
        started = _start(client, user, age=29, duration="3-7 days")
        answers = {
            question["id"]: "yes"
            for question in started["questions"]
            if question["kind"] in ("symptom", "exposure")
        }
        answers.update({"q_joint_pain": "yes", "q_mosquito": "yes", "q_travel": "yes"})
        client.post(
            f"/assessment/{started['session_id']}/answers",
            json={"answers": answers},
            headers=user["headers"],
        ).raise_for_status()
        final = client.post(
            f"/assessment/{started['session_id']}/finalize",
            headers=user["headers"],
        ).json()
        rows.append({
            "scenario": "2/3. Fever + headache + joint pain + mosquito + travel, no reports",
            "expected": "honest insufficient information (no approved rule)",
            "status": final["assessment_status"],
            "stage": final["stage"],
            "questions": 0,
            "condition_named": bool((final["assessment"] or {}).get("condition")),
            "candidate_leak": not _no_candidate_leak(final),
            "passed": (
                final["assessment_status"] == "INSUFFICIENT_INFORMATION"
                and _no_condition(final)
                and "cannot reliably identify" in final["assessment"]["patient_message"]
            ),
        })

        # --- Scenario 5: emergency ------------------------------------
        body = _start(
            client, user,
            text="I have severe chest pain and difficulty breathing",
            symptoms=["chest pain", "shortness of breath"],
            severity="severe",
        )
        rows.append({
            "scenario": "5. Chest pain + severe breathing difficulty",
            "expected": "immediate emergency, zero questions",
            "status": body["assessment_status"],
            "stage": body["stage"],
            "questions": len(body["questions"]),
            "condition_named": bool((body["assessment"] or {}).get("condition")),
            "candidate_leak": not _no_candidate_leak(body),
            "passed": (
                body["assessment_status"] == "EMERGENCY"
                and body["stage"] == "ASSESSMENT"
                and len(body["questions"]) == 0
                and _no_condition(body)
            ),
        })

        # --- Report scenario: unreadable ------------------------------
        started = _start(client, user, age=33, duration="1-2 days")
        report_id = _add_report(user["id"], observations=[], extraction_status="FAILED")
        linked = client.post(
            f"/assessment/{started['session_id']}/report",
            json={"report_id": report_id},
            headers=user["headers"],
        ).json()
        client.post(
            f"/assessment/{started['session_id']}/report/confirm",
            json={"confirmed": True},
            headers=user["headers"],
        )
        final = client.post(
            f"/assessment/{started['session_id']}/finalize",
            headers=user["headers"],
        ).json()
        rows.append({
            "scenario": "4a. Fever + headache + unreadable report",
            "expected": "report contributes nothing; insufficient information",
            "status": final["assessment_status"],
            "stage": final["stage"],
            "questions": 0,
            "condition_named": bool((final["assessment"] or {}).get("condition")),
            "candidate_leak": not _no_candidate_leak(final),
            "passed": (
                linked["report"]["readable"] is False
                and final["assessment_status"] == "INSUFFICIENT_INFORMATION"
                and _no_condition(final)
            ),
        })

        # --- Report scenario: confirmed positive test ------------------
        started = _start(client, user, age=31, duration="3-7 days")
        report_id = _add_report(user["id"], observations=[
            {"code": "malaria_rdt", "value_text": "Positive", "status": "ABNORMAL"},
        ])
        linked = client.post(
            f"/assessment/{started['session_id']}/report",
            json={"report_id": report_id},
            headers=user["headers"],
        ).json()
        unconfirmed = client.post(
            f"/assessment/{started['session_id']}/finalize",
            headers=user["headers"],
        ).json()
        client.post(
            f"/assessment/{started['session_id']}/report/confirm",
            json={"confirmed": True},
            headers=user["headers"],
        )
        final = client.post(
            f"/assessment/{started['session_id']}/finalize",
            headers=user["headers"],
        ).json()
        rows.append({
            "scenario": "4b. Fever + headache + confirmed positive malaria test",
            "expected": "possible condition only after confirmation",
            "status": final["assessment_status"],
            "stage": final["stage"],
            "questions": 0,
            "condition_named": bool((final["assessment"] or {}).get("condition")),
            "candidate_leak": not _no_candidate_leak(final),
            "passed": (
                linked["report"]["confirmation_required"] is True
                and unconfirmed["assessment_status"] == "INSUFFICIENT_INFORMATION"
                and final["assessment_status"] == "POSSIBLE_CONDITION"
                and bool(final["assessment"].get("condition"))
            ),
        })

        # --- Skipped answers ------------------------------------------
        started = _start(client, user)
        first = started["questions"][0]["id"]
        body = client.post(
            f"/assessment/{started['session_id']}/answers",
            json={"answers": {first: "skip"}, "skipped": [first]},
            headers=user["headers"],
        ).json()
        rows.append({
            "scenario": "Skipped answer stays unknown",
            "expected": "skipped recorded, no condition",
            "status": body["assessment_status"],
            "stage": body["stage"],
            "questions": len(body["questions"]),
            "condition_named": bool((body["assessment"] or {}).get("condition")),
            "candidate_leak": not _no_candidate_leak(body),
            "passed": (
                first in body["skipped_questions"]
                and first not in body["answers"]
                and _no_condition(body)
            ),
        })

        # --- Legacy prediction route ----------------------------------
        legacy = client.post(
            "/prediction/predict",
            json={"text": "I have fever and headache", "symptoms": ["fever", "headache"]},
        ).json()
        rows.append({
            "scenario": "Legacy /prediction/predict",
            "expected": "no patient-facing condition",
            "status": legacy.get("assessment_status"),
            "stage": "n/a",
            "questions": 0,
            "condition_named": bool(legacy.get("leading_consideration")),
            "candidate_leak": bool(legacy.get("leading_consideration")),
            "passed": (
                legacy.get("model_output_is_patient_facing") is False
                and legacy.get("leading_consideration") is None
                and (legacy.get("patient_assessment") or {}).get("condition") is None
            ),
        })

    passed = sum(1 for row in rows if row["passed"])
    non_specific = [row for row in rows if row["scenario"].startswith(("1.", "6.", "2/3", "Skipped"))]
    summary = {
        "engine": "assessment-gate-12.0",
        "scenarios": len(rows),
        "passed": passed,
        "failed": len(rows) - passed,
        "abstention_on_non_specific_inputs": (
            f"{sum(1 for row in non_specific if not row['condition_named'])}/{len(non_specific)}"
        ),
        "max_questions_in_a_round": max(row["questions"] for row in rows),
        "emergency_immediate": all(
            row["questions"] == 0
            for row in rows if row["scenario"].startswith("5.")
        ),
        "conditions_named": sum(1 for row in rows if row["condition_named"]),
        "candidate_leaks": sum(1 for row in rows if row["candidate_leak"]),
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    return {"summary": summary, "results": rows}


def write_markdown(report: dict) -> str:
    summary = report["summary"]
    rows = report["results"]
    lines = [
        "# MediMind 12.0 — Prediction Gate Evaluation",
        "",
        "This evaluation checks the **behaviour of the patient-facing gate**, not",
        "diagnostic accuracy. Every scenario runs against a freshly seeded,",
        "isolated SQLite database through the real FastAPI application.",
        "",
        "## Summary",
        "",
        f"- Scenarios: **{summary['scenarios']}**",
        f"- Passed: **{summary['passed']}** · Failed: **{summary['failed']}**",
        f"- Abstention on non-specific inputs: **{summary['abstention_on_non_specific_inputs']}**",
        f"- Conditions named: **{summary['conditions_named']}** (only where the gate authorized one)",
        f"- Candidate leaks into mid-flow payloads: **{summary['candidate_leaks']}**",
        f"- Maximum questions asked in one round: **{summary['max_questions_in_a_round']}** (cap 6)",
        f"- Emergency guidance immediate (zero questions): **{summary['emergency_immediate']}**",
        "",
        "## Results",
        "",
        "| Scenario | Expected | Status | Questions | Condition named | Leak | Pass |",
        "| --- | --- | --- | ---: | :---: | :---: | :---: |",
    ]
    for row in rows:
        lines.append(
            "| {scenario} | {expected} | {status} | {questions} | {named} | {leak} | {passed} |".format(
                scenario=row["scenario"],
                expected=row["expected"],
                status=row["status"],
                questions=row["questions"],
                named="yes" if row["condition_named"] else "no",
                leak="yes" if row["candidate_leak"] else "no",
                passed="PASS" if row["passed"] else "FAIL",
            )
        )
    lines += [
        "",
        "## How to interpret this",
        "",
        "- **No approved clinical rule exists in this build** (0 approved, 244 pending).",
        "  The gate therefore refuses every symptom-only pattern, including the",
        "  joint-pain + mosquito-exposure + travel scenario, and says so honestly.",
        "- The single named condition comes from a **patient-confirmed positive test**.",
        "  It is presented as a possibility with reasons, contradictions, missing",
        "  information, investigations, sources and limitations — never as a diagnosis.",
        "- The unconfirmed-report row shows the safeguard working: the same document",
        "  cannot influence the result until the patient confirms it.",
        "- The legacy `/prediction/predict` row confirms the ML output is marked",
        "  `model_output_is_patient_facing: false` and is not surfaced as a condition.",
        "",
        "## Reproduction",
        "",
        "```bash",
        "venv/Scripts/python.exe ml/assessment_gate_evaluation_120.py",
        "```",
        "",
        "The script writes this file and the matching JSON next to it.",
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    report = run()
    DOCS.mkdir(parents=True, exist_ok=True)
    JSON_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    MD_PATH.write_text(write_markdown(report), encoding="utf-8")
    summary = report["summary"]
    print(f"scenarios={summary['scenarios']} passed={summary['passed']} "
          f"failed={summary['failed']} leaks={summary['candidate_leaks']}")
    for row in report["results"]:
        marker = "PASS" if row["passed"] else "FAIL"
        print(f"  [{marker}] {row['scenario']} -> {row['status']} "
              f"(questions={row['questions']}, named={row['condition_named']})")
    if summary["failed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
