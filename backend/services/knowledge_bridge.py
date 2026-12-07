"""
MediMind 7.0 - knowledge bridge: the unified Q&A orchestrator.

Connects the AI Gateway, the controlled knowledge layer, the controlled
report-QA service and the cardiac analyzer into one evidence-grounded
answer pipeline used by BOTH typed and voice questions (spec section 1):

    Question (text or voice transcript)
      -> multilingual intent understanding (11 languages)
      -> report-aware routing (authorized data only)
      -> evidence retrieval (curated sources only)
      -> composed answer (value + meaning + evidence + discuss)
      -> provenance label + evidence citations + disclaimer
      -> Text+voice display / TTS

Safety:
  * patient-specific answers require a stored, owned report
  * values/units/reference ranges are never altered
  * fallback composes from local engines only - never invented
  * every answer carries a provenance label (spec section 12)
"""

from __future__ import annotations

import json
import re

from sqlalchemy.orm import Session

from backend.database.tables import MedicalReport, User
from backend.utils import audit
from medical_knowledge.knowledge_service import (
    EDUCATION_DISCLAIMER,
    EvidenceFormatter,
    knowledge_service,
)

# ----------------------------------------------------------------------
# Provenance labels (spec section 12) - the ONLY labels the UI shows
# ----------------------------------------------------------------------

SOURCE_AI_ASSISTANT = "AI Assistant"
SOURCE_STRUCTURED = "Structured MediMind Assistant"
SOURCE_EVIDENCE_ANSWER = "Medical Evidence Answer"
SOURCE_CARDIAC_ANALYZER = "Cardiac Report Analyzer"
SOURCE_PATIENT_REPORT = "Patient Report Analysis"
SOURCE_ML_ASSESSMENT = "ML Assessment"
SOURCE_DOCTOR_REVIEW = "Doctor Review"

# ----------------------------------------------------------------------
# Multilingual question-intent patterns (7.0).
#
# The 5.0 phrase dictionaries translate SYMPTOMS; report questions need
# their own question-word patterns. These are intentionally narrow and
# conservative: unknown languages fall back to English intent logic.
# ----------------------------------------------------------------------

_REPORT_Q_PATTERNS: dict[str, list[str]] = {
    "en": [r"\breport\b", r"\bmy (cardiac|heart)\b", r"\bfinding"],
    "hi": [r"\bरिपोर्ट\b", r"\bरिपोर्ट में\b", r"मेरी रिपोर्ट"],
    "kn": [r"ವರದಿ", r"ನನ್ನ ವರದಿ"],
    "te": [r"నివేదిక", r"నా నివేదిక"],
    "ta": [r"அறிக்கை", r"என் அறிக்கை"],
    "ml": [r"റിപ്പോർട്ട്", r"എന്റെ റിപ്പോർട്ട്"],
    "mr": [r"अहवाल", r"माझा अहवाल"],
    "bn": [r"রিপোর্ট", r"আমার রিপোর্ট"],
    "gu": [r"અહેવાલ", r"મારો અહેવાલ"],
    "pa": [r"ਰਿਪੋਰਟ", r"ਮੇਰੀ ਰਿਪੋਰਟ"],
    "ur": [r"رپورٹ", r"میری رپورٹ"],
}

_TERM_Q_PATTERNS: dict[str, list[str]] = {
    "en": [r"\bwhat (is|does|means?)\b", r"\bexplain\b", r"\bmeaning of\b"],
    "hi": [r"क्या है", r"का मतलब", r"समझाइए"],
    "kn": [r"ಎಂದರೇನು", r"ವಿವರಿಸಿ"],
    "te": [r"అంటే ఏమిటి", r"వివరించండి"],
    "ta": [r"என்றால் என்ன", r"விளக்குங்கள்"],
    "ml": [r"എന്നാണ് അർത്ഥമാക്കുന്നത്", r"വിശദീകരിക്കൂ"],
    "mr": [r"म्हणजे काय", r"स्पष्ट करा"],
    "bn": [r"কী", r"ব্যাখ্যা করুন"],
    "gu": [r"એટલે શું", r"સમજાવો"],
    "pa": [r"ਕੀ ਹੈ", r"ਸਮਝਾਓ"],
    "ur": [r"کیا ہے", r"وضاحت کریں"],
}

