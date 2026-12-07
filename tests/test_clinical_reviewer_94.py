"""MediMind 9.4 - clinical reviewer qualification tests (Phase 4).

Administrator permissions are not clinical qualifications: only a DOCTOR
with an administrator-verified credential may approve medicine content.
Rejection/retirement stay available to admins as safety actions.
"""

from __future__ import annotations

from contextlib import contextmanager
from uuid import uuid4

from backend.config import settings
from backend.database.tables import AuditLog, MedicineEntry, User

PARACETAMOL = "MED-PARACETAMOL-ORAL"


@contextmanager
def _db():
    # Resolve at call time: conftest rebinds SessionLocal to the test engine.
    from backend.database import connection

    db = connection.SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _medicine_pk(code: str = PARACETAMOL) -> int:
    with _db() as db:
        row = db.query(MedicineEntry).filter(
            MedicineEntry.medicine_id == code).first()
        assert row is not None
        return row.id


def _status(code: str = PARACETAMOL) -> str:
    with _db() as db:
        return db.query(MedicineEntry).filter(
            MedicineEntry.medicine_id == code).one().approval_status


def _force_status(status: str, code: str = PARACETAMOL) -> None:
    with _db() as db:
        row = db.query(MedicineEntry).filter(
            MedicineEntry.medicine_id == code).one()
        row.approval_status = status
        db.commit()


def _review(client, pk: int, headers, decision: str, comments="Reviewed."):
    return client.post(
        f"/admin/medicines/{pk}/review",
        json={"decision": decision, "comments": comments},
        headers=headers,
    )


def _new_doctor(client):
    """Register an unverified doctor through the real invite-code path."""
    suffix = uuid4().hex[:8]
    old_code = settings.DOCTOR_INVITE_CODE
    settings.DOCTOR_INVITE_CODE = f"INV-{suffix}"
    try:
        response = client.post(
            "/auth/register",
            json={
                "name": f"Dr. Unverified {suffix}",
                "email": f"unverified-doctor-{suffix}@example.com",
                "password": "StrongPass123",
                "requested_role": "DOCTOR",
                "invite_code": f"INV-{suffix}",
            },
        )
    finally:
        settings.DOCTOR_INVITE_CODE = old_code
    assert response.status_code == 201, response.text
    return response.json()["user"]["id"], {
        "Authorization": f"Bearer {response.json()['access_token']}"
    }


class TestAdminIsNotAClinicalReviewer:
    def test_admin_cannot_approve_medicine(self, client, admin_headers):
        pk = _medicine_pk()
        _force_status("PENDING_CLINICAL_REVIEW")
        response = _review(client, pk, admin_headers, "APPROVED")
        assert response.status_code == 403
        assert "administrator permissions" in response.json()["detail"].lower()
        assert _status() == "PENDING_CLINICAL_REVIEW"

    def test_admin_account_cannot_be_verified_as_reviewer(
            self, client, admin_headers, admin_account):
        response = client.post(
            f"/admin/clinical-reviewers/{admin_account['id']}/verify",
            json={"credential": "ADMIN-ONLY"},
            headers=admin_headers,
        )
        assert response.status_code == 422
        assert "clinical" in response.json()["detail"].lower()

    def test_admin_can_still_withdraw_unsafe_content(self, client, admin_headers):
        pk = _medicine_pk()
        _force_status("APPROVED")
        response = _review(
            client, pk, admin_headers, "RETIRED", "Withdrawn pending review.")
        assert response.status_code == 200, response.text
        assert _status() == "RETIRED"
        _force_status("PENDING_CLINICAL_REVIEW")


class TestVerifiedReviewer:
    def test_unverified_doctor_cannot_approve_then_can_after_verification(
            self, client, admin_headers):
        doctor_id, doctor_headers = _new_doctor(client)
        pk = _medicine_pk()
        _force_status("PENDING_CLINICAL_REVIEW")

        denied = _review(client, pk, doctor_headers, "APPROVED")
        assert denied.status_code == 403
        assert "not been verified" in denied.json()["detail"].lower()
        assert _status() == "PENDING_CLINICAL_REVIEW"

        verified = client.post(
            f"/admin/clinical-reviewers/{doctor_id}/verify",
            json={"credential": "REG-12345", "note": "Council register checked."},
            headers=admin_headers,
        )
        assert verified.status_code == 200, verified.text
        assert verified.json()["verified"] is True

        approved = _review(client, pk, doctor_headers, "APPROVED")
        assert approved.status_code == 200, approved.text
        assert approved.json()["clinical_reviewer_verified"] is True
        assert _status() == "APPROVED"

        # Pending/retired entries stay out of the patient directory.
        _force_status("PENDING_CLINICAL_REVIEW")
        listed = client.get(
            "/clinical/health-guidance/medicines", headers=doctor_headers)
        assert listed.status_code == 200
        codes = {row["medicine_id"] for row in listed.json()["medicines"]}
        assert PARACETAMOL not in codes

    def test_verification_and_revocation_are_audited(self, client, admin_headers):
        doctor_id, _headers = _new_doctor(client)
        client.post(
            f"/admin/clinical-reviewers/{doctor_id}/verify",
            json={"credential": "REG-99999"},
            headers=admin_headers,
        )
        revoked = client.post(
            f"/admin/clinical-reviewers/{doctor_id}/revoke", headers=admin_headers)
        assert revoked.status_code == 200
        assert revoked.json()["verified"] is False

        with _db() as db:
            actions = {
                row.action for row in db.query(AuditLog).filter(
                    AuditLog.resource_type == "clinical_reviewer",
                    AuditLog.resource_id == str(doctor_id),
                ).all()
            }
        assert "clinical_reviewer_verified" in actions
        assert "clinical_reviewer_revoked" in actions

    def test_reviewer_roster_requires_admin_and_shows_policy(
            self, client, admin_headers, auth_headers, doctor_headers):
        assert client.get(
            "/admin/clinical-reviewers", headers=auth_headers).status_code == 403
        assert client.get(
            "/admin/clinical-reviewers", headers=doctor_headers).status_code == 403

        response = client.get("/admin/clinical-reviewers", headers=admin_headers)
        assert response.status_code == 200
        body = response.json()
        assert "policy" in body and "ADMIN" in body["policy"]
        assert all(row["role"] == "DOCTOR" for row in body["reviewers"])
        assert any(row["verified"] is True for row in body["reviewers"])

    def test_patient_never_sees_pending_medicine(self, client, auth_headers):
        _force_status("PENDING_CLINICAL_REVIEW")
        response = client.get(
            "/clinical/health-guidance/medicines", headers=auth_headers)
        assert response.status_code == 200
        codes = {row["medicine_id"] for row in response.json()["medicines"]}
        assert PARACETAMOL not in codes


def test_verified_reviewer_columns_exist():
    with _db() as db:
        doctor = db.query(User).filter(
            User.clinical_reviewer_verified.is_(True)).first()
    assert doctor is not None
    assert doctor.clinical_credential
