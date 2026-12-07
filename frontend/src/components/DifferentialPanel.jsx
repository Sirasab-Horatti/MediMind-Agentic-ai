/**
 * MediMind 10.0 - evidence-based clinical assessment panel.
 *
 * This is the primary reading of a prediction result: it decides whether the
 * available evidence is sufficient to name a likely condition at all.
 *
 * It never shows a probability. Support is a qualitative band derived from
 * curated, cited evidence, and the panel states plainly when the information
 * cannot distinguish between conditions.
 */

import { useCallback, useEffect, useState } from 'react'
import {
  IconAlertTriangle,
  IconBrain,
  IconCheck,
  IconStethoscope,
} from './Icons.jsx'
import { clinicalIntelligenceAPI, getErrorMessage } from '../services/api'

const SUPPORT_TONE = {
  strong: { background: '#fef3f2', color: '#b42318', border: '#fecdca' },
  moderate: { background: '#fffaeb', color: '#b54708', border: '#fedf89' },
  limited: { background: '#f0f9ff', color: '#026aa2', border: '#b9e6fe' },
  insufficient: { background: '#f5f3ff', color: '#5925dc', border: '#d9d6fe' },
}

const STATUS_TONE = {
  INSUFFICIENT_INFORMATION: { background: '#f8fafc', border: '#cbd5e1' },
  POSSIBLE_CONDITIONS: { background: '#f8fafc', border: '#cbd5e1' },
  MOST_CONSISTENT_CONSIDERATION: { background: '#f0fdfa', border: '#99f6e4' },
  TEST_SUPPORTED_CONSIDERATION: { background: '#eff8ff', border: '#b2ddff' },
  URGENT_MEDICAL_ATTENTION: { background: '#fef3f2', border: '#fecdca' },
}

const STATUS_LABEL = {
  INSUFFICIENT_INFORMATION: 'Insufficient information',
  POSSIBLE_CONDITIONS: 'Possible conditions',
  MOST_CONSISTENT_CONSIDERATION: 'Most consistent consideration',
  TEST_SUPPORTED_CONSIDERATION: 'Test-supported consideration',
  URGENT_MEDICAL_ATTENTION: 'Urgent medical attention required',
}

const EXPOSURES = [
  { key: 'mosquito_bite', label: 'Mosquito bites' },
  { key: 'malaria_endemic_travel', label: 'Travel to a malaria area' },
  { key: 'contaminated_food_water', label: 'Unsafe food or water' },
  { key: 'sick_contact', label: 'Contact with an unwell person' },
]

function SupportBadge({ level }) {
  const tone = SUPPORT_TONE[level] || SUPPORT_TONE.insufficient
  return (
    <span
      className="badge"
      style={{
        background: tone.background,
        color: tone.color,
        border: `1px solid ${tone.border}`,
        textTransform: 'capitalize',
      }}
    >
      {level} support
    </span>
  )
}

function SourceLine({ sources }) {
  if (!sources || sources.length === 0) return null
  return (
    <p className="small muted" style={{ margin: '6px 0 0' }}>
      Sources:{' '}
      {sources.map((source, index) => (
        <span key={source.source_key || index}>
          {index > 0 ? ' · ' : ''}
          {source.url ? (
            <a href={source.url} target="_blank" rel="noreferrer">{source.name}</a>
          ) : source.name}
          {source.authority_tier ? ` (tier ${source.authority_tier})` : ''}
        </span>
      ))}
    </p>
  )
}

function List({ title, items, tone }) {
  if (!items || items.length === 0) return null
  return (
    <p className="small" style={{ margin: '6px 0 0', color: tone }}>
      <strong>{title}</strong> {items.join(', ')}
    </p>
  )
}

