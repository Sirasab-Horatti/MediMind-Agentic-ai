"""
MediMind Agents - Monitoring Agent (6th agent).

Reviews patient-entered monitoring observations after they are stored:

  * checks optional vitals against conservative, configurable reference
    rules (adult general-population ranges - NOT a diagnosis)
  * compares with the patient's previous readings to detect repeated
    abnormal patterns
  * emits alert specifications for the alert engine

The Monitoring Agent NEVER diagnoses a disease and NEVER prescribes
treatment. Its messages are informational ("consider contacting a
healthcare professional") and every value is labelled patient-entered.

Pipeline position:

    Interaction -> Symptom -> Preprocessing -> Diagnosis -> Recommendation
                                                    |
                                           Monitoring Agent (on monitoring
                                           events) -> Alert Engine
"""

from __future__ import annotations

from dataclasses import dataclass, field

# ----------------------------------------------------------------------
# Reference rules (adult, general population; deliberately conservative).
# Values outside these ranges are flagged for PROFESSIONAL review - they
# are not conclusions about the patient's health.
# ----------------------------------------------------------------------

REFERENCE_RULES = {
    "temperature_c": {"low_urgent": 35.0, "low": 36.0, "high": 39.0, "high_urgent": 40.5, "unit": "°C", "label": "Temperature"},
    "heart_rate": {"low": 50, "high": 120, "high_urgent": 135, "unit": "bpm", "label": "Heart rate"},
    "systolic_bp": {"high": 140, "high_urgent": 180, "unit": "mmHg", "label": "Systolic blood pressure"},
    "diastolic_bp": {"high": 90, "high_urgent": 120, "unit": "mmHg", "label": "Diastolic blood pressure"},
    "blood_glucose": {"low_urgent": 54.0, "low": 70.0, "high": 180.0, "high_urgent": 250.0, "unit": "mg/dL", "label": "Blood glucose"},
}

# Red-flag phrases that warrant an urgent care prompt (informational)
RED_FLAG_PHRASES = [
    "chest pain",
    "difficulty breathing",
    "shortness of breath severe",
    "severe bleeding",
    "unconscious",
    "fainted",
    "seizure",
    "stroke",
    "slurred speech",
    "severe allergic reaction",
]

STATUS_OK = "OK"
STATUS_ATTENTION = "ATTENTION"
STATUS_URGENT = "URGENT"


@dataclass
class MonitoringResult:
    """Outcome of the Monitoring Agent's review of one record."""

    status: str = STATUS_OK
    notes: list[str] = field(default_factory=list)
    alerts: list[dict] = field(default_factory=list)

    @property
    def is_abnormal(self) -> bool:
        return self.status != STATUS_OK


