"""
MediMind backend - feedback routes.

    POST /feedback            - submit feedback about an assessment (PATIENT+)
    GET  /admin/feedback      - review submissions with statistics (ADMIN)

Feedback is stored for human review. It is NEVER used to automatically
retrain the production model (no auto-retraining path exists by design).
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.database.connection import get_db
from backend.database.tables import Feedback, Prediction, User
from backend.utils import audit
from backend.utils.authentication import require_admin, require_user

router = APIRouter(prefix="/feedback", tags=["Feedback"])

VALID_RATINGS = ("HELPFUL", "NOT_HELPFUL", "INCORRECT", "OTHER")


class FeedbackCreate(BaseModel):
    prediction_id: int = Field(ge=1)
    rating: str = Field(pattern="^(HELPFUL|NOT_HELPFUL|INCORRECT|OTHER)$")
    comment: str | None = Field(default=None, max_length=2000)


@router.post("", status_code=status.HTTP_201_CREATED)
def submit_feedback(
    payload: FeedbackCreate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    """Record feedback about one of the user's own assessments."""
    prediction = (
        db.query(Prediction)
        .filter(Prediction.id == payload.prediction_id, Prediction.user_id == user.id)
        .first()
    )
    if prediction is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            "Prediction not found. Feedback can only reference your own assessments.",
        )

    feedback = Feedback(
        user_id=user.id,
        prediction_id=prediction.id,
        rating=payload.rating,
        comment=(payload.comment or "").strip() or None,
    )
    db.add(feedback)
    db.commit()
    db.refresh(feedback)

    audit.record_audit(
        db,
        action=audit.ACTION_FEEDBACK_SUBMIT,
        user=user,
        resource_type="feedback",
        resource_id=feedback.id,
        ip_address=audit.client_ip(request),
        metadata={"prediction_id": prediction.id, "rating": payload.rating},
    )

    return {
        "id": feedback.id,
        "rating": feedback.rating,
        "message": "Thank you - your feedback was recorded for review.",
    }


# ----------------------------------------------------------------------
# Admin review
# ----------------------------------------------------------------------


admin_router = APIRouter(prefix="/admin/feedback", tags=["Admin / Feedback"])


@admin_router.get("")
def list_feedback(
    rating: str | None = Query(default=None, pattern="^(HELPFUL|NOT_HELPFUL|INCORRECT|OTHER)$"),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=25, ge=1, le=100),
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """Feedback review queue with real statistics."""
    query = db.query(Feedback)
    if rating:
        query = query.filter(Feedback.rating == rating)

    total = query.count()
    rows = (
        query.order_by(Feedback.created_at.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )

    rating_counts = dict(
        db.query(Feedback.rating, func.count(Feedback.id)).group_by(Feedback.rating).all()
    )

    items = []
    for f in rows:
        user = db.query(User).filter(User.id == f.user_id).first() if f.user_id else None
        prediction = (
            db.query(Prediction).filter(Prediction.id == f.prediction_id).first()
            if f.prediction_id
            else None
        )
        items.append(
            {
                "id": f.id,
                "rating": f.rating,
                "comment": f.comment,
                "created_at": f.created_at,
                "user_name": user.name if user else None,
                "user_email": user.email if user else None,
                "prediction": (
                    {
                        "id": prediction.id,
                        "condition": prediction.predicted_condition,
                        "confidence": prediction.confidence,
                    }
                    if prediction
                    else None
                ),
            }
        )

    return {
        "total": total,
        "statistics": {
            "helpful": rating_counts.get("HELPFUL", 0),
            "not_helpful": rating_counts.get("NOT_HELPFUL", 0),
            "incorrect": rating_counts.get("INCORRECT", 0),
            "other": rating_counts.get("OTHER", 0),
        },
        "feedback": items,
    }
