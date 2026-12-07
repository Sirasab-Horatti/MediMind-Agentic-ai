/**
 * MediMind 5.0 - reusable voice UI components.
 *
 * Every voice action has a text alternative (accessibility rule):
 *   - VoiceButton: mic button with states idle/listening/error/unsupported
 *   - TranscriptPreview: "You said ..." with Edit / Clear / Use This
 *   - LanguageSelector: globe dropdown for the 11 supported languages
 *   - AudioPlayerBar: play/stop + rate control for TTS responses
 *   - VoicePrivacyNotice: one-line consent info shown before first use
 *   - useVoiceCommands: optional navigation-by-voice hook
 */

import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useVoice, localeFor, nativeNameFor } from '../context/VoiceContext.jsx'
import {
  describeRecognitionError,
  isSTTSupported,
  isTTSSupported,
  matchVoiceCommand,
  speak,
  stopSpeaking,
  createRecognition,
} from '../services/VoiceService.js'
import { IconGlobe, IconMic, IconStop, IconVolume } from './Icons.jsx'

// ------------------------------------------------------------------
// VoiceButton - primary mic control with clear visual states
// ------------------------------------------------------------------

export function VoiceButton({
  onTranscript,
  label,
  listeningLabel,
  size = 'md',
  className = '',
  autoSubmit = false,
  onAutoSubmit,
}) {
  const { locale, t, language } = useVoice()
  const [state, setState] = useState('idle') // idle | listening | error | unsupported
  const [errorMsg, setErrorMsg] = useState(null)
  const [lastError, setLastError] = useState(null) // {code}
  const recognitionRef = useRef(null)

  const effectiveLocale = localeFor(language) || locale

  const stop = () => {
    recognitionRef.current?.stop()
    recognitionRef.current = null
  }

  const start = () => {
    if (!isSTTSupported()) {
      setState('unsupported')
      return
    }
    setState('idle')
    setErrorMsg(null)
    recognitionRef.current = createRecognition({
      lang: effectiveLocale,
      onResult: ({ transcript }) => {
        if (transcript) {
          onTranscript?.(transcript)
          if (autoSubmit) onAutoSubmit?.(transcript)
        }
      },
      onError: ({ code }) => {
        setLastError({ code })
        setErrorMsg(describeRecognitionError(code))
        setState('error')
      },
      onEnd: () => {
        setState((s) => (s === 'listening' ? 'idle' : s))
        recognitionRef.current = null
      },
      onStart: () => setState('listening'),
    })
  }

  useEffect(() => stop, [])

  const big = size === 'lg'
  const isListening = state === 'listening'

  return (
    <div className={`voice-control ${className}`}>
      {isListening ? (
        <button
          type="button"
          className={`btn btn-danger ${big ? 'btn-lg' : ''} voice-mic listening`}
          onClick={stop}
          aria-label={listeningLabel || t.stop}
        >
          <span className="status-dot pulse" />
          {listeningLabel || t.listening}
        </button>
      ) : (
        <button
          type="button"
          className={`btn btn-primary ${big ? 'btn-lg' : ''} voice-mic`}
          onClick={start}
          aria-label={label || t.tapToSpeak}
        >
          <IconMic size={big ? 20 : 16} />
          {label || t.tapToSpeak}
        </button>
      )}

      {state === 'unsupported' && (
        <p className="small muted" role="status">{t.unsupported}</p>
      )}
      {state === 'error' && errorMsg && (
        <div className="voice-error" role="alert">
          <span>{errorMsg}</span>
          <div style={{ display: 'flex', gap: 8, marginTop: 8 }}>
            <button type="button" className="btn btn-secondary btn-sm" onClick={start}>
              Try Again
            </button>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => { setState('idle'); setErrorMsg(null) }}
            >
              Use Text Instead
            </button>
          </div>
          {lastError?.code === 'not-allowed' && (
            <p className="small muted" style={{ marginTop: 6 }}>
              Permission denied. You can re-enable the microphone in your browser&apos;s site settings.
            </p>
          )}
        </div>
      )}
    </div>
  )
}

// ------------------------------------------------------------------
// TranscriptPreview - "You said ..." gate before anything is submitted
// ------------------------------------------------------------------

export function TranscriptPreview({ transcript, onUse, onClear, useLabel }) {
  const { t } = useVoice()
  if (!transcript) return null
  return (
    <div className="transcript-preview" role="region" aria-label="Speech transcript preview">
      <div className="transcript-head">
        <span className="small" style={{ fontWeight: 650 }}>{t.youSaid}:</span>
      </div>
      <p className="transcript-text" style={{ margin: '4px 0 10px' }}>
        &ldquo;{transcript}&rdquo;
      </p>
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
        <button type="button" className="btn btn-primary btn-sm" onClick={onUse}>
          {useLabel || t.useThis}
        </button>
        <button type="button" className="btn btn-secondary btn-sm" onClick={onClear}>
          {t.clear}
        </button>
        <span className="small muted" style={{ alignSelf: 'center' }}>
          You can edit the text before using it.
        </span>
      </div>
    </div>
  )
}

// ------------------------------------------------------------------
// LanguageSelector - globe dropdown, persists via VoiceContext
// ------------------------------------------------------------------

