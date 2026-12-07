"""
MediMind 5.0 - multilingual language service.

Bridges non-English (voice or typed) input into the EXISTING English NLP
pipeline. Nothing here re-implements symptom logic: the canonicalizer
rewrites native-language phrases into the exact English phrasing that
`nlp/symptom_extractor.py` and the agent workflow already understand, so
an English, Hindi and Kannada description of the same complaint produce
the SAME canonical symptoms and therefore the same assessment.

Design constraints (project rules):
  * No paid APIs, no mandatory network calls, no huge models.
  * Local phrase dictionaries for supported languages only - the service
    never invents symptoms that are not in the dataset vocabulary.
  * Negation, duration and severity are translated BEFORE the existing
    extractor sees the text, so negation detection keeps working
    ("मुझे खांसी नहीं है" -> "i do not have cough" -> cough = negated).
  * External translation providers are optional: if none is configured
    the local dictionaries are used (this is the default path).

Public API:
    SUPPORTED_LANGUAGES   dict[code, meta] for the 11 UI languages
    detect_language(text)          script-based language guess
    canonicalize(text, lang)       -> CanonicalResult(translated, source_language, was_translated)
    normalize_multilingual(text, lang) -> English text ready for extract_symptom_details()
    get_voice_languages()          -> list payload for GET /voice/languages
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# ------------------------------------------------------------------
# Language registry (locales used by Web Speech API / SpeechSynthesis)
# ------------------------------------------------------------------

SUPPORTED_LANGUAGES: dict[str, dict] = {
    "en": {"name": "English", "native": "English", "locale": "en-IN"},
    "hi": {"name": "Hindi", "native": "हिन्दी", "locale": "hi-IN"},
    "kn": {"name": "Kannada", "native": "ಕನ್ನಡ", "locale": "kn-IN"},
    "te": {"name": "Telugu", "native": "తెలుగు", "locale": "te-IN"},
    "ta": {"name": "Tamil", "native": "தமிழ்", "locale": "ta-IN"},
    "ml": {"name": "Malayalam", "native": "മലയാളം", "locale": "ml-IN"},
    "mr": {"name": "Marathi", "native": "मराठी", "locale": "mr-IN"},
    "bn": {"name": "Bengali", "native": "বাংলা", "locale": "bn-IN"},
    "gu": {"name": "Gujarati", "native": "ગુજરાતી", "locale": "gu-IN"},
    "pa": {"name": "Punjabi", "native": "ਪੰਜਾਬੀ", "locale": "pa-IN"},
    "ur": {"name": "Urdu", "native": "اردو", "locale": "ur-PK"},
}

LANGUAGE_ORDER = list(SUPPORTED_LANGUAGES.keys())


@dataclass
class CanonicalResult:
    """Outcome of canonicalizing one user utterance."""

    translated_text: str
    source_language: str
    was_translated: bool
    language_detected: bool  # True when the caller-declared lang was confirmed/used
    notes: list[str] = field(default_factory=list)


# ------------------------------------------------------------------
# Script detection
# ------------------------------------------------------------------

_SCRIPT_RANGES = (
    ("kn", 0x0C80, 0x0CFF),  # Kannada
    ("te", 0x0C00, 0x0C7F),  # Telugu
    ("ta", 0x0B80, 0x0BFF),  # Tamil
    ("ml", 0x0D00, 0x0D7F),  # Malayalam
    ("bn", 0x0980, 0x09FF),  # Bengali
    ("gu", 0x0A80, 0x0AFF),  # Gujarati
    ("pa", 0x0A00, 0x0A7F),  # Gurmukhi (Punjabi)
    ("ur", 0x0600, 0x06FF),  # Arabic script (Urdu)
    ("hi", 0x0900, 0x097F),  # Devanagari (Hindi / Marathi)
)

# Marathi-only marker words (Devanagari is shared with Hindi)
_MR_MARKERS = (
    "मला", "दुखत", "आहे", "झाल", "त्रास", "श्वास", "मदत", "लक्षण",
    "भाजल", "घशात", "पोट", "डोक",
)


def detect_language(text: str) -> str:
    """Best-effort script-based language detection ('en' fallback)."""
    if not text or not isinstance(text, str):
        return "en"
    counts: dict[str, int] = {code: 0 for code, _lo, _hi in _SCRIPT_RANGES}
    for ch in text:
        for code, lo, hi in _SCRIPT_RANGES:
            if lo <= ord(ch) <= hi:
                counts[code] += 1
                break
    best = max(counts, key=lambda c: counts[c])
    if counts[best] == 0:
        return "en"
    if best == "hi":  # Devanagari shared by Hindi and Marathi
        return "mr" if any(m in text for m in _MR_MARKERS) else "hi"
    return best


# ------------------------------------------------------------------
# Dictionaries: native phrase -> canonical English phrasing.
# Keys are matched longest-first against the RAW text, so entries may
# contain spaces. Every target is either a dataset symptom phrase, an
# existing ALIAS_MAP target, or plain English scaffolding the existing
# extractor already parses (negation cues, durations, severity words).
# ------------------------------------------------------------------

_SYMPTOM_PHRASES: dict[str, dict[str, str]] = {
    "hi": {
        "बुखार": "fever", "तेज बुखार": "high fever", "खांसी": "cough",
        "सूखी खांसी": "dry cough", "बलगम": "productive cough",
        "सिरदर्द": "headache", "तेज सिरदर्द": "severe headache",
        "पेट दर्द": "stomach pain", "पेट में दर्द": "stomach pain",
        "उल्टी": "vomiting", "जी मिचलाना": "nausea", "मतली": "nausea",
        "दस्त": "diarrhea", "लूज मोशन": "diarrhea",
        "थकान": "fatigue", "कमजोरी": "weakness", "चक्कर": "dizziness",
        "ठंड लगना": "chills", "पसीना": "sweating", "रात पसीना": "night sweats",
        "खुजली": "itching", "चकत्ते": "skin rash", "त्वचा पर चकत्ते": "skin rash",
        "गले में दर्द": "sore throat", "गला खराब": "sore throat",
        "सांस लेने में तकलीफ": "difficulty breathing", "सांस फूलना": "shortness of breath",
        "सीने में दर्द": "chest pain", "सीने में जकड़न": "chest tightness",
        "बदन दर्द": "body ache", "मांसपेशियों में दर्द": "muscle pain",
        "जोड़ों में दर्द": "joint pain", "कमर दर्द": "lower back pain",
        "पीठ दर्द": "back pain", "भूख न लगना": "loss of appetite",
        "वजन घटना": "weight loss", "कब्ज": "constipation",
        "एसिडिटी": "heartburn", "पेट फूलना": "bloating", "अपच": "indigestion",
        "चिंता": "anxiety", "उदासी": "persistent sadness",
        "नींद न आना": "difficulty sleeping", "धुंधला दिखना": "blurred vision",
        "आंखों में जलन": "itchy eyes", "आंखों में दर्द": "pain behind eyes",
        "कान दर्द": "ear pain", "बहती नाक": "runny nose", "नाक बंद": "nasal congestion",
        "छींक": "sneezing", "सांस की तकलीफ": "difficulty breathing",
        "पिलिया": "jaundice", "पीलिया": "jaundice",
        "जलन पेशाब": "burning urination", "पेशाब में जलन": "burning urination",
        "बार बार पेशाब": "frequent urination", "प्यास ज्यादा": "increased thirst",
        "दौरा": "seizures", "झटके": "muscle jerking", "बेहोशी": "loss of consciousness",
    },
    "kn": {
        "ಜ್ವರ": "fever", "ತೀವ್ರ ಜ್ವರ": "high fever", "ಕೆಮ್ಮು": "cough",
        "ಒಣ ಕೆಮ್ಮು": "dry cough", "ತಲೆನೋವು": "headache",
        "ತೀವ್ರ ತಲೆನೋವು": "severe headache", "ಹೊಟ್ಟೆ ನೋವು": "stomach pain",
        "ಹೊಟ್ಟೆನೋವು": "stomach pain", "ವಾಂತಿ": "vomiting",
        "ವಾಕರಿಕೆ": "nausea", "ಅತಿಸಾರ": "diarrhea", "ಸಡಿಲ ಮಲ": "diarrhea",
        "ಆಯಾಸ": "fatigue", "ದೌರ್ಬಲ್ಯ": "weakness", "ತಲೆತಿರುಗುವಿಕೆ": "dizziness",
        "ನಡುಕ": "chills", "ಬೆವರು": "sweating", "ಚರ್ಮ ತುರಿತ": "itching",
        "ತುರಿತ": "itching", "ಚರ್ಮ ದದ್ದು": "skin rash", "ದದ್ದು": "skin rash",
        "ಗಂಟಲ ನೋವು": "sore throat", "ಉಸಿರಾಟ ತೊಂದರೆ": "difficulty breathing",
        "ಉಸಿರಾಟದ ತೊಂದರೆ": "difficulty breathing",
        "ಉಸಿರಾಟದಲ್ಲಿ ತೊಂದರೆ": "difficulty breathing",
        "ಉಸಿರು ತೆಗೆದುಕೊಳ್ಳಲು ಕಷ್ಟ": "difficulty breathing",
        "ಎದೆ ನೋವು": "chest pain", "ಎದೆಯಲ್ಲಿ ನೋವು": "chest pain",
        "ಎದೆಯ ನೋವು": "chest pain", "ಎದೆ ಭಾರ": "chest tightness",
        "ಎದೆ ಒತ್ತಡ": "chest tightness", "ದೇಹ ನೋವು": "body ache",
        "ಸ್ನಾಯು ನೋವು": "muscle pain", "ಕೀಲು ನೋವು": "joint pain",
        "ಸೊಂಟ ನೋವು": "lower back pain", "ಹಸಿವಿಲ್ಲ": "loss of appetite",
        "ತೂಕ ಇಳಿಕೆ": "weight loss", "ಮಲಬದ್ಧತೆ": "constipation",
        "ಆಮ್ಲೀಯತೆ": "heartburn", "ಹೊಟ್ಟೆ ಉಬ್ಬು": "bloating",
        "ಆತಂಕ": "anxiety", "ನಿದ್ರೆ ಇಲ್ಲ": "difficulty sleeping",
        "ಮಂಕಾಗಿ ಕಾಣುವುದು": "blurred vision", "ಕಣ್ಣು ತುರಿತ": "itchy eyes",
        "ಕಿವಿ ನೋವು": "ear pain", "ಮೂಗಿನ ಸುರಿಮಳೆ": "runny nose",
        "ಮೂಗು ಸದಡು": "nasal congestion", "ಸೀನು": "sneezing",
        "ಕಾಮಾಲೆ": "jaundice", "ಮೂತ್ರ ವಿಸರ್ಜನೆ ಸಮಯ ಸುಡುವ": "burning urination",
        "ಆಗಾಗ್ಗೆ ಮೂತ್ರ": "frequent urination", "ಬಾಯಾರಿಕೆ ಜಾಸ್ತಿ": "increased thirst",
        "ಸೆಳೆತ": "seizures", "ಮೂರ್ಛೆ": "loss of consciousness",
    },
    "te": {
        "జ్వరం": "fever", "తీవ్ర జ్వరం": "high fever", "దగ్గు": "cough",
        "పొడి దగ్గు": "dry cough", "తలనొప్పి": "headache",
        "తీవ్ర తలనొప్పి": "severe headache", "కడుపు నొప్పి": "stomach pain",
        "వాంతులు": "vomiting", "వాక్కు": "nausea", "విరేచనాలు": "diarrhea",
        "అలసట": "fatigue", "బలహీనత": "weakness", "తల తిరగడం": "dizziness",
        "వణుకు": "chills", "చెమట": "sweating", "దురద": "itching",
        "చర్మ దద్దుర్లు": "skin rash", "దద్దుర్లు": "skin rash",
        "గొంతు నొప్పి": "sore throat", "శ్వాస తీసుకోవడం కష్టం": "difficulty breathing",
        "ఛాతీ నొప్పి": "chest pain", "శరీర నొప్పి": "body ache",
        "కండరాల నొప్పి": "muscle pain", "కీళ్ల నొప్పి": "joint pain",
        "నడుము నొప్పి": "lower back pain", "ఆకలి లేదు": "loss of appetite",
        "బరువు తగ్గడం": "weight loss", "మలబద్ధకం": "constipation",
        "నిద్ర లేమి": "difficulty sleeping", "మబ్బుగా కనిపించడం": "blurred vision",
        "కళ్ళు నొప్పి": "itchy eyes", "చెవి నొప్పి": "ear pain",
        "ముక్కు కారటం": "runny nose", "ముక్కు బ్లాక్": "nasal congestion",
        "తుమ్ములు": "sneezing", "కామాలు": "jaundice",
        "మూత్రం చేసేటప్పుడు మంట": "burning urination",
        "తరచుగా మూత్రం": "frequent urination", "దప్పిక ఎక్కువ": "increased thirst",
        "అపస్మారక": "seizures", "స్పృహ తప్పటం": "loss of consciousness",
    },
    "ta": {
        "காய்ச்சல்": "fever", "அதிக காய்ச்சல்": "high fever", "இருமல்": "cough",
        "வறட்டு இருமல்": "dry cough", "தலைவலி": "headache",
        "அதிக தலைவலி": "severe headache", "வயிற்று வலி": "stomach pain",
        "வாந்தி": "vomiting", "குமட்டல்": "nausea", "வயிற்றுப்போக்கு": "diarrhea",
        "சோர்வு": "fatigue", "பலவீனம்": "weakness", "தலைச்சுற்றல்": "dizziness",
        "நடுக்கம்": "chills", "வியர்வை": "sweating", "அரிப்பு": "itching",
        "சரும சொறி": "skin rash", "சொறி": "skin rash",
        "தொண்டை வலி": "sore throat", "மூச்சு விட கஷ்டம்": "difficulty breathing",
        "நெஞ்சு வலி": "chest pain", "உடல் வலி": "body ache",
        "தசை வலி": "muscle pain", "மூட்டு வலி": "joint pain",
        "இடுப்பு வலி": "lower back pain", "பசி இல்லை": "loss of appetite",
        "எடை இழப்பு": "weight loss", "மலச்சிக்கல்": "constipation",
        "தூக்கமின்மை": "difficulty sleeping", "மங்கலான பார்வை": "blurred vision",
        "கண் அரிப்பு": "itchy eyes", "காது வலி": "ear pain",
        "மூக்கு ஒழுகுதல்": "runny nose", "தும்மல்": "sneezing",
        "மஞ்சள் காமாலை": "jaundice", "சிறுநீர் கழிக்கும்போது எரிச்சல்": "burning urination",
        "அடிக்கடி சிறுநீர்": "frequent urination", "தாகம் அதிகம்": "increased thirst",
        "வலிப்பு": "seizures", "மயக்கம்": "loss of consciousness",
    },
    "ml": {
        "പനി": "fever", "കടും പനി": "high fever", "ചുമ": "cough",
        "വരണ്ട ചുമ": "dry cough", "തലവേദന": "headache",
        "ശക്തമായ തലവേദന": "severe headache", "വയറുവേദന": "stomach pain",
        "ഛർദി": "vomiting", "ഓക്കാനം": "nausea", "വയറിളക്കം": "diarrhea",
        "ക്ഷീണം": "fatigue", "ബലക്ഷീണം": "weakness", "തലകറക്കം": "dizziness",
        "വിറയൽ": "chills", "വിയർപ്പ്": "sweating", "ചൊറിച്ചിൽ": "itching",
        "ചർമത്തിൽ ചുണങ്ങു": "skin rash", "ചുണങ്ങു": "skin rash",
        "തൊണ്ടവേദന": "sore throat", "ശ്വാസകോശ ബുദ്ധിമുട്ട്": "difficulty breathing",
        "നെഞ്ചുവേദന": "chest pain", "ശരീരവേദന": "body ache",
        "പേശിവേദന": "muscle pain", "സന്ധിവേദന": "joint pain",
        "അരക്കെട്ടുവേദന": "lower back pain", "വിശപ്പില്ലായ്മ": "loss of appetite",
        "ശരീരഭാരം കുറയൽ": "weight loss", "മലബന്ധം": "constipation",
        "ഉറക്കമില്ലായ്മ": "difficulty sleeping", "കാഴ്ച മങ്ങൽ": "blurred vision",
        "കണ്ണിൽ ചൊറിച്ചിൽ": "itchy eyes", "ചെവിവേദന": "ear pain",
        "മൂക്കൊലിപ്പ്": "runny nose", "തുമ്മൽ": "sneezing",
        "മഞ്ഞപ്പിത്തം": "jaundice", "മൂത്രം കഴിക്കുമ്പോൾ ചൊറിഞ്ഞ്": "burning urination",
        "ആവർത്തിച്ച മൂത്രം": "frequent urination", "ദാഹം കൂടുതൽ": "increased thirst",
        "അപസ്മാരം": "seizures", "അറിവ് നഷ്ടം": "loss of consciousness",
    },
    "mr": {
        "ताप": "fever", "ज्वर": "fever", "तेज ताप": "high fever",
        "खोकला": "cough", "कोरडा खोकला": "dry cough", "डोकेदुखी": "headache",
        "तेज डोकेदुखी": "severe headache", "पोटदुखी": "stomach pain",
        "उलटी": "vomiting", "ओटी": "vomiting", "मळमळ": "nausea",
        "अतिसार": "diarrhea", "थकवा": "fatigue", "अशक्तपणा": "weakness",
        "चक्कर येणे": "dizziness", "थंडी वाजणे": "chills", "घाम": "sweating",
        "खाज": "itching", "त्वचेवर पपळे": "skin rash", "पपळे": "skin rash",
        "घशात दुखत": "sore throat", "श्वास घेण्यास त्रास": "difficulty breathing",
        "छातीत दुखत": "chest pain", "अंगदुखी": "body ache",
        "स्नायू दुखत": "muscle pain", "सांधेदुखी": "joint pain",
        "कमरेत दुखत": "lower back pain", "भूक नाही": "loss of appetite",
        "वजन कमी": "weight loss", "बद्धकोष्ठता": "constipation",
        "झोप न येणे": "difficulty sleeping", "धूसर दिसणे": "blurred vision",
        "डोळ्यांना दुखत": "itchy eyes", "कान दुखत": "ear pain",
        "नाक सोंडत": "runny nose", "शिंक": "sneezing", "पिवळेपणा": "jaundice",
        "लघवीला जळजळ": "burning urination", "वारंवार लघवी": "frequent urination",
        "तहान वाढणे": "increased thirst", "मूर्च्छा": "loss of consciousness",
    },
    "bn": {
        "জ্বর": "fever", "তীব্র জ্বর": "high fever", "কাশি": "cough",
        "শুকনো কাশি": "dry cough", "মাথাব্যথা": "headache",
        "তীব্র মাথাব্যথা": "severe headache", "পেটব্যথা": "stomach pain",
        "বমি": "vomiting", "বমিভাব": "nausea", "ডায়রিয়া": "diarrhea",
        "পাতলা পায়খানা": "diarrhea", "ক্লান্তি": "fatigue", "দুর্বলতা": "weakness",
        "মাথা ঘোরা": "dizziness", "ঠান্ডা লাগা": "chills", "ঘাম": "sweating",
        "চুলকানি": "itching", "চর্মে র‍্যাশ": "skin rash", "র‍্যাশ": "skin rash",
        "গলা ব্যথা": "sore throat", "শ্বাস নিতে কষ্ট": "difficulty breathing",
        "বুকে ব্যথা": "chest pain", "শরীর ব্যথা": "body ache",
        "পেশি ব্যথা": "muscle pain", "জয়েন্টে ব্যথা": "joint pain",
        "কোমর ব্যথা": "lower back pain", "ক্ষুধামন্দা": "loss of appetite",
        "ওজন কমে": "weight loss", "কোষ্ঠকাঠিন্য": "constipation",
        "ঘুম না আসা": "difficulty sleeping", "ঝাপসা দেখা": "blurred vision",
        "চোখে চুলকানি": "itchy eyes", "কান ব্যথা": "ear pain",
        "নাক দিয়ে পানি": "runny nose", "হাঁচি": "sneezing",
        "জন্ডিস": "jaundice", "প্রস্রাবে জ্বালা": "burning urination",
        "ঘন ঘন প্রস্রাব": "frequent urination", "তৃষ্ণা বেশি": "increased thirst",
        "খিঁচুনি": "seizures", "অজ্ঞান": "loss of consciousness",
    },
    "gu": {
        "તાવ": "fever", "ઉંચો તાવ": "high fever", "ખાંસી": "cough",
        "સૂકી ખાંસી": "dry cough", "માથાનો દુખાવો": "headache",
        "પેટનો દુખાવો": "stomach pain", "ઉલટી": "vomiting",
        "ઉબકા": "nausea", "ઝાડા": "diarrhea", "થાક": "fatigue",
        "નબળાઇ": "weakness", "ચક્કર": "dizziness", "ઠંડી": "chills",
        "પરસેવો": "sweating", "ખંજવાળ": "itching", "ચામડી પર ફોલ્લા": "skin rash",
        "ગળામાં દુખાવો": "sore throat", "શ્વાસ લેવામાં તકલીફ": "difficulty breathing",
        "છાતીમાં દુખાવો": "chest pain", "શરીરનો દુખાવો": "body ache",
        "સ્નાયુ દુખાવો": "muscle pain", "સાંધાનો દુખાવો": "joint pain",
        "કમરનો દુખાવો": "lower back pain", "ભૂખ ન લાગવી": "loss of appetite",
        "વજન ઘટવું": "weight loss", "કબજિયાત": "constipation",
        "ઊંઘ ન આવવી": "difficulty sleeping", "ઝાંખું દેખાવું": "blurred vision",
        "આંખોમાં ખંજવાળ": "itchy eyes", "કાનમાં દુખાવો": "ear pain",
        "નાક વહેવું": "runny nose", "છીંક": "sneezing", "પીળાપણ": "jaundice",
        "લાંબા સમય સુધી પેશાબ": "frequent urination", "તરસ વધુ": "increased thirst",
        "દૌર્બલ્ય": "seizures", "બેભાન": "loss of consciousness",
    },
    "pa": {
        "ਬੁਖ਼ਾਰ": "fever", "ਤੇਜ਼ ਬੁਖ਼ਾਰ": "high fever", "ਖੰਘ": "cough",
        "ਸੁੱਕੀ ਖੰਘ": "dry cough", "ਸਿਰ ਦਰਦ": "headache",
        "ਤੇਜ਼ ਸਿਰ ਦਰਦ": "severe headache", "ਪੇਟ ਦਰਦ": "stomach pain",
        "ਉਲਟੀ": "vomiting", "ਜੀ ਮਿਚਲਣਾ": "nausea", "ਦਸਤ": "diarrhea",
        "ਥਕਾਵਟ": "fatigue", "ਕਮਜ਼ੋਰੀ": "weakness", "ਚੱਕਰ": "dizziness",
        "ਸਰਦੀ ਲੱਗਣਾ": "chills", "ਪਸੀਨਾ": "sweating", "ਖੁਜਲੀ": "itching",
        "ਚਮੜੀ ਰਾਸ਼": "skin rash", "ਰਾਸ਼": "skin rash",
        "ਗਲੇ ਦਰਦ": "sore throat", "ਸਾਹ ਲੈਣ ਵਿੱਚ ਮੁਸ਼ਕਲ": "difficulty breathing",
        "ਛਾਤੀ ਦਰਦ": "chest pain", "ਸਰੀਰ ਦਰਦ": "body ache",
        "ਮਾਸਪੇਸ਼ੀ ਦਰਦ": "muscle pain", "ਜੋੜਾਂ ਦਰਦ": "joint pain",
        "ਕਮਰ ਦਰਦ": "lower back pain", "ਭੁੱਖ ਨਾ ਲੱਗਣਾ": "loss of appetite",
        "ਭਾਰ ਘਟਣਾ": "weight loss", "ਕਬਜ਼": "constipation",
        "ਨੀਂਦ ਨਾ ਆਉਣਾ": "difficulty sleeping", "ਧੁੰਦਲਾ ਦਿਖਣਾ": "blurred vision",
        "ਅੱਖਾਂ ਵਿੱਚ ਖੁਜਲੀ": "itchy eyes", "ਕੰਨ ਦਰਦ": "ear pain",
        "ਨੱਕ ਵਗਣਾ": "runny nose", "ਛਿੰਕ": "sneezing", "ਪੀਲੀਆ": "jaundice",
        "ਪਿਸ਼ਾਬ ਵਿੱਚ ਜਲਣ": "burning urination", "ਵਾਰ ਵਾਰ ਪਿਸ਼ਾਬ": "frequent urination",
        "ਪਿਆਸ ਵੱਧ": "increased thirst", "ਦੌਰਾ": "seizures",
        "ਬੇਹੋਸ਼": "loss of consciousness",
    },
    "ur": {
        "بخار": "fever", "تیز بخار": "high fever", "کھانسی": "cough",
        "خشک کھانسی": "dry cough", "سر درد": "headache",
        "تیز سر درد": "severe headache", "پیٹ درد": "stomach pain",
        "قے": "vomiting", "متلی": "nausea", "دست": "diarrhea",
        "تھکاوٹ": "fatigue", "کمزوری": "weakness", "چکر": "dizziness",
        "سردی لگنا": "chills", "پسینہ": "sweating", "خارش": "itching",
        "جلد پر دانے": "skin rash", "داغ": "skin rash",
        "گلے میں درد": "sore throat", "سانس لینے میں دشواری": "difficulty breathing",
        "سینے میں درد": "chest pain", "جسم درد": "body ache",
        "پٹھوں میں درد": "muscle pain", "جوڑوں کا درد": "joint pain",
        "کمر درد": "lower back pain", "بھوک نہ لگنا": "loss of appetite",
        "وزن کم": "weight loss", "قبض": "constipation",
        "نیند نہ آنا": "difficulty sleeping", "دھندلا دیکھنا": "blurred vision",
        "آنکھوں میں خارش": "itchy eyes", "کان درد": "ear pain",
        "نکہ بہنا": "runny nose", "چھینک": "sneezing", "یرقان": "jaundice",
        "پیشاب میں جلن": "burning urination", "بار بار پیشاب": "frequent urination",
        "پیاس زیادہ": "increased thirst", "دورے": "seizures",
        "بے ہوشی": "loss of consciousness",
    },
}

# Longer phrases must be matched before shorter ones that contain them
_SORTED_PHRASES: dict[str, list[tuple[str, str]]] = {
    lang: sorted(phrases.items(), key=lambda kv: len(kv[0]), reverse=True)
    for lang, phrases in _SYMPTOM_PHRASES.items()
}

_NEGATION_PHRASES: dict[str, list[str]] = {
    "hi": ["नहीं", "ना", "नही"],
    "kn": ["ಇಲ್ಲ", "ಅಲ್ಲ"],
    "te": ["లేదు", "కాదు"],
    "ta": ["இல்லை"],
    "ml": ["ഇല്ല"],
    "mr": ["नाही", "नाहीत"],
    "bn": ["না", "নেই"],
    "gu": ["નહીં", "ના"],
    "pa": ["ਨਹੀਂ"],
    "ur": ["نہیں"],
}

_DURATION_PATTERNS: dict[str, list[tuple[str, str]]] = {
    # (native pattern, English replacement using the existing extractor's
    #  "for N unit(s)" phrasing)
    "hi": [
        (r"(\d+)\s*(दिनों|दिन)", r"for \1 days"),
        (r"(\d+)\s*(हफ्तों|हफ्ते|हफ्ता|सप्ताह)", r"for \1 weeks"),
        (r"(\d+)\s*(महीनों|महीने|महीना)", r"for \1 months"),
        (r"(\d+)\s*(घंटों|घंटे|घंटा)", r"for \1 hours"),
    ],
    "kn": [
        (r"(\d+)\s*(ದಿನ|ದಿನಗಳ)", r"for \1 days"),
        (r"(\d+)\s*(ವಾರ|ವಾರಗಳ)", r"for \1 weeks"),
        (r"(\d+)\s*(ತಿಂಗಳ)", r"for \1 months"),
        (r"(\d+)\s*(ಗಂಟೆ)", r"for \1 hours"),
        (r"ಎರಡು ದಿನಗಳ", "for two days"),
        (r"ಒಂದು ದಿನ", "for one day"),
        (r"ಮೂರು ದಿನಗಳ", "for three days"),
    ],
    "te": [
        (r"(\d+)\s*(రోజులు|రోజు)", r"for \1 days"),
        (r"(\d+)\s*(వారాలు|వారం)", r"for \1 weeks"),
        (r"(\d+)\s*(నెలలు|నెల)", r"for \1 months"),
        (r"రెండు రోజుల", "for two days"),
        (r"ఒక రోజు", "for one day"),
    ],
    "ta": [
        (r"(\d+)\s*(நாட்கள்|நாள்)", r"for \1 days"),
        (r"(\d+)\s*(வாரங்கள்|வாரம்)", r"for \1 weeks"),
        (r"(\d+)\s*(மாதங்கள்|மாதம்)", r"for \1 months"),
        (r"இரண்டு நாட்கள்", "for two days"),
        (r"ஒரு நாள்", "for one day"),
    ],
    "ml": [
        (r"(\d+)\s*(ദിവസം|ദിവസങ്ങൾ)", r"for \1 days"),
        (r"(\d+)\s*(ആഴ്ച)", r"for \1 weeks"),
        (r"(\d+)\s*(മാസം)", r"for \1 months"),
        (r"രണ്ട് ദിവസം", "for two days"),
        (r"ഒരു ദിവസം", "for one day"),
    ],
    "mr": [
        (r"(\d+)\s*(दिवस|दिवसां)", r"for \1 days"),
        (r"(\d+)\s*(आठवडे|आठवडा)", r"for \1 weeks"),
        (r"(\d+)\s*(महिने|महिना)", r"for \1 months"),
        (r"दोन दिवसां", "for two days"),
        (r"एक दिवस", "for one day"),
    ],
    "bn": [
        (r"(\d+)\s*(দিন)", r"for \1 days"),
        (r"(\d+)\s*(সপ্তাহ)", r"for \1 weeks"),
        (r"(\d+)\s*(মাস)", r"for \1 months"),
        (r"দুই দিন", "for two days"),
        (r"এক দিন", "for one day"),
    ],
    "gu": [
        (r"(\d+)\s*(દિવસ)", r"for \1 days"),
        (r"(\d+)\s*(અઠવાડિયું|અઠવાડિયા)", r"for \1 weeks"),
        (r"(\d+)\s*(મહિના)", r"for \1 months"),
        (r"બે દિવસ", "for two days"),
        (r"એક દિવસ", "for one day"),
    ],
    "pa": [
        (r"(\d+)\s*(ਦਿਨ)", r"for \1 days"),
        (r"(\d+)\s*(ਹਫ਼ਤੇ)", r"for \1 weeks"),
        (r"(\d+)\s*(ਮਹੀਨੇ)", r"for \1 months"),
        (r"ਦੋ ਦਿਨ", "for two days"),
        (r"ਇੱਕ ਦਿਨ", "for one day"),
    ],
    "ur": [
        (r"(\d+)\s*(دن)", r"for \1 days"),
        (r"(\d+)\s*(ہفتے)", r"for \1 weeks"),
        (r"(\d+)\s*(مہینے)", r"for \1 months"),
        (r"دو دن", "for two days"),
        (r"ایک دن", "for one day"),
    ],
}

# Word-number map used by the Hindi duration patterns (and reused by the
# numeral normalizer below).
_NUM_WORDS: dict[str, dict[str, str]] = {
    "hi": {"एक": "1", "दो": "2", "तीन": "3", "चार": "4", "पांच": "5",
           "छह": "6", "सात": "7", "आठ": "8", "नौ": "9", "दस": "10"},
    "kn": {"ಒಂದು": "1", "ಎರಡು": "2", "ಮೂರು": "3", "ನಾಲ್ಕು": "4", "ಐದು": "5"},
    "te": {"ఒకటి": "1", "రెండు": "2", "మూడు": "3", "నాలుగు": "4", "ఐదు": "5"},
    "ta": {"ஒன்று": "1", "இரண்டு": "2", "மூன்று": "3", "நான்கு": "4", "ஐந்து": "5"},
    "ml": {"ഒന്ന്": "1", "രണ്ട്": "2", "മൂന്ന്": "3", "നാല്": "4", "അഞ്ച്": "5"},
    "mr": {"एक": "1", "दोन": "2", "तीन": "3", "चार": "4", "पाच": "5"},
    "bn": {"এক": "1", "দুই": "2", "তিন": "3", "চার": "4", "পাঁচ": "5"},
    "gu": {"એક": "1", "બે": "2", "ત્રણ": "3", "ચાર": "4", "પાંચ": "5"},
    "pa": {"ਇੱਕ": "1", "ਦੋ": "2", "ਤਿੰਨ": "3", "ਚਾਰ": "4", "ਪੰਜ": "5"},
    "ur": {"ایک": "1", "دو": "2", "تین": "3", "چار": "4", "پانچ": "5"},
}

# Native severity words -> English severity keywords (existing extractor)
_SEVERITY_PHRASES: dict[str, dict[str, str]] = {
    "hi": {"तेज": "severe", "असहनीय": "severe", "बहुत ज्यादा": "severe",
           "हल्का": "mild", "हल्की": "mild", "मध्यम": "moderate"},
    "kn": {"ತೀವ್ರ": "severe", "ಸ್ವಲ್ಪ": "mild", "ಮಧ್ಯಮ": "moderate"},
    "te": {"తీవ్రమైన": "severe", "కొద్దిగా": "mild", "మధ్యస్థం": "moderate"},
    "ta": {"கடுமையான": "severe", "சற்று": "mild", "நடுத்தர": "moderate"},
    "ml": {"കടുത്ത": "severe", "അൽപ്പം": "mild", "ഇടത്തരം": "moderate"},
    "mr": {"तीव्र": "severe", "हलका": "mild", "मध्यम": "moderate"},
    "bn": {"তীব্র": "severe", "সামান্য": "mild", "মধ্যম": "moderate"},
    "gu": {"તીવ્ર": "severe", "હળવું": "mild", "મધ્યમ": "moderate"},
    "pa": {"ਤੇਜ਼": "severe", "ਹਲਕਾ": "mild", "ਮੱਧਮ": "moderate"},
    "ur": {"شدید": "severe", "ہلکا": "mild", "درمیانہ": "moderate"},
}

# Polite/filler openers that carry no clinical meaning - dropped so the
# canonical English stays clean ("i have fever").
_FILLERS: tuple[str, ...] = (
    "मुझे", "मुझको", "है", "हूं", "मैं",
    "ನನಗೆ", "ಇದೆ", "ನಾನು",
    "నాకు", "ఉంది", "నేను",
    "எனக்கு", "உள்ளது", "நான்",
    "എനിക്ക്", "ഉണ്ട്", "ഞാൻ",
    "मला", "आहे", "मी",
    "আমার", "আছে", "আমি",
    "મને", "છે", "હું",
    "ਮੈਨੂੰ", "ਹੈ", "ਮੈਂ",
    "مجھے", "ہے", "میں",
)


def _strip_fillers(text: str) -> str:
    out = text
    for filler in _FILLERS:
        out = re.sub(rf"\s*{re.escape(filler)}\s*", " ", out)
    return re.sub(r"\s+", " ", out).strip(" ,.।")


# ------------------------------------------------------------------
# Canonicalization pipeline
# ------------------------------------------------------------------

def _rewrite_duration(text: str, lang: str) -> str:
    # Native word-numbers -> ASCII digits FIRST so the duration patterns
    # below only need to handle digits.
    for word, digit in _NUM_WORDS.get(lang, {}).items():
        if word in text:
            text = text.replace(word, f" {digit} ")
    for pattern, replacement in _DURATION_PATTERNS.get(lang, []):
        text = re.sub(pattern, replacement, text)
    return text


def _rewrite_severity(text: str, lang: str) -> str:
    for native, english in _SEVERITY_PHRASES.get(lang, {}).items():
        text = text.replace(native, english)
    return text


def _rewrite_negation(text: str, lang: str) -> str:
    """Insert the English cue BEFORE the negated word.

    Most Indian languages place negation after the symptom ("खांसी नहीं",
    "ಜ್ವರ ಇಲ್ಲ"), but the existing extractor flags a symptom as negated
    when a cue appears WITHIN 3 TOKENS BEFORE it. So "<symptom> <cue>"
    is rewritten as "not <symptom>" - preserving the meaning while keeping
    the exact convention the existing negation logic expects.
    """
    for cue in _NEGATION_PHRASES.get(lang, []):
        if cue in text:
            # "<word> <cue>" -> "not <word>" (word = usually the symptom)
            text = re.sub(
                rf"(\S+)\s*{re.escape(cue)}",
                r" not \1",
                text,
            )
            text = text.replace(cue, " not ")  # standalone cues
    return text


def canonicalize(text: str, lang: str = "auto") -> CanonicalResult:
    """Rewrite a native-language utterance into canonical English.

    English text passes through untouched. For other languages the local
    dictionaries rewrite symptom phrases, negation, duration and severity
    into the English shapes the existing pipeline understands.
    """
    raw = (text or "").strip()
    if not raw:
        return CanonicalResult("", lang if lang != "auto" else "en", False, True)

    detected = detect_language(raw)
    if lang in ("", None, "auto"):
        lang = detected
    if lang == "en":
        return CanonicalResult(raw, "en", False, True, notes=["native English input"])

    phrases = _SORTED_PHRASES.get(lang, [])
    if not phrases:  # unknown language code: pass through as-is (never crash)
        return CanonicalResult(raw, lang, False, False,
                               notes=[f"no dictionary for '{lang}', using raw text"])

    translated = raw
    matched = 0
    for native, english in phrases:
        if native in translated:
            translated = translated.replace(native, f" {english} ")
            matched += 1

    translated = _rewrite_negation(translated, lang)
    translated = _rewrite_duration(translated, lang)
    translated = _rewrite_severity(translated, lang)
    translated = _strip_fillers(translated)
    translated = re.sub(r"[^\x20-\x7e]+", " ", translated)  # drop leftover non-ASCII
    translated = re.sub(r"\s+", " ", translated).strip()

    notes = [f"canonicalized {matched} phrase(s) from '{lang}'"]
    return CanonicalResult(translated, lang, True, True, notes)


def normalize_multilingual(text: str, lang: str = "auto") -> str:
    """Text ready for extract_symptom_details() (English canonical form)."""
    return canonicalize(text, lang).translated_text


def get_voice_languages() -> list[dict]:
    """Payload for GET /voice/languages (frontend language selector)."""
    return [
        {
            "code": code,
            "name": meta["name"],
            "native": meta["native"],
            "locale": meta["locale"],
            "supported_for_processing": True,  # local dictionaries, always on
        }
        for code, meta in SUPPORTED_LANGUAGES.items()
    ]
