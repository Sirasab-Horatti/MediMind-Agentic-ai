/**
 * MediMind 5.0 - VoiceService.
 *
 * Single abstraction over the browser speech stack so UI components never
 * touch Web Speech API internals and the engine can later be swapped
 * (e.g. server-side Whisper) without touching the app.
 *
 * Capabilities:
 *   isSTTSupported() / isTTSSupported() / isRecorderSupported()
 *   createRecognition({lang, onResult, onError, onEnd, onStateChange})
 *   speak(text, {lang, rate, onStart, onEnd}) / stopSpeaking()
 *   matchLocale(supportedLocales) / getVoicesFor(lang)
 *
 * Everything degrades gracefully: no Web Speech API -> text fallback,
 * never a crash, never a fabricated transcript.
 */

// ------------------------------------------------------------------
// Capability detection (dynamic - browsers differ)
// ------------------------------------------------------------------

const SR = () =>
  typeof window !== 'undefined' && (window.SpeechRecognition || window.webkitSpeechRecognition)

export function isSTTSupported() {
  return Boolean(SR())
}

export function isTTSSupported() {
  return typeof window !== 'undefined' && 'speechSynthesis' in window
}

export function isRecorderSupported() {
  return (
    typeof navigator !== 'undefined' &&
    navigator.mediaDevices &&
    typeof navigator.mediaDevices.getUserMedia === 'function' &&
    typeof window.MediaRecorder !== 'undefined'
  )
}

export function getCapabilities() {
  return {
    speechRecognition: isSTTSupported(),
    speechSynthesis: isTTSSupported(),
    mediaRecorder: isRecorderSupported(),
  }
}

// ------------------------------------------------------------------
// Speech recognition
// ------------------------------------------------------------------

/**
 * Create and start a recognition session.
 * Returns a controller { stop(), abort(), recognition }.
 * All callbacks are optional and wrapped so recognition errors never
 * bubble up as uncaught exceptions.
 */
export function createRecognition({
  lang = 'en-IN',
  interimResults = false,
  continuous = false,
  maxAlternatives = 1,
  onResult,
  onError,
  onEnd,
  onStart,
} = {}) {
  const RecognitionCtor = SR()
  if (!RecognitionCtor) {
    onError?.({ code: 'unsupported', message: 'Speech recognition is not supported in this browser.' })
    return null
  }

  let recognition
  try {
    recognition = new RecognitionCtor()
  } catch (err) {
    onError?.({ code: 'init-failed', message: String(err?.message || err) })
    return null
  }

  recognition.lang = lang
  recognition.interimResults = interimResults
  recognition.continuous = continuous
  recognition.maxAlternatives = maxAlternatives

  recognition.onstart = () => {
    try {
      onStart?.()
    } catch { /* listener bug must not break recognition */ }
  }
  recognition.onresult = (event) => {
    try {
      let transcript = ''
      for (let i = event.resultIndex; i < event.results.length; i += 1) {
        if (event.results[i].isFinal) transcript += event.results[i][0].transcript
      }
      onResult?.({
        transcript: transcript.trim(),
        confidence: event.results?.[event.resultIndex]?.[0]?.confidence ?? null,
      })
    } catch { /* ignore malformed results */ }
  }
  recognition.onerror = (event) => {
    try {
      onError?.({ code: event?.error || 'unknown', message: event?.message || '' })
    } catch { /* ignore */ }
  }
  recognition.onend = () => {
    try {
      onEnd?.()
    } catch { /* ignore */ }
  }

  try {
    recognition.start()
  } catch {
    onError?.({ code: 'start-failed', message: 'Could not start the microphone.' })
    return null
  }

  return {
    stop: () => {
      try {
        recognition.stop()
      } catch { /* ignore */ }
    },
    abort: () => {
      try {
        recognition.abort()
      } catch { /* ignore */ }
    },
    recognition,
  }
}

