"""
MediMind backend - Pydantic schemas for user / profile endpoints.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class UserRegister(BaseModel):
    """Registration payload.

    ``requested_role`` is a *request* only: public signup always lands as
    PATIENT. DOCTOR/ADMIN requests require the matching invite code from
    the server configuration (never exposed to the frontend).
    """

    name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    requested_role: str | None = Field(default=None, pattern="^(PATIENT|DOCTOR|ADMIN)$")
    invite_code: str | None = Field(default=None, max_length=120)


class UserLogin(BaseModel):
    """Login payload."""

    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class UserOut(BaseModel):
    """Safe user representation (never includes the password hash)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    email: EmailStr
    role: str = "PATIENT"
    age: int | None = None
    gender: str | None = None
    created_at: datetime
    # MediMind 5.0 voice preferences (safe defaults for old sessions)
    preferred_language: str = "en"
    voice_enabled: bool = False
    auto_speak: bool = False
    save_voice_messages: bool = False
    speech_rate: float = 1.0


class BootstrapAdminRequest(BaseModel):
    """Payload for the one-time admin bootstrap endpoint."""

    name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class RoleChangeRequest(BaseModel):
    """Admin payload to change a user's role."""

    role: str = Field(pattern="^(PATIENT|DOCTOR|ADMIN)$")


class UserCreateAdmin(BaseModel):
    """Admin payload to create a user with any role."""

    name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    role: str = Field(default="PATIENT", pattern="^(PATIENT|DOCTOR|ADMIN)$")


class AssignmentCreate(BaseModel):
    """Admin payload authorizing a doctor for a patient."""

    doctor_id: int = Field(ge=1)
    patient_id: int = Field(ge=1)


class ProfileUpdate(BaseModel):
    """Editable profile fields (role is never editable here)."""

    name: str | None = Field(default=None, min_length=2, max_length=120)
    age: int | None = Field(default=None, ge=1, le=120)
    gender: str | None = Field(default=None, pattern="^(Male|Female|Other)$")
    # MediMind 5.0 voice preferences - partial updates allowed
    preferred_language: str | None = Field(default=None, max_length=8)
    voice_enabled: bool | None = None
    auto_speak: bool | None = None
    save_voice_messages: bool | None = None
    speech_rate: float | None = Field(default=None, ge=0.5, le=2.0)


class HealthContextUpdate(BaseModel):
    """Patient-editable health context (MediMind 9.4, Phase 3).

    Every field is optional and only what is sent is changed. Lists are
    bounded and trimmed; nothing is inferred from a missing field.
    """

    age: int | None = Field(default=None, ge=1, le=120)
    sex: str | None = Field(default=None, max_length=20)
    allergies: list[str] | None = Field(default=None, max_length=30)
    existing_conditions: list[str] | None = Field(default=None, max_length=30)
    current_medications: list[str] | None = Field(default=None, max_length=30)

    @field_validator("allergies", "existing_conditions", "current_medications")
    @classmethod
    def _clean_list(cls, value):
        if value is None:
            return None
        cleaned = []
        for item in value:
            text = str(item).strip()
            if not text:
                continue
            if len(text) > 200:
                raise ValueError("Each entry must be 200 characters or fewer.")
            cleaned.append(text)
        return cleaned


class TokenResponse(BaseModel):
    """JWT token envelope."""

    access_token: str
    token_type: str = "bearer"
    user: UserOut


class MessageResponse(BaseModel):
    """Generic message envelope."""

    message: str
