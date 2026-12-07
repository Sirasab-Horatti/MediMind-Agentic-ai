"""
MediMind backend - Pydantic schemas for report endpoints.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class ReportOut(BaseModel):
    """Report metadata for list views."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    prediction_id: int
    created_at: datetime
    # Enriched fields (joined from the linked prediction for convenience)
    condition: str | None = None
    confidence: float | None = None
    symptoms: list[str] = []


class ReportDetail(BaseModel):
    """Full report payload (metadata + structured content)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    prediction_id: int
    created_at: datetime
    report_content: dict


class ReportListResponse(BaseModel):
    reports: list[ReportOut]
    total: int
