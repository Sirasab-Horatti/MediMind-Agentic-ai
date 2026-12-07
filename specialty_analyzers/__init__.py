"""
MediMind 6.0 - specialized report analyzers.

Extensible specialty architecture (spec sections 25/26):

    SpecialtyReportAnalyzer      <- interface every specialty implements
        CardiacReportAnalyzer    <- FULLY implemented
        DiabetesReportAnalyzer   <- FULLY implemented (8.5)
        (Renal/Liver/CBC analyzers are future work; the registry
         returns None for them and the system honestly reports
         "Specialized analysis for this report type is not yet available.")

Analyzers receive the cleaned document text + metadata and produce:

  * ``extract()``             -> structured, source-faithful parameters
  * ``analyze()``             -> rule findings + overall risk flag
  * ``explain()``             -> plain-language per-parameter explanations
  * ``generate_suggestions()``-> the seven decision-support sections

Every analyzer only reports values ACTUALLY present in the document.
When a value is absent it is marked unavailable - never invented.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from backend.database.tables import (
    REPORT_TYPE_CARDIAC,
    REPORT_TYPE_CBC,
    REPORT_TYPE_DIABETES,
    REPORT_TYPE_GENERAL_LAB,
    REPORT_TYPE_LIVER,
    REPORT_TYPE_RENAL,
    SUPPORTED_REPORT_TYPES,
)
from medical_rules.base_rules import (
    DISCLAIMER_GENERAL,
    FLAG_NORMAL_INFORMATION,
    NOT_AVAILABLE_TEXT,
    SuggestionSet,
)

SPECIALTY_UNAVAILABLE_MESSAGE = (
    "Specialized analysis for this report type is not yet available. "
    "The document is stored securely and was classified, but MediMind does "
    "not yet provide specialized interpretation for it. You can still "
    "download the original report and share it with your healthcare "
    "professional."
)

# Report types with an implemented analyzer
IMPLEMENTED_SPECIALTIES = (REPORT_TYPE_CARDIAC, REPORT_TYPE_DIABETES)


class SpecialtyReportAnalyzer(ABC):
    """Interface every specialty report analyzer must implement.

    Future specialties (Diabetes, Renal, Liver, CBC, Thyroid, ...) plug in
    by subclassing and registering themselves in ``specialty_registry`` -
    no other part of the system changes.
    """

    #: Report type constant this analyzer handles (e.g. REPORT_TYPE_CARDIAC)
    report_type: str = ""
    #: Human-readable specialty name for the UI
    display_name: str = ""

    @abstractmethod
    def supports(self, report_type: str) -> bool:
        """True when this analyzer handles the given report type."""

    @abstractmethod
    def extract(self, text: str, file_type: str) -> dict:
        """Extract structured, source-faithful fields from document text.

        Must contain ``{"parameters": [...], "impression": ...}`` plus
        whatever specialty-specific sections are appropriate. Values not
        present in the document are marked unavailable - never guessed.
        """

    @abstractmethod
    def analyze(self, extracted: dict) -> dict:
        """Run the specialty rules engine over the extraction.

        Returns ``{"findings": [...], "overall_flag": ...}`` using the
        conservative risk-flag vocabulary.
        """

    @abstractmethod
    def explain(self, extracted: dict) -> list[dict]:
        """Plain-language explanation rows for the Report Explanation UI."""

    @abstractmethod
    def generate_suggestions(self, extracted: dict, analysis: dict,
                             comparison: dict | None = None) -> SuggestionSet:
        """Build the seven decision-support sections from REAL data only."""


def unavailable_specialty_result(report_type: str) -> dict:
    """Standard honest payload for specialties without an analyzer yet."""
    return {
        "available": False,
        "message": SPECIALTY_UNAVAILABLE_MESSAGE,
        "report_type": report_type,
    }


class _UnavailableAnalyzerStub:
    """Placeholder so the UI can explain WHY no analysis exists."""

    report_type = ""
    display_name = ""

    def supports(self, report_type: str) -> bool:  # pragma: no cover - trivial
        return False


def get_specialty_analyzer(report_type: str) -> SpecialtyReportAnalyzer | None:
    """Registry lookup. Returns the analyzer for IMPLEMENTED specialties,
    otherwise None (callers use ``unavailable_specialty_result``)."""
    if report_type == REPORT_TYPE_CARDIAC:
        from specialty_analyzers.cardiac_report_analyzer import CardiacReportAnalyzer
        return CardiacReportAnalyzer()
    if report_type == REPORT_TYPE_DIABETES:
        from specialty_analyzers.diabetes_report_analyzer import DiabetesReportAnalyzer
        return DiabetesReportAnalyzer()
    # Future: RENAL / LIVER / CBC / THYROID / GENERAL_LAB ...
    return None


def specialty_status(report_type: str) -> dict:
    """UI-facing capability description for one report type."""
    analyzer = get_specialty_analyzer(report_type)
    if analyzer is not None:
        return {"available": True, "report_type": report_type,
                "display_name": analyzer.display_name}
    return unavailable_specialty_result(report_type)


__all__ = [
    "DISCLAIMER_GENERAL",
    "FLAG_NORMAL_INFORMATION",
    "NOT_AVAILABLE_TEXT",
    "SPECIALTY_UNAVAILABLE_MESSAGE",
    "IMPLEMENTED_SPECIALTIES",
    "REPORT_TYPE_CARDIAC",
    "REPORT_TYPE_CBC",
    "REPORT_TYPE_DIABETES",
    "REPORT_TYPE_GENERAL_LAB",
    "REPORT_TYPE_LIVER",
    "REPORT_TYPE_RENAL",
    "SUPPORTED_REPORT_TYPES",
    "SpecialtyReportAnalyzer",
    "SuggestionSet",
    "get_specialty_analyzer",
    "specialty_status",
    "unavailable_specialty_result",
]