function InvestigationList({ items }) {
  if (!items || items.length === 0) return null
  return (
    <div style={{ marginTop: 8 }}>
      <p className="small" style={{ margin: 0, fontWeight: 650 }}>
        Investigations a professional may consider
      </p>
      {items.map((test, index) => (
        <div key={`${test.test_name}-${index}`} className="small" style={{ marginTop: 6, paddingLeft: 10, borderLeft: '2px solid var(--border)' }}>
          <strong>{test.test_name}</strong>
          {test.review_status && test.review_status !== 'APPROVED' && (
            <span className="muted"> · awaiting local review</span>
          )}
          {test.clinical_context && <div className="muted">When: {test.clinical_context}</div>}
          {test.timing && <div className="muted">Timing: {test.timing}</div>}
          {test.positive_interpretation && <div className="muted">Positive: {test.positive_interpretation}</div>}
          {test.negative_limitation && <div className="muted">Negative result: {test.negative_limitation}</div>}
        </div>
      ))}
    </div>
  )
}

function QuestionCard({ question, value, onChange }) {
  const isChoice = (question.options || []).length > 2
  return (
    <div style={{ border: '1px solid var(--border)', borderRadius: 10, padding: 10, marginTop: 8 }}>
      <p className="small" style={{ margin: 0, fontWeight: 600 }}>{question.prompt}</p>
      <p className="small muted" style={{ margin: '2px 0 8px' }}>{question.why}</p>
      <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
        {question.kind === 'duration' ? (
          <input
            type="number"
            min="0"
            max="730"
            className="input"
            style={{ maxWidth: 120 }}
            placeholder="days"
            value={value ?? ''}
            onChange={(event) => onChange(question.id, event.target.value)}
          />
        ) : isChoice ? (
          (question.options || []).map((option) => (
            <button
              key={option}
              type="button"
              className={value === option ? 'btn btn-primary btn-sm' : 'btn btn-secondary btn-sm'}
              onClick={() => onChange(question.id, option)}
            >
              {option}
            </button>
          ))
        ) : (
          (question.options || ['yes', 'no']).map((option) => (
            <button
              key={option}
              type="button"
              className={value === option ? 'btn btn-primary btn-sm' : 'btn btn-secondary btn-sm'}
              onClick={() => onChange(question.id, option)}
            >
              {option === 'yes' ? 'Yes' : option === 'no' ? 'No' : option}
            </button>
          ))
        )}
        <button
          type="button"
          className="btn btn-secondary btn-sm"
          onClick={() => onChange(question.id, null)}
        >
          Skip
        </button>
      </div>
    </div>
  )
}

// The same finding can reach the panel from two routes - a curated disease
// link and an answered follow-up question. It is shown once.
function dedupeLabels(items) {
  const seen = new Set()
  return (items || []).filter((item) => {
    const key = String(item).trim().toLowerCase()
    if (!key || seen.has(key)) return false
    seen.add(key)
    return true
  })
}