class MonitoringAgent:
    """Rule-based reviewer of patient-entered monitoring records."""

    name = "MonitoringAgent"

    def __init__(self, rules: dict | None = None):
        self.rules = rules or REFERENCE_RULES

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def analyze(self, record, previous_records: list | None = None) -> MonitoringResult:
        """Analyze one stored MonitoringRecord (record entered by patient).

        ``previous_records`` are the patient's earlier records (newest
        last) used for repeat-pattern detection. Returns a result with an
        overall status, human-readable notes, and alert specifications
        (not yet persisted - the alert engine owns persistence).
        """
        result = MonitoringResult()

        self._check_red_flags(record, result)
        self._check_vitals(record, result)
        self._check_repeat_patterns(record, previous_records or [], result)

        if any(a["severity"] == "critical" for a in result.alerts):
            result.status = STATUS_URGENT
        elif result.alerts or result.notes:
            result.status = result.status if result.status != STATUS_OK else STATUS_ATTENTION

        return result

    # ------------------------------------------------------------------
    # Checks
    # ------------------------------------------------------------------

    def _check_red_flags(self, record, result: MonitoringResult) -> None:
        text = (record.symptom_note or "").lower()
        if not text:
            return
        for phrase in RED_FLAG_PHRASES:
            if phrase in text:
                result.status = STATUS_URGENT
                result.notes.append(
                    f"Red-flag symptom description detected ('{phrase}')."
                )
                result.alerts.append(
                    {
                        "alert_type": "emergency",
                        "severity": "critical",
                        "title": "Possible emergency symptoms described",
                        "message": (
                            "Your description may indicate symptoms that require urgent "
                            "medical attention. Please contact a qualified healthcare "
                            "professional or your local emergency service now."
                        ),
                        "source": "monitoring_agent",
                    }
                )
                return  # one emergency alert is enough

    def _check_vitals(self, record, result: MonitoringResult) -> None:
        for field_name, rule in self.rules.items():
            value = getattr(record, field_name, None)
            if value is None:
                continue

            label, unit = rule["label"], rule["unit"]
            prefix = f"Patient-entered {label.lower()}: {value}{unit}."

            high_urgent = rule.get("high_urgent")
            low_urgent = rule.get("low_urgent")
            high = rule.get("high")
            low = rule.get("low")

            if high_urgent is not None and value >= high_urgent:
                result.alerts.append(self._abnormal_alert(label, prefix, critical=True))
                result.notes.append(f"{prefix} Markedly above the common reference range.")
            elif low_urgent is not None and value <= low_urgent:
                result.alerts.append(self._abnormal_alert(label, prefix, critical=True))
                result.notes.append(f"{prefix} Markedly below the common reference range.")
            elif high is not None and value > high:
                result.alerts.append(self._abnormal_alert(label, prefix, critical=False))
                result.notes.append(f"{prefix} Above the common reference range.")
            elif low is not None and value < low:
                result.alerts.append(self._abnormal_alert(label, prefix, critical=False))
                result.notes.append(f"{prefix} Below the common reference range.")

    def _check_repeat_patterns(self, record, previous: list, result: MonitoringResult) -> None:
        """Flag a value abnormal on 2+ consecutive recent records."""
        if not previous:
            return
        recent = list(previous)[-3:]  # up to 3 most recent earlier records

        for field_name, rule in self.rules.items():
            value = getattr(record, field_name, None)
            if value is None:
                continue
            if "high" not in rule:
                continue

            def _high(v):
                return v >= rule.get("high_urgent", rule["high"]) or v > rule["high"]

            streak = sum(1 for earlier in reversed(recent) if getattr(earlier, field_name, None) is not None and _high(getattr(earlier, field_name)))
            if streak >= 1 and _high(value) and streak + 1 >= 2:
                result.alerts.append(
                    {
                        "alert_type": "monitoring_concern",
                        "severity": "high",
                        "title": f"Repeatedly elevated {rule['label'].lower()} readings",
                        "message": (
                            f"Repeatedly elevated patient-entered {rule['label'].lower()} readings "
                            f"detected across your last {streak + 1} records. Consider contacting "
                            f"a healthcare professional to discuss these measurements."
                        ),
                        "source": "monitoring_agent",
                    }
                )
                result.notes.append(
                    f"{rule['label']} has been above the reference range on "
                    f"{streak + 1} of your recent records."
                )
                break  # one repeat-pattern alert per record

    def _abnormal_alert(self, label: str, prefix: str, critical: bool) -> dict:
        return {
            "alert_type": "abnormal",
            "severity": "critical" if critical else "medium",
            "title": f"{label} outside common reference range",
            "message": (
                f"{prefix} This patient-entered value is outside a common adult reference "
                f"range. This is not a diagnosis - consider sharing it with a qualified "
                f"healthcare professional."
                if not critical
                else (
                    f"{prefix} This patient-entered value is markedly outside a common adult "
                    f"reference range. Please contact a qualified healthcare professional "
                    f"promptly. If you feel unwell, seek urgent care."
                )
            ),
            "source": "monitoring_agent",
        }
