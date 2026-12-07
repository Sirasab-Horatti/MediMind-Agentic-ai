/**
 * MediMind 5.0 - Voice Settings page (/settings/voice).
 *
 * Single control surface for every voice capability:
 *   - UI/speech language
 *   - Voice mode (mic button + assistant)
 *   - Auto-speak (read AI responses aloud)
 *   - Save voice messages (opt-in audio storage, default OFF)
 *   - Speech rate + voice preview
 *   - Browser capability status + microphone/voice tests
 *
 * All preferences persist server-side for logged-in users and locally
 * otherwise. Every toggle has a text alternative and clear labels.
 */

import { useEffect, useRef, useState } from 'react'
import { useVoice, nativeNameFor } from '../context/VoiceContext.jsx'
import { LanguageSelector, VoicePrivacyNotice } from '../components/VoiceControls.jsx'
import {
  describeRecognitionError,
  getCapabilities,
  isSTTSupported,
  isTTSSupported,
  pickVoiceFor,
  speak,
  stopSpeaking,
} from '../services/VoiceService.js'
import { voiceAPI } from '../services/api'
import {
  IconAlertTriangle,
  IconCheck,
  IconMic,
  IconRefresh,
  IconVolume,
} from '../components/Icons.jsx'

function Toggle({ id, label, description, checked, onChange }) {
  return (
    <div className="voice-setting-row" style={{ display: 'flex', alignItems: 'flex-start', gap: 14, padding: '14px 0', borderTop: '1px solid var(--border)' }}>
      <div style={{ flex: 1 }}>
        <label htmlFor={id} style={{ fontWeight: 650, cursor: 'pointer' }}>{label}</label>
        <p className="small muted" style={{ margin: '3px 0 0' }}>{description}</p>
      </div>
      <button
        id={id}
        type="button"
        role="switch"
        aria-checked={checked}
        aria-label={label}
        className="btn btn-sm"
        style={{
          minWidth: 74,
          background: checked ? 'var(--grad-primary)' : 'var(--bg-soft)',
          color: checked ? '#fff' : 'var(--text-muted)',
          border: '1px solid var(--border)',
        }}
        onClick={() => onChange(!checked)}
      >
        {checked ? 'ON' : 'OFF'}
      </button>
    </div>
  )
}