# MediMind 9.0 (§32/§45): "Why is MediMind suggesting...?" / "What are the
# possible causes?" - these must return the SAME structured recommendation
# + evidence the text interface produced, never a fresh LLM invention.
_WHY_Q_PATTERNS: dict[str, list[str]] = {
    "en": [r"\bwhy\b", r"\bpossible causes\b", r"\bwhat could cause\b",
           r"\bwhy did you (flag|suggest|say)\b"],
    "hi": [r"क्यों", r"संभावित कारण", r"कारण क्या"],
    "kn": [r"ಏಕೆ", r"ಸಾಧ್ಯವಿರುವ ಕಾರಣ"],
    "te": [r"ఎందుకు", r"సంభావ్య కారణాలు"],
    "ta": [r"ஏன்", r"சாத்தியமான காரணங்கள்"],
    "ml": [r"എന്തുകൊണ്ട്", r"സാധ്യമായ കാരണങ്ങൾ"],
    "mr": [r"का", r"शक्य कारणे"],
    "bn": [r"কেন", r"সম্ভাব্য কারণ"],
    "gu": [r"કેમ", r"શક્ય કારણો"],
    "pa": [r"ਕਿਉਂ", r"ਸੰਭਾਵਿਤ ਕਾਰਨ"],
    "ur": [r"کیوں", r"ممکنہ وجوہات"],
}

# Term aliases in local scripts -> canonical parameter keys (conservative
# coverage: the 7 most-asked-about cardiac terms per language)
_TERM_ALIASES_I18N: dict[str, dict[str, str]] = {
    "kn": {"ಇಜೆಕ್ಷನ್ ಫ್ರಾಕ್ಷನ್": "ejection_fraction", "ಇಜೆಕ್ಷನ್": "ejection_fraction",
           "ಕ್ಯುಟಿಸಿ": "qtc_ms", "ಎಲ್ಡಿಎಲ್": "ldl_mg_dl", "ಎಚ್ಡಿಎಲ್": "hdl_mg_dl"},
    "hi": {"इजेक्शन फ्रेक्शन": "ejection_fraction", "इजेक्शन": "ejection_fraction",
           "क्यूटीसी": "qtc_ms", "एलडीएल": "ldl_mg_dl", "एचडीएल": "hdl_mg_dl"},
    "te": {"ఇజెక్షన్ ఫ్రాక్షన్": "ejection_fraction", "క్యూటీసి": "qtc_ms",
           "ఎల్డిఎల్": "ldl_mg_dl", "ఎచ్డిఎల్": "hdl_mg_dl"},
    "ta": {"இஜெக்ஷன் பிராக்ஷன்": "ejection_fraction", "கியுடிசி": "qtc_ms",
           "எல்டிஎல்": "ldl_mg_dl", "எச்டிஎல்": "hdl_mg_dl"},
    "ml": {"ഇജക്ഷൻ ഫ്രാക്ഷൻ": "ejection_fraction", "ക്യുടിസി": "qtc_ms",
           "എൽഡിഎൽ": "ldl_mg_dl", "എച്ച്ഡിഎൽ": "hdl_mg_dl"},
}

# English aliases imported from the 6.0 report-QA module (single truth)
from backend.services.report_qa import TERM_ALIASES  # noqa: E402

QUESTION_DISCLAIMER = (
    "This is AI-generated decision support with cited sources - not a medical "
    "diagnosis. Please discuss your results with a qualified healthcare professional."
)


# ----------------------------------------------------------------------
# Language helpers (conservative; reuse 5.0 script detection)
# ----------------------------------------------------------------------

def detect_question_language(text: str, declared: str | None) -> str:
    """Use the declared language when plausible; otherwise detect."""
    if declared and declared != "auto" and len(declared) <= 8:
        return declared
    from nlp.language_service import detect_language

    return detect_language(text or "")


def _matches_any(text: str, patterns: list[str]) -> bool:
    return any(re.search(pattern, text, re.IGNORECASE) for pattern in patterns)


def _all_patterns(lang: str, table: dict[str, list[str]]) -> list[str]:
    """Patterns for the language + English always (bilingual users)."""
    return list(table.get("en", [])) + list(table.get(lang, []))


