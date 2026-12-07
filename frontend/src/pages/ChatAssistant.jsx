/**
 * MediMind 5.0 - voice-enabled AI health assistant page.
 *
 * Full conversation works by voice OR text (text-first access preserved):
 *   - prominent mic: speech -> transcript -> existing chat pipeline
 *   - voice messages show transcript, language and duration
 *   - AI replies get a Listen button (browser TTS in the selected language)
 *   - auto-speak reads replies aloud when voice mode is enabled
 *   - raw audio is captured ONLY when "Save voice messages" is ON, and is
 *     then stored owner-scoped via /voice/messages (privacy default OFF)
 *
 * Backend contract unchanged: chatAPI.sendMessage (agents unchanged).
 *
 * MediMind 6.5: sends go through the AI gateway (/ai/chat) - the backend
 * answers with the primary provider when configured, otherwise with the
 * deterministic local engines. Genuine transport failures render a
 * recovery card (Retry / Structured Assistant / Symptom Checker /
 * Medical Reports) and NEVER save an invalid assistant message.
 */

import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useAuth } from '../context/AuthContext.jsx'
import { useAIStatus } from '../context/AIStatusContext.jsx'
import { useVoice, localeFor, nativeNameFor } from '../context/VoiceContext.jsx'
import { AudioPlayerBar, LanguageSelector, VoicePrivacyNotice } from '../components/VoiceControls.jsx'
import { AIStatusBadge, AIUnavailableBanner, FallbackNotice } from '../components/AIStatus.jsx'
import { EvidenceCard, ProvenanceBadge } from '../components/Evidence.jsx'
import { createRecognition, createRecorder, isSTTSupported, stopSpeaking } from '../services/VoiceService.js'
import {
  getSymptomIcon,
  IconAlertTriangle,
  IconArrowRight,
  IconBot,
  IconCheck,
  IconMic,
  IconPulse,
  IconRefresh,
  IconStop,
} from '../components/Icons.jsx'
import { chatAPI, aiAPI, getErrorMessage, medicalReportsAPI, voiceAPI } from '../services/api'

let messageCounter = 0
const nextId = () => `msg-${++messageCounter}`

const nowTime = () =>
  new Date().toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' })

const WELCOME = {
  id: 'msg-welcome',
  role: 'ai',
  text:
    'Hello! I\'m your MediMind health assistant. Tell me how you\'re feeling in your own words — ' +
    'by voice or text — for example "I have a headache and mild fever" — and I\'ll identify the ' +
    'relevant symptoms. When you\'re ready, press "Run preliminary assessment".\n\n' +
    'Note: I organise symptoms and provide AI-based preliminary assessments — not medical diagnoses.',
  time: nowTime(),
}

const QUICK_PROMPTS = [
  'Analyze my symptoms',
  'What symptoms should I monitor?',
  'Review my recent assessment',
  'Start a health assessment',
  'Explain my cardiac report',
  'What changed from my previous report?',
]

function initialsOf(name) {
  return (
    (name || 'U')
      .split(' ')
      .filter(Boolean)
      .slice(0, 2)
      .map((part) => part[0].toUpperCase())
      .join('') || 'U'
  )
}

