"""
MediMind 9.0 - WHO population-health data layer (sections 3/41).

Integrates the WHO Global Health Observatory (GHO) API for
POPULATION-LEVEL statistics only:

  * prevalence estimates, mortality, risk-factor indicators
  * values are stored ONLY when actually retrieved (never fabricated,
    section 47); every row keeps the WHO indicator name, country, year,
    unit and retrieval timestamp + methodology note.
  * POPULATION STATISTICS are NEVER used as individual patient
    measurements or personal risk calculations (section 41).
  * the fetcher degrades gracefully offline: no network -> honest error
    status, existing stored statistics remain queryable.

Uses only the Python standard library (no new dependencies).
"""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from backend.config import settings
from backend.database.tables import (
    ClinicalSource,
    PopulationHealthStatistic,
    WHO_GHO_INDICATORS,
)

GHO_API = "https://ghoapi.azureedge.net/api/{indicator}"

# Countries surfaced by default (project context: India first)
DEFAULT_COUNTRIES = ("IND",)


class WHOFetchResult(dict):
    """Dict with a ``status`` key: ok | disabled | network_error | no_data."""


def _gho_enabled() -> bool:
    return str(getattr(settings, "WHO_GHO_ENABLED", "1")).lower() not in ("0", "false", "no")


def fetch_gho_indicator(indicator_code: str, *,
                        country: str = "IND",
                        timeout: float | None = None) -> WHOFetchResult:
    """Call the GHO API for one indicator (+ country filter when given).

    Returns {status: ok, rows: [...]} or {status: ..., message: ...}.
    NEVER raises - callers must be able to run offline.
    """
    if not _gho_enabled():
        return WHOFetchResult(status="disabled",
                              message="WHO integration is disabled by configuration.")
    timeout = timeout or float(getattr(settings, "WHO_GHO_TIMEOUT_SECONDS", 6))
    url = GHO_API.format(indicator=urllib.parse.quote(indicator_code))
    if country:
        url += f"?SpatialDim eq '{country}'"
    try:
        request = urllib.request.Request(url, headers={"Accept": "application/json"})
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 (fixed https host)
            payload = json.loads(response.read().decode("utf-8"))
    except Exception as exc:
        return WHOFetchResult(status="network_error",
                              message=f"WHO GHO unreachable: {type(exc).__name__}")
    rows = payload.get("value") or []
    if not rows:
        return WHOFetchResult(status="no_data",
                              message=f"No rows returned for {indicator_code}.")
    return WHOFetchResult(status="ok", rows=rows)


def _parse_row(raw: dict) -> dict | None:
    """Normalize one GHO row, preserving WHO metadata."""
    value = raw.get("NumericValue")
    if value is None:
        return None
    return {
        "indicator_code": raw.get("IndicatorCode"),
        "indicator": raw.get("IndicatorCode") or "",
        "country": raw.get("SpatialDim"),
        "region": raw.get("ParentLocationCode") or raw.get("ParentLocation"),
        "year": int(raw["TimeDim"]) if raw.get("TimeDim") and str(raw.get("TimeDim")).isdigit() else None,
        "value": float(value),
        "unit": raw.get("Dim1") or None,
        "methodology_note": raw.get("DataSourceDim") or raw.get("Comments") or None,
    }


def sync_who_statistics(db: Session, *, country: str = "IND",
                        indicator_codes: list[str] | None = None) -> dict:
    """Fetch curated GHO indicators and store rows (idempotent per
    indicator/country/year). Returns a status dict for the admin UI."""
    codes = list(indicator_codes or WHO_GHO_INDICATORS.keys())
    who_source = (
        db.query(ClinicalSource)
        .filter(ClinicalSource.source_key == "who_gho")
        .first()
    )
    now = datetime.now(timezone.utc)
    result: dict = {
        "status": "no_data",
        "fetched": 0,
        "stored": 0,
        "indicators": {},
        "retrieved_at": now.isoformat(),
    }

    for code in codes:
        outcome = fetch_gho_indicator(code, country=country)
        result["indicators"][code] = outcome.get("status")
        if outcome.get("status") != "ok":
            continue
        result["fetched"] += len(outcome.get("rows", []))
        for raw in outcome.get("rows", []):
            parsed = _parse_row(raw)
            if parsed is None:
                continue
            exists = (
                db.query(PopulationHealthStatistic)
                .filter(
                    PopulationHealthStatistic.indicator_code == code,
                    PopulationHealthStatistic.country == parsed["country"],
                    PopulationHealthStatistic.year == parsed["year"],
                )
                .first()
            )
            if exists is not None:
                # refresh the value in place; history of retrievals lives in
                # retrieved_at - population data is versionless snapshots
                exists.value = parsed["value"]
                exists.unit = parsed["unit"]
                exists.retrieved_at = now
                continue
            db.add(PopulationHealthStatistic(
                indicator=WHO_GHO_INDICATORS.get(code, code),
                indicator_code=code,
                country=parsed["country"],
                region=parsed["region"],
                year=parsed["year"],
                value=parsed["value"],
                unit=parsed["unit"],
                source_id=who_source.id if who_source is not None else None,
                source_name="WHO Global Health Observatory",
                methodology_note=parsed["methodology_note"],
                retrieved_at=now,
            ))
            result["stored"] += 1
    db.commit()
    # Aggregate status: per-indicator outcomes decide the overall one
    statuses = set(result["indicators"].values())
    if result["stored"] > 0 or "ok" in statuses:
        result["status"] = "ok"
    elif "network_error" in statuses:
        result["status"] = "network_error"
    elif "disabled" in statuses:
        result["status"] = "disabled"
    else:
        result["status"] = "no_data"
    return result


def list_population_statistics(db: Session, *, indicator_code: str | None = None,
                               country: str | None = None,
                               limit: int = 100) -> dict:
    """Stored statistics, always labelled POPULATION STATISTICS (section 41)."""
    query = db.query(PopulationHealthStatistic)
    if indicator_code:
        query = query.filter(PopulationHealthStatistic.indicator_code == indicator_code)
    if country:
        query = query.filter(PopulationHealthStatistic.country == country)
    rows = query.order_by(PopulationHealthStatistic.year.desc()).limit(min(limit, 500)).all()
    return {
        "label": "POPULATION STATISTICS",
        "warning": (
            "These are population-level estimates. They describe groups of people - "
            "they are NOT personal measurements and CANNOT tell you your individual risk."
        ),
        "statistics": [
            {
                "indicator": row.indicator,
                "indicator_code": row.indicator_code,
                "country": row.country,
                "year": row.year,
                "value": row.value,
                "unit": row.unit,
                "source": row.source_name,
                "methodology_note": row.methodology_note,
                "retrieved_at": row.retrieved_at.isoformat() if row.retrieved_at else None,
            }
            for row in rows
        ],
    }
