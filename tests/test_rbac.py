"""
MediMind 4.0 - RBAC, ownership and authorization tests.

Covers the security invariants of the platform:

  * public signup is always PATIENT
  * doctor signup requires a server-side invite code
  * admin bootstrap is one-time only
  * patients can never reach admin endpoints
  * doctors can never reach admin endpoints
  * only admins can manage users / roles / assignments
  * role changes are audited
  * failed logins are audited (without storing secrets)
"""

from __future__ import annotations

import uuid

import pytest

from backend.config import settings


def _unique_email(prefix="user") -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10]}@example.com"


def _register(client, name="Test User", email=None, password="StrongPass123", **extra):
    payload = {"name": name, "email": email or _unique_email(), "password": password}
    payload.update(extra)
    return client.post("/auth/register", json=payload)


# admin_headers / doctor_headers come from conftest (shared session admin
# bootstrapped exactly once - the bootstrap endpoint is one-time-only).


@pytest.fixture()
def doctor_headers(client, monkeypatch):
    """Create a fresh doctor via a (temporarily) valid invite code."""
    monkeypatch.setattr(settings, "DOCTOR_INVITE_CODE", "TEST-DOC-CODE")
    email = _unique_email("doctor")
    reg = _register(
        client,
        name="Dr. Test",
        email=email,
        requested_role="DOCTOR",
        invite_code="TEST-DOC-CODE",
    )
    assert reg.status_code == 201, reg.text
    assert reg.json()["user"]["role"] == "DOCTOR"
    return {"Authorization": f"Bearer {reg.json()['access_token']}"}


@pytest.fixture()
def patient_headers(client):
    reg = _register(client, name="Patient X")
    assert reg.status_code == 201, reg.text
    return {"Authorization": f"Bearer {reg.json()['access_token']}"}


# ----------------------------------------------------------------------
# Registration roles
# ----------------------------------------------------------------------


def test_public_signup_defaults_to_patient(client):
    response = _register(client)
    assert response.status_code == 201
    assert response.json()["user"]["role"] == "PATIENT"


def test_doctor_signup_without_invite_code_rejected(client):
    response = _register(client, requested_role="DOCTOR")
    assert response.status_code == 403


def test_doctor_signup_with_wrong_invite_code_rejected(client, monkeypatch):
    monkeypatch.setattr(settings, "DOCTOR_INVITE_CODE", "REAL-CODE")
    response = _register(client, requested_role="DOCTOR", invite_code="WRONG")
    assert response.status_code == 403


def test_admin_signup_via_public_register_rejected(client):
    response = _register(client, requested_role="ADMIN")
    assert response.status_code == 403


def test_auth_me_returns_role(client):
    reg = _register(client)
    token = reg.json()["access_token"]
    me = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["role"] == "PATIENT"


# ----------------------------------------------------------------------
# Admin bootstrap
# ----------------------------------------------------------------------


