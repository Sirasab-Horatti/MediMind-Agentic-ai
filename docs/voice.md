# MediMind 5.0 — Voice & Multilingual Architecture

**MediMind 5.0 turns MediMind into a healthcare assistant people can *talk to* instead of *type to*.**
The design goal: **text-first + voice-first + multilingual access**, with every voice path flowing
through the *existing* NLP → Agentic AI → ML pipeline. There is **no separate voice diagnosis
agent, no separate prediction engine, no paid API, no bundled speech model**.

## 1. End-to-end voice architecture

```
VOICE INPUT (browser mic)
    ↓
Speech Recognition / Speech-to-Text   ← Web Speech API in the user's browser
    ↓                                    (MediaRecorder in parallel ONLY if the
    ↓                                     user opted into saving voice messages)
LANGUAGE (selected or auto-detected)  ← frontend selector + backend script detection
    ↓
TEXT NORMALIZATION                    ← nlp/language_service.py canonicalizer
    ↓                                    native phrase → canonical English
EXISTING NLP PIPELINE                 ← nlp/symptom_extractor.py (UNCHANGED)
    ├─ Symptom Extraction
    ├─ Negation Detection
    ├─ Duration Extraction
    └─ Severity Extraction
    ↓
EXISTING AGENTIC AI PIPELINE          ← agents/graph.py (UNCHANGED)
    Interaction → Symptom Analysis → Preprocessing → Diagnosis → Recommendation → Monitoring
    ↓
EXISTING ML ASSESSMENT                ← ml/models/disease_model.pkl (UNCHANGED)
    ↓
TEXT RESPONSE (always shown)
    ↓
TEXT-TO-SPEECH                        ← browser SpeechSynthesis, selected language
    ↓
VOICE RESPONSE
```

**Guarantee:** an English, Hindi and Kannada description of the same complaint produce the
same canonical symptoms and therefore the same assessment, because they reach the *same*
`extract_symptom_details()` call with equivalent English text.

## 2. Multilingual NLP bridge (`nlp/language_service.py`)

The 4.0 extractor's `normalize()` strips non-ASCII characters, so native-script input yields
zero symptoms on its own. 5.0 adds a **canonicalization layer** in front of it:

1. `detect_language(text)` — Unicode-block script detection (Kannada, Telugu, Tamil,
   Malayalam, Devanagari→Hindi/Marathi via marker words, Bengali, Gujarati, Gurmukhi, Arabic→Urdu,
   Latin→English).
2. **Symptom phrase dictionaries** — per-language `native phrase → canonical English symptom`
   maps covering ~40–60 common symptoms each. Every target is a real phrase from the
   192-symptom dataset vocabulary (verified at build time — never an invented label).
3. **Negation rewriting** — Indian languages place negation *after* the symptom
   ("मुझे खांसी नहीं है", "ನನಗೆ ಕೆಮ್ಮು ಇಲ್ಲ"), but the existing extractor negates when a cue
   appears *within 3 tokens before* a symptom. The canonicalizer rewrites `<symptom> <cue>` →
   `not <symptom>`, preserving meaning and the exact convention the pipeline expects.
4. **Duration rewriting** — native word-numbers → digits, native time units → `for N days/…`
   phrasing the existing `DURATION_PATTERN` accepts (e.g. "ಎರಡು ದಿನಗಳಿಂದ ಜ್ವರ" →
   "for 2 days fever").
5. **Severity rewriting** — native intensity words → the extractor's mild/moderate/severe
   keywords ("तेज बुखार" → "high fever").
6. **Filler stripping + ASCII pass** — politeness openers (मुझे / ನನಗೆ / எனக்கு …) carry no
   clinical meaning and are dropped; leftover non-ASCII is removed so only canonical English
   reaches the pipeline.

**Preserved medical context:** negation, duration, severity and symptom identity are rewritten
*before* extraction — never re-interpreted after — so a negated cough in Hindi stays negated.

**External translation providers are optional and unused by default.** The local dictionaries
work fully offline; no network call is ever required for multilingual processing.

### Verified equivalences (see `tests/test_voice.py`)

| Input | Language | Canonical symptoms | Notes |
|---|---|---|---|
| I have stomach pain | en | `stomach pain` | passthrough unchanged |
| मुझे पेट में दर्द है | hi | `stomach pain` | same canonical result |
| ನನಗೆ ಹೊಟ್ಟೆ ನೋವು ಇದೆ | kn | `stomach pain` | same canonical result |
| मुझे खांसी नहीं है | hi | *(none)* + `cough` NEGATED | negation preserved |
| ನನಗೆ ಎರಡು ದಿನಗಳಿಂದ ಜ್ವರ ಇದೆ | kn | `fever` + duration "for 2 days" | duration preserved |
| मुझे तेज बुखार है | hi | `high fever` | severity preserved |

## 3. VoiceService (frontend, `src/services/VoiceService.js`)

One abstraction over the browser speech stack so components never touch engine internals and
a future server-side engine (e.g. Whisper) can be swapped in without UI changes:

- **STT:** `createRecognition({lang, …})` → controller with `stop()/abort()`; every callback
  wrapped so recognition errors never crash the app. `describeRecognitionError(code)` maps
  error codes to human copy with text-fallback guidance ("…type instead").
- **TTS:** `speak(text, {lang, rate})` / `stopSpeaking()` / `pickVoiceFor(locale)` (exact
  locale → language-prefix fallback → none).
