/**
 * MediMind 5.0 - language + voice preference context.
 *
 * Holds the user's selected UI/speech language and voice settings.
 * Persistence:
 *   - guests:        localStorage only
 *   - logged-in:     backend user profile (single source of truth),
 *                    mirrored to localStorage so the selector renders
 *                    before the profile round-trip finishes.
 */

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import { profileAPI, voiceAPI } from '../services/api'
import { getStoredUser } from '../services/api'

const LANG_KEY = 'medimind_language'
const VOICE_KEY = 'medimind_voice_prefs'

export const LANGUAGES = [
  { code: 'en', name: 'English', native: 'English', locale: 'en-IN' },
  { code: 'hi', name: 'Hindi', native: 'हिन्दी', locale: 'hi-IN' },
  { code: 'kn', name: 'Kannada', native: 'ಕನ್ನಡ', locale: 'kn-IN' },
  { code: 'te', name: 'Telugu', native: 'తెలుగు', locale: 'te-IN' },
  { code: 'ta', name: 'Tamil', native: 'தமிழ்', locale: 'ta-IN' },
  { code: 'ml', name: 'Malayalam', native: 'മലയാളം', locale: 'ml-IN' },
  { code: 'mr', name: 'Marathi', native: 'मराठी', locale: 'mr-IN' },
  { code: 'bn', name: 'Bengali', native: 'বাংলা', locale: 'bn-IN' },
  { code: 'gu', name: 'Gujarati', native: 'ગુજરાતી', locale: 'gu-IN' },
  { code: 'pa', name: 'Punjabi', native: 'ਪੰਜਾਬੀ', locale: 'pa-IN' },
  { code: 'ur', name: 'Urdu', native: 'اردو', locale: 'ur-PK' },
]

export function localeFor(code) {
  return LANGUAGES.find((l) => l.code === code)?.locale || 'en-IN'
}

export function nativeNameFor(code) {
  return LANGUAGES.find((l) => l.code === code)?.native || code
}

// ------------------------------------------------------------------
// i18n strings for shared UI surfaces (selector, voice prompts, disclaimers)
// Every voice feature always shows the English text alongside, so an
// incomplete translation never hides safety information.
// ------------------------------------------------------------------

