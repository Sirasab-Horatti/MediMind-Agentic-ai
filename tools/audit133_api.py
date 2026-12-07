"""MediMind 13.3 - authenticated API health matrix.

Logs in as each role against the RUNNING backend and exercises every
read-only endpoint the pages depend on, plus the security negatives.

Writes docs/api-health-13.3.json and prints a summary table.
Requires the disposable 13.3 fixtures (tools/auth133_setup.py).
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import httpx

BASE = "http://127.0.0.1:8000"
PASSWORD = "MediMind133!Test"
ACCOUNTS = {
    "patient": "auth133.patient@example.com",
    "doctor": "auth133.doctor@example.com",
    "admin": "auth133.admin@example.com",
}

results: list[dict] = []


def login(email: str) -> tuple[str | None, dict | None, float]:
    started = time.perf_counter()
    response = httpx.post(
        f"{BASE}/auth/login", json={"email": email, "password": PASSWORD}, timeout=20
    )
    elapsed = (time.perf_counter() - started) * 1000
    if response.status_code != 200:
        print(f"LOGIN FAILED {email}: {response.status_code} {response.text[:200]}")
        return None, None, elapsed
    body = response.json()
    return body["access_token"], body["user"], elapsed


def call(
    label: str,
    method: str,
    path: str,
    token: str | None,
    expect: int = 200,
    body: dict | None = None,
) -> dict:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    started = time.perf_counter()
    try:
        response = httpx.request(
            method, f"{BASE}{path}", headers=headers, json=body, timeout=30
        )
        status = response.status_code
        detail = ""
        if status >= 400:
            try:
                payload = response.json()
                detail = str(payload.get("detail", ""))[:120]
            except Exception:
                detail = response.text[:120]
    except Exception as exc:  # network/timeout
        status = 0
        detail = f"{type(exc).__name__}: {exc}"
    elapsed = round((time.perf_counter() - started) * 1000, 1)
    entry = {
        "label": label,
        "method": method,
        "path": path,
        "status": status,
        "expected": expect,
        "ok": status == expect,
        "ms": elapsed,
        "detail": detail,
    }
    results.append(entry)
    return entry


def main() -> None:
    tokens: dict[str, str] = {}
    users: dict[str, dict] = {}

    print("=== logins ===")
    for role, email in ACCOUNTS.items():
        token, user, ms = login(email)
        if token and user:
            tokens[role] = token
            users[role] = user
            print(f"{role:8} OK  id={user['id']} role={user['role']} {ms:.0f} ms")

    if len(tokens) != 3:
        raise SystemExit("fixtures missing - run tools/auth133_setup.py first")

    patient_id = users["patient"]["id"]

    print("\n=== system ===")
    call("health", "GET", "/health", None)
    call("health/ready", "GET", "/health/ready", None)
    call("health/db", "GET", "/health/db", None)
    call("model/info", "GET", "/model/info", None)
    call("ai/health", "GET", "/ai/health", None)

    print("\n=== patient pages ===")
    patient_endpoints = [
        ("dashboard.profile", "/profile"),
        ("dashboard.summary", "/profile/summary"),
        ("dashboard.summary_sections", "/profile/summary/sections"),
        ("dashboard.health_context", "/profile/health-context"),
        ("dashboard.history", "/prediction/history?limit=8"),
        ("reports.list", "/reports"),
        ("medical_reports.list", "/medical-reports"),
        ("medical_reports.specialties", "/medical-reports/specialties"),
        ("medical_reports.evidence", "/medical-reports/evidence"),
        ("alerts.list", "/alerts"),
        ("monitoring.list", "/monitoring"),
        ("monitoring.summary", "/monitoring/summary"),
        ("timeline", "/timeline?limit=50"),
        ("voice.settings", "/voice/settings"),
        ("voice.languages", "/voice/languages"),
        ("voice.capabilities", "/voice/capabilities"),
        ("voice.messages", "/voice/messages?limit=10"),
        ("knowledge.topics", "/knowledge/topics"),
        ("clinical.history", f"/clinical/patient/{patient_id}/history"),
        ("clinical.observations", f"/clinical/patient/{patient_id}/observations"),
        ("clinical.measurements", f"/clinical/patient/{patient_id}/measurements"),
        ("clinical.trends", f"/clinical/patient/{patient_id}/trends"),
        ("clinical.specialties", f"/clinical/patient/{patient_id}/specialties"),
        ("clinical.symptoms", f"/clinical/patient/{patient_id}/symptoms"),
        ("clinical.timeline", f"/clinical/patient/{patient_id}/timeline"),
        ("health_guidance.conditions", "/clinical/health-guidance/conditions"),
        ("diseases.catalogue", "/clinical/diseases?limit=10"),
    ]
    for label, path in patient_endpoints:
        call(label, "GET", path, tokens["patient"])

    print("\n=== doctor pages ===")
    for label, path in [
        ("doctor.overview", "/doctor/overview"),
        ("doctor.patients", "/doctor/patients"),
        ("doctor.medical_reports", "/doctor/medical-reports"),
        ("doctor.alerts", "/doctor/alerts"),
        ("clinical_review.queue", "/admin/clinical-knowledge/review-queue"),
        ("clinical_review.rules", "/admin/clinical-knowledge/rules"),
        ("clinical_review.dashboard", "/admin/clinical-knowledge/review-dashboard"),
        ("clinical_knowledge.diseases", "/clinical/diseases?limit=10"),
    ]:
        call(label, "GET", path, tokens["doctor"])

    print("\n=== admin pages ===")
    for label, path in [
        ("admin.overview", "/admin/overview"),
        ("admin.users", "/admin/users"),
        ("admin.doctors", "/admin/doctors"),
        ("admin.assignments", "/admin/assignments"),
        ("admin.audit_logs", "/admin/audit-logs?limit=20"),
        ("admin.feedback", "/admin/feedback"),
        ("admin.analytics", "/admin/analytics?days=30"),
        ("admin.alert_stats", "/admin/alert-stats"),
        ("admin.ai_health", "/admin/ai/health"),
        ("admin.knowledge_sources", "/admin/knowledge/sources"),
        ("admin.knowledge_stats", "/admin/knowledge/stats"),
        ("admin.clinical_knowledge", "/admin/clinical-knowledge"),
        ("admin.clinical_sources", "/admin/clinical-knowledge/sources"),
        ("admin.clinical_conflicts", "/admin/clinical-knowledge/conflicts"),
        ("admin.clinical_quality", "/admin/clinical-knowledge/quality-audit"),
        ("admin.clinical_registry", "/admin/clinical-knowledge/hospital-registry"),
        ("admin.medicines", "/admin/medicines"),
        ("admin.report_analytics", "/medical-reports/admin/analytics"),
        ("admin.voice_analytics", "/voice/admin/voice-analytics?days=30"),
        ("model.catalog", "/models/catalog"),
        ("model.dataset", "/models/dataset-info"),
        ("model.versions", "/models/versions"),
    ]:
        call(label, "GET", path, tokens["admin"])

    print("\n=== security negatives ===")
    call("no token -> /reports", "GET", "/reports", None, expect=401)
    call("bad token -> /reports", "GET", "/reports", "garbage.token.value", expect=401)
    call("patient -> /admin/overview", "GET", "/admin/overview", tokens["patient"], expect=403)
    call("patient -> /doctor/overview", "GET", "/doctor/overview", tokens["patient"], expect=403)
    call("doctor -> /admin/overview", "GET", "/admin/overview", tokens["doctor"], expect=403)
    call(
        "doctor -> unassigned patient clinical",
        "GET",
        "/clinical/patient/1/measurements",
        tokens["doctor"],
        expect=403,
    )
    # A verified doctor WOULD be allowed here - deliberately not executed,
    # because approving clinical content is not an audit action. The admin
    # probe proves clinical authority is not granted by administration.
    call(
        "admin -> rule approval (never clinical authority)",
        "POST",
        "/admin/clinical-knowledge/rules/38/review",
        tokens["admin"],
        expect=403,
        body={"decision": "APPROVE", "note": "13.3 audit probe - no approval"},
    )

    failures = [r for r in results if not r["ok"]]
    slow = sorted([r for r in results if r["ms"] > 300], key=lambda r: -r["ms"])

    summary = {
        "base": BASE,
        "total": len(results),
        "passed": len(results) - len(failures),
        "failed": len(failures),
        "failures": failures,
        "slowest": slow[:10],
        "results": results,
    }
    Path("docs/api-health-13.3.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )

    print("\n=== result ===")
    print(f"checked={summary['total']} passed={summary['passed']} failed={summary['failed']}")
    for failure in failures:
        print(f"FAIL {failure['method']} {failure['path']} -> {failure['status']} {failure['detail']}")
    if slow:
        print("slowest:")
        for row in slow:
            print(f"  {row['ms']:>7} ms  {row['path']} ({row['status']})")


if __name__ == "__main__":
    main()
