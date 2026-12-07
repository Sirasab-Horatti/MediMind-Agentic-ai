/**
 * MediMind 12.0 - guided healthcare assessment.
 *
 * Five stages, driven by the backend session (never by local guesswork):
 *
 *   01 Symptoms          - what the patient is experiencing
 *   02 Follow-up         - questions chosen by the evidence engine
 *   03 Reports & history - optional document, optional context
 *   04 Review            - everything collected, editable
 *   05 Assessment        - the gated result on /prediction
 *
 * No disease name is shown anywhere in this flow. The backend returns none
 * until the strict assessment gate authorizes a possibility, and the final
 * page renders only what the gate returned.
 */

import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import ProcessingOverlay from '../components/ProcessingOverlay.jsx'
import SymptomForm from '../components/SymptomForm.jsx'
import {
  getSymptomIcon,
  IconAlertTriangle,
  IconBrain,
  IconCheck,
  IconFileText,
  IconPulse,
  IconStethoscope,
} from '../components/Icons.jsx'
import { assessmentAPI, getErrorMessage, medicalReportsAPI } from '../services/api'

const SESSION_KEY = 'medimind_assessment_session'

const STEPS = [
  { step: 1, label: 'Symptoms' },
  { step: 2, label: 'Questions' },
  { step: 3, label: 'Reports & history' },
  { step: 4, label: 'Review' },
  { step: 5, label: 'Assessment' },
]

const EMPTY_HISTORY = {
  conditions: '',
  medications: '',
  allergies: '',
  family_history: '',
  pregnancy: '',
  travel_endemic: '',
  malaria_test: '',
  dengue_test: '',
  blood_culture: '',
  lab_hba1c: '',
  lab_fasting_glucose: '',
  lab_hemoglobin: '',
  lab_troponin: '',
  lab_troponin_abnormal: false,
}

function historyFromContext(context = {}) {
  const tests = context.test_results || {}
  const labs = context.lab_values || context.laboratory_values || {}
  const labValue = (code) =>
    labs[code]?.value === undefined || labs[code]?.value === null
      ? ''
      : String(labs[code].value)
  return {
    ...EMPTY_HISTORY,
    conditions: (context.conditions || []).join(', '),
    medications: (context.medications || []).join(', '),
    allergies: (context.allergies || []).join(', '),
    family_history: context.family_history || '',
    pregnancy: context.pregnancy === true ? 'yes' : context.pregnancy === false ? 'no' : '',
    travel_endemic: (context.exposures || []).includes('malaria_endemic_travel') ? 'yes' : '',
    malaria_test: tests.malaria_rdt || '',
    dengue_test: tests.dengue_ns1 || '',
    blood_culture: tests.blood_culture || '',
    lab_hba1c: labValue('hba1c'),
    lab_fasting_glucose: labValue('fasting_glucose'),
    lab_hemoglobin: labValue('hemoglobin'),
    lab_troponin: labValue('troponin'),
    lab_troponin_abnormal: labs.troponin?.abnormal === true,
  }
}

