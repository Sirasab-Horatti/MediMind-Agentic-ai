"""
MediMind 13.2 - authentication / session management regression tests.

These lock the ONE session contract the frontend depends on:

  * expired token   -> 401 "expired"        (normal end of session)
  * forged token    -> 401 "invalid"        (security event)
  * unknown user    -> 401 account missing  (stale session)
  * role tampering  -> 403                  (DB role always wins)
  * 403 is never worded as a session problem

Nothing here changes clinical logic; it protects the repair made in 13.2.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import jwt
import pytest

from backend.config import PROJECT_ROOT, _resolve_database_url, settings
from backend.utils.security import decode_access_token, decode_access_token_verbose


def _make_token(
    user_id: int | str,
    *,
    role: str = "PATIENT",
    minutes: int = 60,
    secret: str | None = None,
    sub: str | None = None,
) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id) if sub is None else sub,
        "email": "session-fixture@example.com",
        "role": role,
        "iat": now,
        "exp": now + timedelta(minutes=minutes),
    }
    return jwt.encode(payload, secret or settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


# ----------------------------------------------------------------------
# Token classification (expired != invalid)
# ----------------------------------------------------------------------


def test_expired_token_is_rejected_as_expired(client, auth_headers):
    user_id = client.get("/auth/me", headers=auth_headers).json()["id"]

    response = client.get("/profile", headers=_bearer(_make_token(user_id, minutes=-5)))

    assert response.status_code == 401
    assert "expired" in response.json()["detail"].lower()
    # RFC 6750 challenge so any client can detect an invalid bearer token
    assert 'error="invalid_token"' in response.headers.get("www-authenticate", "")


def test_forged_signature_is_rejected_as_invalid(client, auth_headers):
    user_id = client.get("/auth/me", headers=auth_headers).json()["id"]

    forged = _make_token(user_id, secret="not-the-server-secret")
    response = client.get("/profile", headers=_bearer(forged))

    assert response.status_code == 401
    detail = response.json()["detail"].lower()
    assert "invalid" in detail
    assert "expired" not in detail


def test_token_without_subject_is_rejected(client):
    response = client.get("/profile", headers=_bearer(_make_token(1, sub="")))
    assert response.status_code == 401
    assert "invalid" in response.json()["detail"].lower()


def test_token_with_non_numeric_subject_is_rejected(client):
    response = client.get("/profile", headers=_bearer(_make_token("not-a-user-id")))
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid authentication token."


def test_token_for_deleted_account_is_rejected(client):
    response = client.get("/profile", headers=_bearer(_make_token(999_999)))
    assert response.status_code == 401
    assert "account not found" in response.json()["detail"].lower()


def test_decode_helpers_report_reason(client, auth_headers):
    user_id = client.get("/auth/me", headers=auth_headers).json()["id"]

    payload, reason = decode_access_token_verbose(_make_token(user_id))
    assert payload is not None and reason is None
    assert decode_access_token(_make_token(user_id)) is not None

    assert decode_access_token_verbose(_make_token(user_id, minutes=-1)) == (None, "expired")
    assert decode_access_token_verbose("garbage.token.value") == (None, "invalid")


# ----------------------------------------------------------------------
# RBAC is unchanged: the JWT role claim is never trusted
# ----------------------------------------------------------------------


def test_role_claim_tampering_does_not_grant_access(client, auth_headers):
    user_id = client.get("/auth/me", headers=auth_headers).json()["id"]

    # Correctly signed, but claims ADMIN while the database says PATIENT.
    elevated = _make_token(user_id, role="ADMIN")

    assert client.get("/profile", headers=_bearer(elevated)).status_code == 200

    admin = client.get("/admin/overview", headers=_bearer(elevated))
    assert admin.status_code == 403
    # A permission problem must never be presented as an expired session
    assert "session" not in admin.json()["detail"].lower()

    assert client.get("/doctor/overview", headers=_bearer(elevated)).status_code == 403


def test_missing_token_is_not_an_expired_session(client):
    response = client.get("/reports")
    assert response.status_code == 401
    assert response.json()["detail"] == "Not authenticated. Please log in."


# ----------------------------------------------------------------------
# Database URL must not depend on the process working directory
# ----------------------------------------------------------------------


def test_relative_sqlite_path_is_anchored_to_project_root():
    resolved = _resolve_database_url("sqlite:///medimind.db")
    assert resolved == f"sqlite:///{(PROJECT_ROOT / 'medimind.db').as_posix()}"
    assert Path(resolved[len("sqlite:///"):]).is_absolute()


def test_absolute_and_non_sqlite_database_urls_are_unchanged():
    absolute = "sqlite:////var/lib/medimind.db"
    postgres = "postgresql+psycopg://user:pass@host:5432/medimind"
    memory = "sqlite:///:memory:"

    assert _resolve_database_url(absolute) == absolute
    assert _resolve_database_url(postgres) == postgres
    assert _resolve_database_url(memory) == memory
    assert _resolve_database_url("sqlite:///C:/data/medimind.db") == "sqlite:///C:/data/medimind.db"
