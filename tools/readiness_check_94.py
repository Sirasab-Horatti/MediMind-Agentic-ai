"""
MediMind 9.4 - reproducibility / readiness checks (Phase 6).

These checks are deliberately separate from the pytest suite:
  * database backup + integrity + restore into a throwaway file
  * safe-migration idempotency (a second run must apply nothing)
  * prediction latency measured on the deployed artifact
  * required operational documents and endpoints exist

No live data is modified: the backup is written to the system temp folder
and removed afterwards. API authorization behaviour is covered by the test
suite, not duplicated here.

Usage (project root):
    venv/Scripts/python.exe tools/readiness_check_94.py

Writes:
    ml/models/readiness_94.json
"""

from __future__ import annotations

import json
import sqlite3
import statistics
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

OUTPUT_PATH = PROJECT_ROOT / "ml" / "models" / "readiness_94.json"
DB_PATH = PROJECT_ROOT / "medimind.db"

REQUIRED_DOCS = [
    "README.md",
    "docs/architecture.md",
    "docs/security.md",
    "docs/testing.md",
    "docs/health-guidance.md",
    "docs/disease-intelligence.md",
    "docs/version-9.4.md",
]


def check_database() -> dict:
    result: dict = {"database": str(DB_PATH.name)}
    if not DB_PATH.exists():
        return {**result, "available": False, "error": "database file not found"}

    with tempfile.TemporaryDirectory() as temp_dir:
        backup_path = Path(temp_dir) / "medimind_backup_test.db"
        started = time.perf_counter()
        source = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
        target = sqlite3.connect(backup_path)
        try:
            source.backup(target)
        finally:
            target.close()
            source.close()
        result["backup_seconds"] = round(time.perf_counter() - started, 3)

        restored = sqlite3.connect(backup_path)
        try:
            integrity = restored.execute("PRAGMA integrity_check").fetchone()[0]
            tables = [
                row[0] for row in restored.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' "
                    "AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall()
            ]
            users = restored.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            medicines = restored.execute(
                "SELECT COUNT(*) FROM medicines").fetchone()[0]
        finally:
            restored.close()

        result.update({
            "available": True,
            "backup_integrity": integrity,
            "backup_size_bytes": backup_path.stat().st_size,
            "tables_restored": len(tables),
            "users_readable": users,
            "medicines_readable": medicines,
            "restore_ok": integrity == "ok" and len(tables) > 20,
        })
    return result


def check_migrations() -> dict:
    from backend.database.tables import run_safe_migrations

    applied = run_safe_migrations()
    return {
        "idempotent": applied == [],
        "applied_on_second_run": applied,
    }


def check_prediction_latency(samples: int = 40) -> dict:
    import joblib

    from ml.preprocessing import MODEL_PATH

    if not MODEL_PATH.exists():
        return {"available": False, "error": "model artifact missing"}

    started = time.perf_counter()
    artifact = joblib.load(MODEL_PATH)
    load_seconds = time.perf_counter() - started

    model = artifact["model"]
    inputs = [
        "fever, cough, sore throat",
        "headache, nausea, sensitivity to light",
        "abdominal pain, diarrhea, vomiting",
        "itching, skin rash, redness",
        "fatigue, weight loss, night sweats",
    ] * (samples // 5)

    durations = []
    for text in inputs:
        tick = time.perf_counter()
        model.predict([text])
        durations.append((time.perf_counter() - tick) * 1000)

    durations.sort()
    return {
        "available": True,
        "model_name": artifact.get("model_name"),
        "trained_at": artifact.get("trained_at"),
        "artifact_load_seconds": round(load_seconds, 3),
        "samples": len(durations),
        "median_ms": round(statistics.median(durations), 2),
        "p95_ms": round(durations[int(len(durations) * 0.95) - 1], 2),
        "max_ms": round(durations[-1], 2),
        "note": "Local single-row prediction latency; not an end-to-end HTTP benchmark.",
    }


def check_docs() -> dict:
    missing = [path for path in REQUIRED_DOCS if not (PROJECT_ROOT / path).exists()]
    return {
        "required": REQUIRED_DOCS,
        "missing": missing,
        "complete": not missing,
    }


def check_endpoints() -> dict:
    from backend.main import app

    # openapi() lists mounted routes without relying on internal route types
    paths = set(app.openapi().get("paths", {}).keys())
    expected = {
        "/health",
        "/prediction/predict",
        "/symptoms/analyze",
        "/clinical/health-guidance/assess",
        "/clinical/health-guidance/medicines",
        "/profile/health-context",
        "/admin/clinical-reviewers",
        "/admin/clinical-knowledge/quality-audit",
        "/admin/medicines",
        "/admin/audit-logs",
    }
    return {
        "registered": sorted(path for path in expected if path in paths),
        "missing": sorted(expected - paths),
        "registered_count": len(paths),
    }


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "readiness_version": "readiness-9.4",
        "database": check_database(),
        "migrations": check_migrations(),
        "prediction": check_prediction_latency(),
        "documentation": check_docs(),
        "endpoints": check_endpoints(),
    }
    report["verdict"] = {
        "database_restore_ok": report["database"].get("restore_ok", False),
        "migrations_idempotent": report["migrations"]["idempotent"],
        "documentation_complete": report["documentation"]["complete"],
        "endpoints_complete": not report["endpoints"]["missing"],
    }

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(OUTPUT_PATH, "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)

    print(f"database restore: {report['verdict']['database_restore_ok']} "
          f"(integrity={report['database'].get('backup_integrity')})")
    print(f"migrations idempotent: {report['verdict']['migrations_idempotent']}")
    print(f"prediction median={report['prediction'].get('median_ms')}ms "
          f"p95={report['prediction'].get('p95_ms')}ms")
    print(f"docs complete: {report['verdict']['documentation_complete']}")
    print(f"endpoints missing: {report['endpoints']['missing']}")
    print(f"wrote {OUTPUT_PATH}")
    return 0 if all(report["verdict"].values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
