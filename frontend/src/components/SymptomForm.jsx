/**
 * MediMind - symptom form component.
 *
 * Stage 01 of the assessment workflow. Fields:
 *   - natural-language description (primary input)
 *   - structured symptom chips (quick-add or NLP extraction)
 *   - age, gender, duration, severity (optional)
 *
 * Presentational + local state; submission is handled by the parent
 * page via onSubmit(formData).
 */

import { useEffect, useRef, useState } from 'react'
import { symptomAPI, voiceAPI } from '../services/api'
import { useVoice, localeFor } from '../context/VoiceContext.jsx'
import { TranscriptPreview, VoiceButton, VoicePrivacyNotice } from './VoiceControls.jsx'
import {
  getSymptomIcon,
  IconAlertTriangle,
  IconCheck,
  IconMic,
  IconPulse,
  IconSearch,
  IconSparkles,
} from './Icons.jsx'

const COMMON_SYMPTOMS = [
  'fever', 'headache', 'cough', 'fatigue', 'nausea', 'vomiting',
  'diarrhea', 'sore throat', 'shortness of breath', 'dizziness',
  'chest pain', 'skin rash',
]

const DURATIONS = [
  'Less than a day', '1-2 days', '3-7 days',
  '1-4 weeks', '1-6 months', 'More than 6 months',
]

const SEVERITIES = ['mild', 'moderate', 'severe']

