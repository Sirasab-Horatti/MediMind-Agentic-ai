"""
MediMind 9.0 - multilingual explanation layer (§33).

The rule: canonical clinical concepts resolve ONCE, then each language
gets its own LOCALIZED EXPLANATION. Codes, parameter names, values,
units and source attributions are NEVER translated - they stay exactly
as stored so a Kannada speaker and an English speaker see the same
clinical identifiers with different surrounding prose.

This is deliberately a presentation-layer concern: disease logic,
matching and recommendations all run on canonical concepts only.
"""

from __future__ import annotations

from backend.database.tables import (
    Disease,
    REC_EDUCATIONAL,
    REC_FOLLOW_UP,
    REC_MONITORING,
    REC_PROFESSIONAL_REVIEW,
    REC_SPECIALIST_REFERRAL,
    REC_TEST_DISCUSSION,
    REC_URGENT_CARE,
)

# The 11 UI languages (mirrors nlp.language_service.SUPPORTED_LANGUAGES).
SUPPORTED_LANGUAGES = (
    "en", "hi", "kn", "te", "ta", "ml", "mr", "bn", "gu", "pa", "ur",
)

# Safe recommendation-type labels. The vocabulary keys stay canonical
# (REC_* constants); only the display text is localized.
_RECOMMENDATION_LABELS: dict[str, dict[str, str]] = {
    REC_EDUCATIONAL: {
        "en": "Educational information",
        "hi": "शैक्षिक जानकारी",
        "kn": "ಶೈಕ್ಷಣಿಕ ಮಾಹಿತಿ",
        "te": "విద్యా సమాచారం",
        "ta": "கல்வி தகவல்",
        "ml": "വിദ്യാഭ്യാസ വിവരം",
        "mr": "शैक्षणिक माहिती",
        "bn": "শিক্ষামূলক তথ্য",
        "gu": "શૈક્ષણિક માહિતી",
        "pa": "ਸਿੱਖਿਆ ਜਾਣਕਾਰੀ",
        "ur": "تعلیمی معلومات",
    },
    REC_MONITORING: {
        "en": "Monitoring suggestion",
        "hi": "निगरानी सुझाव",
        "kn": "ಮೇಲ್ವಿಚಾರಣೆ ಸಲಹೆ",
        "te": "పర్యవేక్షణ సూచన",
        "ta": "கண்காணிப்பு பரிந்துரை",
        "ml": "നിരീക്ഷണ നിർദ്ദേശം",
        "mr": "देखरेख सूचना",
        "bn": "পর্যবেক্ষণ পরামর্শ",
        "gu": "નિરીક્ષણ સૂચન",
        "pa": "ਨਿਗਰਾਨੀ ਸੁਝਾਅ",
        "ur": "نگرانی کا مشورہ",
    },
    REC_FOLLOW_UP: {
        "en": "Follow-up suggestion",
        "hi": "अनुवर्ती सुझाव",
        "kn": "ಅನುಸರಿಸುವ ಸಲಹೆ",
        "te": "తదనంతర సూచన",
        "ta": "பின்தொடர்தல் பரிந்துரை",
        "ml": "പിന്തുടരൽ നിർദ്ദേശം",
        "mr": "पाठपुरावा सूचना",
        "bn": "ফলো-আপ পরামর্শ",
        "gu": "અનુસરણ સૂચન",
        "pa": "ਪਿੱਛੇ ਰਹਿਣ ਦੀ ਸਲਾਹ",
        "ur": "فالو اپ کا مشورہ",
    },
    REC_PROFESSIONAL_REVIEW: {
        "en": "Discuss with a healthcare professional",
        "hi": "स्वास्थ्य पेशेवर से चर्चा करें",
        "kn": "ಆರೋಗ್ಯ ವೃತ್ತಿಪರರೊಂದಿಗೆ ಚರ್ಚಿಸಿ",
        "te": "ఆరోగ్య నిపుణుడితో చర్చించండి",
        "ta": "சுகாதார நிபுணருடன் கலந்துரையாடுங்கள்",
        "ml": "ആരോഗ്യ വിദഗ്ധനുമായി ചർച്ച ചെയ്യുക",
        "mr": "आरोग्य तज्ज्ञांशी चर्चा करा",
        "bn": "স্বাস্থ্য পেশাদারের সাথে আলোচনা করুন",
        "gu": "આરોગ્ય નિષ્ણાત સાથે ચર્ચા કરો",
        "pa": "ਸਿਹਤ ਪੇਸ਼ੇਵਰ ਨਾਲ ਗੱਲ ਕਰੋ",
        "ur": "صحت کے پیشہ ور سے بات کریں",
    },
    REC_TEST_DISCUSSION: {
        "en": "Test to discuss with a professional",
        "hi": "पेशेवर से चर्चा के लिए जांच",
        "kn": "ವೃತ್ತಿಪರರೊಂದಿಗೆ ಚರ್ಚಿಸಬೇಕಾದ ಪರೀಕ್ಷೆ",
        "te": "నిపుణుడితో చర్చించాల్సిన పరీక్ష",
        "ta": "நிபுணருடன் விவாதிக்க வேண்டிய சோதனை",
        "ml": "വിദഗ്ധനുമായി ചർച്ച ചെയ്യേണ്ട പരിശോധന",
        "mr": "तज्ज्ञांशी चर्चा करण्यासाठी चाचणी",
        "bn": "পেশাদারের সাথে আলোচনার পরীক্ষা",
        "gu": "નિષ્ણાત સાથે ચર્ચા માટે પરીક્ષણ",
        "pa": "ਪੇਸ਼ੇਵਰ ਨਾਲ ਚਰਚਾ ਲਈ ਜਾਂਚ",
        "ur": "پیشہ ور سے بحث کے لیے ٹیسٹ",
    },
    REC_SPECIALIST_REFERRAL: {
        "en": "Specialist referral consideration",
        "hi": "विशेषज्ञ रेफरल विचार",
        "kn": "ತಜ್ಞರ ಉಲ್ಲೇಖ ಪರಿಗಣನೆ",
        "te": "నిపుణుల ప్రస్తావన పరిశీలన",
        "ta": "நிபுணர் பரிந்துரை கருத்தில்",
        "ml": "സ്പെഷ്യലിസ്റ്റ് റഫറൽ പരിഗണന",
        "mr": "तज्ज्ञ सल्लामसलत विचार",
        "bn": "বিশেষজ্ঞ রেফারেল বিবেচনা",
        "gu": "નિષ્ણાત રેફરલ વિચારણા",
        "pa": "ਮਾਹਰ ਹਵਾਲਾ ਵਿਚਾਰ",
        "ur": "ماہر ریفرل کا غور",
    },
    REC_URGENT_CARE: {
        "en": "Urgent care warning",
        "hi": "तत्काल देखभाल चेतावनी",
        "kn": "ತುರ್ತು ಆರೈಕೆ ಎಚ್ಚರಿಕೆ",
        "te": "అత్యవసర సంరక్షణ హెచ్చరిక",
        "ta": "அவசர கவனிப்பு எச்சரிக்கை",
        "ml": "അടിയന്തര പരിചരണ മുന്നറിയിപ്പ്",
        "mr": "तातडीची काळजी चेतावणी",
        "bn": "তাৎক্ষণিক যত্নের সতর্কতা",
        "gu": "તાકીદની સંભાળ ચેતવણી",
        "pa": "ਐਮਰਜੈਂਸੀ ਦੇਖਭਾਲ ਚਿਤਾਵਨੀ",
        "ur": "فوری نگہداشت کی تنبیہ",
    },
}

