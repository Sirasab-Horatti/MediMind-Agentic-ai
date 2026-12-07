"""
MediMind backend - authentication and RBAC dependencies.

  * get_current_user / require_user - resolve the JWT bearer token to a user
  * get_optional_user               - anonymous-tolerant variant
  * require_role("ADMIN")           - assert the caller's role (DB-truthed)
  * require_admin / require_doctor  - convenience wrappers
  * get_owned_patient               - ownership + doctor-assignment guard

Authorization is enforced on the BACKEND for every protected endpoint:
role checks always re-read the user's role from the database (never
trusting only the JWT claim, which may be stale), and resource access
verifies ownership or a doctor assignment.
"""

from __future__ import annotations

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from backend.database.connection import get_db
from backend.database.tables import ROLE_ADMIN, ROLE_DOCTOR, DoctorAssignment, User
from backend.utils.security import decode_access_token, decode_access_token_verbose

bearer_scheme = HTTPBearer(auto_error=False)


def _unauthorized(detail: str) -> HTTPException:
    """401 with a standards-compliant challenge (RFC 6750 invalid_token)."""
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": 'Bearer error="invalid_token"'},
    )


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Resolve the current user from the Authorization: Bearer header."""
    if credentials is None or not credentials.credentials:
        raise _unauthorized("Not authenticated. Please log in.")

    payload, token_error = decode_access_token_verbose(credentials.credentials)
    if payload is None:
        # Tell the truth: an expired session is not the same event as a
        # forged/corrupted token, and the client shows a different message.
        if token_error == "expired":
            raise _unauthorized("Your session expired. Please log in again.")
        raise _unauthorized("Invalid authentication token. Please log in again.")

    try:
        user_id = int(payload["sub"])
    except (KeyError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token.",
        ) from None

    user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        raise _unauthorized("Account not found. Please log in again.")
    return user


# Readable alias for route declarations
require_user = get_current_user


def get_optional_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User | None:
    """Like get_current_user but returns None instead of raising.

    Used by endpoints that work for anonymous visitors but offer extra
    behaviour (saving history) for authenticated users.
    """
    if credentials is None or not credentials.credentials:
        return None
    payload = decode_access_token(credentials.credentials)
    if payload is None:
        return None
    try:
        user_id = int(payload["sub"])
    except (KeyError, ValueError):
        return None
    return db.query(User).filter(User.id == user_id).first()


# ------------------------------------------------------------------
# RBAC role dependencies (backend-enforced authorization)
# ------------------------------------------------------------------


def require_role(*allowed_roles: str):
    """Dependency factory: allow only users whose DB role is in allowed_roles."""

    def dependency(current_user: User = Depends(require_user)) -> User:
        if current_user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to access this resource.",
            )
        return current_user

    return dependency


# Convenience wrappers (role re-read from DB inside get_current_user)
require_admin = require_role(ROLE_ADMIN)
require_doctor = require_role(ROLE_DOCTOR, ROLE_ADMIN)


def require_clinical_reviewer(
    current_user: User = Depends(require_user),
) -> User:
    """Only a verified DOCTOR may approve clinical medicine content.

    Administrator permissions are operational, not clinical: an ADMIN
    account is never treated as a clinical reviewer merely because it can
    manage the platform. A clinician who also administers the platform
    must hold a DOCTOR account with a verified credential.
    """
    if current_user.role != ROLE_DOCTOR:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "Clinical approval requires a qualified clinical reviewer "
                "account. Administrator permissions do not grant clinical "
                "review authority."
            ),
        )
    if not current_user.clinical_reviewer_verified:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "This doctor account has not been verified as a clinical "
                "reviewer. Ask an administrator to verify your professional "
                "credential before approving clinical content."
            ),
        )
    return current_user


def get_bootstrap_admin(
    current_user: User = Depends(require_user),
    db: Session = Depends(get_db),
) -> User:
    """Dependency for the one-time admin bootstrap endpoint.

    Permits the caller only while the platform has no admin yet; once an
    admin exists this endpoint refuses everyone (upgrades are admin-only).
    """
    admin_exists = db.query(User).filter(User.role == ROLE_ADMIN).first() is not None
    if admin_exists:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="An administrator already exists. Ask an existing admin to manage roles.",
        )
    return current_user


# ------------------------------------------------------------------
# Resource ownership guards
# ------------------------------------------------------------------


def doctor_can_access_patient(db: Session, doctor: User, patient_id: int) -> bool:
    """True if this doctor is authorized to see this patient's records.

    Admins may inspect any record for administration purposes; doctors must
    have an explicit assignment row.
    """
    if doctor.role == ROLE_ADMIN:
        return True
    return (
        db.query(DoctorAssignment)
        .filter(
            DoctorAssignment.doctor_id == doctor.id,
            DoctorAssignment.patient_id == patient_id,
        )
        .first()
        is not None
    )


def get_owned_patient(
    patient_id: int,
    current_user: User = Depends(require_doctor),
    db: Session = Depends(get_db),
) -> User:
    """Guard for doctor/admin patient-scoped endpoints.

    A doctor may only access patients assigned to them; a patient can never
    pass this guard at all (role check happens before ownership).
    """
    patient = db.query(User).filter(User.id == patient_id).first()
    if patient is None or patient.role != "PATIENT":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Patient not found.",
        )
    if not doctor_can_access_patient(db, current_user, patient.id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not authorized to access this patient's records.",
        )
    return patient