export const STRINGS = {
  en: {
    chooseLanguage: 'Language',
    tapToSpeak: 'Tap to speak',
    listening: 'Listening…',
    processing: 'AI is understanding your message…',
    speaking: 'AI is responding…',
    youSaid: 'You said',
    edit: 'Edit',
    clear: 'Clear',
    useThis: 'Use This',
    micDenied: 'Microphone permission is required for voice input.',
    noSpeech: "No speech detected. Please try again or type instead.",
    unsupported: 'Voice recognition is not available in this browser. You can type instead.',
    langUnavailable: 'Voice recognition for this language is not available in your current browser. You can try another supported language or type your message.',
    playResponse: 'Play response',
    stop: 'Stop',
    startVoiceAssessment: 'Start Voice Assessment',
    disclaimer: 'This is a preliminary AI health assessment and not a medical diagnosis.',
    emergency: 'This may require urgent medical attention. Please contact a qualified healthcare professional or your local emergency service.',
    privacyNote: 'Voice input converts your speech into text for processing. Audio is not permanently stored unless you choose to save voice messages.',
  },
  hi: {
    chooseLanguage: 'भाषा',
    tapToSpeak: 'बोलने के लिए दबाएं',
    listening: 'सुन रहा हूँ…',
    processing: 'AI आपका संदेश समझ रहा है…',
    speaking: 'AI जवाब दे रहा है…',
    youSaid: 'आपने कहा',
    edit: 'संपादित करें',
    clear: 'साफ़ करें',
    useThis: 'इसका उपयोग करें',
    disclaimer: 'यह एक प्रारंभिक AI स्वास्थ्य मूल्यांकन है, चिकित्सा निदान नहीं।',
    emergency: 'इसमें तत्काल चिकित्सा ध्यान देने की आवश्यकता हो सकती है। कृपया योग्य स्वास्थ्य पेशेवर या आपातकालीन सेवा से संपर्क करें।',
    privacyNote: 'वॉइस इनपुट आपकी आवाज़ को प्रोसेसिंग के लिए टेक्स्ट में बदलता है। जब तक आप सहेजना न चुनें, ऑडियो स्थायी रूप से संग्रहीत नहीं होता।',
  },
  kn: {
    chooseLanguage: 'ಭಾಷೆ',
    tapToSpeak: 'ಮಾತನಾಡಲು ಒತ್ತಿ',
    listening: 'ಕೇಳುತ್ತಿದೆ…',
    youSaid: 'ನೀವು ಹೇಳಿದ್ದು',
    disclaimer: 'ಇದು ಪ್ರಾಥಮಿಕ AI ಆರೋಗ್ಯ ಮೌಲ್ಯಮಾಪನವಾಗಿದೆ, ವೈದ್ಯಕೀಯ ರೋಗನಿರ್ಣಯವಲ್ಲ.',
    emergency: 'ಇದಕ್ಕೆ ತುರ್ತು ವೈದ್ಯಕೀಯ ಗಮನ ಬೇಕಾಗಬಹುದು. ಅರ್ಹ ಆರೋಗ್ಯ ವೃತ್ತಿಪರರನ್ನು ಸಂಪರ್ಕಿಸಿ.',
    privacyNote: 'ಧ್ವನಿ ನಮೂದು ನಿಮ್ಮ ಮಾತನ್ನು ಪ್ರಕ್ರಿಯೆಗೊಳಿಸಲು ಪಠ್ಯವಾಗಿ ಪರಿವರ್ತಿಸುತ್ತದೆ. ನೀವು ಉಳಿಸಲು ಆಯ್ಕೆ ಮಾಡದ ಹೊರತು ಆಡಿಯೊ ಶಾಶ್ವತವಾಗಿ ಸಂಗ್ರಹಿಸಲಾಗುವುದಿಲ್ಲ.',
  },
  ta: {
    chooseLanguage: 'மொழி',
    tapToSpeak: 'பேச தட்டவும்',
    youSaid: 'நீங்கள் சொன்னது',
    disclaimer: 'இது ஒரு ஆரம்ப AI சுகாதார மதிப்பீடு, மருத்துவ கண்டறிதல் அல்ல.',
  },
  te: {
    chooseLanguage: 'భాష',
    tapToSpeak: 'మాట్లాడటానికి నొక్కండి',
    youSaid: 'మీరు చెప్పినది',
    disclaimer: 'ఇది ప్రాథమిక AI ఆరోగ్య మూల్యాంకనం, వైద్య నిర్ధారణ కాదు.',
  },
  mr: {
    chooseLanguage: 'भाषा',
    tapToSpeak: 'बोलण्यासाठी दाबा',
    youSaid: 'तुम्ही म्हटले',
    disclaimer: 'हे प्राथमिक AI आरोग्य मूल्यांकन आहे, वैद्यकीय निदान नाही.',
  },
  bn: {
    chooseLanguage: 'ভাষা',
    tapToSpeak: 'কথা বলতে চাপুন',
    youSaid: 'আপনি বলেছেন',
    disclaimer: 'এটি একটি প্রাথমিক AI স্বাস্থ্য মূল্যায়ন, চিকিৎসা নির্ণয় নয়।',
  },
  gu: {
    chooseLanguage: 'ભાષા',
    tapToSpeak: 'બોલવા માટે દબાવો',
    disclaimer: 'આ પ્રાથમિક AI આરોગ્ય મૂલ્યાંકન છે, તબીબી નિદાન નથી.',
  },
  ml: {
    chooseLanguage: 'ഭാഷ',
    tapToSpeak: 'സംസാരിക്കാൻ അമർത്തുക',
    disclaimer: 'ഇത് ഒരു പ്രാഥമിക AI ആരോഗ്യ വിലയിരുത്തലാണ്, വൈദ്യസംബന്ധമായ രോഗനിർണയമല്ല.',
  },
  pa: {
    chooseLanguage: 'ਭਾਸ਼ਾ',
    tapToSpeak: 'ਬੋਲਣ ਲਈ ਦਬਾਓ',
    disclaimer: 'ਇਹ ਸ਼ੁਰੂਆਤੀ AI ਸਿਹਤ ਮੁਲਾਂਕਣ ਹੈ, ਡਾਕਟਰੀ ਜਾਂਚ ਨਹੀਂ।',
  },
  ur: {
    chooseLanguage: 'زبان',
    tapToSpeak: 'بولنے کے لیے دبائیں',
    disclaimer: 'یہ ایک ابتدائی AI صحت کا جائزہ ہے، طبی تشخیص نہیں۔',
  },
}

