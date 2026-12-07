/**
 * MediMind 9.2 - "Healthcare & Medicine Guidance" panel.
 *
 * Rendering order is enforced by the API and repeated here:
 *   A. General healthcare advice (always first)
 *   B. Medicine information - professional advice recommended
 *   C. Medicine precautions
 *   D. Doctor consultation recommended
 *   E. Evidence and medical sources
 *
 * An emergency banner is rendered above everything. Medicine information is
 * never presented as a prescription, and suitability is only assessed from
 * information the patient explicitly provides.
 */

import { useEffect, useState } from 'react'
import {
  IconAlertTriangle,
  IconCheck,
  IconInfo,
  IconShield,
  IconStethoscope,
  IconThermometer,
} from './Icons.jsx'
import { getErrorMessage, healthGuidanceAPI } from '../services/api'

const EMPTY_DETAILS = {
  age: '',
  sex: '',
  weight_kg: '',
  allergies: '',
  existing_conditions: '',
  current_medications: '',
  pregnant: '',
  breastfeeding: '',
  liver_problems: '',
  kidney_problems: '',
}

function triState(value) {
  if (value === 'yes') return true
  if (value === 'no') return false
  return null
}

function SourceLinks({ sources }) {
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
          {source.organization ? ` — ${source.organization}` : ''}
        </span>
      ))}
    </p>
  )
}

function SectionHeading({ letter, title, subtitle }) {
  return (
    <div style={{ marginTop: 20 }}>
      <div className="flex-between" style={{ flexWrap: 'wrap', gap: 8 }}>
        <strong style={{ fontSize: 15 }}>
          <span className="badge badge-muted" style={{ marginRight: 8 }}>{letter}</span>
          {title}
        </strong>
      </div>
      {subtitle && <p className="small muted" style={{ margin: '4px 0 8px' }}>{subtitle}</p>}
    </div>
  )
}

function MedicineCard({ item, tone }) {
  const [open, setOpen] = useState(false)
  return (
    <div style={{
      border: '1px solid var(--border)',
      borderRadius: 12,
      padding: 12,
      marginTop: 10,
      borderLeft: `4px solid ${tone}`,
    }}>
      <div className="flex-between" style={{ flexWrap: 'wrap', gap: 8 }}>
        <div>
          <strong>{item.generic_name}</strong>
          <span className="small muted"> · {item.active_ingredient}</span>
        </div>
        <span className="badge" style={{ color: tone, borderColor: tone }}>
          {item.status_label}
        </span>
      </div>

      {item.related_conditions?.length > 0 && (
        <p className="small muted" style={{ margin: '6px 0 0' }}>
          Related condition(s): {item.related_conditions.join(', ')}
        </p>
      )}

      {(item.safety_checks || []).length > 0 && (
        <ul className="small" style={{ margin: '8px 0 0', paddingLeft: 18, color: '#b91c1c' }}>
          {item.safety_checks.map((check, index) => (
            <li key={index}>{check.message}</li>
          ))}
        </ul>
      )}

      {(item.missing_information || []).length > 0 && (
        <div className="alert alert-warning" style={{ marginTop: 8 }}>
          <strong>Suitability cannot be assessed.</strong> Missing:{' '}
          {item.missing_information.map((gap) => gap.label).join(', ')}.
        </div>
      )}

      {item.may_relieve?.length > 0 && (
        <div className="chip-container" style={{ marginTop: 8 }}>
          {item.may_relieve.map((symptom) => (
            <span key={symptom} className="chip" style={{ cursor: 'default' }}>{symptom}</span>
          ))}
        </div>
      )}

      {item.status === 'SUITABILITY_ASSESSED' && (
        <>
          <p className="small" style={{ margin: '8px 0 0' }}>{item.approved_usage}</p>
          <p className="small muted" style={{ margin: '6px 0 0' }}>
            Intended population: {item.intended_population}
          </p>
        </>
      )}

      <div className="alert alert-warning" style={{ marginTop: 8 }}>
        <IconInfo size={15} /> {item.dosage_note}
      </div>

      <button
        type="button"
        className="btn btn-secondary btn-sm"
        style={{ marginTop: 8 }}
        onClick={() => setOpen((value) => !value)}
      >
        {open ? 'Hide' : 'Show'} medicine details
      </button>

      {open && (
        <div className="small" style={{ marginTop: 10 }}>
          {item.contraindications?.length > 0 && (
            <p style={{ margin: '4px 0' }}>
              <strong>Contraindications/cautions:</strong> {item.contraindications.join(' ')}
            </p>
          )}
          {item.allergy_warnings?.length > 0 && (
            <p style={{ margin: '4px 0' }}>
              <strong>Allergy:</strong> {item.allergy_warnings.join(' ')}
            </p>
          )}
          {item.interaction_warnings?.length > 0 && (
            <p style={{ margin: '4px 0' }}>
              <strong>Interactions:</strong> {item.interaction_warnings.join(' ')}
            </p>
          )}
          {item.side_effects?.length > 0 && (
            <p style={{ margin: '4px 0' }}>
              <strong>Possible side effects:</strong> {item.side_effects.join(' ')}
            </p>
          )}
          <p style={{ margin: '4px 0' }}><strong>Pregnancy:</strong> {item.pregnancy_precaution}</p>
          <p style={{ margin: '4px 0' }}><strong>Breastfeeding:</strong> {item.breastfeeding_precaution}</p>
          <p style={{ margin: '4px 0' }}><strong>Liver:</strong> {item.liver_precaution}</p>
          <p style={{ margin: '4px 0' }}><strong>Kidney:</strong> {item.kidney_precaution}</p>
          <p style={{ margin: '4px 0' }}><strong>Age:</strong> {item.age_restriction}</p>
          {item.approval?.reviewed_at && (
            <p className="muted" style={{ margin: '4px 0' }}>
              Clinically reviewed {new Date(item.approval.reviewed_at).toLocaleDateString()}
              {item.approval.reviewed_by_user_id
                ? ` by reviewer #${item.approval.reviewed_by_user_id}` : ''}.
            </p>
          )}
          <SourceLinks sources={item.sources} />
        </div>
      )}
    </div>
  )
}

