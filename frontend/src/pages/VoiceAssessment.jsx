/**
 * MediMind 5.0 - guided Voice Assessment flow (/voice-assessment).
 *
 * The hands-free version of the symptom checker:
 *   choose language -> hear the prompt (TTS) -> speak symptoms ->
 *   review/edit the transcript ("You said ...") -> confirm ->
 *   NLP + agent pipeline (identical to typed input) -> assessment ->
 *   spoken summary + report link.
 *
 * Uses the EXISTING /prediction/predict endpoint; no separate voice
 * pipeline, no separate diagnosis agent.
 */

import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useVoice } from '../context/VoiceContext.jsx'
import {
  AudioPlayerBar,
  LanguageSelector,
  TranscriptPreview,
  VoicePrivacyNotice,
} from '../components/VoiceControls.jsx'
import {
  createRecognition,
  describeRecognitionError,
  isSTTSupported,
  speak,
  stopSpeaking,
} from '../services/VoiceService.js'
import {
  IconAlertTriangle,
  IconArrowRight,
  IconCheck,
  IconMic,
  IconRefresh,
} from '../components/Icons.jsx'
import { predictionAPI, getErrorMessage } from '../services/api'

const STEPS = [
  { key: 'language', title: 'Choose your language' },
  { key: 'speak', title: 'Tell us your symptoms' },
  { key: 'confirm', title: 'Confirm what we heard' },
  { key: 'analyzing', title: 'AI agents are analyzing' },
  { key: 'result', title: 'Your preliminary assessment' },
]

