/**
 * MediMind 4.0 - Doctor Dashboard (/doctor, /doctor/patients/:id).
 *
 * Clinical workspace for authorized healthcare professionals:
 *   - workspace statistics from real assignments
 *   - patient list (only patients explicitly assigned by an admin)
 *   - patient chart: AI assessments, professional notes, reports
 *   - review status + clinical notes (ML output is never editable)
 */

import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import Loading from '../components/Loading.jsx'
import { EmptyState, ErrorState } from '../components/States.jsx'
import { doctorAPI, getErrorMessage } from '../services/api'
import { downloadProtectedDocument } from '../services/secureDownload'
import {
  IconArrowRight,
  IconBrain,
  IconFileText,
  IconStethoscope,
  IconStickyNote,
  IconUsers,
} from '../components/Icons.jsx'
import { useAuth } from '../context/AuthContext.jsx'
import { VoiceButton } from '../components/VoiceControls.jsx'

const REVIEW_BADGES = {
  PENDING: 'badge badge-warning',
  REVIEWED: 'badge badge-success',
  FLAGGED: 'badge badge-danger',
}

function formatDate(value) {
  if (!value) return '-'
  return new Date(value).toLocaleString(undefined, {
    day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit',
  })
}

/* ------------------------------------------------------------------ */
/* Overview + patient list                                             */
/* ------------------------------------------------------------------ */

function PatientListView() {
  const [overview, setOverview] = useState(null)
  const [patients, setPatients] = useState(null)
  const [search, setSearch] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const navigate = useNavigate()

  useEffect(() => {
    let active = true
    async function load() {
      try {
        const [ov, list] = await Promise.all([
          doctorAPI.overview(),
          doctorAPI.patients(),
        ])
        if (!active) return
        setOverview(ov)
        setPatients(list)
      } catch (err) {
        if (active) setError(getErrorMessage(err))
      } finally {
        if (active) setLoading(false)
      }
    }
    load()
    return () => { active = false }
  }, [])

  if (loading) return <Loading message="Loading your clinical workspace…" />
  if (error) return <ErrorState title="Could not load the workspace" text={error} onRetry={() => window.location.reload()} />

  const stats = [
    { label: 'Assigned Patients', value: overview?.assigned_patients ?? 0, icon: IconUsers, tone: '' },
    { label: 'Total Assessments', value: overview?.total_assessments ?? 0, icon: IconStethoscope, tone: 'cyan' },
    { label: 'Pending Review', value: overview?.pending_review ?? 0, icon: IconBrain, tone: 'navy' },
    { label: 'Reviewed', value: overview?.reviewed ?? 0, icon: IconStickyNote, tone: 'teal' },
  ]

  const filtered = (patients?.patients || []).filter((p) =>
    !search.trim() ||
    p.name?.toLowerCase().includes(search.trim().toLowerCase()) ||
    p.email?.toLowerCase().includes(search.trim().toLowerCase())
  )

  return (
    <>
      <section className="hero" style={{ minHeight: 'auto', padding: '28px 32px' }}>
        <span className="hero-badge">
          <IconStethoscope size={14} /> Clinical Workspace
        </span>
        <h1>Doctor Dashboard</h1>
        <p className="hero-sub">
          Review AI-generated preliminary assessments for your authorized patients, add
          professional notes, and track review status. AI outputs remain read-only.
        </p>
      </section>

      <section className="grid-4">
        {stats.map(({ label, value, icon: Icon, tone }) => (
          <div key={label} className="card card-hover metric-card">
            <span className={`metric-icon ${tone}`}><Icon size={22} /></span>
            <div>
              <div className="metric-value">{value}</div>
              <div className="metric-label">{label}</div>
            </div>
          </div>
        ))}
      </section>

      <div className="card mt-24">
        <div className="card-head">
          <div>
            <h2>My Patients</h2>
            <p className="card-sub mb-0">
              Only patients explicitly assigned to you appear here (admin-controlled).
            </p>
          </div>
          <input
            className="input"
            style={{ maxWidth: 240 }}
            placeholder="Search patients…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>

        {filtered.length === 0 ? (
          <EmptyState
            icon={IconUsers}
            title={search ? 'No patients match your search' : 'No patients assigned yet'}
            text={search
              ? 'Try a different name or email.'
              : 'An administrator must authorize you for patient records before they appear here.'}
          />
        ) : (
          filtered.map((p) => (
            <button
              key={p.id}
              type="button"
              className="list-item"
              style={{ width: '100%', textAlign: 'left', background: 'none', border: 'none', borderBottom: '1px solid var(--border)', cursor: 'pointer' }}
              onClick={() => navigate(`/doctor/patients/${p.id}`)}
            >
              <div>
                <div className="list-title">
                  {p.name}
                  {p.age ? <span className="muted small"> · {p.age}y</span> : null}
                  {p.pending_reviews > 0 && (
                    <span className="badge badge-warning" style={{ marginLeft: 8 }}>
                      {p.pending_reviews} to review
                    </span>
                  )}
                </div>
                <div className="list-sub">
                  {p.last_assessment
                    ? `Last assessment: ${p.last_assessment.condition} (${formatDate(p.last_assessment.created_at)})`
                    : 'No assessments yet'}
                </div>
              </div>
              <span className="flex-between" style={{ gap: 10 }}>
                {p.last_assessment && (
                  <span className={REVIEW_BADGES[p.last_assessment.review_status] || 'badge badge-muted'}>
                    {p.last_assessment.review_status}
                  </span>
                )}
                <IconArrowRight size={16} />
              </span>
            </button>
          ))
        )}
      </div>

      {overview?.recent_assessments?.length > 0 && (
        <div className="card mt-24">
          <div className="card-head">
            <div>
              <h2>Recent Assessments</h2>
              <p className="card-sub mb-0">Latest AI preliminary assessments across your patients.</p>
            </div>
          </div>
          {overview.recent_assessments.map((a) => (
            <div key={a.id} className="list-item">
              <div>
                <div className="list-title">{a.patient_name || `Patient #${a.patient_id}`}</div>
                <div className="list-sub">
                  {a.condition} · {a.confidence != null ? `${(a.confidence * 100).toFixed(1)}% confidence` : 'confidence N/A'} · {formatDate(a.created_at)}
                </div>
              </div>
              <span className={REVIEW_BADGES[a.review_status] || 'badge badge-muted'}>{a.review_status}</span>
            </div>
          ))}
        </div>
      )}
    </>
  )
}