export default function SymptomForm({ onSubmit, submitting, submitLabel = 'Run AI Assessment' }) {
  const { language } = useVoice()
  const [text, setText] = useState('')
  const [symptoms, setSymptoms] = useState([])
  const [negated, setNegated] = useState([])
  const [age, setAge] = useState('')
  const [gender, setGender] = useState('')
  const [duration, setDuration] = useState('')
  const [severity, setSeverity] = useState('')
  const [analyzing, setAnalyzing] = useState(false)
  const [analyzeInfo, setAnalyzeInfo] = useState(null)
  const [localError, setLocalError] = useState(null)
  const [vocabulary, setVocabulary] = useState([])
  const [search, setSearch] = useState('')
  // Voice input state (listening flag kept for the privacy hint row)
  const [voiceState, setVoiceState] = useState('idle')

  // Load the dataset-derived symptom list for quick-add chips
  useEffect(() => {
    symptomAPI.vocabulary()
      .then(setVocabulary)
      .catch(() => setVocabulary(COMMON_SYMPTOMS)) // graceful offline fallback
  }, [])

  // --------------------------------------------------------------
  // Voice input (Web Speech API via VoiceService) - the transcript is
  // ALWAYS shown in a preview gate (Edit / Clear / Use This) before it
  // lands in the textarea, so speech-recognition mistakes never flow
  // into an assessment unnoticed. Language follows the global selector.
  // --------------------------------------------------------------
  const [transcript, setTranscript] = useState('')
  const [showPreview, setShowPreview] = useState(false)

  const handleVoiceTranscript = (raw) => {
    const incoming = (raw || '').trim()
    if (!incoming) return
    setTranscript((prev) => (prev ? `${prev} ${incoming}` : incoming))
    setShowPreview(true)
  }

  const useTranscript = () => {
    setText((prev) => (prev ? `${prev.trim()} ${transcript.trim()}` : transcript.trim()))
    setTranscript('')
    setShowPreview(false)
  }

  const clearTranscript = () => {
    setTranscript('')
    setShowPreview(false)
  }

  // --------------------------------------------------------------
  // Symptom search over the dataset-derived vocabulary
  // (aliases/multi-word terms included - never invented symptoms).
  // Non-Latin queries are routed through /voice/search so native-language
  // voice search maps to canonical dataset symptoms.
  // --------------------------------------------------------------
  const [remoteMatches, setRemoteMatches] = useState(null)

  useEffect(() => {
    const q = search.trim()
    // Too short to search: clear results and never call the API. (13.3: the
    // backend requires a non-empty query; an empty one produced a 422 that
    // showed up as a failed request on every keystroke break.)
    if (q.length < 2) {
      setRemoteMatches(null)
      return undefined
    }
    if (/[\u0900-\u097F\u0A00-\u0A7F\u0A80-\u0AFF\u0B80-\u0BFF\u0C00-\u0C7F\u0C80-\u0CFF\u0D00-\u0D7F\u0600-\u06FF]/.test(q)) {
      // Native-script query: ask the backend multilingual search
      let active = true
      const timer = setTimeout(() => {
        voiceAPI.search(q, 'auto', 8)
          .then((data) => {
            if (active) setRemoteMatches(data.matches || [])
          })
          .catch(() => {
            if (active) setRemoteMatches([])
          })
      }, 300)
      return () => {
        active = false
        clearTimeout(timer)
      }
    }
    setRemoteMatches(null)
    return undefined
  }, [search])

  const searchMatches = (() => {
    if (remoteMatches) return remoteMatches
    const q = search.trim().toLowerCase()
    if (q.length < 2) return []
    const source = vocabulary.length ? vocabulary : COMMON_SYMPTOMS
    const starts = []
    const contains = []
    for (const s of source) {
      const lowered = s.toLowerCase()
      if (lowered.startsWith(q)) starts.push(s)
      else if (lowered.includes(q)) contains.push(s)
      if (starts.length + contains.length >= 8) break
    }
    return [...starts, ...contains]
  })()

  // Quick-add shows common symptoms first, then a spread of dataset terms
  const quickAddList = [...COMMON_SYMPTOMS]
  for (let i = 0; i < vocabulary.length && quickAddList.length < 18; i += 11) {
    if (!quickAddList.includes(vocabulary[i])) quickAddList.push(vocabulary[i])
  }

  const addSymptom = (symptom) => {
    const value = symptom.trim().toLowerCase()
    if (!value) return
    if (!symptoms.includes(value)) setSymptoms((prev) => [...prev, value])
    setNegated((prev) => prev.filter((s) => s !== value))
  }

  const removeSymptom = (symptom) => {
    setSymptoms((prev) => prev.filter((s) => s !== symptom))
    setNegated((prev) => prev.filter((s) => s !== symptom))
  }

  const handleAnalyze = async () => {
    if (!text.trim() || text.trim().length < 3) {
      setLocalError('Please describe your symptoms (at least a few words).')
      return
    }
    setLocalError(null)
    setAnalyzing(true)
    setAnalyzeInfo(null)
    try {
      const result = await symptomAPI.analyze(text)
      setNegated(result.negated_symptoms || [])
      setAnalyzeInfo({
        found: result.extracted_symptoms || [],
        duration: result.duration,
        severity: result.severity,
        suggestions: result.suggested_symptoms || [],
        message: result.message,
      })
      // Merge extracted symptoms into the selected chips
      setSymptoms((prev) => {
        const merged = [...prev]
        for (const s of result.extracted_symptoms || []) {
          if (!merged.includes(s)) merged.push(s)
        }
        return merged
      })
      if (result.severity) setSeverity(result.severity)
    } catch (err) {
      setLocalError(err.userMessage || 'Could not analyze the text. You can still select symptoms manually.')
    } finally {
      setAnalyzing(false)
    }
  }

  const handleSubmit = (event) => {
    event.preventDefault()
    if (!text.trim() && symptoms.length === 0) {
      setLocalError('Describe your symptoms or add at least one symptom below.')
      return
    }
    if (symptoms.length === 0) {
      setLocalError('No symptoms selected. Click "Identify symptoms" or add them manually.')
      return
    }
    if (age && (Number(age) < 1 || Number(age) > 120)) {
      setLocalError('Please enter a valid age between 1 and 120.')
      return
    }
    setLocalError(null)
    onSubmit({
      text: text.trim(),
      symptoms,
      age: age ? Number(age) : undefined,
      gender: gender || undefined,
      severity: severity || undefined,
      duration: duration || undefined,
    })
  }

  const SymptomChip = ({ symptom }) => {
    const Icon = getSymptomIcon(symptom)
    return (
      <span className="chip">
        <Icon size={14} />
        <span style={{ textTransform: 'capitalize' }}>{symptom}</span>
        <button type="button" aria-label={`Remove ${symptom}`} onClick={() => removeSymptom(symptom)}>×</button>
      </span>
    )
  }

  return (
    <form className="card" onSubmit={handleSubmit} noValidate>
      <div className="section-card-head">
        <span className="section-icon"><IconPulse size={18} /></span>
        <div>
          <h3 style={{ fontSize: 17 }}>Tell MediMind what you&apos;re experiencing</h3>
          <p className="section-sub">Write in your own words — the NLP engine will identify relevant symptoms.</p>
        </div>
      </div>

      <label htmlFor="symptom-text">Symptom description</label>
      <textarea
        id="symptom-text"
        placeholder="Example: I've had fever and headache for two days and feel weak..."
        value={text}
        onChange={(e) => setText(e.target.value)}
        rows={4}
      />

      {/* Voice input - transcript gate + text fallback, language-aware */}
      <div style={{ marginTop: 10 }}>
        <VoiceButton
          onTranscript={handleVoiceTranscript}
          label="Speak your symptoms"
          listeningLabel="Listening… speak now"
        />
        {showPreview && (
          <TranscriptPreview
            transcript={transcript}
            onUse={useTranscript}
            onClear={clearTranscript}
            useLabel="Use This"
          />
        )}
        <VoicePrivacyNotice dense />
      </div>

      <div className="mt-16" style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
        <button
          type="button"
          className="btn btn-secondary"
          onClick={handleAnalyze}
          disabled={analyzing || !text.trim()}
        >
          <IconSparkles size={16} />
          {analyzing ? 'Identifying symptoms…' : 'Identify Symptoms with AI'}
        </button>
      </div>

      {/* AI detected panel */}
      {analyzeInfo && (
        <div className="detected-panel" role="status">
          <div className="detected-head">
            <IconSparkles size={15} />
            AI detected
          </div>
          {analyzeInfo.found.length > 0 ? (
            <>
              <div className="chip-container" style={{ margin: '4px 0 8px' }}>
                {analyzeInfo.found.map((symptom) => {
                  const Icon = getSymptomIcon(symptom)
                  return (
                    <span key={symptom} className="chip">
                      <Icon size={14} />
                      <span style={{ textTransform: 'capitalize' }}>{symptom}</span>
                    </span>
                  )
                })}
              </div>
              {(analyzeInfo.duration || analyzeInfo.severity) && (
                <div className="small muted">
                  {analyzeInfo.duration && <>Duration noted: <strong>{analyzeInfo.duration}</strong>. </>}
                  {analyzeInfo.severity && <>Severity: <strong>{analyzeInfo.severity}</strong>.</>}
                </div>
              )}
              {analyzeInfo.suggestions.length > 0 && (
                <div className="small muted" style={{ marginTop: 6 }}>
                  Often reported together: {analyzeInfo.suggestions.join(', ')} — add any that apply.
                </div>
              )}
            </>
          ) : (
            <p className="muted small" style={{ margin: 0 }}>
              {analyzeInfo.message || 'No known symptoms detected in the text — add them manually below.'}
            </p>
          )}

          {/* Negated symptoms shown as "No X detected" */}
          {negated.length > 0 && (
            <div style={{ marginTop: 10 }}>
              <div className="small" style={{ fontWeight: 650, color: 'var(--success)', marginBottom: 6 }}>
                Ruled out by your description
              </div>
              <div className="chip-container" style={{ margin: 0 }}>
                {negated.map((symptom) => {
                  const Icon = getSymptomIcon(symptom)
                  return (
                    <span key={symptom} className="chip chip-negated">
                      <IconCheck size={13} />
                      No {symptom} detected
                    </span>
                  )
                })}
              </div>
            </div>
          )}
        </div>
      )}

      {/* Selected symptoms */}
      {symptoms.length > 0 && (
        <>
          <label>Selected symptoms ({symptoms.length})</label>
          <div className="chip-container">
            {symptoms.map((symptom) => <SymptomChip key={symptom} symptom={symptom} />)}
          </div>
        </>
      )}

      {/* Symptom search with autocomplete + multilingual voice search */}
      <label htmlFor="symptom-search">Search symptoms ({vocabulary.length || 'common'} available) — English or your language</label>
      <div style={{ position: 'relative', maxWidth: 420 }}>
        <span style={{ position: 'absolute', left: 12, top: 12, opacity: 0.5 }}><IconSearch size={16} /></span>
        <input
          id="symptom-search"
          style={{ paddingLeft: 38, paddingRight: 40 }}
          placeholder="Type, or use the mic to search by voice…"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          autoComplete="off"
        />
        <span style={{ position: 'absolute', right: 6, top: 5 }}>
          <VoiceButton
            size="sm"
            onTranscript={(spoken) => setSearch(spoken)}
            label=""
            listeningLabel=""
            className="voice-search-mic"
          />
        </span>
        {searchMatches.length > 0 && (
          <div
            style={{
              position: 'absolute', top: '100%', left: 0, right: 0, zIndex: 30,
              background: 'var(--surface)', border: '1px solid var(--border)',
              borderRadius: 'var(--radius-sm)', boxShadow: 'var(--shadow-md, 0 8px 24px rgba(15,23,42,0.12))',
              maxHeight: 240, overflowY: 'auto', marginTop: 4,
            }}
            role="listbox"
          >
            {searchMatches.map((symptom) => {
              const Icon = getSymptomIcon(symptom)
              return (
                <button
                  key={symptom}
                  type="button"
                  role="option"
                  aria-selected={false}
                  style={{ display: 'flex', alignItems: 'center', gap: 8, width: '100%', padding: '9px 14px', background: 'none', border: 'none', cursor: 'pointer', textAlign: 'left' }}
                  onClick={() => { addSymptom(symptom); setSearch('') }}
                >
                  <Icon size={14} />
                  <span style={{ textTransform: 'capitalize' }}>{symptom}</span>
                  {symptoms.includes(symptom) && <span className="badge badge-teal" style={{ marginLeft: 'auto' }}>added</span>}
                </button>
              )
            })}
          </div>
        )}
      </div>

      {/* Quick add with medical icons */}
      <label>Quick add — common symptoms</label>
      <div className="chip-container">
        {(vocabulary.length ? quickAddList : COMMON_SYMPTOMS).map((symptom) => {
          const Icon = getSymptomIcon(symptom)
          return (
            <button
              key={symptom}
              type="button"
              className="chip-add"
              onClick={() => addSymptom(symptom)}
              disabled={symptoms.includes(symptom)}
              style={symptoms.includes(symptom) ? { opacity: 0.45 } : undefined}
            >
              <span className="chip-add-icon"><Icon size={13} /></span>
              <span style={{ textTransform: 'capitalize' }}>{symptom}</span>
            </button>
          )
        })}
      </div>

      {/* Structured optional info */}
      <label style={{ marginTop: 20 }}>Optional structured information</label>
      <div className="form-row">
        <div>
          <label htmlFor="age">Age</label>
          <input id="age" type="number" min="1" max="120" value={age} onChange={(e) => setAge(e.target.value)} placeholder="e.g. 34" />
        </div>
        <div>
          <label htmlFor="gender">Gender</label>
          <select id="gender" value={gender} onChange={(e) => setGender(e.target.value)}>
            <option value="">Prefer not to say</option>
            <option value="Male">Male</option>
            <option value="Female">Female</option>
            <option value="Other">Other</option>
          </select>
        </div>
      </div>

      <div className="form-row">
        <div>
          <label htmlFor="duration">Duration</label>
          <select id="duration" value={duration} onChange={(e) => setDuration(e.target.value)}>
            <option value="">Not specified</option>
            {DURATIONS.map((d) => <option key={d} value={d}>{d}</option>)}
          </select>
        </div>
        <div>
          <label htmlFor="severity">Severity</label>
          <select id="severity" value={severity} onChange={(e) => setSeverity(e.target.value)}>
            <option value="">Not specified</option>
            {SEVERITIES.map((s) => <option key={s} value={s}>{s.charAt(0).toUpperCase() + s.slice(1)}</option>)}
          </select>
        </div>
      </div>

      {localError && <div className="alert alert-danger">{localError}</div>}

      <div className="mt-16">
        <button className="btn btn-primary btn-lg btn-block" type="submit" disabled={submitting}>
          {submitting ? 'Processing…' : submitLabel}
        </button>
      </div>

      <div className="disclaimer">
        <span className="disclaimer-icon"><IconAlertTriangle size={16} /></span>
        <span>
          MediMind provides an AI-based preliminary health assessment and is not a substitute for
          professional medical diagnosis, treatment, or emergency care.
        </span>
      </div>
    </form>
  )
}