export default function VoiceAssessment() {
  const navigate = useNavigate()
  const { language, locale, t, prefs } = useVoice()
  const [step, setStep] = useState('language')
  const [transcript, setTranscript] = useState('')
  const [editedTranscript, setEditedTranscript] = useState('')
  const [listening, setListening] = useState(false)
  const [error, setError] = useState(null)
  const [result, setResult] = useState(null)
  const [assessment, setAssessment] = useState(null)
  const [age, setAge] = useState('')
  const [gender, setGender] = useState('')
  const recognitionRef = useRef(null)

  useEffect(() => () => stopSpeaking(), [])

  const confirmTranscript = () => {
    const text = (editedTranscript || transcript).trim()
    if (!text) return
    setStep('analyzing')
    setError(null)
    predictionAPI
      .predict({
        text,
        language,
        age: age ? Number(age) : undefined,
        gender: gender || undefined,
        save_history: true,
      })
      .then((data) => {
        setAssessment(data)
        setResult(data)
        sessionStorage.setItem(
          'medimind_last_assessment',
          JSON.stringify({ ...data, executed_agents: data.executed_agents || [] }),
        )
        setStep('result')
        // Speak only the gated assessment. The model's top match is never
        // spoken as a possible condition (MediMind 12.0).
        const gate = data.patient_assessment
        if (prefs.voice_enabled && prefs.auto_speak && gate) {
          const spoken = gate.status === 'POSSIBLE_CONDITION' && gate.condition
            ? `${gate.patient_message} This is not a medical diagnosis. Please consult a doctor.`
            : `${gate.headline}. ${gate.patient_message} This is not a medical diagnosis. Please consult a doctor.`
          speak(spoken, { lang: locale, rate: prefs.speech_rate || 1.0 })
        }
      })
      .catch((err) => {
        // MediMind 6.5: distinguish the speech layer from the AI layer.
        // If the transcript came from the microphone, STT worked - only the
        // assessment service failed, and the wording must say exactly that.
        const cameFromVoice = Boolean((transcript || '').trim() && !(editedTranscript || '').trim())
        setError(
          cameFromVoice
            ? 'Voice input is working, but the assessment service is temporarily unavailable. Your recorded symptoms are kept below - try again or type instead.'
            : getErrorMessage(err),
        )
        setStep('confirm')
      })
  }

  const startListening = () => {
    if (!isSTTSupported()) {
      setError('Voice recognition is not available in this browser. You can type instead.')
      return
    }
    setError(null)
    setTranscript('')
    setEditedTranscript('')
    recognitionRef.current?.abort()
    recognitionRef.current = createRecognition({
      lang: locale,
      onResult: ({ transcript: spoken }) => {
        setTranscript(spoken)
        setEditedTranscript(spoken)
        setStep('confirm')
      },
      onError: ({ code }) => {
        setError(describeRecognitionError(code))
        setListening(false)
      },
      onStart: () => setListening(true),
      onEnd: () => setListening(false),
    })
  }

  const reset = () => {
    stopSpeaking()
    setStep('language')
    setTranscript('')
    setEditedTranscript('')
    setResult(null)
    setAssessment(null)
    setError(null)
  }

  const stepIndex = STEPS.findIndex((s) => s.key === step)

  return (
    <>
      <p className="page-intro">
        A complete hands-free assessment: speak in your language, confirm the transcript, and the
        same AI agents and ML model used for typed assessments produce your preliminary result.
      </p>

      {/* Step track */}
      <div className="voice-steps" style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 16 }}>
        {STEPS.map((s, i) => (
          <span
            key={s.key}
            className="badge"
            style={{
              opacity: i === stepIndex ? 1 : i < stepIndex ? 0.75 : 0.45,
              background: i === stepIndex ? 'var(--grad-primary)' : undefined,
              color: i === stepIndex ? '#fff' : undefined,
            }}
          >
            {i < stepIndex ? '✓' : i + 1} {s.title}
          </span>
        ))}
      </div>

      {/* Step 1: language */}
      {step === 'language' && (
        <div className="card" style={{ maxWidth: 620, margin: '0 auto', textAlign: 'center', padding: 28 }}>
          <h3 style={{ fontSize: 20 }}>🌐 {t.chooseLanguage}</h3>
          <p className="muted small" style={{ margin: '6px 0 18px' }}>
            Speak and read in the language you are most comfortable with.
          </p>
          <div style={{ display: 'flex', justifyContent: 'center' }}>
            <LanguageSelector />
          </div>
          <div style={{ marginTop: 20 }}>
            <button type="button" className="btn btn-primary btn-lg" onClick={() => setStep('speak')}>
              <IconMic size={18} />
              {t.startVoiceAssessment}
            </button>
          </div>
          <VoicePrivacyNotice />
        </div>
      )}

      {/* Step 2: speak */}
      {step === 'speak' && (
        <div className="card" style={{ maxWidth: 620, margin: '0 auto', textAlign: 'center', padding: 28 }}>
          <h3 style={{ fontSize: 20 }}>Please tell me what symptoms you are experiencing</h3>
          <p className="muted small" style={{ margin: '6px 0 18px' }}>
            Example: “I have fever and headache since yesterday” — in your own words.
          </p>
          {listening ? (
            <button type="button" className="btn btn-danger btn-lg voice-mic listening" onClick={() => recognitionRef.current?.stop()}>
              <span className="status-dot pulse" />
              {t.listening}
            </button>
          ) : (
            <button type="button" className="btn btn-primary btn-lg voice-mic" onClick={startListening}>
              <IconMic size={18} />
              {t.tapToSpeak}
            </button>
          )}
          {error && (
            <div className="voice-error" role="alert" style={{ marginTop: 12 }}>
              <span>{error}</span>
              <div style={{ display: 'flex', gap: 8, justifyContent: 'center', marginTop: 8 }}>
                <button type="button" className="btn btn-secondary btn-sm" onClick={startListening}>Try Again</button>
                <button type="button" className="btn btn-secondary btn-sm" onClick={() => setStep('confirm')}>
                  Type Instead
                </button>
              </div>
            </div>
          )}
          <div style={{ marginTop: 18 }}>
            <label htmlFor="va-text">Or type your symptoms</label>
            <textarea
              id="va-text"
              rows={3}
              value={editedTranscript}
              onChange={(e) => setEditedTranscript(e.target.value)}
              placeholder="Describe how you feel…"
            />
          </div>
          <div style={{ marginTop: 12, display: 'flex', gap: 8, justifyContent: 'center', flexWrap: 'wrap' }}>
            <div style={{ width: 120 }}>
              <input id="va-age" type="number" min="1" max="120" placeholder="Age" value={age} onChange={(e) => setAge(e.target.value)} aria-label="Age" />
            </div>
            <div style={{ width: 150 }}>
              <select value={gender} onChange={(e) => setGender(e.target.value)} aria-label="Gender">
                <option value="">Prefer not to say</option>
                <option value="Male">Male</option>
                <option value="Female">Female</option>
                <option value="Other">Other</option>
              </select>
            </div>
          </div>
          {(editedTranscript || transcript) && (
            <div style={{ marginTop: 14 }}>
              <button type="button" className="btn btn-primary" onClick={confirmTranscript}>
                Run assessment <IconArrowRight size={15} />
              </button>
            </div>
          )}
        </div>
      )}

      {/* Step 3: confirm transcript */}
      {step === 'confirm' && (
        <div className="card" style={{ maxWidth: 620, margin: '0 auto', padding: 24 }}>
          <h3 style={{ fontSize: 19 }}>✅ {t.youSaid}</h3>
          <TranscriptPreview
            transcript={transcript}
            onUse={confirmTranscript}
            onClear={() => { setTranscript(''); setEditedTranscript(''); setStep('speak') }}
            useLabel="Use This"
          />
          <label htmlFor="va-edit" style={{ marginTop: 12 }}>Edit the transcript if needed</label>
          <textarea
            id="va-edit"
            rows={3}
            value={editedTranscript}
            onChange={(e) => setEditedTranscript(e.target.value)}
          />
          <div className="small muted" style={{ marginTop: 6 }}>
            The text above is exactly what the NLP pipeline will analyze.
          </div>
          <div style={{ marginTop: 14, display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <button type="button" className="btn btn-primary" onClick={confirmTranscript} disabled={!editedTranscript.trim()}>
              Run assessment <IconArrowRight size={15} />
            </button>
            <button type="button" className="btn btn-secondary" onClick={() => setStep('speak')}>
              Speak again
            </button>
          </div>
        </div>
      )}

      {/* Step 4: analyzing */}
      {step === 'analyzing' && (
        <div className="card" style={{ maxWidth: 620, margin: '0 auto', textAlign: 'center', padding: 40 }}>
          <div className="processing-ring" style={{ margin: '0 auto 16px' }}>
            <IconMic size={30} />
          </div>
          <h3 style={{ fontSize: 19 }}>{t.processing}</h3>
          <p className="muted small">Interaction → Symptom Analysis → Preprocessing → Diagnosis → Recommendation agents</p>
        </div>
      )}

      {/* Step 5: result */}
      {step === 'result' && assessment && (
        <div className="card" style={{ maxWidth: 680, margin: '0 auto', padding: 26 }}>
          <div className="section-card-head">
            <span className="section-icon"><IconCheck size={18} /></span>
            <div>
              <h3 style={{ fontSize: 19 }}>Preliminary AI assessment complete</h3>
              <p className="section-sub">Spoken summary available — text is always shown too.</p>
            </div>
          </div>

          {assessment.emergency_warning && (
            <div className="alert alert-danger" role="alert">
              <strong>{t.emergency}</strong>
              <div className="small" style={{ marginTop: 4 }}>{assessment.emergency_warning}</div>
            </div>
          )}

          <div className="meta-grid" style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12, margin: '14px 0' }}>
            <div>
              <div className="small muted">Assessment status</div>
              <div style={{ fontWeight: 700 }}>
                {(assessment.patient_assessment || assessment.assessment)?.headline || 'Assessment unavailable'}
              </div>
            </div>
            <div>
              <div className="small muted">Possible condition</div>
              <div style={{ fontWeight: 700, textTransform: 'capitalize' }}>
                {(assessment.patient_assessment || assessment.assessment)?.condition?.name || 'No condition named'}
              </div>
            </div>
            <div>
              <div className="small muted">Symptoms identified</div>
              <div>{(assessment.extracted_symptoms || []).join(', ') || '—'}</div>
            </div>
            <div>
              <div className="small muted">Duration noted</div>
              <div>{assessment.duration || '—'}</div>
            </div>
          </div>

          {(assessment.patient_assessment || assessment.assessment) && (
            <AudioPlayerBar
              text={
                (assessment.patient_assessment || assessment.assessment).condition
                  ? `${(assessment.patient_assessment || assessment.assessment).patient_message} This is not a medical diagnosis. Please consult a doctor.`
                  : `${(assessment.patient_assessment || assessment.assessment).headline}. ${(assessment.patient_assessment || assessment.assessment).patient_message} This is not a medical diagnosis. Please consult a doctor.`
              }
              label="Listen to summary"
              autoSpeak={prefs.voice_enabled && prefs.auto_speak}
            />
          )}

          <div className="disclaimer" style={{ marginTop: 16 }}>
            <span className="disclaimer-icon"><IconAlertTriangle size={16} /></span>
            <span>{t.disclaimer} {assessment.disclaimer || ''}</span>
          </div>

          <div style={{ display: 'flex', gap: 10, marginTop: 18, flexWrap: 'wrap' }}>
            <Link to="/prediction" className="btn btn-primary">View full assessment</Link>
            <button type="button" className="btn btn-secondary" onClick={reset}>
              <IconRefresh size={15} /> New voice assessment
            </button>
          </div>
        </div>
      )}

      {error && step !== 'speak' && <div className="alert alert-danger mt-16">{error}</div>}
    </>
  )
}
