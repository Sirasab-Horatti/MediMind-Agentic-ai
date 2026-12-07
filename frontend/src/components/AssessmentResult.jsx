/**
 * MediMind 13.5 - the visual assessment result.
 *
 * This component renders ONLY the backend assessment (the gate's
 * `patient_guidance` block plus the authorized condition, if any). It never
 * derives a clinical conclusion, never invents a symptom, never shows a
 * probability and never displays the ML model's output.
 *
 * Layout: status hero (circle + one short explanation) -> six summary cards ->
 * what we found -> what this means -> next steps -> when to seek help ->
 * medicine & care guidance -> expandable detailed assessment.
 */

import { Link } from 'react-router-dom'
import {
  getSymptomIcon,
  IconActivity,
  IconAlertCircle,
  IconAlertTriangle,
  IconBrain,
  IconCheck,
  IconClock,
  IconFileText,
  IconInfo,
  IconLungs,
  IconShield,
  IconStethoscope,
  IconThermometer,
} from './Icons.jsx'

const TONE = {
  MILD_LOW_CONCERN: {
    key: 'mild',
    label: 'Mild - low concern',
    ring: '#068f52', // 4.15:1 on white
    solid: '#067647',
    soft: '#ecfdf3',
    border: '#a7f3d0',
    Icon: IconCheck,
  },
  MORE_INFORMATION_NEEDED: {
    key: 'info',
    label: 'More information needed',
    ring: '#2f74e5',
    solid: '#1d4ed8',
    soft: '#eff6ff',
    border: '#bfdbfe',
    Icon: IconInfo,
  },
  MEDICAL_REVIEW_RECOMMENDED: {
    key: 'review',
    label: 'Medical review recommended',
    ring: '#c2690a', // 3.95:1 on white
    solid: '#b54708',
    soft: '#fffaeb',
    border: '#fedf89',
    Icon: IconStethoscope,
  },
  URGENT_MEDICAL_ATTENTION: {
    key: 'urgent',
    label: 'Urgent medical attention',
    ring: '#f04438',
    solid: '#b42318',
    soft: '#fef3f2',
    border: '#fecdca',
    Icon: IconAlertTriangle,
  },
}

const WARNING_TEXT = {
  REPORTED: { text: 'A warning sign was reported', className: 'is-urgent' },
  DENIED: { text: 'No warning signs reported', className: 'is-ok' },
  NOT_ASSESSED: { text: 'Warning signs not fully assessed', className: 'is-unknown' },
}

function toneOf(category) {
  return TONE[category] || TONE.MORE_INFORMATION_NEEDED
}

function sentenceLimit(text, limit = 4) {
  if (!text) return ''
  const parts = String(text).match(/[^.!?]+[.!?]+/g) || [String(text)]
  return parts.slice(0, limit).join(' ').trim()
}

function durationText(value) {
  if (typeof value !== 'number') return 'Not reported'
  return value === 1 ? '1 day' : `${value} days`
}

function titleCase(value) {
  const text = String(value || '').trim()
  if (!text) return ''
  return text.charAt(0).toUpperCase() + text.slice(1)
}

function Chip({ children, icon: Icon, variant = 'reported' }) {
  return (
    <span className={`mm-chip mm-chip--${variant}`}>
      {Icon && <Icon size={14} />}
      {children}
    </span>
  )
}

function SummaryCard({ icon: Icon, label, value, note, tone }) {
  return (
    <div className="mm-summary-card">
      <div className="mm-summary-top">
        <span className={`mm-summary-icon${tone ? ` is-${tone}` : ''}`}>
          <Icon size={17} />
        </span>
        <span className="mm-summary-label">{label}</span>
      </div>
      <div className="mm-summary-value">{value}</div>
      {note && <div className="mm-summary-note">{note}</div>}
    </div>
  )
}

function ActionList({ items }) {
  if (!items?.length) return null
  return (
    <ul className="mm-action-list">
      {items.map((item, index) => {
        const text = typeof item === 'string' ? item : item.text
        const reason = typeof item === 'object' ? item.reason : null
        return (
          <li key={`${text}-${index}`}>
            <span className="mm-step-num">{index + 1}</span>
            <span>
              <span className="mm-action-text">{text}</span>
              {reason && <span className="mm-action-reason">{reason}</span>}
            </span>
          </li>
        )
      })}
    </ul>
  )
}