def understand_question(question: str, declared_language: str | None = None) -> dict:
    """Conservative multilingual intent + term detection (§8)."""
    language = detect_question_language(question, declared_language)
    lowered = (question or "").lower()

    is_report_question = _matches_any(lowered, _all_patterns(language, _REPORT_Q_PATTERNS))
    is_term_question = _matches_any(lowered, _all_patterns(language, _TERM_Q_PATTERNS))
    is_why_question = _matches_any(lowered, _all_patterns(language, _WHY_Q_PATTERNS))

    # Term detection: English aliases first, then the language's aliases
    parameter = None
    for alias, parameter_key in TERM_ALIASES.items():
        if re.search(rf"\b{re.escape(alias)}\b", lowered):
            parameter = parameter_key
            break
    if parameter is None:
        for alias, parameter_key in _TERM_ALIASES_I18N.get(language, {}).items():
            if alias in (question or ""):
                parameter = parameter_key
                break

    return {
        "language": language,
        "is_report_question": is_report_question,
        "is_term_question": is_term_question,
        "is_why_question": is_why_question,
        "parameter": parameter,
    }


# ----------------------------------------------------------------------
# Report-aware helpers (authorized data ONLY)
# ----------------------------------------------------------------------

def _load_authorized_report(db: Session, user: User | None,
                            report_id: int | None) -> MedicalReport | None:
    """Load the caller's OWN latest report (or the given one they own)."""
    if user is None:
        return None
    query = db.query(MedicalReport).filter(MedicalReport.user_id == user.id)
    if report_id:
        return query.filter(MedicalReport.id == report_id).first()
    return query.order_by(MedicalReport.uploaded_at.desc()).first()


def _report_summary_data(report: MedicalReport) -> dict:
    try:
        extracted = json.loads(report.extracted_data or "{}")
        analysis = json.loads(report.analysis_json or "{}")
    except (TypeError, ValueError):
        extracted, analysis = {}, {}
    return {"extracted": extracted, "analysis": analysis}


def _format_value(row: dict) -> str:
    value = row.get("display_value") or row.get("value") or ""
    unit = row.get("unit") or ""
    if unit and not str(value).endswith(unit):
        return f"{value} {unit}".strip()
    return str(value)


def _source_for_parameter(parameter: str) -> str | None:
    from medical_knowledge.knowledge_service import _PARAMETER_SOURCE

    return _PARAMETER_SOURCE.get(parameter)


# ----------------------------------------------------------------------
# The evidence-grounded answer pipeline
# ----------------------------------------------------------------------

def answer_question(db: Session, *, user: User | None, question: str,
                    report_id: int | None = None, language: str = "en") -> dict:
    """Produce one evidence-grounded answer (typed or voice transcript)."""
    understanding = understand_question(question, language)
    detected_language = understanding["language"]

    # ------------------------------------------------------------------
    # Path A - REPORT question: authorized report + evidence combined
    # (requires explicit report context in the question)
    # ------------------------------------------------------------------
    if understanding["is_report_question"]:
        from specialty_analyzers import IMPLEMENTED_SPECIALTIES
        report = _load_authorized_report(db, user, report_id)
        if report is not None and (
            report.report_type in IMPLEMENTED_SPECIALTIES and report.analysis_json
        ):
            return _answer_report_question(
                db, user=user, question=question, report=report,
                understanding=understanding,
            )
        if report is not None:
            return _non_cardiac_answer(report, understanding)
        if user is None:
            return _anonymous_guard(understanding)
        # Logged in but no report: honest, no fabrication
        return {
            "intent": "report_question",
            "answer": (
                "You have no medical reports uploaded yet, so I cannot answer "
                "questions about YOUR results. Open Medical Reports to upload one - "
                "I can still explain general medical terms in the meantime."
            ),
            "report_id": None,
            "source_label": SOURCE_STRUCTURED,
            "sources": [],
            "relevance": None,
            "why": "No report data exists to ground a patient-specific answer.",
            "disclaimer": QUESTION_DISCLAIMER,
            "language": detected_language,
        }

    # ------------------------------------------------------------------
    # Path A2 - WHY question (MediMind 9.0, §32/§45): "Why is MediMind
    # suggesting...?" / "What are the possible causes?" returns the SAME
    # structured recommendation + evidence the text interface used -
    # never a fresh LLM invention (§23).
    # ------------------------------------------------------------------
    if understanding["is_why_question"]:
        return _answer_why_question(db, user=user, understanding=understanding)

    # ------------------------------------------------------------------
    # Path B - TERM/education question: curated sources; personal value
    # added ONLY when the caller is authorized and has such a report
    # ------------------------------------------------------------------
    if understanding["parameter"] or understanding["is_term_question"]:
        return _answer_term_question(understanding, question, db=db, user=user)

    # ------------------------------------------------------------------
    # Path C - everything else: AI Gateway (primary or local engines)
    # ------------------------------------------------------------------
    return _gateway_answer(user=user, question=question, language=detected_language)