def test_second_bootstrap_is_refused(client, admin_headers):
    """Once an admin exists, the bootstrap endpoint is permanently closed."""
    reg = _register(client, name="Late User")
    token = reg.json()["access_token"]
    boot = client.post(
        "/auth/bootstrap-admin",
        json={
            "name": "Late User",
            "email": reg.json()["user"]["email"],
            "password": "StrongPass123",
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert boot.status_code == 403


def test_bootstrap_requires_authentication(client):
    boot = client.post(
        "/auth/bootstrap-admin",
        json={"name": "Anon Admin", "email": _unique_email("anon"), "password": "StrongPass123"},
    )
    assert boot.status_code in (401, 403)


# ----------------------------------------------------------------------
# Role enforcement on admin endpoints
# ----------------------------------------------------------------------


def test_patient_cannot_access_admin_overview(client, patient_headers):
    response = client.get("/admin/overview", headers=patient_headers)
    assert response.status_code == 403


def test_doctor_cannot_access_admin_overview(client, doctor_headers):
    response = client.get("/admin/overview", headers=doctor_headers)
    assert response.status_code == 403


def test_anonymous_cannot_access_admin_endpoints(client):
    assert client.get("/admin/overview").status_code == 401
    assert client.get("/admin/users").status_code == 401
    assert client.get("/admin/audit-logs").status_code == 401


def test_admin_can_access_overview(client, admin_headers):
    response = client.get("/admin/overview", headers=admin_headers)
    assert response.status_code == 200
    data = response.json()
    assert data["users"]["admins"] >= 1
    for key in ("assessments", "predictions", "reports", "audit_events"):
        assert key in data


def test_patient_cannot_change_roles(client, patient_headers):
    reg = _register(client, name="Victim")
    victim_id = reg.json()["user"]["id"]
    response = client.put(
        f"/admin/users/{victim_id}/role",
        json={"role": "ADMIN"},
        headers=patient_headers,
    )
    assert response.status_code == 403


def test_doctor_cannot_manage_users(client, doctor_headers):
    response = client.get("/admin/users", headers=doctor_headers)
    assert response.status_code == 403


# ----------------------------------------------------------------------
# Admin user management
# ----------------------------------------------------------------------


def test_admin_can_list_and_create_users(client, admin_headers):
    listed = client.get("/admin/users", headers=admin_headers)
    assert listed.status_code == 200
    assert "users" in listed.json()

    created = client.post(
        "/admin/users",
        json={
            "name": "Admin Made Doctor",
            "email": _unique_email("amd"),
            "password": "StrongPass123",
            "role": "DOCTOR",
        },
        headers=admin_headers,
    )
    assert created.status_code == 201
    assert created.json()["role"] == "DOCTOR"


def test_admin_can_change_role_and_it_is_audited(client, admin_headers):
    reg = _register(client, name="Promote Me")
    user_id = reg.json()["user"]["id"]
    changed = client.put(
        f"/admin/users/{user_id}/role", json={"role": "DOCTOR"}, headers=admin_headers
    )
    assert changed.status_code == 200
    assert changed.json()["role"] == "DOCTOR"

    logs = client.get(
        "/admin/audit-logs",
        params={"action": "role_change"},
        headers=admin_headers,
    )
    assert logs.status_code == 200
    actions = [entry["action"] for entry in logs.json()["logs"]]
    assert "role_change" in actions


def test_admin_cannot_demote_themselves(client, admin_headers):
    me = client.get("/auth/me", headers=admin_headers).json()
    response = client.put(
        f"/admin/users/{me['id']}/role", json={"role": "PATIENT"}, headers=admin_headers
    )
    assert response.status_code == 400


def test_admin_can_delete_user(client, admin_headers):
    reg = _register(client, name="Delete Me")
    user_id = reg.json()["user"]["id"]
    response = client.delete(f"/admin/users/{user_id}", headers=admin_headers)
    assert response.status_code == 200

    # Their token must no longer resolve to an account
    token = reg.json()["access_token"]
    after = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert after.status_code == 401


# ----------------------------------------------------------------------
# Doctor assignments (authorization backbone)
# ----------------------------------------------------------------------


def test_admin_can_assign_doctor_to_patient(client, admin_headers, doctor_headers):
    doctor = client.get("/auth/me", headers=doctor_headers).json()
    reg = _register(client, name="Assigned Patient")
    patient_id = reg.json()["user"]["id"]

    created = client.post(
        "/admin/assignments",
        json={"doctor_id": doctor["id"], "patient_id": patient_id},
        headers=admin_headers,
    )
    assert created.status_code == 201
    assert created.json()["created"] is True

    listing = client.get("/admin/assignments", headers=admin_headers)
    pairs = [
        (a["doctor_id"], a["patient_id"]) for a in listing.json()["assignments"]
    ]
    assert (doctor["id"], patient_id) in pairs


def test_patient_cannot_create_assignments(client, patient_headers, doctor_headers):
    doctor = client.get("/auth/me", headers=doctor_headers).json()
    reg = _register(client, name="Another Patient")
    response = client.post(
        "/admin/assignments",
        json={"doctor_id": doctor["id"], "patient_id": reg.json()["user"]["id"]},
        headers=patient_headers,
    )
    assert response.status_code == 403


# ----------------------------------------------------------------------
# Audit trail content rules
# ----------------------------------------------------------------------


def test_failed_login_is_audited_without_secrets(client, admin_headers):
    # A known email with a wrong password (registered user)
    reg = _register(client, name="Probe Target")
    email = reg.json()["user"]["email"]
    client.post("/auth/login", json={"email": email, "password": "definitely-wrong"})

    logs = client.get(
        "/admin/audit-logs",
        params={"action": "login_failed"},
        headers=admin_headers,
    )
    assert logs.status_code == 200
    entry = next(
        (e for e in logs.json()["logs"] if e["user_email"] == email), None
    )
    assert entry is not None
    raw = str(entry)
    assert "definitely-wrong" not in raw
    assert "password" not in raw.lower()


def test_audit_logs_exclude_non_admins(client, patient_headers):
    response = client.get("/admin/audit-logs", headers=patient_headers)
    assert response.status_code == 403


def test_audit_log_filters(client, admin_headers):
    logs = client.get(
        "/admin/audit-logs",
        params={"search": "login", "limit": 5},
        headers=admin_headers,
    )
    assert logs.status_code == 200
    data = logs.json()
    assert data["total"] >= 1
    assert len(data["logs"]) <= 5
    assert isinstance(data["actions_available"], list)