/** Human-readable copy for recognition error codes (text fallbacks included). */
export function describeRecognitionError(code) {
  const map = {
    'not-allowed': 'Microphone permission is required for voice input. Enable it in your browser settings or type instead.',
    'service-not-allowed': 'Microphone access was blocked. You can type your message instead.',
    'no-speech': 'No speech was detected. Please try again or type your message.',
    'audio-capture': 'No microphone was found. Please type your message instead.',
    network: 'Speech recognition needs a network connection. You can type your message instead.',
    aborted: 'Listening was cancelled.',
    unsupported: 'Voice recognition is not available in your current browser. You can type your message.',
    'start-failed': 'Could not start the microphone. Please try again or type instead.',
    'init-failed': 'Voice input could not start. Please type your message instead.',
    unknown: "Sorry, I couldn't understand the audio. Please try again or type instead.",
  }
  return map[code] || map.unknown
}

// ------------------------------------------------------------------
// Speech synthesis (text-to-speech)
// ------------------------------------------------------------------

let currentUtterance = null

/**
 * Speak text in the given language. Resolves true when playback started,
 * false when TTS is unavailable (callers then show the text response only).
 */
export function speak(text, { lang = 'en-IN', rate = 1.0, voice = null, onStart, onEnd } = {}) {
  if (!isTTSSupported() || !text) {
    return Promise.resolve(false)
  }
  // Stop anything already speaking so responses never overlap
  stopSpeaking()

  const synth = window.speechSynthesis
  const utterance = new SpeechSynthesisUtterance(text)
  utterance.lang = lang
  utterance.rate = rate

  const match = voice || pickVoiceFor(lang)
  if (match) utterance.voice = match

  currentUtterance = utterance
  if (onStart) utterance.onstart = () => onStart()
  utterance.onend = () => {
    if (currentUtterance === utterance) currentUtterance = null
    onEnd?.()
  }
  utterance.onerror = () => {
    if (currentUtterance === utterance) currentUtterance = null
    onEnd?.()
  }

  synth.speak(utterance)
  return Promise.resolve(true)
}

export function stopSpeaking() {
  if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
    try {
      window.speechSynthesis.cancel()
    } catch { /* ignore */ }
  }
  currentUtterance = null
}

export function isSpeaking() {
  return typeof window !== 'undefined' && 'speechSynthesis' in window
    ? window.speechSynthesis.speaking
    : false
}

/** Pick the best installed voice for a locale (exact -> language prefix -> none). */
export function pickVoiceFor(locale) {
  if (!isTTSSupported()) return null
  try {
    const voices = window.speechSynthesis.getVoices()
    if (!voices?.length) return null
    const langLower = (locale || '').toLowerCase()
    const base = langLower.split('-')[0]
    return (
      voices.find((v) => v.lang.toLowerCase() === langLower) ||
      voices.find((v) => v.lang.toLowerCase().replace('_', '-') === langLower) ||
      voices.find((v) => v.lang.toLowerCase().startsWith(base)) ||
      null
    )
  } catch {
    return null
  }
}

/** Check whether the browser has TTS voices for a locale. */
export function hasVoiceFor(locale) {
  return Boolean(pickVoiceFor(locale))
}

// ------------------------------------------------------------------
// Voice-search grammar (safe navigation commands)
// ------------------------------------------------------------------

/**
 * Map a spoken transcript to a safe UI navigation command.
 * Only benign navigation/actions - never clinical or destructive ones.
 * Multilingual phrases can be added per language over time.
 */