function SectionHeading({ icon: Icon, children, aside }) {
  return (
    <div className="mm-section-head">
      <h2>
        {Icon && <span className="mm-section-icon"><Icon size={18} /></span>}
        {children}
      </h2>
      {aside}
    </div>
  )
}

function MedicineSection({ medicine }) {
  if (!medicine) return null
  const options = medicine.options || []
  return (
    <section className="card mm-section" aria-labelledby="mm-medicine-title">
      <SectionHeading
        icon={IconShield}
        aside={<span className="badge badge-muted">{medicine.status_label || 'Information only'}</span>}
      >
        <span id="mm-medicine-title">Medicine &amp; care guidance</span>
      </SectionHeading>

      {options.length > 0 ? (
        <div className="mm-medicine-list">
          {options.map((option) => (
            <div key={option.generic_name} className="mm-medicine-card">
              <div className="mm-medicine-head">
                <h3>{option.generic_name}</h3>
                <span className="badge badge-success">Approved information</span>
              </div>
              {option.active_ingredient && (
                <p className="small muted" style={{ margin: '2px 0 8px' }}>
                  Active ingredient: {option.active_ingredient}
                </p>
              )}
              {(option.approved_usage || option.may_relieve?.length > 0) && (
                <div className="mm-medicine-row">
                  <span className="mm-medicine-label">Purpose</span>
                  <span>
                    {option.approved_usage || `May relieve: ${option.may_relieve.join(', ')}`}
                  </span>
                </div>
              )}
              {option.intended_population && (
                <div className="mm-medicine-row">
                  <span className="mm-medicine-label">Intended for</span>
                  <span>{option.intended_population}</span>
                </div>
              )}
              {option.precautions?.length > 0 && (
                <div className="mm-medicine-row">
                  <span className="mm-medicine-label">Precautions</span>
                  <ul className="mm-plain-list">
                    {option.precautions.map((item) => <li key={item}>{item}</li>)}
                  </ul>
                </div>
              )}
              {option.pregnancy_precaution && (
                <div className="mm-medicine-row">
                  <span className="mm-medicine-label">Pregnancy</span>
                  <span>{option.pregnancy_precaution}</span>
                </div>
              )}
              {option.age_restriction && (
                <div className="mm-medicine-row">
                  <span className="mm-medicine-label">Age</span>
                  <span>{option.age_restriction}</span>
                </div>
              )}
              <p className="mm-dosage-note">{option.dosage_note}</p>
              {option.sources?.length > 0 && (
                <p className="small muted" style={{ margin: '6px 0 0' }}>
                  Source:{' '}
                  {option.sources.map((source, index) => (
                    <span key={source.source_key || index}>
                      {index > 0 ? ' · ' : ''}
                      {source.url ? (
                        <a href={source.url} target="_blank" rel="noreferrer">{source.name}</a>
                      ) : source.name}
                    </span>
                  ))}
                </p>
              )}
            </div>
          ))}
        </div>
      ) : (
        <div className="mm-guidance-empty">
          <IconInfo size={18} />
          <p>{medicine.message || 'No medicine recommendation is available.'}</p>
        </div>
      )}

      {medicine.missing_information?.length > 0 && (
        <div className="mm-subblock">
          <p className="mm-sub-label">Information that would be needed to assess a medicine</p>
          <div className="mm-chip-row">
            {medicine.missing_information.map((item) => (
              <Chip key={item.field} variant="unknown" icon={IconInfo}>
                {item.label || titleCase(item.field)}
              </Chip>
            ))}
          </div>
        </div>
      )}

      {medicine.general_precautions?.length > 0 && (
        <div className="mm-subblock">
          <p className="mm-sub-label">General medicine safety</p>
          <ul className="mm-plain-list">
            {medicine.general_precautions.map((item) => (
              <li key={item.text || item}>{item.text || item}</li>
            ))}
          </ul>
        </div>
      )}

      <p className="mm-policy-note">{medicine.policy_note}</p>
    </section>
  )
}