def _answer_why_question(db: Session, *, user: User | None,
                         understanding: dict) -> dict:
    """Explain the LATEST stored recommendation with its evidence chain.

    The explanation is composed FROM the persisted ClinicalRecommendation
    + RecommendationEvidence rows - the exact artifact the text interface
    produced - so text and voice answers cannot diverge (§32). Patients
    see only their own recommendations; doctors/admins may see the latest
    overall one (same visibility rules as the recommendation detail API).
    """
    from backend.database.tables import ClinicalRecommendation, RecommendationEvidence

    language = understanding["language"]
    query = db.query(ClinicalRecommendation)
    if user is not None and not user.is_admin and not user.is_doctor:
        query = query.filter(ClinicalRecommendation.user_id == user.id)
    recent = query.order_by(ClinicalRecommendation.created_at.desc()).limit(10).all()
    # Within the recent set, explain the SAFETY-MOST recommendation first
    # (an urgent flag outranks a monitoring note from the same batch).
    _PRIORITY = {"URGENT_CARE": 0, "PROFESSIONAL_REVIEW": 1,
                 "SPECIALIST_REFERRAL": 2, "TEST_DISCUSSION": 3,
                 "FOLLOW_UP": 4, "MONITORING": 5, "EDUCATIONAL": 6}
    latest = min(
        recent,
        key=lambda r: (_PRIORITY.get(r.recommendation_type, 9),),
        default=None,
    ) if recent else None

    if latest is None:
        return {
            "intent": "why_question",
            "answer": (
                "I have not generated any recommendations for you yet. Describe how "
                "you are feeling in the Symptom Checker and every suggestion will "
                "come with its reasoning and evidence."
            ),
            "recommendation_id": None,
            "evidence": [],
            "source_label": SOURCE_STRUCTURED,
            "sources": [],
            "relevance": None,
            "why": "No stored recommendation exists to explain - nothing is invented.",
            "disclaimer": QUESTION_DISCLAIMER,
            "language": language,
        }

    evidence_rows = (
        db.query(RecommendationEvidence)
        .filter(RecommendationEvidence.recommendation_id == latest.id)
        .all()
    )
    evidence = [
        {
            "evidence_type": row.evidence_type,
            "ref_key": row.ref_key,
            "reason": row.reason,
            "relevance": row.relevance,
        }
        for row in evidence_rows
    ]

    why_lines = [
        f"Your latest assessment suggested: {latest.title}.",
        f"Why it appeared: {latest.reason}",
    ]
    for item in evidence[:4]:
        label = (item.get("ref_key") or item.get("evidence_type") or "").replace("_", " ")
        why_lines.append(f"- {item.get('evidence_type')}: {label}"
                         + (f" - {item['reason']}" if item.get("reason") else ""))

    audit.record_audit(
        db, action=audit.ACTION_EVIDENCE_USED, user=user,
        resource_type="clinical_recommendation", resource_id=latest.id,
        metadata={"intent": "why_question", "evidence_count": len(evidence)},
    )

    return {
        "intent": "why_question",
        "answer": " ".join(why_lines[:2]) +
                  (" Reasons: " + "; ".join(why_lines[2:]) if len(why_lines) > 2 else ""),
        "recommendation_id": latest.id,
        "recommendation_type": latest.recommendation_type,
        "jurisdiction": latest.jurisdiction,
        "evidence": evidence,
        "source_label": SOURCE_STRUCTURED,
        "sources": [],
        "relevance": latest.confidence,
        "why": latest.reason,
        "disclaimer": QUESTION_DISCLAIMER,
        "language": language,
    }


# ----------------------------------------------------------------------
# Path A: report question (report data + evidence, separately labelled)
# ----------------------------------------------------------------------