export default function HealthGuidancePanel({
  symptoms = [],
  text = null,
  patientId = null,
  severity = null,
  duration = null,
}) {
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const [showSafetyForm, setShowSafetyForm] = useState(false)
  const [details, setDetails] = useState(EMPTY_DETAILS)

  const hasInput = (symptoms && symptoms.length > 0) || (text && text.trim())

  const load = (extra = {}) => {
    if (!hasInput) return
    setLoading(true)
    setError(null)
    healthGuidanceAPI
      .assess({
        text: text || null,
        canonical_symptoms: symptoms && symptoms.length ? symptoms : null,
        patient_id: patientId,
        severity: severity || null,
        duration: duration || null,
        ...extra,
      })
      .then(setData)
      .catch((err) => setError(getErrorMessage(err)))
      .finally(() => setLoading(false))
  }

  useEffect(() => {
    load()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [hasInput, text, patientId, severity, duration, JSON.stringify(symptoms)])

  const setDetail = (field) => (event) => {
    setDetails((current) => ({ ...current, [field]: event.target.value }))
  }

  const submitSafetyDetails = (event) => {
    event.preventDefault()
    load({
      age: details.age === '' ? null : Number(details.age),
      sex: details.sex || null,
      weight_kg: details.weight_kg === '' ? null : Number(details.weight_kg),
      allergies: details.allergies || null,
      existing_conditions: details.existing_conditions || null,
      current_medications: details.current_medications || null,
      pregnant: triState(details.pregnant),
      breastfeeding: triState(details.breastfeeding),
      liver_problems: triState(details.liver_problems),
      kidney_problems: triState(details.kidney_problems),
    })
  }

  if (!hasInput) return null

  const medicine = data?.medicine_guidance
  const options = medicine?.options || []
  const notAssessed = medicine?.not_assessed || []
  const notSuggested = medicine?.not_suggested || []

  return (
    <div className="card health-guidance-panel" id="healthcare-medicine-guidance" style={{ marginBottom: 18 }}>
      <div className="card-head">
        <div>
          <h2 style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <IconShield size={18} /> Healthcare &amp; Medicine Guidance
          </h2>
          <p className="card-sub mb-0">
            General healthcare advice first. Medicine information is limited to five
            common conditions, clinically reviewed, and never a prescription.
          </p>
        </div>
        <span className="badge badge-teal">9.3 · guidance</span>
      </div>

      {loading && <p className="small muted">Loading cited guidance…</p>}
      {error && <div className="alert alert-danger">{error}</div>}

      {data && (
        <>
          {/* Emergency always first */}
          {data.emergency.required && (
            <div className="alert alert-danger" role="alert" style={{ display: 'flex', gap: 8 }}>
              <IconAlertTriangle size={18} />
              <span>
                <strong>Urgent Medical Attention Required.</strong>{' '}
                {data.emergency.instructions || 'Seek urgent professional care now.'}
                {' '}Medicine information is withheld because emergency assessment takes priority.
              </span>
            </div>
          )}

          {/* Recognized symptoms */}
          <div style={{ marginTop: 10 }}>
            <strong className="small">Recognized symptoms used</strong>
            <div className="chip-container">
              {data.recognized_symptoms.length === 0 && (
                <span className="small muted">
                  No canonical symptom was recognized, so no condition matched.
                </span>
              )}
              {data.recognized_symptoms.map((symptom) => (
                <span key={symptom} className="chip" style={{ cursor: 'default' }}>{symptom}</span>
              ))}
            </div>
          </div>

          {/* A. Healthcare suggestions */}
          <SectionHeading
            letter="A"
            title="General Healthcare Advice"
            subtitle="Non-medicine suggestions are always shown before medicine information."
          />
          {data.healthcare_suggestions.length === 0 && (
            <p className="small muted">
              No supported common condition matched. This is not reassurance — discuss
              persistent symptoms with a professional.
            </p>
          )}
          {data.healthcare_suggestions.map((group) => (
            <div
              key={group.condition_key}
              style={{ border: '1px solid var(--border)', borderRadius: 12, padding: 12, marginTop: 10 }}
            >
              <div className="flex-between" style={{ flexWrap: 'wrap', gap: 8 }}>
                <div>
                  <strong>{group.label}</strong>
                  {group.is_symptom_not_disease && (
                    <span className="badge badge-muted" style={{ marginLeft: 8 }}>
                      a symptom — not a diagnosis
                    </span>
                  )}
                </div>
                <span className="small muted">
                  matched: {group.matched_symptoms.join(', ')}
                </span>
              </div>
              <p className="small muted" style={{ margin: '6px 0 0' }}>{group.description}</p>

              {group.categories.map((category) => (
                <div key={category.category} style={{ marginTop: 10 }}>
                  <p className="small" style={{ fontWeight: 650, margin: '0 0 4px' }}>
                    {category.label}
                  </p>
                  <ul className="small" style={{ margin: 0, paddingLeft: 18 }}>
                    {category.items.map((item, index) => (
                      <li key={index}>{item.text}</li>
                    ))}
                  </ul>
                </div>
              ))}
              <SourceLinks sources={group.sources} />
            </div>
          ))}

          {/* Personalized advice (only from details supplied) */}
          {data.personalization && (
            <div style={{
              marginTop: 14,
              border: '1px solid var(--border)',
              borderRadius: 12,
              padding: 12,
            }}>
              <strong className="small">Personalized for this assessment</strong>
              <p className="small muted" style={{ margin: '4px 0 0' }}>
                {data.personalization.summary}
              </p>
              {data.personalization.patient_context?.reused?.length > 0 && (
                <p className="small muted" style={{ margin: '6px 0 0' }}>
                  Reused from your saved profile (not asked again):{' '}
                  {data.personalization.patient_context.reused
                    .map((field) => field.replaceAll('_', ' '))
                    .join(', ')}.
                </p>
              )}
              {data.personalization.patient_context?.missing?.length > 0 && (
                <p className="small muted" style={{ margin: '4px 0 0' }}>
                  Not on file, so not assumed:{' '}
                  {data.personalization.patient_context.missing
                    .map((field) => field.replaceAll('_', ' '))
                    .join(', ')}. Add it in your profile for more complete guidance.
                </p>
              )}
              {(data.personalized_advice || []).length > 0 ? (
                <ul className="small" style={{ margin: '8px 0 0', paddingLeft: 18 }}>
                  {data.personalized_advice.map((item, index) => (
                    <li key={index}>{item.text}</li>
                  ))}
                </ul>
              ) : !data.personalization.limited ? (
                <p className="small muted" style={{ margin: '8px 0 0' }}>
                  No extra situation-specific advice applies to the details provided.
                </p>
              ) : null}
            </div>
          )}

          {/* Patient safety details */}
          <div style={{ marginTop: 14 }}>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => setShowSafetyForm((value) => !value)}
            >
              <IconStethoscope size={14} />{' '}
              {showSafetyForm ? 'Hide safety details' : 'Add safety details to check suitability'}
            </button>
            {showSafetyForm && (
              <form onSubmit={submitSafetyDetails} style={{ marginTop: 12 }}>
                <p className="small muted" style={{ marginTop: 0 }}>
                  Nothing is assumed. Leave a field blank if unknown — medicine suitability
                  will then be reported as “cannot be assessed”. Enter “none known” where
                  that is the answer.
                </p>
                <div className="grid-2">
                  <label className="small">
                    Age (years)
                    <input className="input" type="number" min="0" max="120"
                      value={details.age} onChange={setDetail('age')} />
                  </label>
                  <label className="small">
                    Sex
                    <select className="input" value={details.sex} onChange={setDetail('sex')}>
                      <option value="">Not provided</option>
                      <option value="female">Female</option>
                      <option value="male">Male</option>
                      <option value="other">Other</option>
                    </select>
                  </label>
                  <label className="small">
                    Body weight (kg)
                    <input className="input" type="number" min="1" max="400" step="0.1"
                      value={details.weight_kg} onChange={setDetail('weight_kg')} />
                  </label>
                  <label className="small">
                    Known allergies
                    <input className="input" type="text" placeholder="e.g. none known"
                      value={details.allergies} onChange={setDetail('allergies')} />
                  </label>
                  <label className="small">
                    Existing medical conditions
                    <input className="input" type="text" placeholder="e.g. none"
                      value={details.existing_conditions} onChange={setDetail('existing_conditions')} />
                  </label>
                  <label className="small">
                    Current medicines
                    <input className="input" type="text" placeholder="e.g. none"
                      value={details.current_medications} onChange={setDetail('current_medications')} />
                  </label>
                  <label className="small">
                    Pregnant
                    <select className="input" value={details.pregnant} onChange={setDetail('pregnant')}>
                      <option value="">Not provided</option>
                      <option value="yes">Yes</option>
                      <option value="no">No</option>
                    </select>
                  </label>
                  <label className="small">
                    Breastfeeding
                    <select className="input" value={details.breastfeeding} onChange={setDetail('breastfeeding')}>
                      <option value="">Not provided</option>
                      <option value="yes">Yes</option>
                      <option value="no">No</option>
                    </select>
                  </label>
                  <label className="small">
                    Liver problems
                    <select className="input" value={details.liver_problems} onChange={setDetail('liver_problems')}>
                      <option value="">Not provided</option>
                      <option value="yes">Yes</option>
                      <option value="no">No</option>
                    </select>
                  </label>
                  <label className="small">
                    Kidney problems
                    <select className="input" value={details.kidney_problems} onChange={setDetail('kidney_problems')}>
                      <option value="">Not provided</option>
                      <option value="yes">Yes</option>
                      <option value="no">No</option>
                    </select>
                  </label>
                </div>
                <button type="submit" className="btn btn-primary btn-sm" disabled={loading} style={{ marginTop: 12 }}>
                  <IconCheck size={14} /> {loading ? 'Checking…' : 'Check medicine suitability'}
                </button>
              </form>
            )}
          </div>

          {/* B. Medicine information */}
          <SectionHeading
            letter="B"
            title="Possible Symptom Relief Options"
            subtitle="Medicine Information – Professional Advice Recommended. Approved generic entries only; never a prescription."
          />

          {medicine.status !== 'AVAILABLE' && (
            <div className="alert alert-warning">
              <IconInfo size={16} /> {medicine.blocked_reason}
              {medicine.pending_review_count > 0 && (
                <>
                  {' '}
                  {`${medicine.pending_review_count} entr${
                    medicine.pending_review_count === 1 ? 'y is' : 'ies are'
                  } awaiting clinical review.`}
                </>
              )}
            </div>
          )}

          {options.length === 0 && notAssessed.length === 0 && notSuggested.length === 0
            && medicine.status === 'AVAILABLE' && (
              <p className="small muted">No approved medicine entry applies to these symptoms.</p>
            )}

          {options.map((item) => (
            <MedicineCard key={item.medicine_id} item={item} tone="#047857" />
          ))}
          {notAssessed.map((item) => (
            <MedicineCard key={item.medicine_id} item={item} tone="#b45309" />
          ))}
          {notSuggested.map((item) => (
            <MedicineCard key={item.medicine_id} item={item} tone="#b91c1c" />
          ))}

          {medicine.options.length === 0 && (
            <p className="small muted" style={{ marginTop: 8 }}>
              No medicine is being recommended. Consult a doctor or pharmacist for advice
              specific to this person.
            </p>
          )}

          {/* C. Precautions */}
          <SectionHeading
            letter="C"
            title="Medicine Precautions"
            subtitle="Applies even when a medicine looks suitable — check every label."
          />
          <ul className="small" style={{ margin: 0, paddingLeft: 18 }}>
            {(medicine.general_precautions || []).map((item, index) => (
              <li key={index}>{item.text}</li>
            ))}
          </ul>
          {medicine.precautions.map((item) => (
            <details key={item.medicine_id} style={{ marginTop: 8 }}>
              <summary className="small" style={{ cursor: 'pointer' }}>
                <strong>{item.generic_name}</strong> — contraindications, interactions,
                pregnancy, liver/kidney and age precautions
              </summary>
              <ul className="small" style={{ margin: '6px 0 0', paddingLeft: 18 }}>
                {[...(item.contraindications || []), ...(item.allergy_warnings || []),
                  ...(item.interaction_warnings || [])].map((line, index) => (
                  <li key={index}>{line}</li>
                ))}
                <li>Pregnancy: {item.pregnancy_precaution}</li>
                <li>Breastfeeding: {item.breastfeeding_precaution}</li>
                <li>Liver: {item.liver_precaution}</li>
                <li>Kidney: {item.kidney_precaution}</li>
                <li>Age: {item.age_restriction}</li>
              </ul>
            </details>
          ))}

          {/* D. Doctor consultation */}
          <SectionHeading
            letter="D"
            title="Doctor Consultation Recommended"
            subtitle="When to seek professional advice — and when to seek urgent care."
          />
          <ul className="small" style={{ margin: 0, paddingLeft: 18 }}>
            {data.when_to_consult_doctor.map((item, index) => (
              <li key={index}>
                {item.text}
                {item.condition && <span className="muted"> ({item.condition})</span>}
              </li>
            ))}
          </ul>

          {/* E. Sources */}
          <SectionHeading
            letter="E"
            title="Evidence and Medical Sources"
            subtitle="Every suggestion and medicine entry cites a public source; no content is LLM-generated."
          />
          {data.sources.length === 0 ? (
            <p className="small muted">No source metadata applies to this entry.</p>
          ) : (
            <ul className="small" style={{ margin: 0, paddingLeft: 18 }}>
              {data.sources.map((source) => (
                <li key={source.source_key}>
                  {source.url ? (
                    <a href={source.url} target="_blank" rel="noreferrer">{source.name}</a>
                  ) : source.name}
                  {' — '}{source.organization}
                  {source.publication_date ? ` · ${source.publication_date}` : ''}
                  {source.authority_tier ? ` · tier ${source.authority_tier}` : ''}
                </li>
              ))}
            </ul>
          )}

          {data.patient_safety.missing_information.length > 0
            && !data.personalization?.limited && (
            <div className="alert alert-warning" style={{ marginTop: 14 }}>
              <IconThermometer size={16} /> <strong>Missing patient information:</strong>{' '}
              {data.patient_safety.missing_information.map((gap) => gap.label).join(', ')}.
              Suitability is not guessed; add these details above or ask a pharmacist.
            </div>
          )}

          <p className="small muted" style={{ marginTop: 14, marginBottom: 0 }}>
            {data.disclaimer} Engine {data.engine_version}.
          </p>
        </>
      )}
    </div>
  )
}
