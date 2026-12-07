"""
MediMind test suite - shared fixtures.

Uses an isolated SQLite database for every test session so tests never
touch real user data.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from backend.database import connection  # noqa: E402
from backend.database.connection import Base  # noqa: E402
from backend.main import app  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def test_database(tmp_path_factory):
    """Swap the engine to a throwaway SQLite file for the test session."""
    db_path = tmp_path_factory.mktemp("db") / "medimind_test.db"
    test_url = f"sqlite:///{db_path.as_posix()}"

    test_engine = connection.create_engine(
        test_url, connect_args={"check_same_thread": False}
    )
    original_engine = connection.engine
    connection.engine = test_engine
    # Rebind SessionLocal to the test engine
    original_sessionlocal = connection.SessionLocal
    connection.SessionLocal = connection.sessionmaker(
        bind=test_engine, autoflush=False, autocommit=False
    )

    Base.metadata.create_all(bind=test_engine)

    yield

    connection.engine = original_engine
    connection.SessionLocal = original_sessionlocal
    test_engine.dispose()


@pytest.fixture(scope="session")
def client(test_database):
    """TestClient wired to the isolated test database."""
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def auth_headers(client):
    """Register a fresh user and return Authorization headers."""
    import uuid

    suffix = uuid.uuid4().hex[:8]
    payload = {
        "name": f"Test User {suffix}",
        "email": f"test-{suffix}@example.com",
        "password": "TestPass123!",
    }
    response = client.post("/auth/register", json=payload)
    assert response.status_code == 201, response.text
    token = response.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(scope="session")
def admin_account(client):
    """One platform admin for the whole test session (bootstrapped once).

    The admin bootstrap endpoint is one-time-only, so every test module
    shares this single account instead of each trying to create its own.
    """
    import uuid

    email = f"admin-{uuid.uuid4().hex[:10]}@example.com"
    reg = client.post(
        "/auth/register",
        json={"name": "Platform Admin", "email": email, "password": "StrongPass123"},
    )
    assert reg.status_code == 201, reg.text
    token = reg.json()["access_token"]

    boot = client.post(
        "/auth/bootstrap-admin",
        json={"name": "Platform Admin", "email": email, "password": "StrongPass123"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert boot.status_code == 200, boot.text
    return {
        "email": email,
        "password": "StrongPass123",
        "id": boot.json()["user"]["id"],
        "token": boot.json()["access_token"],
    }


@pytest.fixture(scope="session")
def admin_headers(admin_account):
    return {"Authorization": f"Bearer {admin_account['token']}"}


@pytest.fixture(scope="session")
def doctor_account(client, admin_headers):
    """A doctor account available to any test module (no invite juggling)."""
    import uuid

    from backend.config import settings

    suffix = uuid.uuid4().hex[:10]
    old_code = settings.DOCTOR_INVITE_CODE
    settings.DOCTOR_INVITE_CODE = f"TEST-INVITE-{suffix}"
    try:
        reg = client.post(
            "/auth/register",
            json={
                "name": "Dr. Share",
                "email": f"doctor-{suffix}@example.com",
                "password": "StrongPass123",
                "requested_role": "DOCTOR",
                "invite_code": f"TEST-INVITE-{suffix}",
            },
        )
        assert reg.status_code == 201, reg.text
    finally:
        settings.DOCTOR_INVITE_CODE = old_code

    doctor_id = reg.json()["user"]["id"]
    # 9.4: clinical approval requires a verified reviewer credential. The
    # fixture verifies the doctor through the real admin endpoint so tests
    # exercise the same qualification gate as production.
    verified = client.post(
        f"/admin/clinical-reviewers/{doctor_id}/verify",
        json={"credential": f"TEST-REG-{suffix}", "note": "Test fixture credential"},
        headers=admin_headers,
    )
    assert verified.status_code == 200, verified.text

    return {"id": doctor_id, "token": reg.json()["access_token"]}


@pytest.fixture(scope="session")
def doctor_headers(doctor_account):
    return {"Authorization": f"Bearer {doctor_account['token']}"}