- **Recording:** `createRecorder()` — MediaRecorder with pause/resume/stop/cancel; audio is
  captured *only* when the user's `save_voice_messages` preference is ON.
- **Voice commands:** `matchVoiceCommand()` maps a closed set of safe navigation phrases
  ("show my reports", "open monitoring", "stop speaking"…) to UI actions. Never clinical or
  destructive actions.
- **Capability detection:** `getCapabilities()` — dynamic checks for SpeechRecognition,
  SpeechSynthesis, MediaRecorder; nothing is assumed.

## 4. Voice UI components (`src/components/VoiceControls.jsx`)

- `VoiceButton` — large mic with Idle / Listening (pulsing) / Error / Unsupported states,
  "Try Again" + "Use Text Instead" recovery buttons.
- `TranscriptPreview` — **"You said …" gate** shown after every recognition result with
  **Edit / Clear / Use This**; speech mistakes can never flow silently into an assessment.
- `LanguageSelector` — globe dropdown with the 11 languages in native script; persists per user.
- `AudioPlayerBar` — Listen/Stop + 0.75×–1.5× rate for spoken responses.
- `VoicePrivacyNotice` — the consent line shown near every mic surface.
- `useVoiceCommands` — opt-in navigation-by-voice hook.

## 5. Voice surfaces

| Surface | What voice does |
|---|---|
| `/voice-assessment` | Guided hands-free flow: language → prompt → speak → confirm transcript → 5-agent analysis → spoken + text result |
| `/assistant` | Mic conversations; voice-message bubbles (transcript, language, duration, optional audio); Listen buttons; auto-speak in voice mode |
| `/symptom-checker` | Language-aware symptom dictation via the transcript gate; multilingual symptom search (native-script queries hit `/voice/search`) |
| Doctor chart | "Dictate note" fills the note editor — the doctor must review/edit before saving (never auto-saved) |
| Admin | Aggregate voice analytics; voice search populates admin search fields only |
| `/settings/voice` | Language, Voice Mode, Auto-speak, Save Voice Messages, speech rate, mic/voice tests, capability status |
| `/transparency` | "Voice & multilingual processing" section documenting the privacy model |

## 6. Languages

`English (en-IN), हिन्दी (hi-IN), ಕನ್ನಡ (kn-IN), తెలుగు (te-IN), தமிழ் (ta-IN),
മലയാളം (ml-IN), मराठी (mr-IN), বাংলা (bn-IN), ગુજરાતી (gu-IN), ਪੰਜਾਬੀ (pa-IN), اردو (ur-PK)`

- **Processing:** all 11 via local dictionaries (offline, deterministic).
- **Recognition (STT):** depends on the browser/OS; the UI warns when a locale has no
  recognizer and falls back to typing — never crashes, never fabricates.
- **Playback (TTS):** browser voice availability is detected per locale; without a matching
  voice the text response is simply shown.

## 7. Privacy model

- **Default: no audio retention.** Speech → text happens in the browser; the audio is dropped.
- **Opt-in storage** (`Save Voice Messages`, default OFF): audio is base64-uploaded to
  `/voice/messages`, validated (5 MB cap, MIME allow-list, base64 check) and stored in the
  `voice_messages` table.
- **Owner-scoped access:** every `/voice/messages*` endpoint filters by `user_id`; admins get
  *aggregate counts only* from `/voice/admin/voice-analytics` — never audio or transcripts.
- **No public audio URLs** — audio streams only through the authorized endpoint.
- Storage, deletion and settings changes are audit-logged (no content, no secrets).
- The consent line — *"Voice input converts your speech into text for processing. Audio is not
  permanently stored unless you choose to save voice messages."* — appears before mic use, in
  Voice Settings, and in the Transparency Center.

## 8. Backend API (`/voice/*`)

```
GET    /voice/languages                    supported languages + locales
GET    /voice/capabilities                 server-side voice inventory
GET    /voice/settings                     user voice preferences
PUT    /voice/settings                     update preferences (validated, audited)
POST   /voice/normalize                    canonicalize text → English + NLP preview
POST   /voice/search                       multilingual symptom search (dataset vocabulary)
POST   /voice/messages                     store opt-in voice message (owner)
GET    /voice/messages                     list own voice messages
DELETE /voice/messages/{id}                delete own voice message
GET    /voice/messages/{id}/audio          stream own audio (404 for anyone else)
GET    /voice/admin/voice-analytics        ADMIN aggregate metrics (no PII/audio)
```

Language also flows through the existing endpoints — `/symptoms/analyze`,
`/chat/message` and `/prediction/predict` accept an optional `language` field and
canonicalize before the unchanged pipeline runs.

## 9. Browser limitations

- Web Speech recognition is Chrome/Edge-only today (Firefox/Safari lack it); the UI detects
  this and shows "type instead" guidance — text mode is always first-class.
- Recognition quality varies by locale; Kannada/Telugu/etc. depend on OS voice packs.
- SpeechSynthesis voices differ per OS; `pickVoiceFor` degrades gracefully.
- No large models are ever downloaded to the browser.

## 10. Future extension points

- Server-side STT via faster-whisper behind the same VoiceService interface (no UI change).
- Expanding per-language dictionaries (data-driven; targets must stay dataset vocabulary).
- Voice-command grammar localization per language.
