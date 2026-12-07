/**
 * MediMind 12.0 - the patient-facing assessment result.
 *
 * This page renders ONLY the central assessment gate's output:
 *
 *   EMERGENCY                -> urgent guidance, no condition
 *   NEEDS_MORE_INFORMATION   -> what is missing and how to continue
 *   INSUFFICIENT_INFORMATION -> an honest "we cannot tell" with next steps
 *   POSSIBLE_CONDITION       -> one possible condition, with why, what does
 *                               not fit, what is missing, investigations,
 *                               sources and limitations
 *
 * The ML model's top class is never rendered here as a prediction. It is not
 * even part of this payload; a note explains how the model was (and was not)
 * used.
 */

import { useEffect, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import AgentPipeline from '../components/AgentPipeline.jsx'
import AssessmentResult from '../components/AssessmentResult.jsx'
import {
  getSymptomIcon,
  IconAlertTriangle,
  IconBrain,
  IconFileText,
} from '../components/Icons.jsx'
import { feedbackAPI, getErrorMessage, reportAPI } from '../services/api'

function formatDateTime(value) {
  if (!value) return new Date().toLocaleString()
  return new Date(value).toLocaleString(undefined, {
    day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit',
  })
}

const STATUS_TONE = {
  EMERGENCY: { border: '#fecdca', background: '#fef3f2', badge: 'Urgent' },
  POSSIBLE_CONDITION: { border: '#99f6e4', background: '#f0fdfa', badge: 'Possible condition' },
  NEEDS_MORE_INFORMATION: { border: '#fedf89', background: '#fffaeb', badge: 'Needs more information' },
  INSUFFICIENT_INFORMATION: { border: '#cbd5e1', background: '#f8fafc', badge: 'Insufficient information' },
}

function Paragraphs({ text }) {
  if (!text) return null
  return String(text)
    .split(/\n\n+/)
    .filter(Boolean)
    .map((part, index) => (
      <p key={index} style={{ margin: index === 0 ? 0 : '8px 0 0' }}>{part}</p>
    ))
}

export default function Prediction() {
  const location = useLocation()
  const [assessment, setAssessment] = useState(null)
  const [generating, setGenerating] = useState(false)
  const [reportLink, setReportLink] = useState(null)
  const [reportError, setReportError] = useState(null)

  useEffect(() => {
    const fromState = location.state?.assessment
    if (fromState) {
      setAssessment(fromState)
      return
    }
    try {
      const saved = sessionStorage.getItem('medimind_last_assessment')
      if (saved) setAssessment(JSON.parse(saved))
    } catch {
      /* ignore corrupt cache */
    }
  }, [location.state])

  const handleGenerateReport = async () => {
    if (!assessment?.prediction_id) {
      setReportError(
        'A report can be generated once the assessment supports a possible condition. This assessment did not, so there is no condition to report.',
      )
      return
    }
    setGenerating(true)
    setReportError(null)
    try {
      const report = await reportAPI.generate(assessment.prediction_id)
      setReportLink(report.id)
    } catch (err) {
      setReportError(getErrorMessage(err))
    } finally {
      setGenerating(false)
    }
  }

  if (!assessment) {
    return (
      <div className="card empty-state">
        <div className="empty-icon"><IconBrain size={30} /></div>
        <h2>No assessment to display</h2>
        <p className="muted">Start a guided assessment to see a result here.</p>
        <Link to="/symptom-checker" className="btn btn-primary">Start Guided Assessment</Link>
      </div>
    )
  }

  const gate = assessment.patient_assessment || assessment.assessment || null
  const status = gate?.status || assessment.assessment_status || null
  const tone = STATUS_TONE[status] || STATUS_TONE.INSUFFICIENT_INFORMATION
  const symptoms = assessment.extracted_symptoms || gate?.symptoms_provided || assessment.symptoms || []
  const agents = assessment.executed_agents || []
  const condition = gate?.condition || null
  const emergencyText = gate?.patient_message || assessment.emergency_warning
  const isEmergency = status === 'EMERGENCY' || Boolean(assessment.emergency_warning)

  return (
    <>
      {isEmergency && (
        <div className="emergency-banner" role="alert">
          <IconAlertTriangle size={20} />
          <span>{emergencyText}</span>
        </div>
      )}

      {/* 13.5 - the visual result dashboard. It renders the gate's own
          `patient_guidance` block and never invents a clinical conclusion. */}
      {gate?.patient_guidance && (
        <AssessmentResult assessment={assessment} gate={gate} />
      )}

      {/* Everything below is the legacy presentation, kept only for stored
          results that predate the patient-guidance block. */}
      {!gate?.patient_guidance && (
        <>
      {/* CLINICAL STATUS - the gate's own decision, kept for transparency */}
      <div
        className="card"
        style={{
          border: `1px solid ${tone.border}`,
          background: tone.background,
          marginBottom: 18,
        }}
      >
        <div className="card-head" style={{ marginBottom: 8 }}>
          <div>
            <p className="section-eyebrow" style={{ marginBottom: 4 }}>How this result was reached</p>
            <h2 style={{ margin: 0, fontSize: 15 }}>{gate?.headline || 'Assessment unavailable'}</h2>
          </div>
          <span className="badge" style={{ background: '#fff', border: `1px solid ${tone.border}` }}>
            {tone.badge}
          </span>
        </div>

        {gate ? (
          <div className="small" style={{ fontSize: 14 }}>
            {/* The emergency banner above already carries this message. */}
            {!isEmergency && <Paragraphs text={gate.patient_message} />}
          </div>
        ) : (
          <p className="small" style={{ margin: 0 }}>
            This stored result predates the guided assessment and cannot be shown as a condition.
            Please run a new guided assessment.
          </p>
        )}

        {gate?.next_action && !gate?.patient_guidance && (
          <p className="small muted" style={{ margin: '10px 0 0' }}>
            <strong>Next step:</strong> {gate.next_action}
          </p>
        )}

        {gate?.red_flag_messages?.length > 0 && (
          <ul className="small" style={{ margin: '10px 0 0', paddingLeft: 18, color: '#b42318' }}>
            {gate.red_flag_messages.map((message, index) => <li key={index}>{message}</li>)}
          </ul>
        )}

        <p className="small muted" style={{ margin: '10px 0 0' }}>
          {formatDateTime(assessment.created_at)}
          {assessment.session_id ? ` · Guided assessment ${assessment.session_id.slice(0, 8)}` : ''}
        </p>
      </div>

      {/* CASE B - a gated possible condition, always framed as a possibility */}
      {condition && (
        <div className="card" style={{ marginBottom: 18 }}>
          <div className="card-head">
            <div>
              <p className="section-eyebrow" style={{ marginBottom: 4 }}>Clinical assessment</p>
              <h2 style={{ margin: 0 }}>Possible condition</h2>
            </div>
            <span className="badge badge-teal">Consideration, not a diagnosis</span>
          </div>

          <div className="flex-between" style={{ flexWrap: 'wrap', gap: 8, marginBottom: 10 }}>
            <div style={{ fontSize: 24, fontWeight: 800, letterSpacing: '-0.02em' }}>
              {condition.name}
            </div>
            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
              {condition.icd11_code && (
                <span className="badge badge-muted">ICD-11 {condition.icd11_code}</span>
              )}
              {condition.support_level && (
                <span className="badge badge-muted">{condition.support_level} evidence</span>
              )}
            </div>
          </div>

          <p className="small" style={{ marginTop: 0 }}>
            Based on the information provided, this is one condition that may be worth discussing
            with a healthcare professional.
          </p>

          {condition.why_considered && (
            <div style={{ marginTop: 12 }}>
              <p className="section-eyebrow" style={{ marginBottom: 6 }}>Why it is being considered</p>
              <p className="small" style={{ margin: 0 }}>{condition.why_considered}</p>
            </div>
          )}

          {condition.supporting_findings?.length > 0 && (
            <div style={{ marginTop: 12 }}>
              <p className="section-eyebrow" style={{ marginBottom: 6 }}>Supporting findings</p>
              <div className="chip-container" style={{ margin: 0 }}>
                {condition.supporting_findings.map((finding) => (
                  <span key={finding} className="chip" style={{ cursor: 'default' }}>{finding}</span>
                ))}
              </div>
            </div>
          )}

          {condition.not_supporting_findings?.length > 0 && (
            <p className="small" style={{ margin: '10px 0 0', color: '#b42318' }}>
              <strong>Does not fit:</strong> {condition.not_supporting_findings.join(', ')}
            </p>
          )}

          {condition.missing_information?.length > 0 && (
            <p className="small muted" style={{ margin: '8px 0 0' }}>
              <strong>Not reported (treated as unknown, not absent):</strong>{' '}
              {condition.missing_information.join(', ')}
            </p>
          )}

          {condition.investigations?.length > 0 && (
            <div style={{ marginTop: 12 }}>
              <p className="section-eyebrow" style={{ marginBottom: 6 }}>
                Investigations a professional may consider
              </p>
              {condition.investigations.map((test, index) => (
                <div
                  key={`${test.test_name}-${index}`}
                  className="small"
                  style={{ padding: '6px 0 6px 10px', borderLeft: '2px solid var(--border)' }}
                >
                  <strong>{test.test_name}</strong>
                  {test.purpose && <div className="muted">{test.purpose}</div>}
                </div>
              ))}
            </div>
          )}

          {condition.sources?.length > 0 && (
            <p className="small muted" style={{ margin: '10px 0 0' }}>
              Sources:{' '}
              {condition.sources.map((source, index) => (
                <span key={source.source_key || index}>
                  {index > 0 ? ' · ' : ''}
                  {source.url ? (
                    <a href={source.url} target="_blank" rel="noreferrer">{source.name}</a>
                  ) : source.name}
                  {source.authority_tier ? ` (tier ${source.authority_tier})` : ''}
                </span>
              ))}
            </p>
          )}

          {condition.review && (
            <p className="small muted" style={{ margin: '8px 0 0' }}>
              {condition.review.approved_rules > 0
                ? `${condition.review.approved_rules} clinically approved rule(s) support this.`
                : 'A reported test result supports this consideration.'}
              {condition.review.pending_rules > 0 && (
                <> {condition.review.pending_rules} further rule(s) await local clinical review.</>
              )}
              {condition.review.profile_status && condition.review.profile_status !== 'APPROVED' && (
                <> The knowledge profile is awaiting local clinical review.</>
              )}
            </p>
          )}

          {condition.caveat && (
            <p className="small" style={{ margin: '10px 0 0' }}>{condition.caveat}</p>
          )}
        </div>
      )}

      {/* CASE A - legacy assessments only. New sessions get this information
          from the guidance card above, so it is not repeated (and its
          clinician-facing "consult a professional" step does not compete with
          the patient-friendly next step). */}
      {gate && status !== 'POSSIBLE_CONDITION' && !gate?.patient_guidance && (
        <div className="card" style={{ marginBottom: 18 }}>
          <div className="card-head">
            <div>
              <h2>What we know and what is missing</h2>
              <p className="card-sub mb-0">
                Transparent summary of the information behind this assessment.
              </p>
            </div>
          </div>

          <p className="section-eyebrow" style={{ marginBottom: 6 }}>Symptoms you provided</p>
          <div className="chip-container" style={{ marginTop: 0 }}>
            {symptoms.length === 0 && <span className="small muted">None recorded.</span>}
            {symptoms.map((symptom) => {
              const Icon = getSymptomIcon(symptom)
              return (
                <span key={symptom} className="chip" style={{ cursor: 'default' }}>
                  <Icon size={14} />
                  <span style={{ textTransform: 'capitalize' }}>{symptom}</span>
                </span>
              )
            })}
          </div>

          {gate.information_collected && (
            <p className="small muted" style={{ margin: '10px 0 0' }}>
              {gate.information_collected.age_provided ? 'Age provided' : 'Age not provided'}
              {' · '}
              {gate.information_collected.duration_provided ? 'Duration provided' : 'Duration not provided'}
              {' · '}
              {gate.information_collected.exposures_reported?.length
                ? `Exposures: ${gate.information_collected.exposures_reported.join(', ')}`
                : 'No exposure reported'}
              {' · '}
              {gate.information_collected.test_results_reported?.length
                ? `Test results: ${gate.information_collected.test_results_reported.join(', ')}`
                : 'No test result reported'}
            </p>
          )}

          {gate.missing_information?.length > 0 && (
            <div style={{ marginTop: 14 }}>
              <p className="section-eyebrow" style={{ marginBottom: 6 }}>Important information still missing</p>
              <ul className="small muted" style={{ margin: 0, paddingLeft: 18 }}>
                {gate.missing_information.map((item, index) => <li key={index}>{item}</li>)}
              </ul>
            </div>
          )}

          {gate.next_steps?.length > 0 && (
            <div style={{ marginTop: 14 }}>
              <p className="section-eyebrow" style={{ marginBottom: 6 }}>Suggested next steps</p>
              <ul className="small" style={{ margin: 0, paddingLeft: 18 }}>
                {gate.next_steps.map((item, index) => <li key={index}>{item}</li>)}
              </ul>
            </div>
          )}

          {gate.warning_signs?.length > 0 && (
            <div style={{ marginTop: 14 }}>
              <p className="section-eyebrow" style={{ marginBottom: 6 }}>Warning signs that need urgent care</p>
              <ul className="small" style={{ margin: 0, paddingLeft: 18, color: '#b42318' }}>
                {gate.warning_signs.map((item, index) => <li key={index}>{item}</li>)}
              </ul>
            </div>
          )}

          {status === 'NEEDS_MORE_INFORMATION' && (
            <div style={{ marginTop: 14 }}>
              <Link to="/symptom-checker" className="btn btn-primary">
                Continue the assessment
              </Link>
            </div>
          )}
        </div>
      )}

      {/* REVIEW - what the patient supplied (new guided sessions) */}
      {assessment.review?.answers?.length > 0 && (
        <div className="card" style={{ marginBottom: 18 }}>
          <div className="card-head">
            <h2>Follow-up answers used</h2>
            <span className="badge badge-muted">
              {assessment.review.skipped_questions?.length || 0} skipped (unknown)
            </span>
          </div>
          <ul className="small" style={{ margin: 0, paddingLeft: 18 }}>
            {assessment.review.answers.map((item) => (
              <li key={item.question_id}>
                {item.prompt} — <strong>{item.answer}</strong>
              </li>
            ))}
          </ul>
          {assessment.review.report && (
            <p className="small muted" style={{ margin: '10px 0 0' }}>
              Report:{' '}
              {assessment.review.report.confirmed
                ? 'used after your confirmation'
                : 'not used as evidence'}
              {assessment.review.report.mapped_tests?.length
                ? ` · ${assessment.review.report.mapped_tests.length} recognised test result(s)`
                : ''}
            </p>
          )}
        </div>
      )}

      {/* TRANSPARENCY - how the model was and was not used */}
      {gate?.model_transparency && (
        <div className="card" style={{ marginBottom: 18 }}>
          <div className="card-head">
            <h2 style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <IconBrain size={18} /> How the AI model was used
            </h2>
            <span className="badge badge-teal">Transparency</span>
          </div>
          <p className="small" style={{ marginTop: 0 }}>{gate.model_transparency.note}</p>
          <p className="small muted" style={{ margin: '6px 0 0' }}>
            {gate.model_transparency.available
              ? 'The statistical model was available and its output was kept separate from this assessment.'
              : 'The statistical model was unavailable for this assessment; the result used curated evidence only.'}
          </p>
        </div>
      )}

      {/* AGENT WORKFLOW (legacy assessments only) */}
      {agents.length > 0 && (
        <div className="card pipeline-card" style={{ marginBottom: 18 }}>
          <div className="card-head">
            <div>
              <h2>AI Agent Workflow</h2>
              <p className="card-sub mb-0">Agents that processed this assessment, in execution order.</p>
            </div>
            <span className="badge badge-teal">Agentic AI Pipeline</span>
          </div>
          <AgentPipeline agents={agents} runKey={agents.join('|')} />
        </div>
      )}
        </>
      )}

      {/* REPORT ACTIONS */}
      {reportError && <div className="alert alert-danger">{reportError}</div>}
      {reportLink && (
        <div className="alert alert-success">
          Report saved. <Link to={`/reports/${reportLink}`}>View it in Reports</Link>.
        </div>
      )}

      <div className="card">
        <div className="flex-between" style={{ flexWrap: 'wrap', gap: 12 }}>
          <div>
            <h2 className="mb-0" style={{ fontSize: 17 }}>Next</h2>
            <p className="muted small mb-0">
              Start another assessment, or save this one as a health report when a possible
              condition was supported.
            </p>
          </div>
          <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
            <Link to="/symptom-checker" className="btn btn-secondary">
              {gate?.patient_guidance?.completion?.update_label || 'New Assessment'}
            </Link>
            <button
              className="btn btn-primary"
              onClick={handleGenerateReport}
              disabled={generating || !assessment.prediction_id}
            >
              <IconFileText size={16} />
              {generating ? 'Generating…' : reportLink ? 'View Report' : 'Generate Report'}
            </button>
          </div>
        </div>
      </div>

      {assessment.prediction_id && <FeedbackCard predictionId={assessment.prediction_id} />}

      <p className="small muted" style={{ textAlign: 'center', maxWidth: 720, margin: '0 auto 8px' }}>
        {gate?.disclaimer ||
          'MediMind provides decision support, not a medical diagnosis. It does not replace professional assessment or emergency care.'}
      </p>
    </>
  )
}

/* "Was this assessment useful?" feedback card */
function FeedbackCard({ predictionId }) {
  const [rating, setRating] = useState(null)
  const [comment, setComment] = useState('')
  const [submitted, setSubmitted] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState(null)

  async function send(optionalRating) {
    const chosen = optionalRating || rating
    if (!chosen) return
    setSaving(true)
    setError(null)
    try {
      await feedbackAPI.submit({
        prediction_id: predictionId,
        rating: chosen,
        comment: comment.trim() || null,
      })
      setRating(chosen)
      setSubmitted(true)
    } catch (err) {
      setError(getErrorMessage(err))
    } finally {
      setSaving(false)
    }
  }

  if (submitted) {
    return (
      <div className="alert alert-success" style={{ marginBottom: 18 }}>
        Thank you — your feedback has been recorded for human review.
      </div>
    )
  }

  return (
    <div className="card" style={{ marginBottom: 18 }}>
      <div className="flex-between" style={{ flexWrap: 'wrap', gap: 12 }}>
        <div>
          <h2 className="mb-0" style={{ fontSize: 16 }}>Was this assessment useful?</h2>
          <p className="muted small mb-0">Reviewed by humans; it never retrains the model automatically.</p>
        </div>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          {[['HELPFUL', 'Helpful'], ['NOT_HELPFUL', 'Not helpful'], ['INCORRECT', 'Incorrect'], ['OTHER', 'Other']].map(([value, label]) => (
            <button
              key={value}
              type="button"
              className={`btn btn-sm ${rating === value ? 'btn-primary' : 'btn-secondary'}`}
              disabled={saving}
              onClick={() => setRating(value)}
            >
              {label}
            </button>
          ))}
          <button type="button" className="btn btn-primary btn-sm" disabled={!rating || saving} onClick={() => send()}>
            {saving ? 'Sending…' : 'Send'}
          </button>
        </div>
      </div>
      {rating && (
        <textarea
          className="input"
          rows={2}
          style={{ marginTop: 12 }}
          placeholder="Optional: tell us more…"
          value={comment}
          onChange={(event) => setComment(event.target.value)}
          maxLength={2000}
        />
      )}
      {error && <div className="alert alert-danger" style={{ marginTop: 10 }}>{error}</div>}
    </div>
  )
}
