"""
MediMind tests - authentication flows.

Covers registration, login, logout, duplicate email handling, weak
passwords, invalid credentials, and protected-route access.
"""

from __future__ import annotations

import uuid


def _unique_email() -> str:
    return f"user-{uuid.uuid4().hex[:8]}@example.com"


# ----------------------------------------------------------------------
# Registration
# ----------------------------------------------------------------------


def test_register_success(client):
    response = client.post(
        "/auth/register",
        json={"name": "Alice Walker", "email": _unique_email(), "password": "StrongPass123"},
    )
    assert response.status_code == 201
    body = response.json()
    assert body["access_token"]
    assert body["user"]["name"] == "Alice Walker"
    assert "password" not in body["user"]
    assert "password_hash" not in body["user"]


def test_register_duplicate_email(client):
    email = _unique_email()
    payload = {"name": "First User", "email": email, "password": "StrongPass123"}
    assert client.post("/auth/register", json=payload).status_code == 201

    response = client.post(
        "/auth/register",
        json={"name": "Second User", "email": email, "password": "AnotherPass123"},
    )
    assert response.status_code == 409
    assert "already exists" in response.json()["detail"]


def test_register_password_too_short(client):
    response = client.post(
        "/auth/register",
        json={"name": "Shorty", "email": _unique_email(), "password": "short"},
    )
    assert response.status_code == 422


def test_register_invalid_email(client):
    response = client.post(
        "/auth/register",
        json={"name": "Bad Email", "email": "not-an-email", "password": "StrongPass123"},
    )
    assert response.status_code == 422


# ----------------------------------------------------------------------
# Login
# ----------------------------------------------------------------------


def test_login_success(client):
    email = _unique_email()
    client.post("/auth/register", json={"name": "Bob", "email": email, "password": "StrongPass123"})

    response = client.post("/auth/login", json={"email": email, "password": "StrongPass123"})
    assert response.status_code == 200
    assert response.json()["access_token"]


def test_login_wrong_password(client):
    email = _unique_email()
    client.post("/auth/register", json={"name": "Carol", "email": email, "password": "StrongPass123"})

    response = client.post("/auth/login", json={"email": email, "password": "WrongPass999"})
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid email or password."


def test_login_unknown_email(client):
    response = client.post(
        "/auth/login", json={"email": "ghost@nowhere.com", "password": "Whatever123"}
    )
    assert response.status_code == 401


# ----------------------------------------------------------------------
# Protected routes / token handling
# ----------------------------------------------------------------------


def test_protected_route_requires_token(client):
    assert client.get("/profile").status_code == 401


def test_protected_route_with_valid_token(client, auth_headers):
    response = client.get("/profile", headers=auth_headers)
    assert response.status_code == 200
    assert "email" in response.json()


def test_protected_route_with_garbage_token(client):
    response = client.get("/profile", headers={"Authorization": "Bearer not-a-real-token"})
    assert response.status_code == 401


def test_logout(client, auth_headers):
    response = client.post("/auth/logout", headers=auth_headers)
    assert response.status_code == 200
    assert "message" in response.json()