/** English fallback merge so every key always resolves. */
export function stringsFor(code) {
  return { ...STRINGS.en, ...(STRINGS[code] || {}) }
}

export function VoiceProvider({ children }) {
  const storedUser = getStoredUser()

  const [language, setLanguageState] = useState(
    () => localStorage.getItem(LANG_KEY) || storedUser?.preferred_language || 'en',
  )
  const [prefs, setPrefs] = useState(() => {
    try {
      const raw = localStorage.getItem(VOICE_KEY)
      return raw
        ? JSON.parse(raw)
        : {
            voice_enabled: storedUser?.voice_enabled ?? false,
            auto_speak: storedUser?.auto_speak ?? false,
            save_voice_messages: storedUser?.save_voice_messages ?? false,
            speech_rate: storedUser?.speech_rate ?? 1.0,
          }
    } catch {
      return { voice_enabled: false, auto_speak: false, save_voice_messages: false, speech_rate: 1.0 }
    }
  })
  const [serverSynced, setServerSynced] = useState(false)

  // Pull server-side preferences once after login
  useEffect(() => {
    if (storedUser && !serverSynced) {
      setServerSynced(true)
      voiceAPI
        .getSettings()
        .then((settings) => {
          if (settings?.preferred_language) {
            setLanguageState(settings.preferred_language)
            localStorage.setItem(LANG_KEY, settings.preferred_language)
          }
          setPrefs((prev) => ({
            ...prev,
            voice_enabled: settings.voice_enabled ?? prev.voice_enabled,
            auto_speak: settings.auto_speak ?? prev.auto_speak,
            save_voice_messages: settings.save_voice_messages ?? prev.save_voice_messages,
            speech_rate: settings.speech_rate ?? prev.speech_rate,
          }))
        })
        .catch(() => { /* offline/unauthenticated: local prefs remain */ })
    }
  }, [storedUser, serverSynced])

  const setLanguage = useCallback(
    (code) => {
      setLanguageState(code)
      localStorage.setItem(LANG_KEY, code)
      voiceAPI
        .updateSettings({ preferred_language: code })
        .catch(() => { /* guest or offline: localStorage only */ })
    },
    [],
  )

  const updatePrefs = useCallback((patch) => {
    setPrefs((prev) => {
      const next = { ...prev, ...patch }
      localStorage.setItem(VOICE_KEY, JSON.stringify(next))
      voiceAPI
        .updateSettings(patch)
        .catch(() => { /* guest or offline: localStorage only */ })
      return next
    })
  }, [])

  const t = useMemo(() => stringsFor(language), [language])

  const value = useMemo(
    () => ({
      language,
      setLanguage,
      locale: localeFor(language),
      languages: LANGUAGES,
      t,
      prefs,
      updatePrefs,
    }),
    [language, setLanguage, t, prefs, updatePrefs],
  )

  return <VoiceContext.Provider value={value}>{children}</VoiceContext.Provider>
}

const VoiceContext = createContext(null)

export function useVoice() {
  const context = useContext(VoiceContext)
  if (!context) throw new Error('useVoice must be used inside a VoiceProvider')
  return context
}