def _answer_report_question(db: Session, *, user: User | None, question: str,
                            report: MedicalReport, understanding: dict) -> dict:
    from backend.services.report_qa import answer_report_question

    detected_language = understanding["language"]

    # 1. Controlled report answer (authorized data only)
    controlled = answer_report_question(
        db, user, question, report.id, detected_language
    )

    # 2. Evidence retrieval for the parameters involved
    parameters = _parameters_touched(question, controlled, report)
    citations = knowledge_service.citations_for_parameters(parameters)
    evidence_hits = knowledge_service.retrieve(
        question, parameters=parameters, top_k=2,
    )

    # 3. Compose: report facts + cited education (never blended silently)
    parts = [controlled["answer"]]
    if evidence_hits:
        parts.append(
            "\nMedical reference: " + evidence_hits[0]["text"]
        )

    all_sources = list(controlled.get("citations") or []) + citations
    formatter = EvidenceFormatter(knowledge_service)
    patient_value_used = bool(controlled.get("report_id"))

    audit.record_audit(
        db,
        action=audit.ACTION_MEDICAL_EVIDENCE_USED,
        user=user,
        resource_type="medical_report",
        resource_id=report.id,
        metadata={"evidence_count": len(all_sources), "parameters": parameters[:4]},
    )

    return {
        "intent": controlled.get("intent", "report_question"),
        "answer": "\n".join(parts),
        "report_id": report.id,
        "source_label": SOURCE_PATIENT_REPORT if patient_value_used else SOURCE_EVIDENCE_ANSWER,
        "sources": formatter.evidence_used(all_sources),
        "evidence_hits": evidence_hits,
        "relevance": evidence_hits[0]["relevance"] if evidence_hits else None,
        "why": formatter.why_this_answer(
            patient_value_used=patient_value_used, sources=all_sources,
        ),
        "disclaimer": controlled.get("disclaimer") or QUESTION_DISCLAIMER,
        "language": detected_language,
    }


def _parameters_touched(question: str, controlled: dict, report: MedicalReport) -> list[str]:
    """Which cardiac parameters the answer touches (drives citations)."""
    parameters: list[str] = []
    detected = understand_question(question, None).get("parameter")
    if detected:
        parameters.append(detected)
    try:
        extracted = json.loads(report.extracted_data or "{}")
    except (TypeError, ValueError):
        extracted = {}
    for row in (extracted.get("parameters") or [])[:6]:
        parameter = row.get("parameter")
        if parameter and parameter not in parameters:
            parameters.append(parameter)
    return parameters[:6]


def _non_cardiac_answer(report: MedicalReport, understanding: dict) -> dict:
    return {
        "intent": "report_question",
        "answer": (
            f"Your latest report ({report.report_type}) is stored securely. "
            "Specialized analysis for this report type is not yet available, so I can "
            "confirm only that it is stored - I will not guess at its contents."
        ),
        "report_id": report.id,
        "source_label": SOURCE_STRUCTURED,
        "sources": [],
        "relevance": None,
        "why": "No specialized analyzer exists for this report type yet (spec section 25).",
        "disclaimer": QUESTION_DISCLAIMER,
        "language": understanding["language"],
    }


def _anonymous_guard(understanding: dict) -> dict:
    return {
        "intent": "report_question",
        "answer": (
            "Please log in first - I can only discuss reports stored in your own account."
        ),
        "report_id": None,
        "source_label": SOURCE_STRUCTURED,
        "sources": [],
        "relevance": None,
        "disclaimer": QUESTION_DISCLAIMER,
        "language": understanding["language"],
    }


# ----------------------------------------------------------------------
# Path B: term / education question (curated knowledge only)
# ----------------------------------------------------------------------