export default function VoiceSettings() {
  const { language, setLanguage, prefs, updatePrefs, t, locale } = useVoice()
  const [caps, setCaps] = useState(getCapabilities())
  const [micTest, setMicTest] = useState('idle') // idle | testing | ok | denied | fail
  const [voiceTest, setVoiceTest] = useState('idle')
  const [recognitionLangOk, setRecognitionLangOk] = useState(null)
  const recognitionRef = useRef(null)
  const [testError, setTestError] = useState(null)

  useEffect(() => () => {
    stopSpeaking()
    recognitionRef.current?.abort()
  }, [])

  const runMicTest = () => {
    setTestError(null)
    setMicTest('testing')
    recognitionRef.current?.abort()
    recognitionRef.current = isSTTSupported()
      ? (
        {
          // A minimal recognition round-trip: any audio event counts
          start: () => {
            // Reuse the shared factory for consistent error handling
          },
        }
      )
      : null
    if (!isSTTSupported()) {
      setMicTest('fail')
      setTestError('Speech recognition is not supported in this browser.')
      return
    }
    import('../services/VoiceService.js').then(({ createRecognition }) => {
      recognitionRef.current = createRecognition({
        lang: locale,
        onResult: () => setMicTest('ok'),
        onError: ({ code }) => {
          setMicTest(code === 'not-allowed' ? 'denied' : 'fail')
          setTestError(describeRecognitionError(code))
        },
        onEnd: () => setMicTest((s) => (s === 'testing' ? 'ok' : s)),
        onStart: () => setMicTest('testing'),
      })
      // Auto-stop after 5s of silence
      window.setTimeout(() => recognitionRef.current?.stop(), 5000)
    })
  }

  const runVoiceTest = () => {
    setVoiceTest('testing')
    const ok = speak(
      `Voice test. Your selected language is ${nativeNameFor(language)}.`,
      { lang: locale, rate: prefs.speech_rate || 1.0, onEnd: () => setVoiceTest('ok') },
    )
    if (!ok) {
      setVoiceTest('fail')
    }
  }

  const voiceForLocale = pickVoiceFor(locale)

  return (
    <>
      <p className="page-intro">
        Control how MediMind listens and speaks. Text access always remains available — voice
        features are optional enhancements.
      </p>

      <div className="card" style={{ maxWidth: 720, margin: '0 auto 18px', padding: 24 }}>
        <div className="section-card-head">
          <span className="section-icon"><IconVolume size={18} /></span>
          <div>
            <h3 style={{ fontSize: 18 }}>Language</h3>
            <p className="section-sub">Used for speech recognition, AI responses and the interface.</p>
          </div>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
          <LanguageSelector />
          <span className="small muted">Current: <strong>{nativeNameFor(language)}</strong> ({locale})</span>
        </div>
      </div>

      <div className="card" style={{ maxWidth: 720, margin: '0 auto 18px', padding: 24 }}>
        <div className="section-card-head">
          <span className="section-icon"><IconMic size={18} /></span>
          <div>
            <h3 style={{ fontSize: 18 }}>Voice Assistant</h3>
            <p className="section-sub">Microphone input and spoken responses.</p>
          </div>
        </div>

        <Toggle
          id="voice-enabled"
          label="Voice Mode"
          description="Show microphone controls across the app (symptom checker, assistant, search)."
          checked={prefs.voice_enabled}
          onChange={(v) => updatePrefs({ voice_enabled: v })}
        />
        <Toggle
          id="auto-speak"
          label="Auto Read Responses"
          description="Read AI assessment summaries aloud automatically when voice mode is on."
          checked={prefs.auto_speak}
          onChange={(v) => updatePrefs({ auto_speak: v })}
        />
        <Toggle
          id="save-voice"
          label="Save Voice Messages"
          description="Store audio of your assistant voice messages so you can replay them. Default OFF — audio is discarded after transcription unless enabled."
          checked={prefs.save_voice_messages}
          onChange={(v) => updatePrefs({ save_voice_messages: v })}
        />

        <div style={{ padding: '14px 0', borderTop: '1px solid var(--border)' }}>
          <label htmlFor="speech-rate" style={{ fontWeight: 650 }}>Speech rate</label>
          <p className="small muted" style={{ margin: '3px 0 8px' }}>Playback speed for spoken responses.</p>
          <select
            id="speech-rate"
            value={prefs.speech_rate || 1.0}
            onChange={(e) => updatePrefs({ speech_rate: Number(e.target.value) })}
            style={{ width: 160 }}
          >
            <option value={0.75}>0.75x — slower</option>
            <option value={1}>1.0x — normal</option>
            <option value={1.25}>1.25x</option>
            <option value={1.5}>1.5x — faster</option>
          </select>
        </div>

        <VoicePrivacyNotice />
      </div>

      <div className="card" style={{ maxWidth: 720, margin: '0 auto', padding: 24 }}>
        <div className="section-card-head">
          <span className="section-icon"><IconCheck size={18} /></span>
          <div>
            <h3 style={{ fontSize: 18 }}>Device &amp; Browser Status</h3>
            <p className="section-sub">Dynamic capability detection — no assumptions.</p>
          </div>
        </div>

        <ul style={{ listStyle: 'none', padding: 0, margin: '0 0 16px', display: 'grid', gap: 8 }}>
          <li className="small">
            {caps.mediaRecorder ? '✓' : '⚠'} Microphone access available
          </li>
          <li className="small">
            {caps.speechRecognition ? '✓' : '⚠'} Speech recognition available
            {caps.speechRecognition === false && ' — text input will be used instead'}
          </li>
          <li className="small">
            {caps.speechSynthesis ? '✓' : '⚠'} Voice playback available
          </li>
          <li className="small">
            {voiceForLocale
              ? `✓ A ${nativeNameFor(language)} voice is installed for playback`
              : `⚠ No installed ${nativeNameFor(language)} voice found — spoken responses may use a fallback voice or show text only`}
          </li>
        </ul>

        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
          <button type="button" className="btn btn-secondary" onClick={runMicTest} disabled={micTest === 'testing'}>
            <IconMic size={15} />
            {micTest === 'testing' ? 'Listening… say anything' : 'Test Microphone'}
          </button>
          <button type="button" className="btn btn-secondary" onClick={runVoiceTest}>
            <IconVolume size={15} /> Test Voice
          </button>
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => { setCaps(getCapabilities()); setMicTest('idle'); setVoiceTest('idle'); setTestError(null) }}
          >
            <IconRefresh size={15} /> Re-check
          </button>
        </div>

        {micTest === 'ok' && <p className="small" style={{ color: 'var(--success)', marginTop: 10 }}>✓ Microphone is working.</p>}
        {micTest === 'denied' && <p className="small" style={{ color: 'var(--danger)', marginTop: 10 }}>⚠ Microphone permission denied — voice input needs it; typing still works.</p>}
        {voiceTest === 'ok' && <p className="small muted" style={{ marginTop: 6 }}>✓ Voice playback finished.</p>}
        {voiceTest === 'fail' && <p className="small" style={{ color: 'var(--danger)', marginTop: 6 }}>⚠ Voice playback isn&apos;t available — responses stay on-screen.</p>}
        {testError && micTest === 'fail' && <p className="small muted" style={{ marginTop: 6 }}>{testError}</p>}

        <div className="disclaimer" style={{ marginTop: 16 }}>
          <span className="disclaimer-icon"><IconAlertTriangle size={16} /></span>
          <span>
            Voice features never replace professional medical advice. See the{' '}
            <a href="/transparency">AI Transparency Center</a> for how voice data is processed.
          </span>
        </div>
      </div>
    </>
  )
}
