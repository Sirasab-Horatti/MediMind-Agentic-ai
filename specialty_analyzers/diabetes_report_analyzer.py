"""
MediMind 8.5 - diabetes report analyzer (second implemented specialty).

Reuses the EXACT interface of ``CardiacReportAnalyzer`` (spec section 3):
``supports`` / ``extract`` / ``analyze`` / ``explain`` /
``generate_suggestions``. No parallel pipeline is created - the upload
route, report storage, 8.0 structured persistence (report_observations /
clinical_measurements), comparison, alerts, timeline and doctor review
all work unchanged through the existing specialty registry.

Diabetes fields parsed (spec section 5):

  GLYCEMIC : HbA1c, fasting glucose, random glucose, post-meal glucose,
             urine glucose, urine ketones, insulin
  LABS     : total cholesterol, LDL, HDL, triglycerides
  VITALS   : blood pressure (when explicitly reported)

Safety rules enforced here (mirroring the cardiac analyzer):
  * a field exists in the output ONLY when its text appears in the report
  * the ORIGINAL value/unit/reference text is preserved verbatim
  * a bare "Glucose" line is recorded as generic glucose - it is NOT
    promoted to fasting/post-meal without the report saying so
  * mmol/L results are recorded but NEVER converted or thresholded
  * the physician impression is kept separate and attributed to the
    source document - MediMind never rewrites it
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
from medical_rules.diabetes_rules import (
    FASTING_MARKERS,
    INSULIN_MARKERS,
    POST_MEAL_MARKERS,
    RANDOM_MARKERS,
    URINE_GLUCOSE_MARKERS,
    URINE_KETONE_MARKERS,
    evaluate_diabetes_report,
    source_attribution,
)
from specialty_analyzers.document_extraction import extract_impression

# ----------------------------------------------------------------------
# Field metadata (spec sections 5/10/11 - codes match clinical_parameters)
# ----------------------------------------------------------------------

FIELD_LABELS = {
    "hba1c": "HbA1c",
    "fasting_glucose": "Fasting glucose",
    "random_glucose": "Random glucose",
    "post_meal_glucose": "Post-meal glucose",
    "glucose_mg_dl": "Glucose",
    "insulin": "Insulin",
    "urine_glucose": "Urine glucose",
    "urine_ketones": "Urine ketones",
    "total_cholesterol_mg_dl": "Total cholesterol",
    "ldl_mg_dl": "LDL cholesterol",
    "hdl_mg_dl": "HDL cholesterol",
    "triglycerides_mg_dl": "Triglycerides",
    "systolic_bp": "Systolic blood pressure",
    "diastolic_bp": "Diastolic blood pressure",
}

# Standard fields the UI lists even when absent (value: unavailable)
EXPECTED_FIELDS = list(FIELD_LABELS.keys())

EXPLANATIONS = {
    "hba1c": "HbA1c reflects your average blood sugar over roughly the past two to three months, because glucose attaches to hemoglobin in red blood cells over their lifespan.",
    "fasting_glucose": "Fasting glucose is the sugar level in your blood after not eating for at least eight hours, usually measured in the morning.",
    "random_glucose": "Random glucose is the sugar level in your blood at whatever time the sample was taken, regardless of your last meal.",
    "post_meal_glucose": "Post-meal (post-prandial) glucose is measured after eating - commonly two hours after a meal - and shows how your body handles a glucose rise.",
    "glucose_mg_dl": "Glucose is the amount of sugar present in your blood.",
    "insulin": "Insulin is the hormone that moves glucose from your blood into your cells; insulin assays vary between laboratories.",
    "urine_glucose": "Urine glucose means glucose spilled into the urine, which can happen when blood sugar is higher than the kidneys' threshold.",
    "urine_ketones": "Ketones are acids the body makes when it burns fat instead of glucose for energy; laboratories check urine for them because higher levels need prompt professional attention.",
    "total_cholesterol_mg_dl": "Total cholesterol is the overall amount of cholesterol in your blood.",
    "ldl_mg_dl": "LDL cholesterol is often called 'bad' cholesterol; higher levels are associated with fatty build-up inside arteries.",
    "hdl_mg_dl": "HDL cholesterol is often called 'good' cholesterol; it helps carry cholesterol away from the arteries.",
    "triglycerides_mg_dl": "Triglycerides are a type of fat found in the blood; levels are often higher in insulin resistance.",
    "systolic_bp": "Systolic blood pressure is the pressure in your arteries when the heart beats.",
    "diastolic_bp": "Diastolic blood pressure is the pressure in your arteries between heartbeats.",
    "impression": "This is the interpreting physician's own conclusion from the source document.",
}

# Fields compared across reports (longitudinal comparison, real data only)
COMPARABLE_FIELDS = {
    "hba1c": {"unit": "%"},
    "fasting_glucose": {"unit": "mg/dL"},
    "random_glucose": {"unit": "mg/dL"},
    "post_meal_glucose": {"unit": "mg/dL"},
    "glucose_mg_dl": {"unit": "mg/dL"},
    "total_cholesterol_mg_dl": {"unit": "mg/dL"},
    "ldl_mg_dl": {"unit": "mg/dL"},
    "hdl_mg_dl": {"unit": "mg/dL"},
    "triglycerides_mg_dl": {"unit": "mg/dL"},
    "systolic_bp": {"unit": "mmHg"},
    "diastolic_bp": {"unit": "mmHg"},
}

# Parameter-specific follow-up discussion prompts (discussion prompts ONLY)
FOLLOW_UP_PROMPTS = {
    "hba1c": "Ask your doctor how your reported HbA1c fits your overall glucose management plan and how often it should be repeated.",
    "fasting_glucose": "Ask your doctor whether the reported fasting glucose needs follow-up testing such as an HbA1c.",
    "random_glucose": "Ask your doctor how the reported random glucose should be interpreted alongside your other results.",
    "post_meal_glucose": "Ask your doctor what your reported post-meal glucose means for your meal-time management.",
    "glucose_mg_dl": "Ask your doctor whether the reported glucose value needs further testing.",
    "insulin": "Ask your doctor to explain the reported insulin result together with your glucose values.",
    "urine_glucose": "Ask your doctor what the reported urine glucose finding means in your situation.",
    "urine_ketones": "Ask your doctor promptly about the reported urine ketones finding.",
    "ldl_mg_dl": "Ask your doctor how your reported LDL level fits your overall cardiovascular risk profile.",
    "hdl_mg_dl": "Ask your doctor how the reported HDL level fits your overall profile.",
    "total_cholesterol_mg_dl": "Ask your doctor to interpret the reported cholesterol level together with your other results.",
    "triglycerides_mg_dl": "Ask your doctor how the reported triglyceride level fits your overall profile.",
    "systolic_bp": "Ask your doctor how this reported blood pressure reading should be followed up.",
}

MONITORING_PROMPTS = {
    "hba1c": "HbA1c is typically repeated at intervals your doctor sets - ask how often is appropriate for you.",
    "fasting_glucose": "If home blood-glucose checks have been advised by a healthcare professional, record them in Monitoring to build a real history.",
    "random_glucose": "If home blood-glucose checks have been advised by a healthcare professional, record them in Monitoring.",
    "post_meal_glucose": "If post-meal checks have been advised by a healthcare professional, record them in Monitoring.",
    "glucose_mg_dl": "If blood-glucose checks have been advised by a healthcare professional, record them in Monitoring.",
    "systolic_bp": "If home blood-pressure checks have been advised by a healthcare professional, record them in Monitoring.",
}

BASE_QUESTIONS = [
    "Can you explain the findings in this report in simple terms?",
    "Do any of these results need a follow-up test or visit?",
    "How do these results relate to my symptoms and history?",
]

# ----------------------------------------------------------------------
# Parsing helpers (mirroring the cardiac analyzer's approach)
# ----------------------------------------------------------------------

_NUM = r"(\d+(?:\.\d+)?)"

_UNIT_PATTERNS = r"(mg/dl|mg/dL|mg %|mmol/L|mmol/l|µU/mL|uU/mL|mIU/L|IU/L|mmHg|mm Hg|%)"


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
    match = re.search(
        r"\b(?:ref(?:erence)?(?:\s*range)?)\s*[:\-]?\s*"
        r"([<>]?\s*\d+(?:\.\d+)?\s*(?:[-–—]|to)\s*\d+(?:\.\d+)?|[<>]\s*\d+(?:\.\d+)?)",
        line,
        re.IGNORECASE,
    )
    return match.group(1).strip() if match else None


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


def _matches_any(line: str, markers: tuple[str, ...]) -> bool:
    return any(re.search(rf"\b{re.escape(marker)}", line, re.IGNORECASE) for marker in markers)


# Ordered so specific glucose variants beat generic (first match wins)
_LINE_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("hba1c", re.compile(
        rf"\b(?:hba1c|hb\s*a\s*1\s*c|glycated\s*haemoglobin|glycated\s*hemoglobin|glycosylated\s*haemoglobin)\b[^\d%]*?(\d{{1,2}}(?:\.\d+)?)\s*(%)?", re.I)),
    ("post_meal_glucose", re.compile(
        rf"\b(?:post[\s\-]?prandial|pp[\s\-]*(?:blood\s*)?(?:sugar|glucose))\b[^\d\-]*{_NUM}\s*(mg/dl|mmol/L)?", re.I)),
    ("fasting_glucose", re.compile(
        rf"\b(?:fasting[\s\-]*(?:blood\s*)?(?:sugar|plasma\s*glucose|glucose)|fbs|fpg)\b[^\d\-]*{_NUM}\s*(mg/dl|mmol/L)?", re.I)),
    ("random_glucose", re.compile(
        rf"\b(?:random[\s\-]*(?:blood\s*)?(?:sugar|glucose)|rbs)\b[^\d\-]*{_NUM}\s*(mg/dl|mmol/L)?", re.I)),
    ("urine_glucose", re.compile(
        r"\burine\s*(?:sugar|glucose)\b\s*[:\-]?\s*([^\(\n]{1,28}?)(?:\s*\(|$)", re.I)),
    ("urine_ketones", re.compile(
        r"\burine\s*(?:ketone(?:s)?|ketone\s*bodies)\b\s*[:\-]?\s*([^\(\n]{1,28}?)(?:\s*\(|$)", re.I)),
    ("insulin", re.compile(
        rf"\b(?:fasting|serum)?\s*insulin\b[^\d\-]*{_NUM}\s*(µU/mL|uU/mL|mIU/L|IU/L)?", re.I)),
    ("ldl_mg_dl", re.compile(
        rf"\bldl(?:[\s\-]*c(?:holesterol)?)?\b[^\d\-]*{_NUM}\s*(mg/dl|mmol/L)?", re.I)),
    ("hdl_mg_dl", re.compile(
        rf"\bhdl(?:[\s\-]*c(?:holesterol)?)?\b[^\d\-]*{_NUM}\s*(mg/dl|mmol/L)?", re.I)),
    ("total_cholesterol_mg_dl", re.compile(
        rf"\b(?:total|serum)\s*cholesterol\b[^\d\-]*{_NUM}\s*(mg/dl|mmol/L)?", re.I)),
    ("triglycerides_mg_dl", re.compile(
        rf"\b(?:triglycerides|triglyceride)\b[^\d\-]*{_NUM}\s*(mg/dl|mmol/L)?", re.I)),
    ("glucose_mg_dl", re.compile(
        rf"\b(?:blood\s*sugar|plasma\s*glucose|blood\s*glucose|glucose)\b[^\d\-]*{_NUM}\s*(mg/dl|mmol/L)?", re.I)),
]


def _extract_numeric_fields(lines: list[str]) -> list[dict]:
    """Scan lines for labeled numeric/descriptive parameters."""
    rows: list[dict] = []
    section = _SectionState()
    matched_params: dict[int, dict] = {}

    for index, raw_line in enumerate(lines):
        line = raw_line.strip()
        if not line:
            continue
        lowered = line.lower()
        # Track coarse document sections for source attribution
        if re.search(r"\b(hba1c|glyc(?:os|at)ed\s*h(?:a)?emoglobin)\b", lowered) and len(line) < 60:
            section.name = "GLYCEMIC"
        elif re.search(r"\b(urine|urinalysis)\b", lowered) and len(line) < 60:
            section.name = "URINE"
        elif re.search(r"\b(lab|laboratory|biochemistry|lipid profile|chemistry|glucose)\b", lowered) and len(line) < 60:
            section.name = "LABS"

        if "base64" in lowered or len(line) > 220:
            continue  # skip base64-ish/long prose lines

        for parameter, pattern in _LINE_PATTERNS:
            if parameter in matched_params and matched_params[parameter]["line"] >= index - 6:
                continue  # already matched nearby (repeated value lines)
            match = pattern.search(line)
            if not match:
                continue

            if parameter in ("urine_glucose", "urine_ketones"):
                # Descriptive results: "Urine ketones: Positive (+2)"
                display = match.group(1).strip().rstrip(".,;")
                if not display:
                    continue
                row = _row(parameter, None, display, None,
                           _ref_range_fragment(line), index + 1, section.name, 0.8)
            else:
                raw_value = match.group(1).replace(" ", "").lstrip("<")
                try:
                    numeric = float(raw_value)
                except ValueError:
                    continue
                unit = (match.group(2) if match.lastindex and match.lastindex >= 2 and match.group(2)
                        else None)
                if parameter == "hba1c" and unit is None:
                    unit = "%"
                unit = unit or _unit_fragment(line)
                row = _row(parameter, numeric, raw_value, unit,
                           _ref_range_fragment(line), index + 1, section.name,
                           0.95 if re.search(r"[:\-]", line) else 0.8)

            # Duplicate-value guard: same parameter+value re-matched nearby
            if any(
                existing["display_value"] == row["display_value"]
                and existing["source_section"] == section.name
                for existing in rows
                if existing["parameter"] == parameter
            ):
                continue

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
        if rows and rows[-1]["source_section"] == section_index(index, lines) and \
                rows[-1]["display_value"] == f"{systolic}/{diastolic}":
            continue  # same reading matched twice
        rows.append(_row("systolic_bp", systolic, f"{systolic}/{diastolic}", unit,
                         _ref_range_fragment(line), index + 1, section_index(index, lines), 0.85))
        rows.append(_row("diastolic_bp", diastolic, f"{systolic}/{diastolic}", unit,
                         _ref_range_fragment(line), index + 1, section_index(index, lines), 0.85))
    return rows


def section_index(index: int, lines: list[str]) -> str:
    """Coarse section name for the line at ``index`` (BP helper)."""
    for lookback in range(index, max(index - 12, -1), -1):
        if lookback < 0 or lookback >= len(lines):
            continue
        lowered = (lines[lookback] or "").strip().lower()
        if re.search(r"\b(lab|laboratory|biochemistry|chemistry|lipid profile)\b", lowered) and len(lowered) < 60:
            return "LABS"
    return "OTHER"


def _promote_glucose_variants(rows: list[dict], lines: list[str]) -> None:
    """§5: promote generic glucose rows ONLY when the line names the variant.

    A bare 'Glucose: 110 mg/dL' stays generic; 'Fasting glucose' /
    'RBS' / 'PP sugar' wording on the same line upgrades the row.
    """
    for row in rows:
        if row.get("parameter") != "glucose_mg_dl":
            continue
        line_no = (row.get("location") or {}).get("line")
        if not line_no or line_no - 1 >= len(lines):
            continue
        line = lines[line_no - 1] if line_no - 1 >= 0 else ""
        if _matches_any(line, POST_MEAL_MARKERS):
            row["parameter"] = "post_meal_glucose"
            row["label"] = FIELD_LABELS["post_meal_glucose"]
        elif _matches_any(line, FASTING_MARKERS):
            row["parameter"] = "fasting_glucose"
            row["label"] = FIELD_LABELS["fasting_glucose"]
        elif _matches_any(line, RANDOM_MARKERS):
            row["parameter"] = "random_glucose"
            row["label"] = FIELD_LABELS["random_glucose"]


# ----------------------------------------------------------------------
# The analyzer (spec section 3: same interface as Cardiac)
# ----------------------------------------------------------------------

class DiabetesReportAnalyzer:
    """Fully implemented SpecialtyReportAnalyzer for DIABETES reports."""

    report_type = "DIABETES"
    display_name = "Diabetology"

    # -- interface -----------------------------------------------------

    def supports(self, report_type: str) -> bool:
        return report_type == self.report_type

    def extract(self, text: str, file_type: str = "text/plain") -> dict:
        """Extract structured diabetes fields from document text.

        Only fields actually present are filled; everything else is
        reported as unavailable - never invented.
        """
        lines = text.splitlines() if text else []
        numeric_rows = _extract_numeric_fields(lines)
        numeric_rows.extend(_extract_blood_pressure(lines))

        # De-duplicate (BP adds two rows per reading)
        parameter_rows: list[dict] = []
        seen: set[str] = set()
        for row in numeric_rows:
            parameter = row["parameter"]
            if parameter in ("systolic_bp", "diastolic_bp"):
                if parameter in seen:
                    continue
                seen.add(parameter)
                parameter_rows.append(row)
                continue
            if parameter in seen:
                continue
            seen.add(parameter)
            parameter_rows.append(row)

        _promote_glucose_variants(parameter_rows, lines)

        # Stable, report-like order
        order = {name: idx for idx, name in enumerate(
            ["hba1c", "fasting_glucose", "random_glucose", "post_meal_glucose",
             "glucose_mg_dl", "insulin", "urine_glucose", "urine_ketones",
             "total_cholesterol_mg_dl", "ldl_mg_dl", "hdl_mg_dl",
             "triglycerides_mg_dl", "systolic_bp", "diastolic_bp"])}
        parameter_rows.sort(key=lambda r: order.get(r["parameter"], 99))

        impression = extract_impression(text)

        availability = {
            field: ("present" if field in seen else NOT_AVAILABLE_TEXT)
            for field in EXPECTED_FIELDS
        }

        extracted: dict = {
            "report_type": self.report_type,
            "available": True,
            "analyzer": "DiabetesReportAnalyzer",
            "parameters": parameter_rows,
            "field_availability": availability,
            "extracted_count": len(parameter_rows),
        }
        if impression:
            extracted["impression"] = impression["text"]
            extracted["impression_section"] = impression["section"]
        return extracted

    def analyze(self, extracted: dict) -> dict:
        """Run the source-attributed diabetes rules engine."""
        result = evaluate_diabetes_report(extracted)
        return {
            "findings": [f.to_dict() for f in result.findings],
            "overall_flag": result.overall_flag,
            "flag_wording": self.flag_wording(result.overall_flag),
        }

    @staticmethod
    def flag_wording(flag: str) -> str:
        """Conservative, non-diagnostic flag wording."""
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

        if extracted.get("impression"):
            rows.append({
                "parameter": "impression",
                "label": "Physician impression (source document)",
                "reported_value": extracted["impression"],
                "unit": None,
                "reference_range": None,
                "status": "Reported by the source document",
                "explanation": EXPLANATIONS["impression"],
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
                "No structured diabetes values could be identified in the uploaded document.")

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
        if "hba1c" in present:
            suggestions.questions_to_ask.insert(
                0, "How often should my HbA1c be checked, and what target is appropriate for me?")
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
                "No previous diabetes reports available for comparison.")

        # 7. Emergency warning - only when justified by rule severity
        if analysis.get("overall_flag") == FLAG_URGENT:
            suggestions.emergency_warnings.append(EMERGENCY_WORDING)

        return suggestions


__all__ = [
    "DiabetesReportAnalyzer",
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