def _answer_term_question(understanding: dict, question: str, *,
                          db: Session | None = None,
                          user: User | None = None) -> dict:
    """Education answer from curated sources; personal value only when
    the authorized user's own report documents it (§4/§10/§13)."""
    parameter = understanding["parameter"]
    explanation = knowledge_service.explanation_for(parameter) if parameter else None

    sources: list[dict] = [explanation["source"]] if explanation else []
    value_line: str | None = None
    patient_value_used = False

    report = _load_authorized_report(db, user, None) if (db and user) else None
    if report and parameter:
        try:
            extracted = json.loads(report.extracted_data or "{}")
        except (TypeError, ValueError):
            extracted = {}
        rows = {r.get("parameter"): r for r in extracted.get("parameters", []) if r.get("parameter")}
        row = rows.get(parameter)
        if row:
            stamp = report.report_date or report.uploaded_at
            date_label = stamp.strftime("%d %b %Y") if stamp else "recently uploaded"
            value_line = (
                f"From your {report.report_type.lower()} report ({date_label}): "
                f"{row.get('label', parameter)} = {_format_value(row)}"
                + (f" (reference on report: {row.get('reference_range')})" if row.get("reference_range") else "")
            )
            patient_value_used = True
            source_key = _source_for_parameter(parameter)
            if source_key:
                sources.append(knowledge_service.citation_for(source_key))

    if explanation is not None:
        answer = explanation["text"]
        if value_line:
            answer = f"{answer}\n\n{value_line}"
        formatter = EvidenceFormatter(knowledge_service)
        return {
            "intent": "term_explanation",
            "answer": answer,
            "report_id": report.id if patient_value_used else None,
            "source_label": SOURCE_PATIENT_REPORT if patient_value_used else SOURCE_EVIDENCE_ANSWER,
            "sources": formatter.evidence_used(sources),
            "relevance": 0.95,
            "why": formatter.why_this_answer(
                patient_value_used=patient_value_used, sources=sources,
            ),
            "disclaimer": EDUCATION_DISCLAIMER,
            "language": understanding["language"],
        }

    # No curated explanation for this term - retrieval over curated chunks
    general = knowledge_service.answer_general_question(
        question, language=understanding["language"],
    )
    general["source_label"] = SOURCE_EVIDENCE_ANSWER
    general["why"] = (
        "This answer comes from the cited medical reference - it does not use "
        "your personal data."
    )
    return general


# ----------------------------------------------------------------------
# Path C: general questions through the AI Gateway (§21)
# ----------------------------------------------------------------------

def _gateway_answer(*, user: User | None, question: str, language: str) -> dict:
    from backend.services.ai_gateway import gateway

    result = gateway.generate_response(
        question,
        kind="chat",
        user=user,
        context={"collected_symptoms": [], "language": language},
    )
    return {
        "intent": "general_chat",
        "answer": result["reply"],
        "report_id": None,
        "source_label": (SOURCE_AI_ASSISTANT if result["provider"] == "primary"
                         else SOURCE_STRUCTURED),
        "sources": [],
        "relevance": None,
        "why": None,
        "disclaimer": QUESTION_DISCLAIMER,
        "language": language,
    }


# ----------------------------------------------------------------------
# Topics + admin management helpers (§15/§17)
# ----------------------------------------------------------------------

def seed_registry(db) -> int:
    """Module-level seeding hook used by app startup (7.0/8.0)."""
    return knowledge_service.seed_registry(db)


def list_topics(specialty: str | None = None) -> list[dict]:
    return knowledge_service.topics(specialty)


def topic_detail(topic_id: str) -> dict | None:
    return knowledge_service.topic_detail(topic_id)


def list_sources(db: Session) -> list[dict]:
    knowledge_service.seed_registry(db)
    rows = db.query(KnowledgeSourceModel).order_by(KnowledgeSourceModel.source_name).all()
    return [
        {
            "source_key": row.source_key,
            "source_name": row.source_name,
            "organization": row.organization,
            "title": row.title,
            "version": row.version,
            "specialty": row.specialty,
            "url": row.url,
            "status": row.status,
            "updated_at": row.updated_at.isoformat() if row.updated_at else None,
            "has_content": bool(row.content),
        }
        for row in rows
    ]


def add_source(db: Session, payload: dict) -> dict:
    from backend.database.tables import KnowledgeSource

    existing = db.query(KnowledgeSource).filter(
        KnowledgeSource.source_key == payload["source_key"]
    ).first()
    if existing is not None:
        for field_name in ("source_name", "organization", "title", "version",
                           "specialty", "url", "content"):
            if payload.get(field_name) is not None:
                setattr(existing, field_name, payload[field_name])
        db.commit()
        db.refresh(existing)
        row = existing
    else:
        row = KnowledgeSource(**payload)
        db.add(row)
        db.commit()
        db.refresh(row)
    return {
        "source_key": row.source_key,
        "status": row.status,
        "updated": True,
    }


def set_source_status(db: Session, source_key: str, new_status: str):
    from backend.database.tables import KnowledgeSource

    row = db.query(KnowledgeSource).filter(KnowledgeSource.source_key == source_key).first()
    if row is None:
        return None
    row.status = new_status
    db.commit()
    db.refresh(row)
    return {"source_key": row.source_key, "status": row.status}


def rebuild_index(db: Session) -> int:
    return knowledge_service.build_index(db)


def status() -> dict:
    return knowledge_service.status()


# Late import to avoid a cycle with tables
from backend.database.tables import KnowledgeSource as KnowledgeSourceModel  # noqa: E402