export default function DifferentialPanel({
  symptoms = [],
  text = null,
  patientId = null,
  duration = null,
  severity = null,
}) {
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const [answers, setAnswers] = useState({})
  const [exposures, setExposures] = useState([])
  const [showLimitations, setShowLimitations] = useState(false)

  const hasInput = (symptoms && symptoms.length > 0) || (text && text.trim())
  const symptomKey = JSON.stringify(symptoms || [])

  const fetchAssessment = useCallback(
    (payloadAnswers) => {
      if (!hasInput) return
      setLoading(true)
      setError(null)
      clinicalIntelligenceAPI
        .assess({
          text: text || null,
          canonical_symptoms: symptoms && symptoms.length ? symptoms : null,
          patient_id: patientId,
          duration: duration || null,
          severity: severity || null,
          exposures: exposures.length ? exposures : null,
          answers: payloadAnswers || null,
        })
        .then((result) => {
          setData(result)
          setAnswers({})
        })
        .catch((err) => setError(getErrorMessage(err)))
        .finally(() => setLoading(false))
    },
    [hasInput, text, patientId, duration, severity, symptomKey, exposures],
  )

  useEffect(() => {
    fetchAssessment(null)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [symptomKey, text, patientId, duration, severity, exposures])

  if (!hasInput) return null

  const evidence = data?.evidence_assessment
  const followUp = data?.follow_up
  const answeredCount = Object.values(answers).filter(
    (value) => value !== null && value !== undefined && value !== '',
  ).length

  const onAnswer = (questionId, value) => {
    setAnswers((previous) => {
      const next = { ...previous }
      if (value === null) delete next[questionId]
      else next[questionId] = value
      return next
    })
  }

  const interfaceStatus = data?.interface_status || evidence?.status
  const statusTone = STATUS_TONE[interfaceStatus] || STATUS_TONE.INSUFFICIENT_INFORMATION

  const toggleExposure = (key) => {
    setExposures((previous) => (
      previous.includes(key)
        ? previous.filter((item) => item !== key)
        : [...previous, key]
    ))
  }

  return (
    <div className="card" style={{ marginBottom: 18 }}>
      <div className="card-head">
        <h2 style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <IconBrain size={18} /> Evidence-based clinical assessment
        </h2>
        <span className="badge badge-teal">11.0 · decision support</span>
      </div>

      <p className="small muted" style={{ marginTop: 0 }}>
        Built from cited disease knowledge, the findings you reported and the context you
        provided. It decides whether the information is sufficient to name a likely
        condition, and it never replaces a qualified healthcare professional.
      </p>

      {loading && <p className="small muted">Weighing the reported evidence…</p>}
      {error && <div className="alert alert-danger">{error}</div>}

      {data && evidence && (
        <>
          {data.urgent_warning && (
            <div className="alert alert-danger" style={{ display: 'flex', gap: 8 }}>
              <IconAlertTriangle size={18} />
              <span>
                A warning pattern was detected. Do not wait — seek urgent or emergency
                professional care now (India: 108).
              </span>
            </div>
          )}

          {/* VERDICT */}
          <div className="small" style={{ marginTop: 12 }}>
            <strong>Exposure and risk context</strong>{' '}
            <span className="muted">— optional; only what you select is used</span>
            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 6 }}>
              {EXPOSURES.map((item) => (
                <button
                  key={item.key}
                  type="button"
                  className={exposures.includes(item.key)
                    ? 'btn btn-primary btn-sm'
                    : 'btn btn-secondary btn-sm'}
                  onClick={() => toggleExposure(item.key)}
                >
                  {item.label}
                </button>
              ))}
            </div>
          </div>

          <div
            style={{
              marginTop: 12,
              padding: 14,
              borderRadius: 12,
              border: `1px solid ${statusTone.border}`,
              background: statusTone.background,
            }}
          >
            <p className="small muted" style={{ margin: '0 0 6px' }}>
              Assessment status: <strong>{STATUS_LABEL[interfaceStatus] || interfaceStatus}</strong>
            </p>
            <div className="flex-between" style={{ gap: 10, flexWrap: 'wrap' }}>
              <strong style={{ fontSize: 16 }}>{evidence.headline}</strong>
              {evidence.leading_consideration ? (
                <span className="badge badge-teal">consideration, not a diagnosis</span>
              ) : (
                <span className="badge badge-muted">no condition named</span>
              )}
            </div>
            <p className="small" style={{ margin: '6px 0 0' }}>{evidence.explanation}</p>
            {evidence.leading_consideration && (
              <p className="small muted" style={{ margin: '6px 0 0' }}>
                {evidence.leading_consideration.basis} {evidence.leading_consideration.caveat}
              </p>
            )}
            {evidence.indistinguishable_candidates?.length > 0 && (
              <p className="small" style={{ margin: '6px 0 0' }}>
                Cannot be separated with the current information:{' '}
                <strong>{evidence.indistinguishable_candidates.join(', ')}</strong>
              </p>
            )}
            {evidence.shared_nonspecific_findings?.length > 0 && (
              <p className="small muted" style={{ margin: '6px 0 0' }}>
                Shared, non-specific findings: {evidence.shared_nonspecific_findings.join(', ')}.
                These occur in several conditions and cannot distinguish between them on their own.
              </p>
            )}
          </div>

          {/* POSSIBILITIES */}
          <div style={{ marginTop: 18 }}>
            <div className="flex-between" style={{ flexWrap: 'wrap', gap: 8 }}>
              <strong className="small">Possibilities considered</strong>
              <span className="small muted">
                Ordered by documented evidence, not by a probability
              </span>
            </div>

            {(evidence.possible_conditions || []).length === 0 && (
              <p className="small muted" style={{ marginTop: 8 }}>
                No condition in the curated knowledge base matched these findings closely
                enough to list. That is not reassurance — please discuss ongoing symptoms
                with a professional.
              </p>
            )}

            {(evidence.possible_conditions || []).map((condition) => (
              <div
                key={condition.disease_id}
                style={{ border: '1px solid var(--border)', borderRadius: 12, padding: 12, marginTop: 10 }}
              >
                <div className="flex-between" style={{ flexWrap: 'wrap', gap: 8 }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                    <strong>{condition.canonical_name}</strong>
                    {condition.icd11_code && (
                      <span className="badge badge-muted">ICD-11 {condition.icd11_code}</span>
                    )}
                    <SupportBadge level={condition.support_level} />
                  </div>
                  {condition.profile_status !== 'APPROVED' && (
                    <span className="small muted">profile awaiting local clinical review</span>
                  )}
                </div>

                {dedupeLabels(condition.supporting_findings).length > 0 && (
                  <div className="chip-container" style={{ margin: '8px 0 0' }}>
                    {dedupeLabels(condition.supporting_findings).map((finding) => (
                      <span key={finding} className="chip" style={{ cursor: 'default' }}>{finding}</span>
                    ))}
                  </div>
                )}

                <List title="Does not fit:" items={condition.not_supporting_findings} tone="#b42318" />
                <List title="Not reported (treated as unknown, not absent):"
                      items={condition.missing_critical_information} tone="#667085" />

                {condition.evidence_conflicts?.length > 0 && (
                  <p className="small" style={{ margin: '6px 0 0', color: '#b54708' }}>
                    <strong>Conflicting evidence:</strong>{' '}
                    {condition.evidence_conflicts.join(', ')}. The support level is
                    capped until this is clarified.
                  </p>
                )}

                {condition.matched_risk_factors?.length > 0 && (
                  <div style={{ margin: '6px 0 0' }}>
                    <strong className="small">Risk factors you reported</strong>
                    <ul className="small muted" style={{ margin: '4px 0 0', paddingLeft: 18 }}>
                      {condition.matched_risk_factors.slice(0, 4).map((factor, index) => (
                        <li key={index}>
                          {typeof factor === 'string' ? factor : (factor.factor || factor.name)}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                {condition.negative_test_evidence?.length > 0 && (
                  <p className="small" style={{ margin: '6px 0 0', color: '#667085' }}>
                    <strong>Reported test evidence considered against:</strong>{' '}
                    {condition.negative_test_evidence.map((item) => item.finding).join(', ')}.
                    A negative result does not exclude the condition when timing or
                    sampling was inadequate.
                  </p>
                )}

                {condition.investigations?.length > 0 && (
                  <InvestigationList items={condition.investigations} />
                )}

                {condition.differential_considerations?.length > 0 && (
                  <p className="small muted" style={{ margin: '8px 0 0' }}>
                    Distinguish from:{' '}
                    {condition.differential_considerations
                      .map((item) => item.alternative_disease)
                      .join(', ')}
                  </p>
                )}

                {condition.rule_review?.pending > 0 && (
                  <p className="small muted" style={{ margin: '6px 0 0' }}>
                    {condition.rule_review.pending} evidence rule(s) still awaiting local
                    clinical review; they inform the questions but cannot confirm this condition.
                  </p>
                )}

                <SourceLine sources={condition.evidence_sources} />
              </div>
            ))}
          </div>

          {/* FOLLOW-UP */}
          {followUp && (
            <div style={{ marginTop: 18 }}>
              <strong className="small">
                {followUp.screening === 'EMERGENCY'
                  ? 'Safety screen'
                  : 'Questions that could change this assessment'}
              </strong>
              {followUp.screening === 'EMERGENCY' ? (
                <div className="alert alert-danger" style={{ marginTop: 8 }}>
                  {followUp.message}
                </div>
              ) : (
                <>
                  <p className="small muted" style={{ margin: '4px 0 0' }}>{followUp.message}</p>
                  {(followUp.questions || []).map((question) => (
                    <QuestionCard
                      key={question.id}
                      question={question}
                      value={answers[question.id]}
                      onChange={onAnswer}
                    />
                  ))}
                  {(followUp.questions || []).length > 0 && (
                    <div style={{ display: 'flex', gap: 8, marginTop: 12, alignItems: 'center', flexWrap: 'wrap' }}>
                      <button
                        type="button"
                        className="btn btn-primary btn-sm"
                        disabled={answeredCount === 0 || loading}
                        onClick={() => fetchAssessment(answers)}
                      >
                        <IconStethoscope size={14} /> Update assessment
                      </button>
                      <span className="small muted">
                        {answeredCount} answer(s) ready. Skipped questions stay unknown.
                      </span>
                    </div>
                  )}
                </>
              )}
            </div>
          )}

          {(data.follow_up_answers_applied || []).length > 0 && (
            <p className="small muted" style={{ marginTop: 8 }}>
              <IconCheck size={13} /> Applied answers: {data.follow_up_answers_applied.join(', ')}.
            </p>
          )}

          {(evidence.discrimination || []).length > 0 && (
            <div style={{ marginTop: 14 }}>
              <strong className="small">Why these possibilities differ</strong>
              <ul className="small muted" style={{ margin: '6px 0 0', paddingLeft: 18 }}>
                {evidence.discrimination.map((item, index) => (
                  <li key={index}>
                    <strong>{item.condition}</strong> versus {item.compared_with}
                    {item.findings_unique_to_this_condition.length > 0 && (
                      <> — documented for {item.condition}: {item.findings_unique_to_this_condition.join(', ')}</>
                    )}
                    {item.still_unknown.length > 0 && (
                      <> · still unknown: {item.still_unknown.join(', ')}</>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {(evidence.information_needed || []).length > 0 && (
            <div style={{ marginTop: 14 }}>
              <strong className="small">Information that would help</strong>
              <ul className="small muted" style={{ margin: '6px 0 0', paddingLeft: 18 }}>
                {evidence.information_needed.map((item, index) => (
                  <li key={index}>
                    {item.for_condition ? `${item.for_condition}: ` : ''}{item.why}
                  </li>
                ))}
              </ul>
            </div>
          )}

          <div style={{ marginTop: 16 }}>
            <div className="flex-between" style={{ flexWrap: 'wrap', gap: 8 }}>
              <span className="small muted">
                Engine {evidence.engine_version} · model top match kept separately and never
                converted into a condition · reviewed rules only can support a leading
                consideration
              </span>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => setShowLimitations((value) => !value)}
              >
                <IconStethoscope size={14} /> {showLimitations ? 'Hide' : 'Show'} limitations
              </button>
            </div>
            {showLimitations && (
              <ul className="small muted" style={{ margin: '8px 0 0', paddingLeft: 18 }}>
                {(evidence.limitations || []).map((item, index) => (
                  <li key={index}>{item}</li>
                ))}
              </ul>
            )}
          </div>

          <p className="small muted" style={{ marginTop: 12, marginBottom: 0 }}>
            {data.disclaimer}
          </p>
        </>
      )}
    </div>
  )
}
