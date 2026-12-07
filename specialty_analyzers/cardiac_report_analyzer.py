"""
MediMind 6.0 - cardiac report analyzer (the implemented specialty).

Parses text ALREADY extracted from an uploaded document (ECG reports,
echocardiograms, cardiac lab panels) into structured, source-faithful
fields, then runs the cardiac rules engine and builds the seven
decision-support sections.

Cardiac fields parsed (spec section 5):

  ECG : heart rate, rhythm, PR interval, QRS duration, QT/QTc, axis
  ECHO: ejection fraction, chamber measurements, valve findings,
        wall-motion findings
  LABS: troponin, total cholesterol, LDL, HDL, triglycerides, glucose,
        blood pressure

Safety rules enforced here:
  * a field exists in the output ONLY when its text appears in the report
  * the ORIGINAL value/unit/reference text is preserved verbatim
  * the physician impression is kept separate and attributed to the
    source document - MediMind never rewrites it
  * mmol/L results are recorded but NOT compared against mg/dL
    reference thresholds (no unit conversion guessing)
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from medical_rules.base_rules import (
    ACTION_DISCUSS,
    ACTION_TIMELY,
    DISCLAIMER_GENERAL,
    EMERGENCY_WORDING,
    Finding,
    FLAG_IMPORTANT_REVIEW,
    FLAG_NORMAL_INFORMATION,
    FLAG_REVIEW,
    FLAG_URGENT,
    NOT_AVAILABLE_TEXT,
    SEVERITY_INFORMATION,
    SuggestionSet,
)
from medical_rules.cardiac_rules import (
    evaluate_cardiac_report,
    source_attribution,
)
from specialty_analyzers.document_extraction import extract_impression

# ----------------------------------------------------------------------
# Field metadata
# ----------------------------------------------------------------------

FIELD_LABELS = {
    "heart_rate": "Heart rate",
    "rhythm": "Rhythm",
    "pr_interval_ms": "PR interval",
    "qrs_duration_ms": "QRS duration",
    "qt_ms": "QT interval",
    "qtc_ms": "QTc interval",
    "axis": "Cardiac axis",
    "ejection_fraction": "Ejection fraction",
    "troponin": "Troponin",
    "total_cholesterol_mg_dl": "Total cholesterol",
    "ldl_mg_dl": "LDL cholesterol",
    "hdl_mg_dl": "HDL cholesterol",
    "triglycerides_mg_dl": "Triglycerides",
    "glucose_mg_dl": "Glucose",
    "systolic_bp": "Systolic blood pressure",
    "diastolic_bp": "Diastolic blood pressure",
}

# Standard fields the UI lists even when absent (value: unavailable)
EXPECTED_FIELDS = list(FIELD_LABELS.keys())

EXPLANATIONS = {
    "heart_rate": "Heart rate is the number of heartbeats per minute.",
    "rhythm": "Rhythm describes the pattern of the heartbeat - for example, whether it starts consistently from the heart's natural pacemaker (sinus rhythm).",
    "pr_interval_ms": "The PR interval measures the time the electrical impulse takes to travel from the heart's upper chambers to the lower chambers.",
    "qrs_duration_ms": "QRS duration measures how long the lower chambers of the heart take to activate electrically.",
    "qt_ms": "The QT interval measures how long the lower chambers take to contract and reset electrically.",
    "qtc_ms": "QTc is the QT interval adjusted for heart rate, so it can be compared across different heart rates.",
    "axis": "The cardiac axis describes the overall direction of the heart's electrical activity.",
    "ejection_fraction": "Ejection fraction is the percentage of blood the heart's main pumping chamber pushes out with each beat.",
    "troponin": "Troponin is a protein that can be released when heart muscle is stressed or injured; laboratories measure it to help assess possible heart injury.",
    "total_cholesterol_mg_dl": "Total cholesterol is the overall amount of cholesterol in your blood.",
    "ldl_mg_dl": "LDL cholesterol is often called 'bad' cholesterol; higher levels are associated with fatty build-up inside arteries.",
    "hdl_mg_dl": "HDL cholesterol is often called 'good' cholesterol; it helps carry cholesterol away from the arteries.",
    "triglycerides_mg_dl": "Triglycerides are a type of fat found in the blood.",
    "glucose_mg_dl": "Glucose is the amount of sugar present in your blood.",
    "systolic_bp": "Systolic blood pressure is the pressure in your arteries when the heart beats.",
    "diastolic_bp": "Diastolic blood pressure is the pressure in your arteries between heartbeats.",
    "chamber_measurements": "Chamber measurements describe the size of the heart's receiving and pumping chambers.",
    "valve_findings": "Valve findings describe how the heart's one-way valves are opening and closing.",
    "wall_motion_findings": "Wall-motion findings describe how uniformly the heart muscle contracts.",
    "impression": "This is the interpreting physician's own conclusion from the source document.",
}

# Fields compared across reports (longitudinal comparison, spec section 16)
COMPARABLE_FIELDS = {
    "heart_rate": {"unit": "bpm"},
    "ejection_fraction": {"unit": "%"},
    "ldl_mg_dl": {"unit": "mg/dL"},
    "hdl_mg_dl": {"unit": "mg/dL"},
    "total_cholesterol_mg_dl": {"unit": "mg/dL"},
    "triglycerides_mg_dl": {"unit": "mg/dL"},
    "glucose_mg_dl": {"unit": "mg/dL"},
    "systolic_bp": {"unit": "mmHg"},
    "diastolic_bp": {"unit": "mmHg"},
    "qtc_ms": {"unit": "ms"},
}

# Parameter-specific follow-up discussion prompts (discussion prompts ONLY)
FOLLOW_UP_PROMPTS = {
    "ejection_fraction": "Ask your doctor what your reported ejection fraction means in your situation and whether the heart-muscle assessment should be repeated.",
    "heart_rate": "Ask your doctor whether the reported heart rate is expected for you.",
    "rhythm": "Ask your doctor to explain the reported rhythm and whether any monitoring is advisable.",
    "qtc_ms": "Ask your doctor to review the reported QTc, especially in relation to any medicines you take.",
    "ldl_mg_dl": "Ask your doctor how your reported LDL level fits your overall cardiovascular risk profile.",
    "triglycerides_mg_dl": "Ask your doctor how the reported triglyceride level fits your overall profile.",
    "total_cholesterol_mg_dl": "Ask your doctor to interpret the reported cholesterol level together with your other results.",
    "hdl_mg_dl": "Ask your doctor how the reported HDL level fits your overall profile.",
    "glucose_mg_dl": "Ask your doctor whether the reported glucose value needs further testing.",
    "systolic_bp": "Ask your doctor how this reported blood pressure reading should be followed up.",
    "troponin": "Ask your doctor to explain the reported troponin result and its timing in your care.",
    "axis": "Ask your doctor what the reported cardiac axis means in your ECG.",
}

MONITORING_PROMPTS = {
    "systolic_bp": "If home blood-pressure checks have been advised by a healthcare professional, record them in Monitoring to build a real history.",
    "heart_rate": "If you measure your pulse at home, adding readings to Monitoring builds a record you can share with your doctor.",
    "glucose_mg_dl": "If blood-glucose checks have been advised by a healthcare professional, record them in Monitoring.",
    "ejection_fraction": "Repeat heart-muscle imaging is decided by your cardiologist - discuss the appropriate schedule.",
    "ldl_mg_dl": "Periodic lipid testing is decided by your doctor - discuss how often is appropriate for you.",
}

BASE_QUESTIONS = [
    "Can you explain the findings in this report in simple terms?",
    "Do any of these results need a follow-up test or visit?",
    "How do these results relate to my symptoms and history?",
]

# ----------------------------------------------------------------------
# Parsing helpers
# ----------------------------------------------------------------------

_NUM = r"(\d+(?:\.\d+)?)"

# Unit and reference-range fragments commonly printed after values
_UNIT_PATTERNS = r"(mg/dl|mg/dL|mg %|mmol/L|mmol/l|ng/mL|ng/ml|ng/dL|µg/L|ug/L|pg/mL|ng/L|bpm|b\.p\.m|ms|msec|milliseconds|mmHg|mm Hg|%)"


def _ref_range_fragment(line: str) -> str | None:
    """Pull a reference range printed on the line (verbatim text)."""
    match = re.search(
        r"\(\s*(?:normal|ref(?:erence)?(?:\s*range)?)?\.?\s*[:\-]?\s*"
        r"([<>]?\s*\d+(?:\.\d+)?\s*(?:[-–—]|to)\s*\d+(?:\.\d+)?|[<>]\s*\d+(?:\.\d+)?)\s*\)",
        line,
        re.IGNORECASE,
    )
    if match:
        return match.group(1).strip()
    match = re.search(r"\b(?:ref(?:erence)?(?:\s*range)?)\s*[:\-]?\s*([<>]?\s*\d+(?:\.\d+)?\s*(?:[-–—]|to)\s*\d+(?:\.\d+)?|[<>]\s*\d+(?:\.\d+)?)", line, re.IGNORECASE)
    if match:
        return match.group(1).strip()
    return None


def _unit_fragment(line: str) -> str | None:
    match = re.search(_UNIT_PATTERNS, line, re.IGNORECASE)
    return match.group(1) if match else None


def _row(parameter: str, value, display_value: str, unit: str | None,
         reference_range: str | None, line_no: int, section: str,
         confidence: float) -> dict:
    return {
        "parameter": parameter,
        "label": FIELD_LABELS.get(parameter, parameter.replace("_", " ").title()),
        "value": value,
        "unit": unit,
        "display_value": display_value.strip(),
        "reference_range": reference_range,
        "location": {"line": line_no},
        "source_section": section,
        "confidence": confidence,
    }


@dataclass
class _SectionState:
    name: str = "OTHER"


# Line patterns: parameter -> regex. Ordered so specific beats generic.
_LINE_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("ejection_fraction", re.compile(
        rf"\b(?:lv\s*ef|lvef|ejection\s*fraction|ef)\b[^\d%]*?(\d{{1,3}})\s*%", re.I)),
    ("troponin", re.compile(
        rf"\btrop(?:onin)?[\s\-]*[iItT]?\b[^\d<>]*([<>]?\s*\d+(?:\.\d+)?)\s*([a-zA-Z/%]*)", re.I)),
    ("ldl_mg_dl", re.compile(
        rf"\bldl(?:[\s\-]*c(?:holesterol)?)?\b[^\d\-]*{_NUM}\s*(mg/dl|mmol/L)?", re.I)),
    ("hdl_mg_dl", re.compile(
        rf"\bhdl(?:[\s\-]*c(?:holesterol)?)?\b[^\d\-]*{_NUM}\s*(mg/dl|mmol/L)?", re.I)),
    ("total_cholesterol_mg_dl", re.compile(
        rf"\b(?:total|serum)\s*cholesterol\b[^\d\-]*{_NUM}\s*(mg/dl|mmol/L)?", re.I)),
    ("triglycerides_mg_dl", re.compile(
        rf"\b(?:triglycerides|triglyceride)\b[^\d\-]*{_NUM}\s*(mg/dl|mmol/L)?", re.I)),
    ("glucose_mg_dl", re.compile(
        rf"\b(?:fasting\s+blood\s+sugar|fbs|blood\s+sugar|plasma\s+glucose|glucose)\b[^\d\-]*{_NUM}\s*(mg/dl|mmol/L)?", re.I)),
    ("pr_interval_ms", re.compile(
        rf"\bp[\s.\-]*r\s*(?:interval|int|duration)?\b[^\d\-]*{_NUM}\s*(ms|msec|milliseconds)?", re.I)),
    ("qrs_duration_ms", re.compile(
        rf"\bqrs\s*(?:complex|duration|width)?\b[^\d\-]*{_NUM}\s*(ms|msec|milliseconds)?", re.I)),
    ("qtc_ms", re.compile(
        rf"\bqt[/\s]*c\b[^\d\-]*{_NUM}\s*(ms|msec|milliseconds)?", re.I)),
    ("qt_ms", re.compile(
        rf"\bqt\s*(?:interval)?\b[^\d\-]*{_NUM}\s*(ms|msec|milliseconds)?", re.I)),
    ("heart_rate", re.compile(
        rf"\b(?:heart\s*rate|ventricular\s*rate|hr)\b[^\d\-]*{_NUM}\s*(bpm|b\.p\.m)?", re.I)),
]


def _extract_numeric_fields(lines: list[str]) -> list[dict]:
    """Scan lines for labeled numeric parameters (first match per line wins)."""
    rows: list[dict] = []
    section = _SectionState()
    matched_params: dict[int, dict] = {}

    for index, raw_line in enumerate(lines):
        line = raw_line.strip()
        if not line:
            continue
        lowered = line.lower()
        # Track coarse document sections for source attribution
        if re.search(r"\b(e\.?c\.?g|electrocardiogram|ekg)\b", lowered) and len(line) < 60:
            section.name = "ECG"
        elif re.search(r"\b(echo|echocardiogram|2d[\s\-]?echo)\b", lowered) and len(line) < 60:
            section.name = "ECHO"
        elif re.search(r"\b(lab|laboratory|biochemistry|lipid profile|chemistry)\b", lowered) and len(line) < 60:
            section.name = "LABS"

        if "=" in line or len(line) > 200:
            continue  # skip base64-ish/long prose lines

        for parameter, pattern in _LINE_PATTERNS:
            if parameter in matched_params and matched_params[parameter]["line"] >= index - 6:
                continue  # already matched nearby (repeated value lines)
            match = pattern.search(line)
            if not match:
                continue

            raw_value = match.group(1).replace(" ", "").lstrip("<")
            try:
                numeric = float(raw_value)
            except ValueError:
                continue

            # Duplicate-value guard: PR/QRS/QTc labels can re-match the same number
            if any(
                existing["display_value"] == raw_value and existing["source_section"] == section.name
                for existing in rows
                if existing["parameter"] in (parameter,)
            ):
                continue

            unit = match.group(2) if match.lastindex and match.lastindex >= 2 and match.group(2) else _unit_fragment(line)
            if parameter in ("ldl_mg_dl", "hdl_mg_dl", "total_cholesterol_mg_dl",
                             "triglycerides_mg_dl", "glucose_mg_dl", "troponin"):
                unit = unit or _unit_fragment(line)
            reference = _ref_range_fragment(line)
            confidence = 0.95 if re.search(r"[:\-]", line) else 0.8
            row = _row(parameter, numeric, raw_value, unit, reference, index + 1, section.name, confidence)
            rows.append(row)
            matched_params[parameter] = {"line": index}
            break  # one parameter per line

    return rows


def _extract_blood_pressure(lines: list[str]) -> list[dict]:
    """Blood pressure: 'BP: 140/90 mmHg' or 'Blood pressure 130/85'."""
    rows: list[dict] = []
    pattern = re.compile(
        rf"\b(?:bp|blood\s*pressure)\b[^\d/]{{0,12}}(\d{{2,3}})\s*/\s*(\d{{2,3}})\s*(mmHg|mm Hg)?", re.I)
    for index, raw_line in enumerate(lines):
        line = raw_line.strip()
        if len(line) > 120:
            continue
        match = pattern.search(line)
        if not match:
            continue
        systolic, diastolic = int(match.group(1)), int(match.group(2))
        if not (60 <= systolic <= 260 and 30 <= diastolic <= 160):
            continue
        unit = match.group(3) or _unit_fragment(line) or "mmHg"
        confidence = 0.95 if ":" in line else 0.8
        rows.append(_row("systolic_bp", systolic, str(systolic), unit,
                         _ref_range_fragment(line), index + 1, "OTHER", confidence))
        rows.append(_row("diastolic_bp", diastolic, str(diastolic), unit,
                         _ref_range_fragment(line), index + 1, "OTHER", confidence))
        break
    return rows


def _extract_descriptive(lines: list[str]) -> dict:
    """Rhythm, axis, chamber/valve/wall-motion descriptive sections."""
    rhythm = None
    axis = None
    chamber_lines: list[str] = []
    valve_lines: list[str] = []
    wall_lines: list[str] = []
    in_echo = False

    rhythm_pattern = re.compile(
        r"\b(rhythm)\b[^\w]*(?:is|:|-)?\s*([A-Za-z][A-Za-z ,\-/]{2,60})", re.I)
    axis_pattern = re.compile(
        r"\b(?:cardiac\s*)?axis\b[^\w:]*[:\-]?\s*([A-Za-z][A-Za-z /]{2,40}|[+\-]?\d{1,3}\s*(?:degrees|°)?)", re.I)

    for line in lines:
        stripped = line.strip()
        lowered = stripped.lower()
        if re.search(r"\b(echo|echocardiogram|2d[\s\-]?echo)\b", lowered) and len(stripped) < 60:
            in_echo = True

        if rhythm is None:
            match = rhythm_pattern.search(stripped)
            if match and not re.search(r"\b(irregular|rate)\b.*\b\d", match.group(2)):
                rhythm = match.group(2).strip().rstrip(".,")
        if axis is None:
            match = axis_pattern.search(stripped)
            if match:
                axis = match.group(1).strip().rstrip(".,")
        if in_echo or re.search(r"\b(la|lv|aortic|ivs|lvedd|lvesd|chamber)\b", lowered):
            if re.search(r"\b(la|lv|aortic root|ivs|lvedd|lvesd|chamber|atrium|ventricular dimension)\b.{0,40}\b\d", lowered):
                chamber_lines.append(stripped)
        if re.search(r"\b(mitral|aortic|tricuspid|pulmonary|pulmonic)\s+valve\b", lowered):
            valve_lines.append(stripped)
        if re.search(r"\b(wall\s*motion|hypokin\w*|akin\w*|dyskin\w*|systolic\s*function)\b", lowered):
            wall_lines.append(stripped)

    return {
        "rhythm": (rhythm[:120] if rhythm else None),
        "axis": (axis[:80] if axis else None),
        "chamber_measurements": ("; ".join(chamber_lines)[:600] if chamber_lines else None),
        "valve_findings": ("; ".join(valve_lines)[:600] if valve_lines else None),
        "wall_motion_findings": ("; ".join(wall_lines)[:600] if wall_lines else None),
    }


# ----------------------------------------------------------------------
# The analyzer
# ----------------------------------------------------------------------

class CardiacReportAnalyzer:
    """Fully implemented SpecialtyReportAnalyzer for CARDIAC reports."""

    report_type = "CARDIAC"
    display_name = "Cardiology"

    # -- interface -----------------------------------------------------

    def supports(self, report_type: str) -> bool:
        return report_type == self.report_type

    def extract(self, text: str, file_type: str = "text/plain") -> dict:
        """Extract structured cardiac fields from document text.

        Only fields actually present are filled; everything else is
        reported as unavailable - never invented.
        """
        lines = text.splitlines() if text else []
        numeric_rows = _extract_numeric_fields(lines)
        numeric_rows.extend(_extract_blood_pressure(lines))
        descriptive = _extract_descriptive(lines)

        # De-duplicate: descriptive rhythm/axis become parameter rows too
        parameter_rows: list[dict] = []
        seen: set[str] = set()
        for row in numeric_rows:
            parameter = row["parameter"]
            if parameter in seen:
                continue
            seen.add(parameter)
            parameter_rows.append(row)

        if descriptive["rhythm"] and "rhythm" not in seen:
            parameter_rows.append(_row("rhythm", None, descriptive["rhythm"],
                                       None, None, 0, "ECG", 0.85))
            seen.add("rhythm")
        if descriptive["axis"] and "axis" not in seen:
            parameter_rows.append(_row("axis", None, descriptive["axis"],
                                       None, None, 0, "ECG", 0.8))
            seen.add("axis")

        # Sort into a stable, report-like order
        order = {name: index for index, name in enumerate(
            ["heart_rate", "rhythm", "pr_interval_ms", "qrs_duration_ms",
             "qt_ms", "qtc_ms", "axis", "ejection_fraction", "troponin",
             "total_cholesterol_mg_dl", "ldl_mg_dl", "hdl_mg_dl",
             "triglycerides_mg_dl", "glucose_mg_dl", "systolic_bp",
             "diastolic_bp"])}
        parameter_rows.sort(key=lambda r: order.get(r["parameter"], 99))

        impression = extract_impression(text)

        availability = {
            field: ("present" if field in seen else NOT_AVAILABLE_TEXT)
            for field in EXPECTED_FIELDS
        }
        for key in ("chamber_measurements", "valve_findings", "wall_motion_findings"):
            if descriptive.get(key):
                availability[key] = "present"

        extracted: dict = {
            "report_type": self.report_type,
            "available": True,
            "analyzer": "CardiacReportAnalyzer",
            "parameters": parameter_rows,
            "field_availability": availability,
            "extracted_count": len(parameter_rows),
        }
        if descriptive["rhythm"]:
            extracted["rhythm"] = descriptive["rhythm"]
        if descriptive["axis"]:
            extracted["axis"] = descriptive["axis"]
        if descriptive["chamber_measurements"]:
            extracted["chamber_measurements"] = descriptive["chamber_measurements"]
        if descriptive["valve_findings"]:
            extracted["valve_findings"] = descriptive["valve_findings"]
        if descriptive["wall_motion_findings"]:
            extracted["wall_motion_findings"] = descriptive["wall_motion_findings"]
        if impression:
            extracted["impression"] = impression["text"]
            extracted["impression_section"] = impression["section"]
        return extracted

    def analyze(self, extracted: dict) -> dict:
        """Run the source-attributed cardiac rules engine."""
        result = evaluate_cardiac_report(extracted)
        return {
            "findings": [f.to_dict() for f in result.findings],
            "overall_flag": result.overall_flag,
            "flag_wording": self.flag_wording(result.overall_flag),
        }

    @staticmethod
    def flag_wording(flag: str) -> str:
        """Conservative, non-diagnostic flag wording (spec section 11)."""
        return {
            FLAG_NORMAL_INFORMATION: (
                "No findings requiring review were identified from the information "
                "present in this report. This is not a confirmation of normal health."
            ),
            FLAG_REVIEW: (
                "Some information in this report requires professional review. "
                "Discuss it with a qualified healthcare professional."
            ),
            FLAG_IMPORTANT_REVIEW: (
                "Important information in this report requires professional review. "
                "Please share this report with a qualified healthcare professional."
            ),
            FLAG_URGENT: EMERGENCY_WORDING,
        }.get(flag, "This report requires professional review.")

    def explain(self, extracted: dict) -> list[dict]:
        """Explanation rows: Parameter / Value / Unit / Range / Status /
        Explanation / Source. Status comes from the rules findings."""
        findings = extracted.get("_findings")
        if findings is None:
            findings = self.analyze(extracted).get("findings", [])
        findings_by_param: dict[str, dict] = {}
        for finding in findings:
            if finding.get("parameter") and finding["parameter"] not in findings_by_param:
                findings_by_param[finding["parameter"]] = finding

        rows: list[dict] = []
        for row in extracted.get("parameters", []):
            parameter = row.get("parameter")
            finding = findings_by_param.get(parameter)
            status = (finding["reason"] if finding else
                      "Documented in the uploaded report; meaning reviewed by professionals.")
            rows.append({
                "parameter": parameter,
                "label": row["label"],
                "reported_value": row["display_value"],
                "unit": row.get("unit"),
                "reference_range": row.get("reference_range"),
                "status": status,
                "explanation": EXPLANATIONS.get(parameter, ""),
                "source": finding.get("source") if finding else None,
                "source_attribution": (source_attribution(finding["source"]) if finding and finding.get("source") else None),
            })

        for key, label in (("chamber_measurements", "Chamber measurements"),
                           ("valve_findings", "Valve findings"),
                           ("wall_motion_findings", "Wall-motion findings"),
                           ("impression", "Physician impression (source document)")):
            if extracted.get(key):
                rows.append({
                    "parameter": key,
                    "label": label,
                    "reported_value": extracted[key],
                    "unit": None,
                    "reference_range": None,
                    "status": "Reported by the source document",
                    "explanation": EXPLANATIONS.get(key, ""),
                    "source": None,
                    "source_attribution": None,
                })
        return rows

    def generate_suggestions(self, extracted: dict, analysis: dict,
                             comparison: dict | None = None) -> SuggestionSet:
        """Build the seven decision-support sections from REAL data only."""
        findings: list[dict] = analysis.get("findings", [])
        parameters = extracted.get("parameters", [])
        present = {row["parameter"] for row in parameters}

        suggestions = SuggestionSet()

        # 1. Key findings - the actual extracted parameters + findings
        for row in parameters:
            suggestions.key_findings.append(
                f"{row['label']}: {row['display_value']}"
                + (f" {row['unit']}" if row.get("unit") and not str(row['display_value']).endswith(str(row['unit'])) else "")
            )
        for finding in findings:
            if finding.get("parameter") == "impression":
                suggestions.key_findings.append(finding["finding"])
        if not suggestions.key_findings:
            suggestions.key_findings.append(
                "No structured cardiac values could be identified in the uploaded document.")

        # 2. Items for professional review (review or worse)
        for finding in findings:
            if finding["severity"] in ("review", "important_review", "urgent"):
                suggestions.items_for_professional_review.append(
                    f"{finding['finding']} - {finding['reason']}"
                )

        # 3. Suggested follow-up discussion (only for PRESENT parameters)
        for parameter in sorted(present):
            if parameter in FOLLOW_UP_PROMPTS:
                suggestions.follow_up_discussion.append(FOLLOW_UP_PROMPTS[parameter])

        # 4. Monitoring suggestions (only for PRESENT parameters)
        for parameter in sorted(present):
            if parameter in MONITORING_PROMPTS:
                suggestions.monitoring_suggestions.append(MONITORING_PROMPTS[parameter])
        if extracted.get("impression"):
            suggestions.monitoring_suggestions.append(
                "Keep this report with your health records so future comparisons use real history.")

        # 5. Questions to ask a doctor
        suggestions.questions_to_ask = list(BASE_QUESTIONS)
        for parameter in sorted(present):
            if parameter in FOLLOW_UP_PROMPTS and parameter in ("ejection_fraction", "troponin", "rhythm"):
                suggestions.questions_to_ask.insert(0, FOLLOW_UP_PROMPTS[parameter])
        suggestions.questions_to_ask = suggestions.questions_to_ask[:6]

        # 6. Report comparison - ONLY from supplied real comparison data
        if comparison and comparison.get("changes"):
            for change in comparison["changes"]:
                suggestions.comparison_notes.append(
                    f"{change['label']}: previous {change['previous']} {change['unit']}, "
                    f"current {change['current']} {change['unit']} "
                    f"(change {change['change']:+g} {change['unit']})."
                )
            suggestions.comparison_notes.append(
                "The clinical meaning of any change should be discussed with your "
                "healthcare professional; MediMind does not label changes as "
                "improving or worsening on its own.")
            suggestions.comparison = comparison
        else:
            suggestions.comparison_notes.append(
                "No previous cardiac reports available for comparison.")

        # 7. Emergency warning - only when justified by rule severity
        if analysis.get("overall_flag") == FLAG_URGENT:
            suggestions.emergency_warnings.append(EMERGENCY_WORDING)

        return suggestions


__all__ = [
    "CardiacReportAnalyzer",
    "COMPARABLE_FIELDS",
    "EXPECTED_FIELDS",
    "FIELD_LABELS",
    "EXPLANATIONS",
    "DISCLAIMER_GENERAL",
    "SEVERITY_INFORMATION",
    "ACTION_DISCUSS",
    "ACTION_TIMELY",
    "FLAG_IMPORTANT_REVIEW",
    "FLAG_NORMAL_INFORMATION",
    "FLAG_REVIEW",
    "FLAG_URGENT",
    "Finding",
    "SuggestionSet",
]
