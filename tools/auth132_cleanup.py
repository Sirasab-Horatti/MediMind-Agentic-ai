"""MediMind 13.2 - remove the disposable browser-test accounts and their data.

Deletes every account created by tools/auth132_setup.py plus the records
from the API-only audit probe, relying on the schema's ON DELETE CASCADE.
Then reports any orphan rows so cleanup is verifiable, not assumed.
"""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DB_PATH = PROJECT_ROOT / "medimind.db"

EMAIL_PATTERNS = ("auth132.%", "authaudit-%")


def main() -> None:
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys=ON")

    ids = [
        row[0]
        for pattern in EMAIL_PATTERNS
        for row in conn.execute("SELECT id FROM users WHERE email LIKE ?", (pattern,))
    ]
    if not ids:
        print("no disposable accounts found")
        return

    placeholders = ",".join("?" for _ in ids)
    conn.execute(f"DELETE FROM doctor_assignments WHERE doctor_id IN ({placeholders})", ids)
    conn.execute(f"DELETE FROM doctor_assignments WHERE patient_id IN ({placeholders})", ids)
    conn.execute(f"DELETE FROM users WHERE id IN ({placeholders})", ids)
    conn.commit()

    remaining = [
        row[0]
        for pattern in EMAIL_PATTERNS
        for row in conn.execute("SELECT email FROM users WHERE email LIKE ?", (pattern,))
    ]
    print(f"deleted user ids: {ids}")
    print(f"remaining disposable accounts: {remaining}")

    orphan_checks = {
        "symptoms": "user_id",
        "predictions": "user_id",
        "reports": "user_id",
        "medical_reports": "user_id",
        "monitoring_records": "user_id",
        "alerts": "patient_id",
        "audit_logs": "user_id",
    }
    for table, column in orphan_checks.items():
        try:
            count = conn.execute(
                f"SELECT COUNT(*) FROM {table} WHERE {column} IS NOT NULL "
                f"AND {column} NOT IN (SELECT id FROM users)"
            ).fetchone()[0]
        except sqlite3.Error as exc:
            count = f"unavailable ({exc})"
        print(f"orphan rows in {table}: {count}")

    conn.close()
    if remaining:
        sys.exit(1)


if __name__ == "__main__":
    main()