export default function AssessmentResult({ assessment, gate }) {
  const guidance = gate?.patient_guidance
  if (!guidance) return null

  const tone = toneOf(guidance.category)
  const Icon = tone.Icon
  const summary = guidance.symptom_summary || {}
  const warning = guidance.warning_screen || {}
  const findings = guidance.findings || {}
  const condition = gate?.condition || null
  const medicine = guidance.medicine_guidance || null
  const warningText = WARNING_TEXT[warning.status] || WARNING_TEXT.NOT_ASSESSED
  const symptoms = findings.reported_symptoms?.length
    ? findings.reported_symptoms
    : summary.symptoms || []
  const denied = findings.explicitly_denied || []
  const notAssessed = findings.not_assessed_warning_signs || []
  const report = assessment?.review?.report
  const reportFindings = report?.confirmed ? (report.mapped_tests || []) : []
  const isUrgent = guidance.category === 'URGENT_MEDICAL_ATTENTION'
  const answers = assessment?.review?.answers || []

  return (
    <div className="mm-result">
      {/* ---------------- HERO ---------------- */}
      <section
        className={`mm-hero mm-hero--${tone.key}`}
        aria-labelledby="mm-result-title"
      >
        <div className="mm-ring" role="img" aria-label={tone.label}>
          <svg viewBox="0 0 120 120" aria-hidden="true">
            <circle className="mm-ring-track" cx="60" cy="60" r="52" />
            <circle className="mm-ring-arc" cx="60" cy="60" r="52" />
          </svg>
          <span className="mm-ring-center"><Icon size={40} /></span>
        </div>

        <div className="mm-hero-body">
          <p className="section-eyebrow">Your assessment result</p>
          <h1 id="mm-result-title">{guidance.headline}</h1>
          <div className="mm-status-line">
            <span className="mm-pill">{tone.label}</span>
            <span className={`mm-warning-state ${warningText.className}`}>
              {warningText.text}
            </span>
          </div>
          <p className="mm-lead">{sentenceLimit(guidance.what_this_may_mean, 4)}</p>
          {condition ? (
            <div className="mm-condition-hero">
              <p className="mm-condition-eyebrow">PREDICTED DISEASE</p>
              <p className="mm-condition-name">{condition.name}</p>
              {guidance.condition_consideration?.evidence_strength && (
                <>
                  <p className="mm-evidence-strength">
                    <strong>
                      Confidence level:{' '}
                      {guidance.condition_consideration.evidence_strength.label}
                    </strong>
                    <span className="mm-evidence-strength__meaning">
                      {' '}
                      {guidance.condition_consideration.evidence_strength.meaning}
                    </span>
                  </p>
                  <p className="mm-confidence-note">
                    {guidance.condition_consideration.evidence_strength.confidence_note ||
                      'No validated percentage is available, so none is shown.'}
                  </p>
                </>
              )}
              <p className="mm-condition-status">
                Assessment: <strong>{tone.label}</strong>
              </p>
              {guidance.condition_consideration?.why?.plain_language && (
                <p className="mm-prediction-why">
                  {sentenceLimit(
                    guidance.condition_consideration.why.plain_language, 3)}
                </p>
              )}
              {guidance.condition_consideration?.alternatives?.length > 0 && (
                <div className="mm-prediction-alts">
                  <span className="mm-sub-label">Other possible diseases</span>
                  <div className="mm-chip-row">
                    {guidance.condition_consideration.alternatives.map((item) => (
                      <Chip key={item.name} variant="unknown" icon={IconInfo}>
                        {item.name}
                      </Chip>
                    ))}
                  </div>
                </div>
              )}
              <p className="small muted" style={{ margin: '4px 0 0' }}>
                {guidance.condition_consideration?.caveat ||
                  'This condition is one possible explanation for the symptoms you reported. It is not a confirmed diagnosis.'}
              </p>
            </div>
          ) : (
            <div className="mm-condition-hero mm-condition-hero--abstain">
              <p className="mm-condition-eyebrow">PREDICTED DISEASE</p>
              <p className="mm-condition-name">No disease named</p>
              <p className="small muted" style={{ margin: '4px 0 0' }}>
                Your symptom pattern was not specific enough, or the matching
                condition knowledge has not yet been clinically approved, so
                naming a disease here would be a guess. The findings and next
                steps below still apply.
              </p>
            </div>
          )}
          {isUrgent && (
            <div className="mm-emergency-action" role="alert">
              <IconAlertTriangle size={18} />
              <span>
                Do not wait. Seek urgent or emergency care now (India: call 108 or
                go to the nearest emergency department).
              </span>
            </div>
          )}
        </div>
      </section>

      {/* ---------------- SUMMARY CARDS ---------------- */}
      <section className="mm-cards" aria-label="Assessment summary">
        <SummaryCard
          icon={tone.Icon}
          label="Assessment status"
          value={tone.label}
          note={guidance.completion?.label}
          tone={tone.key}
        />
        <SummaryCard
          icon={IconActivity}
          label="Reported symptoms"
          value={symptoms.length ? symptoms.map(titleCase).join(', ') : 'None listed'}
          note={symptoms.length ? `${symptoms.length} reported` : 'No symptom text recorded'}
        />
        <SummaryCard
          icon={IconClock}
          label="Symptom duration"
          value={durationText(findings.duration_days ?? summary.duration_days)}
          note={summary.duration_days ? 'As reported by you' : 'Not reported'}
        />
        <SummaryCard
          icon={IconShield}
          label="Warning sign screening"
          value={warningText.text}
          note={
            warning.status === 'DENIED'
              ? 'Explicitly answered "no"'
              : warning.status === 'REPORTED'
                ? 'Escalated for review'
                : 'Skipped or not asked'
          }
          tone={warning.status === 'REPORTED' ? 'urgent' : warning.status === 'DENIED' ? 'mild' : 'info'}
        />
        <SummaryCard
          icon={IconFileText}
          label="Important finding"
          value={condition ? 'One possibility to discuss' : 'Cause not established'}
          note={
            condition
              ? condition.name
              : summary.severity
                ? `Symptoms described as ${summary.severity}`
                : 'Severity not reported'
          }
        />
        <SummaryCard
          icon={IconStethoscope}
          label="Recommended next step"
          value={guidance.next_step_short || 'Review your result'}
          note={isUrgent ? 'Urgent care today' : 'Based on this assessment'}
          tone={tone.key}
        />
      </section>

      {/* ---------------- WHAT WE FOUND ---------------- */}
      <section className="card mm-section" aria-labelledby="mm-found-title">
        <SectionHeading icon={IconActivity}>
          <span id="mm-found-title">What we found</span>
        </SectionHeading>

        <div className="mm-found-grid">
          <div className="mm-found-group">
            <p className="mm-sub-label">You reported</p>
            <div className="mm-chip-row">
              {symptoms.length === 0 && (
                <span className="small muted">No specific symptoms were listed.</span>
              )}
              {symptoms.map((symptom) => {
                const SymptomIcon = getSymptomIcon(symptom)
                return (
                  <Chip key={symptom} icon={SymptomIcon}>{titleCase(symptom)}</Chip>
                )
              })}
            </div>
          </div>

          {denied.length > 0 && (
            <div className="mm-found-group">
              <p className="mm-sub-label">Reported as not present</p>
              <div className="mm-chip-row">
                {denied.map((item) => (
                  <Chip key={item} variant="denied" icon={IconCheck}>{titleCase(item)}</Chip>
                ))}
              </div>
            </div>
          )}

          {notAssessed.length > 0 && (
            <div className="mm-found-group">
              <p className="mm-sub-label">Not assessed (treated as unknown)</p>
              <div className="mm-chip-row">
                {notAssessed.map((item) => (
                  <Chip key={item} variant="unknown" icon={IconInfo}>{titleCase(item)}</Chip>
                ))}
              </div>
            </div>
          )}

          {reportFindings.length > 0 && (
            <div className="mm-found-group">
              <p className="mm-sub-label">From your confirmed report</p>
              <div className="mm-chip-row">
                {reportFindings.map((item, index) => (
                  <Chip key={`${item.test}-${index}`} variant="report" icon={IconFileText}>
                    {item.test}: {item.result}
                  </Chip>
                ))}
              </div>
            </div>
          )}
        </div>

        <div className="mm-unknown">
          <IconInfo size={16} />
          <div>
            {(findings.unknown || []).map((item) => (
              <p key={item} className="mm-unknown-line">{item}</p>
            ))}
          </div>
        </div>

        {condition && (
          <div className="mm-condition">
            <div>
              <p className="mm-sub-label">Possible condition - not a diagnosis</p>
              <p className="mm-condition-name">{condition.name}</p>
              {condition.why_considered && (
                <p className="small muted" style={{ margin: '4px 0 0' }}>{condition.why_considered}</p>
              )}
            </div>
            {condition.icd11_code && (
              <span className="badge badge-muted">ICD-11 {condition.icd11_code}</span>
            )}
          </div>
        )}
      </section>

      {/* ---------------- WHY CONSIDERED ---------------- */}
      {guidance.condition_consideration?.why && (
        <section className="card mm-section" aria-labelledby="mm-why-title">
          <SectionHeading icon={IconStethoscope}>
            <span id="mm-why-title">Why this condition was considered</span>
          </SectionHeading>
          <p className="mm-prose">{guidance.condition_consideration.why.plain_language}</p>
          <div className="mm-found-grid">
            {guidance.condition_consideration.why.supporting_symptoms?.length > 0 && (
              <div className="mm-found-group">
                <p className="mm-sub-label">Supporting symptoms</p>
                <div className="mm-chip-row">
                  {guidance.condition_consideration.why.supporting_symptoms.map((item) => (
                    <Chip key={item} icon={IconActivity}>{titleCase(item)}</Chip>
                  ))}
                </div>
              </div>
            )}
            {guidance.condition_consideration.why.risk_factors?.length > 0 && (
              <div className="mm-found-group">
                <p className="mm-sub-label">Relevant risk factors / history</p>
                <div className="mm-chip-row">
                  {guidance.condition_consideration.why.risk_factors.map((item) => (
                    <Chip key={item} variant="report" icon={IconFileText}>{titleCase(item)}</Chip>
                  ))}
                </div>
              </div>
            )}
            {guidance.condition_consideration.why.exposures?.length > 0 && (
              <div className="mm-found-group">
                <p className="mm-sub-label">Exposure information</p>
                <div className="mm-chip-row">
                  {guidance.condition_consideration.why.exposures.map((item) => (
                    <Chip key={item} variant="report" icon={IconFileText}>{titleCase(item)}</Chip>
                  ))}
                </div>
              </div>
            )}
            {guidance.condition_consideration.why.confirmed_tests?.length > 0 && (
              <div className="mm-found-group">
                <p className="mm-sub-label">Confirmed test results</p>
                <div className="mm-chip-row">
                  {guidance.condition_consideration.why.confirmed_tests.map((item) => (
                    <Chip key={item} variant="report" icon={IconFileText}>{titleCase(item)}</Chip>
                  ))}
                </div>
              </div>
            )}
          </div>
        </section>
      )}

      {/* ---------------- WHAT REMAINS UNCERTAIN ---------------- */}
      {guidance.condition_consideration?.uncertainty && (
        <section className="card mm-section" aria-labelledby="mm-uncertain-title">
          <SectionHeading icon={IconInfo}>
            <span id="mm-uncertain-title">What remains uncertain</span>
          </SectionHeading>
          <p className="mm-prose">
            {guidance.condition_consideration.uncertainty.note ||
              'Missing information is not treated as an absent symptom.'}
          </p>

          {guidance.condition_consideration.uncertainty.missing_information?.length > 0 && (
            <div className="mm-found-group" style={{ marginTop: 10 }}>
              <p className="mm-sub-label">Information still missing</p>
              <div className="mm-chip-row">
                {guidance.condition_consideration.uncertainty.missing_information.map((item) => (
                  <Chip key={item} variant="unknown" icon={IconInfo}>{titleCase(item)}</Chip>
                ))}
              </div>
            </div>
          )}

          {guidance.condition_consideration.uncertainty.contradictory_findings?.length > 0 && (
            <div className="mm-found-group" style={{ marginTop: 10 }}>
              <p className="mm-sub-label">Findings that do not fit</p>
              <div className="mm-chip-row">
                {guidance.condition_consideration.uncertainty.contradictory_findings.map((item) => (
                  <Chip key={item} variant="unknown" icon={IconInfo}>{titleCase(item)}</Chip>
                ))}
              </div>
            </div>
          )}

          {guidance.condition_consideration.uncertainty.documented_contradictions?.length > 0 && (
            <div className="mm-found-group" style={{ marginTop: 10 }}>
              <p className="mm-sub-label">Features that would argue against this condition</p>
              <ul className="mm-plain-list">
                {guidance.condition_consideration.uncertainty.documented_contradictions.map((item) => (
                  <li key={item}>{item}</li>
                ))}
              </ul>
            </div>
          )}

          {guidance.condition_consideration.uncertainty.other_possibilities?.length > 0 && (
            <div className="mm-found-group" style={{ marginTop: 10 }}>
              <p className="mm-sub-label">Alternative possibilities</p>
              <div className="mm-chip-row">
                {guidance.condition_consideration.uncertainty.other_possibilities.map((item) => (
                  <Chip key={item} variant="unknown" icon={IconInfo}>{item}</Chip>
                ))}
              </div>
              <p className="small muted" style={{ margin: '4px 0 0' }}>
                These are not supported strongly enough to show as a possible condition.
              </p>
            </div>
          )}

          {guidance.condition_consideration.uncertainty.stage_note && (
            <p className="small muted" style={{ marginTop: 10 }}>
              {guidance.condition_consideration.uncertainty.stage_note}
            </p>
          )}
        </section>
      )}

      {/* ---------------- WHAT THIS MEANS ---------------- */}
      <section className="card mm-section" aria-labelledby="mm-means-title">
        <SectionHeading icon={IconInfo}>
          <span id="mm-means-title">What this means</span>
        </SectionHeading>
        <p className="mm-prose">{sentenceLimit(guidance.what_this_may_mean, 4)}</p>
        {summary.risk_factors?.length > 0 && (
          <p className="small muted" style={{ margin: '8px 0 0' }}>
            Because you reported {summary.risk_factors.join(', ')}, advice to seek
            help earlier applies.
          </p>
        )}
      </section>

      {/* ---------------- WHAT YOU SHOULD DO NOW ---------------- */}
      <section className="card mm-section" aria-labelledby="mm-do-title">
        <SectionHeading icon={IconCheck}>
          <span id="mm-do-title">What you should do now</span>
        </SectionHeading>
        {guidance.what_you_can_do?.length > 0 ? (
          <ActionList items={guidance.what_you_can_do} />
        ) : isUrgent ? (
          <ActionList
            items={[
              { text: 'Call 108 (ambulance) or go to the nearest emergency department now.', reason: 'This result needs urgent medical attention.' },
              { text: 'Do not drive yourself if you feel very unwell.', reason: 'It is safer to be taken by someone else or by ambulance.' },
              { text: 'Stay with someone and keep your phone nearby.', reason: 'Someone can help if your symptoms get worse.' },
            ]}
          />
        ) : (
          <p className="mm-prose">
            No self-care measures are suggested for this result.
          </p>
        )}
        {guidance.self_care_note && (
          <p className="mm-policy-note">{guidance.self_care_note}</p>
        )}
      </section>

      {/* ---------------- WHEN TO SEEK HELP ---------------- */}
      <section
        className={`card mm-section${isUrgent ? ' mm-section--urgent' : ''}`}
        aria-labelledby="mm-help-title"
      >
        <SectionHeading
          icon={IconAlertCircle}
          aside={isUrgent ? <span className="badge badge-danger">Seek care now</span> : null}
        >
          <span id="mm-help-title">When to seek medical help</span>
        </SectionHeading>

        {isUrgent && (
          <div className="mm-emergency-box">
            Call 108 (ambulance) or go to the nearest emergency department. Do not
            wait for an appointment, and do not drive yourself if you feel very unwell.
          </div>
        )}

        <ActionList items={guidance.when_to_seek_medical_attention} />

        {guidance.urgent_warning_signs?.length > 0 && (
          <div className={`mm-urgent-signs${isUrgent || warning.status === 'REPORTED' ? '' : ' mm-urgent-signs--soft'}`}>
            <p className="mm-sub-label">Seek urgent care immediately if you develop any of these</p>
            <ul>
              {guidance.urgent_warning_signs.map((item) => <li key={item}>{item}</li>)}
            </ul>
          </div>
        )}
      </section>

      {/* ---------------- MEDICINE & CARE ---------------- */}
      <MedicineSection medicine={medicine} />

      {/* ---------------- DETAILED ---------------- */}
      <details className="card mm-section mm-details">
        <summary>
          <span>View detailed assessment</span>
          <span className="mm-details-hint">Reasoning, evidence and limitations</span>
        </summary>

        <div className="mm-details-body">
          <div className="mm-detail-block">
            <h3>How this was assessed</h3>
            <p>{guidance.preliminary_assessment}</p>
            <p className="small muted" style={{ margin: 0 }}>
              {warning.label} {warning.explanation}
            </p>
            <p className="small muted" style={{ margin: '6px 0 0' }}>
              Completed {new Date(assessment?.created_at || Date.now()).toLocaleString()}
              {gate?.patient_guidance ? ' · MediMind patient guidance 13.8' : ''}
            </p>
          </div>

          {guidance.missing_information?.length > 0 && (
            <div className="mm-detail-block">
              <h3>Information still missing</h3>
              <ul className="mm-plain-list">
                {guidance.missing_information.map((item) => <li key={item}>{item}</li>)}
              </ul>
            </div>
          )}

          {guidance.questions_to_answer?.length > 0 && (
            <div className="mm-detail-block">
              <h3>Information that would help most</h3>
              <ul className="mm-plain-list">
                {guidance.questions_to_answer.map((item) => <li key={item}>{item}</li>)}
              </ul>
            </div>
          )}

          {condition && (
            <>
              {condition.supporting_findings?.length > 0 && (
                <div className="mm-detail-block">
                  <h3>Supporting findings</h3>
                  <p>{condition.supporting_findings.join(', ')}</p>
                </div>
              )}
              {condition.not_supporting_findings?.length > 0 && (
                <div className="mm-detail-block">
                  <h3>Does not fit</h3>
                  <p>{condition.not_supporting_findings.join(', ')}</p>
                </div>
              )}
              {condition.investigations?.length > 0 && (
                <div className="mm-detail-block">
                  <h3>Investigations a professional may consider</h3>
                  <ul className="mm-plain-list">
                    {condition.investigations.map((test, index) => (
                      <li key={`${test.test_name}-${index}`}>
                        <strong>{test.test_name}</strong>
                        {test.purpose ? ` - ${test.purpose}` : ''}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              {condition.sources?.length > 0 && (
                <div className="mm-detail-block">
                  <h3>Evidence sources</h3>
                  <ul className="mm-plain-list">
                    {condition.sources.map((source, index) => (
                      <li key={source.source_key || index}>
                        {source.url ? (
                          <a href={source.url} target="_blank" rel="noreferrer">{source.name}</a>
                        ) : source.name}
                        {source.authority_tier ? ` (tier ${source.authority_tier})` : ''}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              {condition.review && (
                <div className="mm-detail-block">
                  <h3>Clinical review status</h3>
                  <p>
                    {condition.review.approved_rules > 0
                      ? `${condition.review.approved_rules} clinically approved rule(s) support this consideration.`
                      : 'A reported test result supports this consideration.'}
                    {condition.review.pending_rules > 0
                      ? ` ${condition.review.pending_rules} further rule(s) await local clinical review.`
                      : ''}
                  </p>
                </div>
              )}
              {condition.caveat && (
                <div className="mm-detail-block">
                  <h3>Caveat</h3>
                  <p>{condition.caveat}</p>
                </div>
              )}
            </>
          )}

          {answers.length > 0 && (
            <div className="mm-detail-block">
              <h3>Follow-up answers used</h3>
              <ul className="mm-plain-list">
                {answers.map((item) => (
                  <li key={item.question_id}>
                    {item.prompt} <strong>{item.answer}</strong>
                  </li>
                ))}
              </ul>
              <p className="small muted" style={{ margin: '8px 0 0' }}>
                {assessment?.review?.skipped_questions?.length || 0} question(s) skipped
                and kept unknown.
              </p>
            </div>
          )}

          {report && (
            <div className="mm-detail-block">
              <h3>Report</h3>
              <p>
                {report.confirmed
                  ? 'A report you confirmed was used as supporting evidence.'
                  : 'No report was used as evidence for this assessment.'}
                {report.note ? ` ${report.note}` : ''}
              </p>
            </div>
          )}

          {gate?.model_transparency && (
            <div className="mm-detail-block">
              <h3><IconBrain size={15} /> How the AI model was used</h3>
              <p>{gate.model_transparency.note}</p>
              <p className="small muted" style={{ margin: 0 }}>
                {gate.model_transparency.available
                  ? 'The statistical model was available and its output was kept separate from this assessment.'
                  : 'The statistical model was unavailable; the result used curated evidence only.'}
              </p>
            </div>
          )}

          {guidance.limitations?.length > 0 && (
            <div className="mm-detail-block">
              <h3>Important limitations</h3>
              <ul className="mm-plain-list">
                {guidance.limitations.map((item) => <li key={item}>{item}</li>)}
              </ul>
            </div>
          )}

          <div className="mm-detail-block">
            <h3>Completion</h3>
            <p style={{ marginBottom: 10 }}>{guidance.completion?.message}</p>
            <Link to="/symptom-checker" className="btn btn-secondary btn-sm">
              {guidance.completion?.update_label || 'Update my symptoms'}
            </Link>
          </div>
        </div>
      </details>
    </div>
  )
}
