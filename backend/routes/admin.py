"""
MediMind backend - admin routes (RBAC: ADMIN only).

    GET  /admin/overview            - real system statistics (no fake numbers)
    GET  /admin/users               - user list with search + role filter
    POST /admin/users               - create a user with any role
    PUT  /admin/users/{id}/role     - change a role (audited)
    PUT  /admin/users/{id}/status   - activate / deactivate accounts
    DELETE /admin/users/{id}        - delete a user (cascades their data)

    GET  /admin/doctors             - doctor directory + assignment counts
    GET  /admin/assignments         - all doctor-patient assignments
    POST /admin/assignments         - authorize a doctor for a patient
    DELETE /admin/assignments/{id}  - revoke an authorization

    GET  /admin/audit-logs          - searchable, paginated audit trail

Every route re-verifies the caller's role from the database via the
require_admin dependency (frontend hiding is never trusted).
"""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from backend.database.connection import get_db
from backend.database.tables import (
    ALL_ROLES,
    ROLE_ADMIN,
    ROLE_DOCTOR,
    ROLE_PATIENT,
    AuditLog,
    DoctorAssignment,
    DoctorNote,
    Prediction,
    Report,
    SymptomRecord,
    User,
)
from backend.models.user import (
    AssignmentCreate,
    MessageResponse,
    RoleChangeRequest,
    UserCreateAdmin,
    UserOut,
)
from backend.utils import audit
from backend.utils.authentication import require_admin
from backend.utils.security import hash_password

router = APIRouter(prefix="/admin", tags=["Admin"])


# ----------------------------------------------------------------------
# Overview - real statistics only
# ----------------------------------------------------------------------