function formatDuration(seconds) {
  const s = Math.max(0, Math.round(seconds || 0))
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`
}

const RECOVERY_ACTIONS = {
  retry: { label: 'Retry', primary: true },
  structured: { label: 'Use Structured Assistant' },
  'symptom-checker': { label: 'Open Symptom Checker' },
  'medical-reports': { label: 'Open Medical Reports' },
  retryAssessment: { label: 'Retry Assessment', primary: true },
}

/**
 * Recovery card for a failed assistant request (6.5 section 13/30):
 * the failed message is NOT saved as an AI response - the user gets
 * explicit next actions instead of a dead-end chat.
 */
function RecoveryCard({ message, onAction }) {
  const actions = message.failedAssessment
    ? ['retryAssessment', 'symptom-checker']
    : ['retry', 'structured', 'symptom-checker', 'medical-reports']
  return (
    <div className="chat-msg chat-msg-ai">
      <div className="ai-msg-row">
        <span className="ai-avatar-sm"><IconAlertTriangle size={15} /></span>
        <div style={{ minWidth: 0 }}>
          <div className="ai-bubble" style={{ borderColor: '#d97706' }}>
            <strong>Response unavailable.</strong> {message.text}
          </div>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 6 }}>
            {actions.map((action) => {
              const meta = RECOVERY_ACTIONS[action]
              return (
                <button
                  key={action}
                  type="button"
                  className={`btn ${meta.primary ? 'btn-primary' : 'btn-secondary'} btn-sm`}
                  onClick={() => onAction(action, message.id)}
                >
                  {meta.label}
                </button>
              )
            })}
          </div>
          {message.errorText && (
            <span className="small muted" style={{ display: 'block', marginTop: 4 }}>
              {message.errorText}
            </span>
          )}
          <span className="ai-msg-time">{message.time}</span>
        </div>
      </div>
    </div>
  )
}

export default function ChatAssistant() {
  const { user } = useAuth()
  const navigate = useNavigate()
  const { aiStatus, retry } = useAIStatus()
  const { language, locale, prefs, t } = useVoice()
  const [messages, setMessages] = useState([WELCOME])
  const [collected, setCollected] = useState([])
  const [negated, setNegated] = useState([])
  const [suggestions, setSuggestions] = useState([])
  const [sending, setSending] = useState(false)
  const [assessing, setAssessing] = useState(false)
  const [error, setError] = useState(null)
  const [assessmentDone, setAssessmentDone] = useState(false)
  const [assessment, setAssessment] = useState(null)
  const [micState, setMicState] = useState('idle') // idle | listening | processing
  const [micError, setMicError] = useState(null)
  const [voiceUnsupported, setVoiceUnsupported] = useState(!isSTTSupported())
  const scrollRef = useRef(null)
  const recognitionRef = useRef(null)
  const recorderRef = useRef(null)
  const blobUrlRef = useRef(null)

  useEffect(() => () => {
    stopSpeaking()
    try {
      recognitionRef.current?.abort()
      recorderRef.current?.cancel()
      if (blobUrlRef.current) URL.revokeObjectURL(blobUrlRef.current)
    } catch { /* ignore */ }
  }, [])

  // Keep the latest message in view
  useEffect(() => {
    const el = scrollRef.current
    if (el) el.scrollTop = el.scrollHeight
  }, [messages, sending, assessing])

  const append = (role, text, extra = {}) =>
    setMessages((prev) => [
      ...prev,
      { id: nextId(), role, text, time: nowTime(), ...extra },
    ])

  const speakReply = (text) => {
    if (prefs.voice_enabled && prefs.auto_speak && text) {
      window.setTimeout(() => {
        import('../services/VoiceService.js').then(({ speak }) => {
          speak(text, { lang: locale, rate: prefs.speech_rate || 1.0 })
        }).catch(() => { /* TTS unavailable: text is always shown */ })
      }, 300)
    }
  }

  const runSend = async (text, voiceMeta = {}) => {
    append('user', text, voiceMeta)
    setSending(true)
    setError(null)
    const attemptId = nextId()
    try {
      // MediMind 7.0: report-specific and term questions go through the
      // UNIFIED evidence-grounded pipeline (/knowledge/ask) - the same path
      // voice takes. It composes authorized report data + curated evidence
      // and returns a provenance label with citations.
      const reportIntent = /\b(explain|what changed|changes?|previous|last)\b[^\n]*\breport\b|\b(ejection fraction|troponin|qtc|ldl|hdl)\b|\bcardiac report\b|\bimportant findings\b|\bwhat (is|does|are)|\bmeaning of\b/i
        .test(text)
      if (reportIntent && user) {
        const answer = await aiAPI.ask(text, { language })
        append('ai', answer.answer, {
          reportQA: true,
          citations: answer.sources || [],
          evidenceWhy: answer.why,
          relevance: answer.relevance,
          provenance: answer.source_label,
        })
        speakReply(answer.answer)
        return
      }
      // MediMind 6.5/7.0: routed through the AI gateway. The gateway answers
      // with the deterministic local engines whenever the primary provider
      // is unconfigured/unhealthy - it does NOT error on provider outages.
      const reply = await aiAPI.chat({
        message: text,
        collected_symptoms: collected,
        language,
      })
      append('ai', reply.reply, {
        source: reply.source,
        provenance: reply.source === 'ai_assistant' ? 'AI Assistant' : 'Structured MediMind Assistant',
      })
      speakReply(reply.reply)
      setCollected(reply.collected_symptoms || [])
      setNegated(reply.negated_symptoms || [])
      setSuggestions(reply.suggested_symptoms || [])
    } catch (err) {
      // Genuine transport failure (backend unreachable / timed out).
      // Do NOT save an invalid assistant message - offer recovery instead.
      const spokeByVoice = Boolean(voiceMeta && voiceMeta.voice)
      append(
        'system',
        spokeByVoice
          ? 'Voice input is working, but the conversational AI service is temporarily unavailable. Your health assessment and report-analysis features remain available.'
          : 'MediMind AI Assistant is temporarily unavailable. Your health assessment and report-analysis features remain available.',
        { attemptId, recovery: true, errorText: getErrorMessage(err) },
      )
      setError(getErrorMessage(err))
    } finally {
      setSending(false)
    }
  }

  const lastUserMessage = () => [...messages].reverse().find((m) => m.role === 'user')

  const handleRecovery = (action, attemptId) => {
    setMessages((prev) => prev.filter((m) => m.id !== attemptId))
    if (action === 'retry') {
      const lastUser = lastUserMessage()
      if (lastUser) {
        // Drop the user bubble too; runSend re-appends it.
        setMessages((prev) => prev.filter((m) => m.id !== lastUser.id))
        runSend(lastUser.text)
      }
    } else if (action === 'structured') {
      // Direct call to the deterministic engine (same code the gateway's
      // fallback uses) - always local, no external provider involved.
      const lastUser = lastUserMessage()
      if (lastUser) {
        setSending(true)
        const wasReportIntent = /\breport\b|\bejection fraction\b/i.test(lastUser.text)
        const structuredCall = wasReportIntent && user
          ? aiAPI.ask(lastUser.text, { language })
          : chatAPI.sendMessage({ message: lastUser.text, collected_symptoms: collected, language })
        structuredCall
          .then((reply) => {
            append('ai', reply.reply || reply.answer, {
              source: 'structured_assistant',
              provenance: 'Structured MediMind Assistant',
              reportQA: wasReportIntent,
              citations: reply.sources || [],
              evidenceWhy: reply.why,
              relevance: reply.relevance,
            })
            speakReply(reply.reply || reply.answer)
            setCollected(reply.collected_symptoms || [])
            setNegated(reply.negated_symptoms || [])
            setSuggestions(reply.suggested_symptoms || [])
          })
          .catch(() => {
            setError('The structured assistant is also unreachable. Your assessment and report features remain available.')
          })
          .finally(() => setSending(false))
      }
    } else if (action === 'symptom-checker') {
      navigate('/symptom-checker')
    } else if (action === 'medical-reports') {
      navigate('/medical-reports')
    } else if (action === 'retryAssessment') {
      handleRunAssessment()
    }
  }

  const handleSend = (text) => {
    const trimmed = (text || '').trim()
    if (!trimmed || sending || assessing) return
    runSend(trimmed)
  }

  // --------------------------------------------------------------
  // Voice message: SpeechRecognition for the transcript; MediaRecorder
  // in parallel ONLY when the user opted into saving voice messages.
  // --------------------------------------------------------------
  const handleVoiceTap = async () => {
    if (micState === 'listening') {
      recognitionRef.current?.stop()
      recorderRef.current?.stop()
      return
    }
    if (!isSTTSupported()) {
      setVoiceUnsupported(true)
      return
    }
    setMicError(null)

    // MediaRecorder runs in parallel ONLY when the user opted into saving
    // voice messages; otherwise no audio is ever captured.
    let recorder = null
    if (prefs.save_voice_messages) {
      recorder = createRecorder({
        onError: () => { /* recording is optional; transcription continues */ },
      })
      if (recorder) {
        const ok = await recorder.start()
        if (!ok) recorder = null
      }
    }
    recorderRef.current = recorder

    const finalizeAndSend = (transcript, capture) => {
      setMicState('processing')
      const voiceMeta = {
        voice: true,
        language,
        languageLabel: nativeNameFor(language),
      }
      if (capture) {
        capture.onStopRef = (result) => {
          if (result) {
            voiceMeta.duration = result.duration
            voiceMeta.audioUrl = URL.createObjectURL(result.blob)
            persistVoiceMessage(transcript, result.duration, result.mimeType, result.blob)
          }
          runSend(transcript, voiceMeta)
        }
        capture.stop()
      } else {
        runSend(transcript, voiceMeta)
      }
    }

    recognitionRef.current = createRecognition({
      lang: locale,
      onResult: ({ transcript }) => {
        if (!transcript) return
        finalizeAndSend(transcript, recorderRef.current)
      },
      onError: ({ code }) => {
        setMicState('idle')
        setMicError(code)
        recorderRef.current?.cancel()
        recorderRef.current = null
      },
      onEnd: () => setMicState((s) => (s === 'listening' ? 'idle' : s)),
      onStart: () => setMicState('listening'),
    })
  }

  // Store the opt-in voice message (owner-scoped, server-side). Audio is
  // base64-encoded and sent only because save_voice_messages is ON.
  const persistVoiceMessage = (transcript, duration, mimeType, blob) => {
    if (!prefs.save_voice_messages || !blob) return
    const reader = new FileReader()
    reader.onloadend = () => {
      const audioBase64 = String(reader.result).split(',')[1] || null
      voiceAPI
        .createMessage({
          transcript,
          language,
          duration_seconds: duration || undefined,
          audio_base64: audioBase64,
          audio_format: mimeType || 'audio/webm',
        })
        .catch(() => { /* storage failure must not break the chat flow */ })
    }
    reader.onerror = () => { /* transcript-only fallback */ }
    reader.readAsDataURL(blob)
  }

  const handleQuickPrompt = (prompt) => {
    if (sending || assessing) return
    if (prompt === 'Start a health assessment') {
      handleRunAssessment()
    } else {
      handleSend(prompt)
    }
  }

  const handleRunAssessment = async () => {
    if (collected.length === 0) {
      append('ai', 'Add at least one symptom first — describe how you\'re feeling by voice or text and I\'ll extract symptoms from your message.')
      return
    }
    const attemptId = nextId()
    setAssessing(true)
    setError(null)
    try {
      const reply = await chatAPI.sendMessage({
        message: '',
        collected_symptoms: collected,
        start_assessment: true,
      })
      append('user', `Run preliminary assessment (${collected.length} symptoms)`)
      append('ai', reply.reply, { source: 'ml_assessment' })
      speakReply(reply.reply)

      if (reply.assessment) {
        setAssessmentDone(true)
        setAssessment(reply.assessment)
        // Cache for the Prediction page (same contract as SymptomChecker)
        sessionStorage.setItem('medimind_last_assessment', JSON.stringify({
          ...reply.assessment,
          executed_agents: reply.assessment.executed_agents || [],
        }))
      }
    } catch (err) {
      append('system',
        'The assessment service could not be reached. Your health tools remain available.',
        { attemptId, recovery: true, failedAssessment: true, errorText: getErrorMessage(err) })
      setError(getErrorMessage(err))
    } finally {
      setAssessing(false)
    }
  }

  const handleReset = () => {
    stopSpeaking()
    setMessages([{ ...WELCOME, time: nowTime() }])
    setCollected([])
    setNegated([])
    setSuggestions([])
    setAssessmentDone(false)
    setAssessment(null)
    setError(null)
  }

  // Latest detected symptoms to render as an inline card
  const lastDetection = [...messages].reverse().find((m) => m.role === 'ai' && m.detected?.length)

  const micCopy = {
    idle: t.tapToSpeak,
    listening: t.listening,
    processing: t.processing,
  }

  return (
    <>
      <p className="page-intro">
        Talk or type — your message is processed by the Interaction Agent and NLP symptom extractor
        in your selected language. No external AI service is involved.
      </p>

      {aiStatus !== 'loading' && (
        <AIUnavailableBanner status={aiStatus} onRetry={retry} />
      )}

      <div className="chat-window" style={{ height: 'auto', minHeight: 0 }}>
        {/* Header */}
        <div className="chat-header">
          <div className="chat-ai-avatar"><IconBot size={22} /></div>
          <div style={{ flex: 1 }}>
            <h3 className="chat-title">MediMind AI</h3>
            <p className="chat-sub">Your multilingual voice health assistant</p>
          </div>
          <LanguageSelector compact />
          <AIStatusBadge status={aiStatus} compact />
          <button
            type="button"
            className="icon-btn"
            aria-label="Reset conversation"
            title="Reset conversation"
            onClick={handleReset}
          >
            <IconRefresh size={16} />
          </button>
        </div>

        {/* Context bar: running symptom list + assessment trigger */}
        <div className="chat-context">
          <span className="context-label">Symptoms so far:</span>
          {collected.length === 0 ? (
            <span className="muted" style={{ color: 'var(--text-muted)' }}>none yet</span>
          ) : (
            collected.map((symptom) => {
              const Icon = getSymptomIcon(symptom)
              return (
                <span key={symptom} className="badge">
                  <Icon size={12} />
                  {symptom}
                </span>
              )
            })
          )}
          <span style={{ flex: 1 }} />
          <button
            className="btn btn-primary btn-sm"
            onClick={handleRunAssessment}
            disabled={assessing || collected.length === 0 || assessmentDone}
          >
            {assessing ? 'Running assessment…' : assessmentDone ? 'Assessment complete' : 'Run preliminary assessment'}
          </button>
        </div>

        {suggestions.length > 0 && !assessmentDone && (
          <div className="chat-context" style={{ background: 'var(--bg-soft)', color: 'var(--text-muted)' }}>
            <span className="small">Often reported together: {suggestions.join(', ')}</span>
          </div>
        )}

        {/* Messages */}
        <div className="chat-messages" style={{ height: '48vh' }} ref={scrollRef}>
          {messages.map((message) =>
            message.role === 'user' ? (
              <div key={message.id} className="chat-msg chat-msg-user">
                <div className="chat-user-row">
                  <span className="user-avatar-sm">{initialsOf(user?.name)}</span>
                  <div
                    className="ai-bubble"
                    style={{ background: 'var(--grad-primary)', color: '#fff', border: 'none', borderRadius: '18px 18px 5px 18px', maxWidth: '80%' }}
                  >
                    {message.voice && (
                      <div className="voice-msg-tag" style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 4, opacity: 0.9 }}>
                        <IconMic size={12} />
                        <span className="small">Voice · {message.languageLabel || message.language}</span>
                        {message.duration != null && <span className="small">{formatDuration(message.duration)}</span>}
                      </div>
                    )}
                    <div>{message.text}</div>
                    {message.audioUrl && (
                      <audio controls src={message.audioUrl} style={{ marginTop: 6, width: 220, height: 30 }} />
                    )}
                  </div>
                </div>
                <span className="user-time">{message.time}</span>
              </div>
            ) : message.recovery ? (
              <RecoveryCard key={message.id} message={message} onAction={handleRecovery} />
            ) : (
              <div key={message.id} className="chat-msg chat-msg-ai">
                <div className="ai-msg-row">
                  <span className="ai-avatar-sm"><IconBot size={15} /></span>
                  <div style={{ minWidth: 0 }}>
                    <div className="ai-bubble">{message.text}</div>
                    {message.source && message.id !== 'msg-welcome' && (
                      <FallbackNotice source={message.source} />
                    )}
                    {message.provenance && (
                      <div style={{ marginTop: 5 }}>
                        <ProvenanceBadge label={message.provenance} />
                      </div>
                    )}
                    {message.reportQA && (message.citations?.length > 0 || message.evidenceWhy) && (
                      <EvidenceCard
                        sources={message.citations}
                        why={message.evidenceWhy}
                        relevance={message.relevance}
                      />
                    )}
                    {message.id !== 'msg-welcome' && (
                      <div style={{ marginTop: 4 }}>
                        <AudioPlayerBar text={message.text} label="Listen" />
                      </div>
                    )}
                    <span className="ai-msg-time">{message.time}</span>
                  </div>
                </div>
              </div>
            ),
          )}

          {/* Inline "Symptoms identified" card */}
          {lastDetection && !assessmentDone && (
            <div className="symptom-detect-card">
              <div className="sdc-head">
                <IconPulse size={15} />
                Symptoms identified
              </div>
              <div className="sdc-body">
                {lastDetection.detected.map((symptom) => {
                  const Icon = getSymptomIcon(symptom)
                  return (
                    <span key={symptom} className="chip">
                      <Icon size={13} />
                      <span style={{ textTransform: 'capitalize' }}>{symptom}</span>
                    </span>
                  )
                })}
              </div>
              <div className="sdc-foot">
                <Link to="/symptom-checker" className="btn btn-primary btn-sm">
                  Continue to Assessment
                  <IconArrowRight size={14} />
                </Link>
              </div>
            </div>
          )}

          {/* "Assessment Ready" card with the REAL prediction values */}
          {assessmentDone && assessment && (
            <div className="symptom-detect-card">
              <div className="sdc-head">
                <IconCheck size={15} />
                Assessment Ready
              </div>
              <div className="sdc-body sdc-meta" style={{ flexDirection: 'column', alignItems: 'stretch' }}>
                <div className="meta-row">
                  <span className="meta-label">Assessment status</span>
                  <span className="meta-value">
                    {(assessment.patient_assessment || assessment.assessment)?.headline || 'Needs more information'}
                  </span>
                </div>
                <div className="meta-row">
                  <span className="meta-label">Possible condition</span>
                  <span className="meta-value" style={{ color: 'var(--teal-600)' }}>
                    {(assessment.patient_assessment || assessment.assessment)?.condition?.name || 'No condition named'}
                  </span>
                </div>
                <p className="small muted" style={{ margin: '6px 0 0' }}>
                  A condition is named only when the assessment evidence supports one.
                </p>
              </div>
              <div className="sdc-foot">
                <Link to="/prediction" className="btn btn-primary btn-sm">
                  View Full Assessment
                  <IconArrowRight size={14} />
                </Link>
              </div>
            </div>
          )}

          {(sending || assessing || micState === 'processing') && (
            <div className="chat-msg chat-msg-ai" aria-label="Assistant is typing">
              <div className="ai-msg-row">
                <span className="ai-avatar-sm"><IconBot size={15} /></span>
                <div className="ai-bubble">
                  <span className="typing-dots"><span /><span /><span /></span>
                </div>
              </div>
            </div>
          )}
        </div>

        {/* Quick prompts */}
        <div className="quick-prompts">
          {QUICK_PROMPTS.map((prompt) => (
            <button
              key={prompt}
              type="button"
              className="quick-prompt"
              disabled={sending || assessing}
              onClick={() => handleQuickPrompt(prompt)}
            >
              {prompt}
            </button>
          ))}
        </div>

        {/* Voice + text input */}
        <div className="chat-voice-row" style={{ display: 'flex', gap: 10, alignItems: 'center', padding: '10px 14px 0', flexWrap: 'wrap' }}>
          {micState === 'listening' ? (
            <button type="button" className="btn btn-danger voice-mic" onClick={handleVoiceTap}>
              <span className="status-dot pulse" />
              {micCopy.listening}
            </button>
          ) : (
            <button
              type="button"
              className="btn btn-primary voice-mic"
              onClick={handleVoiceTap}
              disabled={sending || assessing}
              aria-label={micCopy.idle}
            >
              <IconMic size={16} />
              {micState === 'processing' ? micCopy.processing : micCopy.idle}
            </button>
          )}
          <span className="small muted" style={{ flex: 1, minWidth: 160 }}>
            {voiceUnsupported
              ? 'Voice input isn\'t supported in this browser — you can type instead.'
              : 'Speak in your selected language — the transcript appears in the chat and can be edited by typing.'}
          </span>
        </div>
        {micError && (
          <p className="small muted" style={{ padding: '4px 14px 0' }} role="alert">
            {micError === 'not-allowed'
              ? 'Microphone permission is required for voice input. You can type instead.'
              : 'Sorry, I couldn\'t understand the audio. Try again or type instead.'}
          </p>
        )}

        <form
          className="chat-input-bar"
          onSubmit={(event) => {
            event.preventDefault()
            const input = event.target.elements.message
            const text = input.value.trim()
            if (!text || sending || assessing) return
            input.value = ''
            handleSend(text)
          }}
        >
          <input
            name="message"
            type="text"
            placeholder="Or type how you are feeling…"
            aria-label="Message MediMind AI"
            disabled={sending || assessing}
          />
          <button className="btn btn-primary send-btn" type="submit" disabled={sending || assessing}>
            Send
          </button>
        </form>
        <VoicePrivacyNotice dense />
      </div>

      {error && <div className="alert alert-danger mt-16">{error}</div>}

      <div className="disclaimer">
        <span className="disclaimer-icon"><IconAlertTriangle size={16} /></span>
        <span>
          MediMind provides an AI-based preliminary health assessment and is not a substitute for
          professional medical diagnosis, treatment, or emergency care. For emergencies, contact
          your local emergency number immediately. MediMind AI features may occasionally be
          unavailable; structured assessment and report-analysis features remain available
          independently.
        </span>
      </div>
    </>
  )
}
