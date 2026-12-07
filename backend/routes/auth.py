"""
MediMind backend - authentication routes.

    POST /auth/register         - create account (201)
    POST /auth/login            - obtain JWT access token (200)
    POST /auth/logout           - client-side token discard (200, requires auth)
    GET  /auth/me               - current session profile
    POST /auth/bootstrap-admin  - one-time: promote first user to ADMIN

RBAC notes:
  * Public signup always creates a PATIENT.
  * DOCTOR / ADMIN registration requires the matching invite code from the
    server configuration (invite codes never reach the frontend bundle).
  * Role changes afterwards are strictly admin-only (role_change audit).
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from backend.config import settings
from backend.database.connection import get_db
from backend.database.tables import (
    ROLE_ADMIN,
    ROLE_DOCTOR,
    ROLE_PATIENT,
    User,
)
from backend.models.user import (
    BootstrapAdminRequest,
    MessageResponse,
    TokenResponse,
    UserLogin,
    UserOut,
    UserRegister,
)
from backend.utils import audit
from backend.utils.authentication import get_bootstrap_admin, require_user
from backend.utils.security import create_access_token, hash_password, verify_password

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _issue_session(user: User) -> TokenResponse:
    """Build a token + user envelope for a freshly authenticated user."""
    token = create_access_token(user.id, user.email, role=user.role)
    return TokenResponse(access_token=token, user=UserOut.model_validate(user))


def _resolve_registration_role(payload: UserRegister) -> str:
    """Determine the role a new signup may actually receive."""
    requested = (payload.requested_role or ROLE_PATIENT).upper()
    if requested == ROLE_PATIENT:
        return ROLE_PATIENT

    if requested == ROLE_DOCTOR:
        code = getattr(settings, "DOCTOR_INVITE_CODE", "") or ""
        if payload.invite_code != code or not code:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Invalid or missing doctor invite code.",
            )
        return ROLE_DOCTOR

    # ADMIN: never via public signup, only through the one-time bootstrap
    # endpoint or an existing admin.
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Administrator accounts cannot be created through public signup.",
    )


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(payload: UserRegister, request: Request, db: Session = Depends(get_db)):
    """Create a new account and return a token (user is logged in)."""
    email = payload.email.lower().strip()

    existing = db.query(User).filter(User.email == email).first()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    role = _resolve_registration_role(payload)

    user = User(
        name=payload.name.strip(),
        email=email,
        password_hash=hash_password(payload.password),
        role=role,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    audit.record_audit(
        db,
        action=audit.ACTION_REGISTER,
        user=user,
        resource_type="user",
        resource_id=user.id,
        ip_address=audit.client_ip(request),
        metadata={"role": role},
    )

    return _issue_session(user)


@router.post("/login", response_model=TokenResponse)
def login(payload: UserLogin, request: Request, db: Session = Depends(get_db)):
    """Verify credentials and issue a JWT access token."""
    email = payload.email.lower().strip()
    user = db.query(User).filter(User.email == email).first()

    # Same generic message for unknown email / wrong password (no user probing)
    if user is None or not verify_password(payload.password, user.password_hash):
        # Audit failed attempts without ever storing the password itself.
        # (13.3: reuse the lookup above instead of querying the same row twice.)
        audit.record_audit(
            db,
            action=audit.ACTION_LOGIN_FAILED,
            user=user,
            resource_type="user",
            resource_id=user.id if user else None,
            ip_address=audit.client_ip(request),
            metadata={"reason": "invalid_credentials"},
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    audit.record_audit(
        db,
        action=audit.ACTION_LOGIN,
        user=user,
        resource_type="user",
        resource_id=user.id,
        ip_address=audit.client_ip(request),
    )
    return _issue_session(user)


@router.post("/logout", response_model=MessageResponse)
def logout(
    request: Request,
    current_user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    """Stateless JWT logout - the client discards the token."""
    audit.record_audit(
        db,
        action=audit.ACTION_LOGOUT,
        user=current_user,
        resource_type="user",
        resource_id=current_user.id,
        ip_address=audit.client_ip(request),
    )
    return MessageResponse(
        message=f"Logged out successfully. Goodbye, {current_user.name}!"
    )


@router.get("/me", response_model=UserOut)
def me(current_user: User = Depends(require_user)):
    """Return the current session's profile (role included)."""
    return UserOut.model_validate(current_user)


@router.post("/bootstrap-admin", response_model=TokenResponse)
def bootstrap_admin(
    payload: BootstrapAdminRequest,
    request: Request,
    db: Session = Depends(get_db),
    acting_user: User = Depends(get_bootstrap_admin),
):
    """One-time endpoint: while no admin exists, the authenticated caller may
    promote an account (or create one) to ADMIN.

    The endpoint is permanently disabled once an admin exists; further role
    changes require an existing admin (audited as role_change).
    """
    email = payload.email.lower().strip()
    user = db.query(User).filter(User.email == email).first()

    if user is None:
        user = User(
            name=payload.name.strip(),
            email=email,
            password_hash=hash_password(payload.password),
            role=ROLE_ADMIN,
        )
        db.add(user)
        message_meta = {"created": True}
    else:
        # Only the caller's own account may be self-promoted; nobody can
        # bootstrap an arbitrary other account into admin.
        if user.id != acting_user.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Bootstrap can only upgrade the calling account. Register first, then bootstrap.",
            )
        message_meta = {"created": False}

    user.role = ROLE_ADMIN
    db.commit()
    db.refresh(user)

    audit.record_audit(
        db,
        action=audit.ACTION_ROLE_CHANGE,
        user=user,
        resource_type="user",
        resource_id=user.id,
        ip_address=audit.client_ip(request),
        metadata={"role": ROLE_ADMIN, **message_meta, "via": "bootstrap"},
    )

    return _issue_session(user)
