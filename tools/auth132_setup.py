"""MediMind 13.2 browser-test fixtures (DEVELOPMENT ONLY).

Creates three disposable accounts (patient / doctor / admin) and one
doctor→patient assignment so the role workspaces can be exercised in a
browser. No clinical content is created or approved, and the accounts are
removed by tools/auth132_cleanup.py when the run is over.
"""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from backend.database.connection import SessionLocal  # noqa: E402
from backend.database.tables import (  # noqa: E402
    ROLE_ADMIN,
    ROLE_DOCTOR,
    ROLE_PATIENT,
    DoctorAssignment,
    User,
)
from backend.utils.security import hash_password  # noqa: E402

PASSWORD = "MediMind132!Test"
ACCOUNTS = [
    ("auth132.patient@example.com", "Auth Test Patient", ROLE_PATIENT),
    ("auth132.doctor@example.com", "Dr Auth Test", ROLE_DOCTOR),
    ("auth132.admin@example.com", "Auth Test Admin", ROLE_ADMIN),
]


def main() -> None:
    with SessionLocal() as db:
        users: dict[str, User] = {}
        for email, name, role in ACCOUNTS:
            user = db.query(User).filter(User.email == email).first()
            if user is None:
                user = User(
                    name=name,
                    email=email,
                    password_hash=hash_password(PASSWORD),
                    role=role,
                )
                db.add(user)
                db.flush()
            else:
                user.name = name
                user.role = role
                user.password_hash = hash_password(PASSWORD)
            if role == ROLE_DOCTOR:
                # Test fixture only: exercises the reviewer workspace.
                user.clinical_credential = "TEST FIXTURE - not a real clinician"
                user.clinical_reviewer_verified = True
            users[role] = user

        db.flush()
        linked = (
            db.query(DoctorAssignment)
            .filter(
                DoctorAssignment.doctor_id == users[ROLE_DOCTOR].id,
                DoctorAssignment.patient_id == users[ROLE_PATIENT].id,
            )
            .first()
        )
        if linked is None:
            db.add(
                DoctorAssignment(
                    doctor_id=users[ROLE_DOCTOR].id,
                    patient_id=users[ROLE_PATIENT].id,
                )
            )
        db.commit()

        print(f"password: {PASSWORD}")
        for role, user in users.items():
            print(f"{role:<8} id={user.id} {user.email}")


if __name__ == "__main__":
    main()