/* ------------------------------------------------------------------ */
/* Patient detail (chart)                                              */
/* ------------------------------------------------------------------ */

function PatientDetail({ patientId }) {
  const [chart, setChart] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [noteText, setNoteText] = useState('')
  const [noteType, setNoteType] = useState('clinical_review')
  const [savingNote, setSavingNote] = useState(false)
  const [notice, setNotice] = useState(null)
  const { isDoctor } = useAuth()

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      setChart(await doctorAPI.patientDetail(patientId))
    } catch (err) {
      setError(getErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }, [patientId])

  useEffect(() => { load() }, [load])

  async function addNote(e) {
    e.preventDefault()
    if (noteText.trim().length < 3) return
    setSavingNote(true)
    setNotice(null)
    try {
      await doctorAPI.addNote(patientId, { note_type: noteType, note_text: noteText.trim() })
      setNoteText('')
      setNotice('Note saved to the patient record.')
      await load()
    } catch (err) {
      setNotice(getErrorMessage(err))
    } finally {
      setSavingNote(false)
    }
  }

  async function setReview(predictionId, status) {
    try {
      await doctorAPI.setReviewStatus(predictionId, status)
      await load()
    } catch (err) {
      setNotice(getErrorMessage(err))
    }
  }

  if (loading) return <Loading message="Loading patient chart…" />
  if (error) {
    return error.includes('authorized')
      ? <ErrorState title="Access denied" text={error} onRetry={() => window.history.back()} />
      : <ErrorState title="Could not load the patient chart" text={error} onRetry={load} />
  }
  if (!chart) return null

  const p = chart.patient

  return (
    <>
      <Link to="/doctor" className="small muted" style={{ textDecoration: 'none' }}>
        ← Back to patient list
      </Link>

      <div className="card mt-16">
        <div className="card-head">
          <div>
            <h2>{p.name}</h2>
            <p className="card-sub mb-0">
              {p.age ? `${p.age} years · ` : ''}{p.gender || 'Gender not set'} · {p.email} ·
              Patient since {formatDate(p.member_since)}
            </p>
          </div>
          <span className="role-pill">AI outputs read-only</span>
        </div>
      </div>

      {notice && <div className="alert alert-success mt-16">{notice}</div>}

      {/* AI assessments */}
      <div className="card mt-16">
        <div className="card-head">
          <div>
            <h2>AI Assessments</h2>
            <p className="card-sub mb-0">
              Preliminary AI outputs produced by the multi-agent pipeline. Review status is the
              only field doctors can change.
            </p>
          </div>
        </div>

        {chart.predictions.length === 0 ? (
          <EmptyState
            icon={IconBrain}
            title="No assessments yet"
            text="This patient has not run any AI health assessments."
          />
        ) : (
          chart.predictions.map((pred) => (
            <div key={pred.id} className="note-card">
              <div className="flex-between">
                <div>
                  <span className="badge badge-teal">AI-generated</span>
                  <strong style={{ marginLeft: 8 }}>{pred.condition}</strong>
                  <span className="small muted" style={{ marginLeft: 8 }}>
                    {pred.confidence != null ? `${(pred.confidence * 100).toFixed(1)}% confidence` : ''} · {formatDate(pred.created_at)} · {pred.model_name}
                  </span>
                </div>
                <span className={REVIEW_BADGES[pred.review_status] || 'badge badge-muted'}>{pred.review_status}</span>
              </div>

              <div className="small" style={{ marginTop: 8 }}>
                <strong>Reported:</strong> {pred.symptom_text || '—'}
              </div>
              <div className="small muted">
                Detected symptoms: {(pred.extracted_symptoms || []).join(', ') || '—'}
                {pred.duration ? ` · Duration: ${pred.duration}` : ''}
                {pred.severity ? ` · Severity: ${pred.severity}` : ''}
              </div>

              {isDoctor && (
                <div style={{ marginTop: 10, display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                  <button type="button" className="btn btn-secondary btn-sm" onClick={() => setReview(pred.id, 'REVIEWED')}>
                    Mark reviewed
                  </button>
                  <button type="button" className="btn btn-danger btn-sm" onClick={() => setReview(pred.id, 'FLAGGED')}>
                    Flag for follow-up
                  </button>
                  <button type="button" className="btn btn-ghost btn-sm" onClick={() => setReview(pred.id, 'PENDING')}>
                    Reset to pending
                  </button>
                </div>
              )}
            </div>
          ))
        )}
      </div>

      {/* Professional notes */}
      <div className="card mt-16">
        <div className="card-head">
          <div>
            <h2>Professional Notes</h2>
            <p className="card-sub mb-0">Clinical review and follow-up notes (clearly separate from AI output).</p>
          </div>
        </div>

        {isDoctor && (
          <form onSubmit={addNote}>
            <div className="form-row">
              <select className="input" value={noteType} onChange={(e) => setNoteType(e.target.value)} aria-label="Note type">
                <option value="clinical_review">Clinical review note</option>
                <option value="follow_up">Follow-up recommendation</option>
              </select>
            </div>
            <div className="form-row">
              <textarea
                className="input"
                rows={3}
                placeholder="Write a professional note for this patient's record…"
                value={noteText}
                onChange={(e) => setNoteText(e.target.value)}
                required
                minLength={3}
              />
            </div>
            {/* MediMind 5.0: voice dictation - speech only FILLS the editor;
                the doctor must review/edit before saving (never auto-saved). */}
            <div style={{ marginBottom: 10 }}>
              <VoiceButton
                onTranscript={(spoken) => setNoteText((prev) => (prev ? `${prev.trim()} ${spoken}` : spoken))}
                label="Dictate note"
                listeningLabel="Listening… dictate now"
              />
              <span className="small muted" style={{ marginLeft: 10 }}>
                Dictation fills the editor above — review and edit before saving.
              </span>
            </div>
            <button type="submit" className="btn btn-primary btn-sm" disabled={savingNote || noteText.trim().length < 3}>
              {savingNote ? 'Saving…' : 'Add note'}
            </button>
          </form>
        )}

        {chart.notes.length === 0 ? (
          <EmptyState
            icon={IconStickyNote}
            title="No professional notes yet"
            text="Notes added here are stored separately from AI-generated content."
          />
        ) : (
          chart.notes.map((n) => (
            <div key={n.id} className="note-card">
              <div className="flex-between">
                <span className="badge badge-navy">{n.note_type === 'follow_up' ? 'Follow-up' : 'Clinical review'}</span>
                <span className="small muted">{n.doctor_name} · {formatDate(n.created_at)}</span>
              </div>
              <p style={{ margin: '8px 0 0' }}>{n.note_text}</p>
            </div>
          ))
        )}
      </div>

      {/* Reports */}
      <div className="card mt-16">
        <div className="card-head">
          <div>
            <h2>Reports</h2>
            <p className="card-sub mb-0">Assessment reports stored by the patient.</p>
          </div>
        </div>
        {chart.reports.length === 0 ? (
          <EmptyState icon={IconFileText} title="No reports yet" text="Reports generated by the patient will appear here." />
        ) : (
          chart.reports.map((r) => (
            <div key={r.id} className="list-item">
              <div>
                <div className="list-title">{r.condition || `Report #${r.id}`}</div>
                <div className="list-sub">{formatDate(r.created_at)}</div>
              </div>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() =>
                  // Doctor-scoped endpoint: the authorization is the
                  // assignment check, and the JWT is attached by the client.
                  downloadProtectedDocument(
                    doctorAPI.reportPdfPath(r.id),
                    `medimind_report_${r.id}.pdf`,
                  ).catch((err) => setNotice(getErrorMessage(err)))
                }
              >
                View PDF
              </button>
            </div>
          ))
        )}
      </div>
    </>
  )
}

/* ------------------------------------------------------------------ */

export default function DoctorDashboard() {
  const params = useParams()
  const patientId = params.id ? Number(params.id) : null
  return patientId ? <PatientDetail patientId={patientId} /> : <PatientListView />
}