@router.get("/overview")
def admin_overview(
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """System-wide statistics computed from actual tables (never fabricated)."""
    role_counts = dict(
        db.query(User.role, func.count(User.id)).group_by(User.role).all()
    )
    return {
        "users": {
            "total": sum(role_counts.values()),
            "patients": role_counts.get(ROLE_PATIENT, 0),
            "doctors": role_counts.get(ROLE_DOCTOR, 0),
            "admins": role_counts.get(ROLE_ADMIN, 0),
        },
        "assessments": db.query(SymptomRecord).count(),
        "predictions": db.query(Prediction).count(),
        "reports": db.query(Report).count(),
        "doctor_notes": db.query(DoctorNote).count(),
        "assignments": db.query(DoctorAssignment).count(),
        "audit_events": db.query(AuditLog).count(),
    }


# ----------------------------------------------------------------------
# User management
# ----------------------------------------------------------------------


@router.get("/users")
def list_users(
    search: str | None = Query(default=None, max_length=120),
    role: str | None = Query(default=None, pattern="^(PATIENT|DOCTOR|ADMIN)$"),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """Paginated user directory with search and role filter."""
    query = db.query(User)
    if search:
        like = f"%{search.strip()}%"
        query = query.filter(or_(User.name.ilike(like), User.email.ilike(like)))
    if role:
        query = query.filter(User.role == role)

    total = query.count()
    rows = query.order_by(User.created_at.desc()).offset(skip).limit(limit).all()

    items = []
    for u in rows:
        item = UserOut.model_validate(u).model_dump()
        item["assessment_count"] = (
            db.query(Prediction).filter(Prediction.user_id == u.id).count()
        )
        items.append(item)

    return {"total": total, "users": items}


@router.post("/users", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreateAdmin,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """Admin-only user creation (the only path besides bootstrap to ADMIN)."""
    email = payload.email.lower().strip()
    if db.query(User).filter(User.email == email).first() is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists.")

    user = User(
        name=payload.name.strip(),
        email=email,
        password_hash=hash_password(payload.password),
        role=payload.role,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    audit.record_audit(
        db,
        action=audit.ACTION_ADMIN_ACTION,
        user=admin,
        resource_type="user",
        resource_id=user.id,
        ip_address=audit.client_ip(request),
        metadata={"op": "user_create", "new_role": payload.role},
    )
    return UserOut.model_validate(user)


def _get_target_user(db: Session, user_id: int) -> User:
    user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found.")
    return user


@router.put("/users/{user_id}/role", response_model=UserOut)
def change_role(
    user_id: int,
    payload: RoleChangeRequest,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """Change a user's role (audited). Admins cannot demote themselves."""
    user = _get_target_user(db, user_id)
    old_role = user.role

    if user.id == admin.id and payload.role != ROLE_ADMIN:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "You cannot demote your own admin account.",
        )

    user.role = payload.role
    db.commit()
    db.refresh(user)

    audit.record_audit(
        db,
        action=audit.ACTION_ROLE_CHANGE,
        user=admin,
        resource_type="user",
        resource_id=user.id,
        ip_address=audit.client_ip(request),
        metadata={"old_role": old_role, "new_role": payload.role, "target_email": user.email},
    )
    return UserOut.model_validate(user)


@router.delete("/users/{user_id}", response_model=MessageResponse)
def delete_user(
    user_id: int,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """Delete a user account (cascades their data). Cannot delete yourself."""
    if user_id == admin.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "You cannot delete your own account.")

    user = _get_target_user(db, user_id)
    email = user.email
    db.delete(user)
    db.commit()

    audit.record_audit(
        db,
        action=audit.ACTION_ADMIN_ACTION,
        user=admin,
        resource_type="user",
        resource_id=user_id,
        ip_address=audit.client_ip(request),
        metadata={"op": "user_delete", "deleted_email": email},
    )
    return MessageResponse(message=f"Account for {email} has been deleted.")


# ----------------------------------------------------------------------
# Doctor management & assignments (authorization backbone)
# ----------------------------------------------------------------------


@router.get("/doctors")
def list_doctors(
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """Doctor directory with patient counts (real data)."""
    doctors = db.query(User).filter(User.role == ROLE_DOCTOR).order_by(User.name).all()
    items = []
    for d in doctors:
        assigned = (
            db.query(DoctorAssignment).filter(DoctorAssignment.doctor_id == d.id).count()
        )
        notes = db.query(DoctorNote).filter(DoctorNote.doctor_id == d.id).count()
        items.append({**UserOut.model_validate(d).model_dump(), "assigned_patients": assigned, "notes_written": notes})
    return {"total": len(items), "doctors": items}


@router.get("/assignments")
def list_assignments(
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """All doctor-patient authorizations."""
    rows = db.query(DoctorAssignment).order_by(DoctorAssignment.created_at.desc()).all()
    return {
        "total": len(rows),
        "assignments": [
            {
                "id": a.id,
                "doctor_id": a.doctor_id,
                "doctor_name": a.doctor.name if a.doctor else None,
                "patient_id": a.patient_id,
                "patient_name": a.patient.name if a.patient else None,
                "created_at": a.created_at,
            }
            for a in rows
        ],
    }


@router.post("/assignments", status_code=status.HTTP_201_CREATED)
def create_assignment(
    payload: AssignmentCreate,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """Authorize a doctor to access one patient's records."""
    doctor_id = payload.doctor_id
    patient_id = payload.patient_id
    if not isinstance(doctor_id, int) or not isinstance(patient_id, int):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "doctor_id and patient_id are required integers.")

    doctor = db.query(User).filter(User.id == doctor_id, User.role == ROLE_DOCTOR).first()
    if doctor is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Doctor not found.")
    patient = db.query(User).filter(User.id == patient_id, User.role == ROLE_PATIENT).first()
    if patient is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Patient not found.")

    existing = (
        db.query(DoctorAssignment)
        .filter(
            DoctorAssignment.doctor_id == doctor_id,
            DoctorAssignment.patient_id == patient_id,
        )
        .first()
    )
    if existing is not None:
        return {"id": existing.id, "message": "Assignment already exists.", "created": False}

    assignment = DoctorAssignment(doctor_id=doctor_id, patient_id=patient_id, created_by=admin.id)
    db.add(assignment)
    db.commit()
    db.refresh(assignment)

    audit.record_audit(
        db,
        action=audit.ACTION_ASSIGNMENT_CHANGE,
        user=admin,
        resource_type="doctor_assignment",
        resource_id=assignment.id,
        ip_address=audit.client_ip(request),
        metadata={"doctor_id": doctor_id, "patient_id": patient_id, "op": "create"},
    )
    return {"id": assignment.id, "message": "Doctor authorized for this patient.", "created": True}


@router.delete("/assignments/{assignment_id}", response_model=MessageResponse)
def delete_assignment(
    assignment_id: int,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """Revoke a doctor's authorization for a patient."""
    assignment = db.query(DoctorAssignment).filter(DoctorAssignment.id == assignment_id).first()
    if assignment is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Assignment not found.")

    meta = {"doctor_id": assignment.doctor_id, "patient_id": assignment.patient_id, "op": "revoke"}
    db.delete(assignment)
    db.commit()

    audit.record_audit(
        db,
        action=audit.ACTION_ASSIGNMENT_CHANGE,
        user=admin,
        resource_type="doctor_assignment",
        resource_id=assignment_id,
        ip_address=audit.client_ip(request),
        metadata=meta,
    )
    return MessageResponse(message="Doctor authorization revoked.")


# ----------------------------------------------------------------------
# Audit log access (search / filter / paginate)
# ----------------------------------------------------------------------


@router.get("/audit-logs")
def list_audit_logs(
    search: str | None = Query(default=None, max_length=120),
    action: str | None = Query(default=None, max_length=60),
    user_id: int | None = Query(default=None, ge=1),
    date_from: str | None = Query(default=None, max_length=30),
    date_to: str | None = Query(default=None, max_length=30),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=25, ge=1, le=100),
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """Searchable, filterable, paginated audit trail (admin-only)."""
    query = db.query(AuditLog)
    if search:
        like = f"%{search.strip()}%"
        query = query.filter(
            or_(
                AuditLog.action.ilike(like),
                AuditLog.user_email.ilike(like),
                AuditLog.resource_type.ilike(like),
            )
        )
    if action:
        query = query.filter(AuditLog.action == action.strip())
    if user_id is not None:
        query = query.filter(AuditLog.user_id == user_id)
    if date_from:
        try:
            from datetime import datetime, timezone
            df = datetime.fromisoformat(date_from.replace("Z", "+00:00"))
            if df.tzinfo is None:
                df = df.replace(tzinfo=timezone.utc)
            query = query.filter(AuditLog.timestamp >= df)
        except ValueError:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "date_from must be an ISO date string.")
    if date_to:
        try:
            from datetime import datetime, timedelta, timezone
            dt = datetime.fromisoformat(date_to.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            query = query.filter(AuditLog.timestamp <= dt + timedelta(days=1))
        except ValueError:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "date_to must be an ISO date string.")

    total = query.count()
    rows = query.order_by(AuditLog.timestamp.desc()).offset(skip).limit(limit).all()

    items = []
    for entry in rows:
        meta = None
        if entry.event_metadata:
            try:
                meta = json.loads(entry.event_metadata)
            except (TypeError, ValueError):
                meta = None
        items.append(
            {
                "id": entry.id,
                "timestamp": entry.timestamp,
                "user_id": entry.user_id,
                "user_email": entry.user_email,
                "user_role": entry.user_role,
                "action": entry.action,
                "resource_type": entry.resource_type,
                "resource_id": entry.resource_id,
                "ip_address": entry.ip_address,
                "metadata": meta,
            }
        )

    actions_available = [
        row[0]
        for row in db.query(AuditLog.action).distinct().order_by(AuditLog.action).all()
        if row[0]
    ]

    return {"total": total, "logs": items, "actions_available": actions_available}