# "Possible consideration" framing (§46) - the core never-diagnose line.
POSSIBLE_CONSIDERATION_LABEL: dict[str, str] = {
    "en": "Possible consideration (not a diagnosis)",
    "hi": "संभावित विचार (निदान नहीं)",
    "kn": "ಸಾಧ್ಯವಿರುವ ಪರಿಗಣನೆ (ರೋಗನಿರ್ಣಯವಲ್ಲ)",
    "te": "సాధ్యమైన పరిశీలన (నిర్ధారణ కాదు)",
    "ta": "சாத்தியமான கருத்து (நோய் கண்டறிதல் அல்ல)",
    "ml": "സാധ്യമായ പരിഗണന (രോഗനിർണയമല്ല)",
    "mr": "शक्य विचार (निदान नाही)",
    "bn": "সম্ভাব্য বিবেচনা (রোগনির্ণয় নয়)",
    "gu": "શક્ય વિચારણા (નિદાન નથી)",
    "pa": "ਸੰਭਾਵਿਤ ਵਿਚਾਰ (ਨਿਦਾਨ ਨਹੀਂ)",
    "ur": "ممکنہ غور و فکر (تشخیص نہیں)",
}


def normalize_language(code: str | None) -> str:
    """Unknown/missing languages fall back to English explanations."""
    return code if code in SUPPORTED_LANGUAGES else "en"


def recommendation_label(rec_type: str | None, language: str | None = None) -> str:
    """Localized display label for a canonical recommendation type."""
    lang = normalize_language(language)
    table = _RECOMMENDATION_LABELS.get(rec_type) or {}
    return table.get(lang) or table.get("en") or (rec_type or "")


def possible_consideration_label(language: str | None = None) -> str:
    return POSSIBLE_CONSIDERATION_LABEL.get(normalize_language(language),
                                            POSSIBLE_CONSIDERATION_LABEL["en"])


def localize_consideration(consideration: dict, language: str | None = None) -> dict:
    """Wrap one possible_consideration for display.

    Identity fields (ICD-11 code, canonical name, ids) are preserved
    VERBATIM; only the framing text is localized. ``canonical_name`` is
    kept as-is because it IS the clinical identifier (§33).
    """
    lang = normalize_language(language)
    return {
        **consideration,
        "display_label": possible_consideration_label(lang),
        "language": lang,
        "note": ("Codes, values and units are intentionally not translated - "
                 "they are clinical identifiers."),
    }


def localize_recommendations(recommendations: list[dict],
                             language: str | None = None) -> list[dict]:
    """Attach localized labels to a recommendation list (read-only)."""
    lang = normalize_language(language)
    return [
        {**rec, "type_label": recommendation_label(rec.get("recommendation_type"), lang)}
        for rec in recommendations
    ]


def disease_display_name(db, disease: Disease, language: str | None = None) -> str | None:
    """Localized common name from the disease's own alias registry when
    available; the canonical name is always returned unchanged too."""
    import json as _json

    lang = normalize_language(language)
    if lang == "en" or not disease.aliases_json:
        return None
    try:
        aliases = _json.loads(disease.aliases_json)
    except (TypeError, ValueError):
        return None
    names = aliases.get(lang) or []
    return names[0] if names else None