export function matchVoiceCommand(transcript) {
  const text = (transcript || '').toLowerCase().trim()
  if (!text) return null
  const rules = [
    [/\b(start|run|begin|do)\b.*\b(assessment|check)\b|\bcheck my symptoms\b/, { command: 'start_assessment', route: '/symptom-checker' }],
    [/\bvoice assessment\b|\bstart voice\b/, { command: 'voice_assessment', route: '/voice-assessment' }],
    [/\b(show|open|view)\b.*\b(medical reports?|uploaded reports?)\b/, { command: 'medical_reports', route: '/medical-reports' }],
    [/\b(show|open|view)\b.*\b(cardiac|heart) (reports?|dashboard)\b|\bcardiac dashboard\b/, { command: 'cardiac', route: '/cardiac' }],
    [/\b(show|open|view)\b.*\b(diabetes|sugar) (reports?|dashboard)\b|\bdiabetes dashboard\b/, { command: 'diabetes', route: '/diabetes' }],
    [/\b(show|open|view)\b.*\b(reports?|report)\b/, { command: 'reports', route: '/reports' }],
    [/\b(health )?timeline\b|\bhistory\b/, { command: 'timeline', route: '/health-timeline' }],
    [/\b(monitoring|monitor my health)\b/, { command: 'monitoring', route: '/monitoring' }],
    [/\b(alerts?|notifications)\b/, { command: 'alerts', route: '/alerts' }],
    [/\b(health )?summary\b/, { command: 'summary', route: '/health-summary' }],
    [/\bprofile\b|\bmy account\b/, { command: 'profile', route: '/profile' }],
    [/\b(voice )?settings\b/, { command: 'voice_settings', route: '/settings/voice' }],
    [/\b(transparency|how (do|does) (you|this) work)\b/, { command: 'transparency', route: '/transparency' }],
    [/\b(go back|back)\b/, { command: 'back' }],
    [/\b(stop speaking|be quiet|shut up)\b/, { command: 'stop_speaking' }],
  ]
  for (const [pattern, action] of rules) {
    if (pattern.test(text)) return action
  }
  return null
}

// ------------------------------------------------------------------
// Audio helpers (MediaRecorder wrapper for optional voice storage)
// ------------------------------------------------------------------

/**
 * Record audio with pause/resume/stop/cancel. Returns a controller.
 * onData gives Blob chunks; onStop resolves { blob, duration }.
 */
export function createRecorder({ onData, onStop, onError } = {}) {
  if (!isRecorderSupported()) {
    onError?.('recorder-unsupported')
    return null
  }
  let mediaStream = null
  let recorder = null
  let chunks = []
  let startedAt = 0
  let pausedTotal = 0
  let pauseStart = 0
  // Overridable per-recording: lets a caller attach the stop handler after
  // construction (e.g. when the transcript arrives from SpeechRecognition).
  const controller = { onStopRef: onStop || null }

  const cleanup = () => {
    try {
      mediaStream?.getTracks().forEach((track) => track.stop())
    } catch { /* ignore */ }
  }

  return {
    start: async () => {
      try {
        mediaStream = await navigator.mediaDevices.getUserMedia({ audio: true })
        recorder = new MediaRecorder(mediaStream)
        chunks = []
        recorder.ondataavailable = (event) => {
          if (event.data?.size) {
            chunks.push(event.data)
            onData?.(event.data)
          }
        }
        recorder.onstop = () => {
          const blob = new Blob(chunks, { type: recorder.mimeType || 'audio/webm' })
          const duration = (Date.now() - startedAt - pausedTotal) / 1000
          cleanup()
          const result = { blob, duration: Math.max(0, duration), mimeType: recorder.mimeType }
          if (controller.onStopRef) controller.onStopRef(result)
          onStop?.(result)
        }
        recorder.start(1000)
        startedAt = Date.now()
        pausedTotal = 0
        return true
      } catch (err) {
        cleanup()
        onError?.(err?.name === 'NotAllowedError' ? 'permission-denied' : 'recorder-failed')
        return false
      }
    },
    pause: () => {
      try {
        if (recorder?.state === 'recording') {
          recorder.pause()
          pauseStart = Date.now()
        }
      } catch { /* ignore */ }
    },
    resume: () => {
      try {
        if (recorder?.state === 'paused') {
          pausedTotal += Date.now() - pauseStart
          recorder.resume()
        }
      } catch { /* ignore */ }
    },
    stop: () => {
      try {
        recorder?.stop()
      } catch { /* ignore */ }
    },
    cancel: () => {
      try {
        if (recorder) recorder.onstop = null
        recorder?.stop()
      } catch { /* ignore */ }
      cleanup()
    },
  }
}