export function LanguageSelector({ compact = false }) {
  const { language, setLanguage, languages, t } = useVoice()
  const [open, setOpen] = useState(false)
  const ref = useRef(null)

  useEffect(() => {
    const close = (event) => {
      if (ref.current && !ref.current.contains(event.target)) setOpen(false)
    }
    document.addEventListener('mousedown', close)
    return () => document.removeEventListener('mousedown', close)
  }, [])

  return (
    <div className="lang-selector" ref={ref} style={{ position: 'relative' }}>
      <button
        type="button"
        className={compact ? 'icon-btn' : 'btn btn-secondary btn-sm'}
        aria-label={`${t.chooseLanguage}: ${nativeNameFor(language)}`}
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
      >
        <IconGlobe size={16} />
        {!compact && <span style={{ marginLeft: 6 }}>{nativeNameFor(language)}</span>}
      </button>
      {open && (
        <div
          className="lang-menu"
          role="listbox"
          aria-label={t.chooseLanguage}
          style={{
            position: 'absolute', right: 0, top: 'calc(100% + 6px)', zIndex: 60,
            background: 'var(--surface)', border: '1px solid var(--border)',
            borderRadius: 'var(--radius-sm)', boxShadow: 'var(--shadow-md, 0 8px 24px rgba(15,23,42,0.15))',
            minWidth: 180, maxHeight: 320, overflowY: 'auto',
          }}
        >
          {languages.map((lang) => (
            <button
              key={lang.code}
              type="button"
              role="option"
              aria-selected={lang.code === language}
              className="lang-option"
              style={{
                display: 'flex', alignItems: 'center', justifyContent: 'space-between',
                gap: 12, width: '100%', padding: '9px 14px', cursor: 'pointer',
                background: lang.code === language ? 'var(--bg-soft)' : 'none',
                border: 'none', textAlign: 'left', fontWeight: lang.code === language ? 650 : 400,
              }}
              onClick={() => { setLanguage(lang.code); setOpen(false) }}
            >
              <span>{lang.native}</span>
              <span className="small muted">{lang.code.toUpperCase()}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  )
}

// ------------------------------------------------------------------
// AudioPlayerBar - TTS playback for AI responses
// ------------------------------------------------------------------

export function AudioPlayerBar({ text, label, autoSpeak = false }) {
  const { locale, prefs } = useVoice()
  const [playing, setPlaying] = useState(false)
  const [available, setAvailable] = useState(true)
  const [rate, setRate] = useState(prefs.speech_rate || 1.0)

  useEffect(() => setRate(prefs.speech_rate || 1.0), [prefs.speech_rate])

  const play = useCallback(() => {
    if (!isTTSSupported()) {
      setAvailable(false)
      return
    }
    speak(text, { lang: locale, rate, onStart: () => setPlaying(true), onEnd: () => setPlaying(false) })
  }, [text, locale, rate])

  const stop = useCallback(() => {
    stopSpeaking()
    setPlaying(false)
  }, [])

  useEffect(() => {
    if (autoSpeak && text) {
      const timer = setTimeout(() => play(), 400)
      return () => clearTimeout(timer)
    }
    return undefined
  }, [autoSpeak, text, play])

  useEffect(() => () => stopSpeaking(), [])

  if (!text) return null

  return (
    <div className="audio-bar" style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
      {playing ? (
        <button type="button" className="btn btn-secondary btn-sm" onClick={stop} aria-label="Stop playback">
          <IconStop size={14} /> Stop
        </button>
      ) : (
        <button type="button" className="btn btn-secondary btn-sm" onClick={play} aria-label={label || 'Listen'}>
          <IconVolume size={14} /> {label || 'Listen'}
        </button>
      )}
      <select
        aria-label="Speech rate"
        value={rate}
        onChange={(e) => setRate(Number(e.target.value))}
        style={{ width: 'auto', padding: '4px 8px' }}
      >
        <option value={0.75}>0.75x</option>
        <option value={1}>1.0x</option>
        <option value={1.25}>1.25x</option>
        <option value={1.5}>1.5x</option>
      </select>
      {!available && <span className="small muted">Voice playback isn&apos;t available — the text response is shown above.</span>}
    </div>
  )
}

// ------------------------------------------------------------------
// VoicePrivacyNotice - concise consent info (first-use + settings)
// ------------------------------------------------------------------

export function VoicePrivacyNotice({ dense = false }) {
  const { t } = useVoice()
  return (
    <p className={`small muted voice-privacy ${dense ? '' : 'voice-privacy-lg'}`} style={!dense ? { marginTop: 10 } : undefined}>
      🔒 {t.privacyNote}
    </p>
  )
}

// ------------------------------------------------------------------
// useVoiceCommands - safe navigation commands (opt-in per surface)
// ------------------------------------------------------------------

export function useVoiceCommands({ enabled = false, onCommand } = {}) {
  const navigate = useNavigate()
  const { locale } = useVoice()
  const [listening, setListening] = useState(false)
  const recognitionRef = useRef(null)

  const stop = useCallback(() => {
    recognitionRef.current?.stop()
    recognitionRef.current = null
    setListening(false)
  }, [])

  const start = useCallback(() => {
    if (!enabled || !isSTTSupported()) return
    stop()
    recognitionRef.current = createRecognition({
      lang: locale,
      continuous: false,
      onResult: ({ transcript }) => {
        const action = matchVoiceCommand(transcript)
        if (action) {
          if (action.command === 'stop_speaking') stopSpeaking()
          else if (action.command === 'back') navigate(-1)
          else if (action.route) navigate(action.route)
          onCommand?.(action, transcript)
        }
      },
      onEnd: () => setListening(false),
      onStart: () => setListening(true),
    })
  }, [enabled, locale, navigate, onCommand, stop])

  useEffect(() => () => stop(), [stop])

  return { listening, start, stop }
}