export default function SymptomChecker() {
  const navigate = useNavigate()
  const [session, setSession] = useState(null)
  const [viewStep, setViewStep] = useState(1)
  const [questionBatch, setQuestionBatch] = useState([])
  const [answers, setAnswers] = useState({})
  const [history, setHistory] = useState(EMPTY_HISTORY)
  const [reportUploading, setReportUploading] = useState(false)
  const [busy, setBusy] = useState(false)
  const [restoring, setRestoring] = useState(true)
  const [error, setError] = useState(null)

  // Resume an in-progress assessment after a refresh.
  useEffect(() => {
    const sessionId = sessionStorage.getItem(SESSION_KEY)
    if (!sessionId) {
      setRestoring(false)
      return
    }
    assessmentAPI
      .get(sessionId)
      .then((data) => {
        setSession(data)
        setQuestionBatch(data.questions || [])
        setHistory(historyFromContext(data.context))
        setViewStep(data.step)
      })
      .catch(() => sessionStorage.removeItem(SESSION_KEY))
      .finally(() => setRestoring(false))
  }, [])

  function apply(next) {
    setSession(next)
    sessionStorage.setItem(SESSION_KEY, next.session_id)
    setQuestionBatch(next.questions || [])
    setAnswers({})
    setHistory(historyFromContext(next.context))
    setViewStep(next.step)
    if (next.stage === 'ASSESSMENT') {
      finish(next)
    }
  }

  function finish(next) {
    const result = {
      assessment: next.assessment,
      patient_assessment: next.assessment,
      assessment_status: next.assessment_status,
      symptoms: next.symptoms || [],
      duration: next.context?.duration || null,
      severity: next.context?.severity || null,
      review: next.review || null,
      session_id: next.session_id,
      prediction_id: next.prediction_id,
      created_at: new Date().toISOString(),
      model_output_is_patient_facing: false,
    }
    sessionStorage.removeItem(SESSION_KEY)
    sessionStorage.setItem('medimind_last_assessment', JSON.stringify(result))
    navigate('/prediction', { state: { assessment: result } })
  }

  async function run(action) {
    setBusy(true)
    setError(null)
    try {
      const next = await action()
      if (next) apply(next)
    } catch (err) {
      setError(getErrorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  const handleStart = (formData) => {
    if (session) {
      sessionStorage.removeItem(SESSION_KEY)
      setSession(null)
      setQuestionBatch([])
    }
    run(() => assessmentAPI.start({ ...formData, language: 'en' }))
  }

  const handleAnswers = () => {
    const answered = {}
    const skipped = []
    for (const question of questionBatch) {
      const value = answers[question.id]
      if (value === undefined || value === null || value === '' || value === 'skip') {
        skipped.push(question.id)
      } else {
        answered[question.id] = value
      }
    }
    run(() => assessmentAPI.answers(session.session_id, { answers: answered, skipped }))
  }

  function historyPayload() {
    const payload = {
      conditions: history.conditions,
      medications: history.medications,
      allergies: history.allergies,
      family_history: history.family_history || null,
      pregnancy: history.pregnancy === 'yes' ? true : history.pregnancy === 'no' ? false : null,
      travel_endemic:
        history.travel_endemic === 'yes' ? true : history.travel_endemic === 'no' ? false : null,
      previous_tests: {},
    }
    if (history.malaria_test) payload.previous_tests.malaria_rdt = history.malaria_test
    if (history.dengue_test) payload.previous_tests.dengue_ns1 = history.dengue_test
    if (history.blood_culture) payload.previous_tests.blood_culture = history.blood_culture

    // Values the patient can read off their own report. Units are fixed by the
    // backend allow-list, and a blank field is left out rather than zeroed.
    const labs = {}
    if (history.lab_hba1c) labs.hba1c = { value: history.lab_hba1c, unit: '%' }
    if (history.lab_fasting_glucose) {
      labs.fasting_glucose = { value: history.lab_fasting_glucose, unit: 'mg/dL' }
    }
    if (history.lab_hemoglobin) {
      labs.hemoglobin = { value: history.lab_hemoglobin, unit: 'g/dL' }
    }
    if (history.lab_troponin) {
      labs.troponin = {
        value: history.lab_troponin,
        unit: 'ng/mL',
        abnormal: history.lab_troponin_abnormal,
      }
    }
    if (Object.keys(labs).length > 0) payload.lab_values = labs
    return payload
  }

  const continueWithoutReport = () =>
    run(async () => {
      const saved = await assessmentAPI.history(session.session_id, historyPayload())
      if (saved.stage === 'REPORTS') {
        return assessmentAPI.skipReport(session.session_id)
      }
      return saved
    })

  const uploadReport = async (file) => {
    if (!file) return
    setReportUploading(true)
    setError(null)
    try {
      const uploaded = await medicalReportsAPI.upload(file)
      const reportId = uploaded.id || uploaded.report_id
      if (!reportId) throw new Error('The report upload did not return an id.')
      const next = await assessmentAPI.linkReport(session.session_id, reportId)
      apply(next)
    } catch (err) {
      setError(getErrorMessage(err))
    } finally {
      setReportUploading(false)
    }
  }

  const confirmReport = (confirmed) =>
    run(() => assessmentAPI.confirmReport(session.session_id, confirmed))

  const finalize = () => run(() => assessmentAPI.finalize(session.session_id))

  if (restoring) {
    return <div className="card"><p className="muted">Resuming your assessment…</p></div>
  }

  const currentStep = session ? session.step : 1
  const shownStep = session ? viewStep : 1

  return (
    <>
      <ProgressTrack current={currentStep} shown={shownStep} />

      {error && <div className="alert alert-danger">{error}</div>}
      <ProcessingOverlay active={busy || reportUploading} />

      {!session && (
        <>
          <p className="page-intro">
            MediMind will first understand your symptoms, ask relevant questions, and only then
            decide whether there is enough evidence to discuss a possible condition. It will tell
            you honestly when the information is not sufficient.
          </p>
          <SymptomForm
            onSubmit={handleStart}
            submitting={busy}
            submitLabel="Start Guided Assessment"
          />
        </>
      )}

      {session && shownStep === 1 && (
        <>
          <p className="page-intro">
            Your symptoms are the starting point. Nothing has been concluded yet.
          </p>
          <div className="card" style={{ marginBottom: 14 }}>
            <p className="small muted" style={{ margin: 0 }}>
              This assessment is already in progress. Changing the symptoms starts a new
              assessment; the current one stays saved until you leave it.
            </p>
          </div>
          <SymptomForm
            onSubmit={handleStart}
            submitting={busy}
            submitLabel="Start a New Assessment"
          />
        </>
      )}

      {session && shownStep === 2 && (
        <FollowUpStep
          session={session}
          questions={questionBatch}
          answers={answers}
          onChange={(id, value) => setAnswers((prev) => ({ ...prev, [id]: value }))}
          onBack={() => setViewStep(1)}
          onContinue={handleAnswers}
          busy={busy}
        />
      )}

      {session && shownStep === 3 && (
        <ReportsStep
          session={session}
          history={history}
          setHistory={setHistory}
          onContinue={continueWithoutReport}
          onUpload={uploadReport}
          uploading={reportUploading}
          onConfirm={confirmReport}
          busy={busy}
          onBack={() => setViewStep(2)}
        />
      )}

      {session && shownStep === 4 && (
        <ReviewStep
          session={session}
          onBack={() => setViewStep(3)}
          onFinalize={finalize}
          busy={busy}
        />
      )}
    </>
  )
}

/* ------------------------------------------------------------------ */
/* Progress                                                            */
/* ------------------------------------------------------------------ */

function ProgressTrack({ current, shown }) {
  return (
    <div className="stage-track" aria-label={`Assessment progress: step ${current} of 5`}>
      {STEPS.map(({ step, label }, index) => (
        <div key={step} style={{ display: 'contents' }}>
          {index > 0 && <div className="stage-link" />}
          <div
            className={`stage-node${shown === step ? ' active' : step < current || shown > step ? ' done' : ''}`}
          >
            <span className="stage-num">
              {step < current || shown > step ? <IconCheck size={13} /> : step}
            </span>
            <span className="stage-label">{step} · {label}</span>
          </div>
        </div>
      ))}
    </div>
  )
}

/* ------------------------------------------------------------------ */
/* Step 2 - follow-up questions                                        */
/* ------------------------------------------------------------------ */

function FollowUpStep({ session, questions, answers, onChange, onBack, onContinue, busy }) {
  const block = session.assessment || {}
  const answeredBefore = session.review?.answers || []

  return (
    <div className="card">
      <div className="card-head">
        <div>
          <h2 style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <IconBrain size={18} /> Let&apos;s understand your symptoms better
          </h2>
          <p className="card-sub mb-0">
            {block.patient_message ||
              'These questions were chosen because their answers can change the assessment.'}
          </p>
        </div>
        <span className="badge badge-teal">Step 2 of 5</span>
      </div>

      {session.symptoms?.length > 0 && (
        <p className="small muted" style={{ margin: '4px 0 0' }}>
          Your symptoms: {session.symptoms.join(', ')}
          {questions.length > 0 && ` · ${questions.length} short question${questions.length === 1 ? '' : 's'} to finish`}
        </p>
      )}

      {questions.length === 0 && (
        <div style={{ marginTop: 8 }}>
          <p className="small muted">
            No further questions are needed at this stage. You can review what has been collected.
          </p>
          {answeredBefore.length > 0 && (
            <ul className="small" style={{ paddingLeft: 18 }}>
              {answeredBefore.map((item) => (
                <li key={item.question_id}>
                  {item.prompt} — <strong>{item.answer}</strong>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      {questions.map((question, index) => (
        <QuestionCard
          key={question.id}
          question={question}
          value={answers[question.id]}
          onChange={onChange}
          number={index + 1}
          total={questions.length}
        />
      ))}

      <div style={{ display: 'flex', gap: 10, marginTop: 18, flexWrap: 'wrap' }}>
        <button type="button" className="btn btn-secondary" onClick={onBack} disabled={busy}>
          Previous
        </button>
        <button
          type="button"
          className="btn btn-primary"
          onClick={onContinue}
          disabled={busy}
        >
          <IconCheck size={15} /> Continue
        </button>
        <span className="small muted" style={{ alignSelf: 'center' }}>
          Skip anything you cannot answer — a skipped question stays unknown.
        </span>
      </div>
    </div>
  )
}

function QuestionCard({ question, value, onChange, number, total }) {
  const options = question.options?.length ? question.options : ['yes', 'no']
  return (
    <div style={{ border: '1px solid var(--border)', borderRadius: 12, padding: 12, marginTop: 12 }}>
      {number && total ? (
        <p className="section-eyebrow" style={{ margin: '0 0 4px' }}>
          Question {number} of {total}
        </p>
      ) : null}
      <p className="small" style={{ margin: 0, fontWeight: 650 }}>{question.prompt}</p>
      <p className="small muted" style={{ margin: '3px 0 10px' }}>
        {question.why_patient || question.why}
      </p>

      {question.kind === 'duration' ? (
        <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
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
          <span className="small muted">Number of days</span>
        </div>
      ) : (
        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
          {options.map((option) => (
            <button
              key={option}
              type="button"
              className={value === option ? 'btn btn-primary btn-sm' : 'btn btn-secondary btn-sm'}
              onClick={() => onChange(question.id, option)}
            >
              {option === 'yes' ? 'Yes' : option === 'no' ? 'No' : option}
            </button>
          ))}
        </div>
      )}

      <button
        type="button"
        className={value === 'skip' ? 'btn btn-primary btn-sm' : 'btn btn-secondary btn-sm'}
        style={{ marginTop: 8 }}
        onClick={() => onChange(question.id, 'skip')}
      >
        I don&apos;t know / Not sure
      </button>
    </div>
  )
}

/* ------------------------------------------------------------------ */
/* Step 3 - reports and history                                        */
/* ------------------------------------------------------------------ */

function ReportsStep({
  session, history, setHistory, onContinue, onUpload, uploading,
  onConfirm, busy, onBack,
}) {
  const report = session.report
  const needsConfirmation = report && report.confirmation_required && !report.skipped

  const update = (field, value) => setHistory((prev) => ({ ...prev, [field]: value }))

  return (
    <>
      <div className="card">
        <div className="card-head">
          <div>
            <h2 style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <IconFileText size={18} /> Do you have any recent medical reports?
            </h2>
            <p className="card-sub mb-0">
              A report is optional. If you share one, MediMind extracts the values and asks you to
              confirm them before they are used.
            </p>
          </div>
          <span className="badge badge-teal">Step 3 of 5</span>
        </div>

        {!report && (
          <>
            <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginTop: 8 }}>
              <label className="btn btn-primary" style={{ cursor: 'pointer' }}>
                <IconFileText size={15} />
                {uploading ? ' Reading report…' : ' Upload Medical Report'}
                <input
                  type="file"
                  accept=".pdf,.png,.jpg,.jpeg,.txt,.webp"
                  style={{ display: 'none' }}
                  disabled={uploading || busy}
                  onChange={(event) => {
                    const file = event.target.files?.[0]
                    event.target.value = ''
                    onUpload(file)
                  }}
                />
              </label>
              <button type="button" className="btn btn-secondary" onClick={onContinue} disabled={busy}>
                Continue Without Report
              </button>
            </div>
            <p className="small muted" style={{ margin: '10px 0 0' }}>
              Supported: PDF, PNG, JPEG, text. A report is supporting evidence only — it never
              establishes a diagnosis on its own.
            </p>
          </>
        )}

        {report?.skipped && (
          <div className="alert alert-success" style={{ marginTop: 10 }}>
            {report.note}
          </div>
        )}

        {needsConfirmation && (
          <div style={{ marginTop: 12 }}>
            <div className="alert alert-warning">
              <strong>Please check these extracted findings.</strong> Confirm they belong to you and
              relate to your current symptoms. Nothing has been used yet.
            </div>
            {report.extracted_rows?.length > 0 ? (
              <div style={{ display: 'grid', gap: 6, marginTop: 10 }}>
                {report.extracted_rows.slice(0, 12).map((row, index) => (
                  <div
                    key={index}
                    className="flex-between small"
                    style={{ borderBottom: '1px dashed var(--border)', padding: '6px 0', gap: 10 }}
                  >
                    <span>{row.name || 'Unnamed value'}</span>
                    <span style={{ fontWeight: 650 }}>
                      {row.value ?? '—'}{row.unit ? ` ${row.unit}` : ''}
                      {row.status ? <span className="muted"> · {row.status}</span> : null}
                    </span>
                  </div>
                ))}
              </div>
            ) : (
              <p className="small muted">No readable values were extracted from this document.</p>
            )}
            {report.mapped_tests?.length > 0 && (
              <p className="small" style={{ marginTop: 8 }}>
                <strong>Test results recognised:</strong>{' '}
                {report.mapped_tests.map((test) => `${test.test} — ${test.result}`).join('; ')}
              </p>
            )}
            <p className="small muted">{report.note}</p>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              <button
                type="button"
                className="btn btn-primary btn-sm"
                onClick={() => onConfirm(true)}
                disabled={busy || !report.readable}
              >
                <IconCheck size={14} /> Yes, use these findings
              </button>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => onConfirm(false)}
                disabled={busy}
              >
                No, do not use them
              </button>
            </div>
          </div>
        )}
      </div>

      <div className="card">
        <div className="card-head">
          <div>
            <h2 style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <IconStethoscope size={18} /> Medical history and context
            </h2>
            <p className="card-sub mb-0">
              Optional. Only what you enter is used; anything left blank stays unknown.
            </p>
          </div>
        </div>

        <div className="form-row">
          <div>
            <label htmlFor="conditions">Existing medical conditions</label>
            <input
              id="conditions"
              placeholder="e.g. diabetes, asthma"
              value={history.conditions}
              onChange={(event) => update('conditions', event.target.value)}
            />
          </div>
          <div>
            <label htmlFor="medications">Current medications</label>
            <input
              id="medications"
              placeholder="e.g. antibiotics"
              value={history.medications}
              onChange={(event) => update('medications', event.target.value)}
            />
          </div>
        </div>

        <div className="form-row">
          <div>
            <label htmlFor="allergies">Known allergies</label>
            <input
              id="allergies"
              placeholder="e.g. penicillin"
              value={history.allergies}
              onChange={(event) => update('allergies', event.target.value)}
            />
          </div>
          <div>
            <label htmlFor="family">Relevant family history</label>
            <input
              id="family"
              placeholder="e.g. family history of diabetes"
              value={history.family_history}
              onChange={(event) => update('family_history', event.target.value)}
            />
          </div>
        </div>

        <div className="form-row">
          <div>
            <label htmlFor="pregnancy">Pregnancy (where relevant)</label>
            <select
              id="pregnancy"
              value={history.pregnancy}
              onChange={(event) => update('pregnancy', event.target.value)}
            >
              <option value="">Prefer not to say</option>
              <option value="yes">Yes</option>
              <option value="no">No</option>
            </select>
          </div>
          <div>
            <label htmlFor="travel">Recent travel to a malaria-endemic area</label>
            <select
              id="travel"
              value={history.travel_endemic}
              onChange={(event) => update('travel_endemic', event.target.value)}
            >
              <option value="">Not specified</option>
              <option value="yes">Yes</option>
              <option value="no">No</option>
            </select>
          </div>
        </div>

        <label style={{ marginTop: 8 }}>Previous relevant tests</label>
        <div className="form-row">
          <div>
            <select
              aria-label="Malaria test result"
              value={history.malaria_test}
              onChange={(event) => update('malaria_test', event.target.value)}
            >
              <option value="">Malaria test — not reported</option>
              <option value="positive">Positive</option>
              <option value="negative">Negative</option>
            </select>
          </div>
          <div>
            <select
              aria-label="Dengue test result"
              value={history.dengue_test}
              onChange={(event) => update('dengue_test', event.target.value)}
            >
              <option value="">Dengue test — not reported</option>
              <option value="positive">Positive</option>
              <option value="negative">Negative</option>
            </select>
          </div>
          <div>
            <select
              aria-label="Blood culture result"
              value={history.blood_culture}
              onChange={(event) => update('blood_culture', event.target.value)}
            >
              <option value="">Blood culture — not reported</option>
              <option value="positive">Positive</option>
              <option value="negative">Negative</option>
            </select>
          </div>
        </div>

        <p className="small muted">
          Enter only results you actually have. An unreported test is unknown, never negative.
        </p>

        <label style={{ marginTop: 8 }} htmlFor="lab-hba1c">
          Laboratory values from a report you have (optional)
        </label>
        <div className="form-row">
          <div>
            <label htmlFor="lab-hba1c">HbA1c (%)</label>
            <input
              id="lab-hba1c"
              inputMode="decimal"
              placeholder="e.g. 8.2"
              value={history.lab_hba1c}
              onChange={(event) => update('lab_hba1c', event.target.value)}
            />
          </div>
          <div>
            <label htmlFor="lab-fasting">Fasting glucose (mg/dL)</label>
            <input
              id="lab-fasting"
              inputMode="decimal"
              placeholder="e.g. 168"
              value={history.lab_fasting_glucose}
              onChange={(event) => update('lab_fasting_glucose', event.target.value)}
            />
          </div>
          <div>
            <label htmlFor="lab-hb">Haemoglobin (g/dL)</label>
            <input
              id="lab-hb"
              inputMode="decimal"
              placeholder="e.g. 9.4"
              value={history.lab_hemoglobin}
              onChange={(event) => update('lab_hemoglobin', event.target.value)}
            />
          </div>
        </div>
        <div className="form-row">
          <div>
            <label htmlFor="lab-troponin">Troponin (ng/mL)</label>
            <input
              id="lab-troponin"
              inputMode="decimal"
              placeholder="e.g. 2.4"
              value={history.lab_troponin}
              onChange={(event) => update('lab_troponin', event.target.value)}
            />
          </div>
          <div>
            <label htmlFor="lab-troponin-abnormal">Was troponin flagged as high?</label>
            <select
              id="lab-troponin-abnormal"
              value={history.lab_troponin_abnormal ? 'yes' : 'no'}
              onChange={(event) =>
                update('lab_troponin_abnormal', event.target.value === 'yes')
              }
            >
              <option value="no">Not flagged / unknown</option>
              <option value="yes">Yes, the laboratory flagged it as high</option>
            </select>
          </div>
        </div>
        <p className="small muted">
          These values are used only when they are plausible for the stated unit. A
          value inside the usual range counts against a condition, not for it.
        </p>

        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginTop: 12 }}>
          <button type="button" className="btn btn-secondary" onClick={onBack} disabled={busy}>
            Previous
          </button>
          <button type="button" className="btn btn-primary" onClick={onContinue} disabled={busy}>
            <IconCheck size={15} /> Continue to Review
          </button>
        </div>
      </div>
    </>
  )
}

/* ------------------------------------------------------------------ */
/* Step 4 - review                                                     */
/* ------------------------------------------------------------------ */

function ReviewStep({ session, onBack, onFinalize, busy }) {
  const review = session.review || {}
  const symptoms = review.symptoms || session.symptoms || []
  const block = session.assessment || {}

  return (
    <>
      <div className="card">
        <div className="card-head">
          <div>
            <h2 style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <IconPulse size={18} /> Review your information
            </h2>
            <p className="card-sub mb-0">
              Check what will be used. You can go back and correct anything before the assessment.
            </p>
          </div>
          <span className="badge badge-teal">Step 4 of 5</span>
        </div>

        <label>Symptoms you reported</label>
        <div className="chip-container">
          {symptoms.length === 0 && <span className="small muted">No symptom recorded.</span>}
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

        <div className="detail-table" style={{ marginTop: 14 }}>
          <Row label="Age" value={review.age ?? 'Not provided'} />
          <Row label="Duration" value={review.duration || 'Not provided'} />
          <Row label="Severity" value={review.severity || 'Not provided'} />
          <Row label="Conditions" value={(review.conditions || []).join(', ') || 'Not provided'} />
          <Row label="Medications" value={(review.medications || []).join(', ') || 'Not provided'} />
          <Row label="Allergies" value={(review.allergies || []).join(', ') || 'Not provided'} />
          <Row label="Pregnancy" value={review.pregnancy === true ? 'Yes' : review.pregnancy === false ? 'No' : 'Not provided'} />
          <Row
            label="Report"
            value={
              !review.report
                ? 'No report used'
                : review.report.confirmed
                  ? `Used after your confirmation (${review.report.report_type || 'report'})`
                  : 'Linked but not used'
            }
          />
        </div>

        {(review.answers || []).length > 0 && (
          <div style={{ marginTop: 16 }}>
            <label>Follow-up answers</label>
            <ul className="small" style={{ paddingLeft: 18, margin: 0 }}>
              {review.answers.map((item) => (
                <li key={item.question_id}>
                  {item.prompt} — <strong>{item.answer}</strong>
                </li>
              ))}
            </ul>
          </div>
        )}

        {(review.skipped_questions || []).length > 0 && (
          <p className="small muted" style={{ marginTop: 10 }}>
            {review.skipped_questions.length} question(s) skipped. Skipped answers stay unknown and
            are never treated as absent symptoms.
          </p>
        )}

        {block.missing_information?.length > 0 && (
          <div style={{ marginTop: 14 }}>
            <p className="section-eyebrow" style={{ marginBottom: 6 }}>Information still missing</p>
            <ul className="small muted" style={{ paddingLeft: 18, margin: 0 }}>
              {block.missing_information.slice(0, 5).map((item, index) => (
                <li key={index}>{item}</li>
              ))}
            </ul>
          </div>
        )}
      </div>

      <div className="card">
        <div className="flex-between" style={{ flexWrap: 'wrap', gap: 10 }}>
          <div style={{ display: 'flex', gap: 8, alignItems: 'flex-start' }}>
            <IconAlertTriangle size={18} style={{ color: 'var(--warning, #b54708)', marginTop: 2 }} />
            <p className="small muted" style={{ margin: 0, maxWidth: 520 }}>
              You are about to generate a preliminary assessment. It can conclude that the
              information is insufficient — that is a valid and useful result.
            </p>
          </div>
          <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
            <button type="button" className="btn btn-secondary" onClick={onBack} disabled={busy}>
              Back
            </button>
            <button type="button" className="btn btn-primary" onClick={onFinalize} disabled={busy}>
              <IconBrain size={15} /> Get My Assessment
            </button>
          </div>
        </div>
      </div>
    </>
  )
}

function Row({ label, value }) {
  return (
    <div style={{ display: 'flex', gap: 12, padding: '8px 0', borderBottom: '1px dashed var(--border)' }}>
      <span className="muted small" style={{ width: 120 }}>{label}</span>
      <span style={{ fontWeight: 600, fontSize: 14, textTransform: 'capitalize' }}>{value}</span>
    </div>
  )
}
