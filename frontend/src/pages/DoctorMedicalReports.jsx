/**
 * MediMind 6.0 - Doctor: Patient Medical Reports (/doctor/medical-reports).
 *
 * Doctors review medical reports of ASSIGNED patients only (enforced by
 * the backend; this page simply reflects it). Labels are explicit:
 *   AI EXTRACTION  - fields read from the document
 *   AI EXPLANATION - MediMind's source-attributed interpretation
 *   DOCTOR REVIEW  - the professional's own conclusion (never AI-written)
 */

import { useCallback, useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { EmptyState, ErrorState, LoadingState } from '../components/States.jsx'
import { AudioPlayerBar } from '../components/VoiceControls.jsx'
import {
  IconArrowLeft, IconDownload, IconEye, IconFileText, IconStethoscope,
} from '../components/Icons.jsx'
import { getErrorMessage, medicalReportsAPI } from '../services/api'
import { downloadProtectedDocument, fetchProtectedDocument } from '../services/secureDownload'
import { useVoice } from '../context/VoiceContext.jsx'

const STATUS_BADGES = {
  UPLOADED: 'badge badge-muted',
  PROCESSING: 'badge badge-warning',
  ANALYZED: 'badge badge-success',
  REVIEW_REQUIRED: 'badge badge-warning',
  FAILED: 'badge badge-danger',
}

function fmtDate(value) {
  if (!value) return '-'
  return new Date(value).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })
}

/** Authenticated inline preview (same pattern as the patient detail page). */
function AuthenticatedPreview({ url, fileType }) {
  const [blobUrl, setBlobUrl] = useState(null)
  const [previewError, setPreviewError] = useState(null)
  useEffect(() => {
    let active = true
    let objectUrl = null
    fetchProtectedDocument(url)
      .then((blob) => {
        if (!active) return
        objectUrl = URL.createObjectURL(blob)
        setBlobUrl(objectUrl)
      })
      .catch(() => { if (active) setPreviewError('Preview unavailable - use Download instead.') })
    return () => {
      active = false
      if (objectUrl) URL.revokeObjectURL(objectUrl)
    }
  }, [url])
  if (previewError) return <div className="alert alert-warning">{previewError}</div>
  if (!blobUrl) return <LoadingState label="Loading document…" />
  if (fileType === 'application/pdf') {
    return <iframe src={blobUrl} title="Original report" style={{ width: '100%', height: 460, border: '1px solid var(--border, #e2e8f0)', borderRadius: 10 }} />
  }
  return <img src={blobUrl} alt="Report" style={{ maxWidth: '100%', borderRadius: 10, border: '1px solid var(--border, #e2e8f0)' }} />
}

export default function DoctorMedicalReports() {
  const { id } = useParams()
  const navigate = useNavigate()
  const { language } = useVoice()
  const [list, setList] = useState(null)
  const [detail, setDetail] = useState(null)
  const [evidenceBy, setEvidenceBy] = useState({})
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [reviewStatus, setReviewStatus] = useState('REVIEWED')
  const [notes, setNotes] = useState('')
  const [saving, setSaving] = useState(false)
  const [notice, setNotice] = useState(null)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const data = await medicalReportsAPI.doctorList()
      setList(data)
      if (id) {
        const d = await medicalReportsAPI.get(id)
        setDetail(d)
        setReviewStatus(d.review_status === 'PENDING' ? 'REVIEWED' : d.review_status)
        setNotes(d.review_notes || '')
      } else {
        setDetail(null)
      }
    } catch (err) {
      setError(getErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }, [id])

  useEffect(() => { load() }, [load])

  useEffect(() => {
    medicalReportsAPI.evidence()
      .then((data) => setEvidenceBy(Object.fromEntries((data.sources || []).map((s) => [s.source_key, s]))))
      .catch(() => {})
  }, [])

  async function saveReview(e) {
    e.preventDefault()
    if (!detail) return
    setSaving(true)
    setNotice(null)
    try {
      await medicalReportsAPI.setReview(detail.id, reviewStatus, notes || null)
      setNotice('Review saved. The patient can see your professional notes, clearly labelled as DOCTOR REVIEW.')
      await load()
    } catch (err) {
      setNotice(getErrorMessage(err))
    } finally {
      setSaving(false)
    }
  }

  if (loading && !list) return <LoadingState label="Loading patient reports…" />
  if (error) return <ErrorState title="Could not load patient reports" text={error} onRetry={load} />

  // ---------------- Detail view ----------------
  if (detail) {
    const specialty = detail.specialty_analysis || {}
    const extracted = detail.extracted_data || {}
    const findings = specialty.findings || []
    const suggestions = specialty.suggestions || {}
    return (
      <div>
        <button type="button" className="btn btn-secondary btn-sm" style={{ marginBottom: 12 }} onClick={() => navigate('/doctor/medical-reports')}>
          <IconArrowLeft size={14} /> Back to report list
        </button>

        <div className="card">
          <div className="flex-between" style={{ flexWrap: 'wrap', gap: 10 }}>
            <div>
              <h2 style={{ margin: 0 }}>{detail.file_name}</h2>
              <p className="small muted" style={{ margin: '4px 0 0' }}>
                Patient: <strong>{detail.patient_name || detail.user_name || 'Assigned patient'}</strong> ·
                {' '}{detail.report_type_label || detail.report_type} · uploaded {fmtDate(detail.uploaded_at)}
              </p>
            </div>
            <span className={STATUS_BADGES[detail.status] || 'badge badge-muted'}>{detail.status}</span>
          </div>
        </div>

        <div className="grid-2" style={{ marginTop: 14 }}>
          {/* AI EXTRACTION */}
          <div className="card">
            <div className="card-head"><span className="section-eyebrow">AI EXTRACTION</span><h2>Extracted information</h2></div>
            {(extracted.parameters || []).length === 0 ? (
              <p className="small muted">No structured values could be extracted from this document.</p>
            ) : (
              <div className="detail-table">
                <table>
                  <thead><tr><th>Parameter</th><th>Reported value</th><th>Unit</th><th>Ref.</th></tr></thead>
                  <tbody>
                    {extracted.parameters.map((row) => (
                      <tr key={row.parameter}>
                        <td>{row.label}</td><td><strong>{row.display_value}</strong></td>
                        <td>{row.unit || '-'}</td><td>{row.reference_range || '-'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {/* AI EXPLANATION */}
          <div className="card">
            <div className="card-head"><span className="section-eyebrow">AI EXPLANATION</span><h2>MediMind analysis</h2></div>
            {findings.length === 0 ? (
              <p className="small muted">No analysis is available for this report.</p>
            ) : (
              <div style={{ display: 'grid', gap: 8 }}>
                <p className="small" style={{ margin: 0 }}>
                  <strong>Overall status:</strong> {specialty.flag_wording || specialty.overall_flag}
                </p>
                {findings.filter((f) => f.severity !== 'normal').slice(0, 6).map((finding, index) => (
                  <div key={index} className="note-card">
                    <strong className="small">{finding.finding}</strong>
                    <p className="small muted" style={{ margin: '4px 0 0' }}>{finding.reason}</p>
                    <p className="small muted" style={{ margin: '4px 0 0' }}>
                      Source: {finding.source ? (evidenceBy[finding.source]?.source_name || finding.source) : 'source document'}
                    </p>
                  </div>
                ))}
                <AudioPlayerBar label={`Listen (${language})`} text={`AI analysis summary. ${(specialty.flag_wording || '')} ${findings.filter((f) => f.severity !== 'normal').slice(0, 3).map((f) => f.finding).join('. ')}`} />
              </div>
            )}
          </div>
        </div>

        {/* Original document */}
        <div className="card" style={{ marginTop: 14 }}>
          <div className="card-head"><h2><IconFileText size={18} /> Original document</h2></div>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => downloadProtectedDocument(medicalReportsAPI.downloadPath(detail.id), detail.file_name)}>
              <IconDownload size={14} /> Download
            </button>
          </div>
          <div style={{ marginTop: 10 }}>
            {detail.file_type !== 'text/plain' ? (
              <AuthenticatedPreview url={`${medicalReportsAPI.downloadPath(detail.id)}?inline=1`} fileType={detail.file_type} />
            ) : (
              <pre className="small" style={{ background: 'var(--bg, #f8fafc)', padding: 14, borderRadius: 10, overflow: 'auto', maxHeight: 380 }}>
                {detail.extracted_text || 'Stored text document.'}
              </pre>
            )}
          </div>
        </div>

        {/* DOCTOR REVIEW */}
        <div className="card" style={{ marginTop: 14 }}>
          <div className="card-head"><span className="section-eyebrow">DOCTOR REVIEW</span><h2>Professional review</h2></div>
          <p className="small muted" style={{ marginTop: 0 }}>
            Record your own professional conclusion. AI output above is never modified and never
            presented as yours.
          </p>
          <form onSubmit={saveReview}>
            <div className="form-row">
              <label htmlFor="rev-status">Review status</label>
              <select id="rev-status" className="input" value={reviewStatus} onChange={(e) => setReviewStatus(e.target.value)}>
                <option value="REVIEWED">REVIEWED - professional review completed</option>
                <option value="FLAGGED">FLAGGED - needs attention / follow-up</option>
                <option value="PENDING">PENDING - review not completed</option>
              </select>
            </div>
            <div className="form-row">
              <label htmlFor="rev-notes">Professional notes</label>
              <textarea id="rev-notes" className="input" rows={4} maxLength={4000} value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Your professional assessment of this report…" />
            </div>
            <button type="submit" className="btn btn-primary" disabled={saving}>{saving ? 'Saving…' : 'Save review'}</button>
            {notice && <span className="small" style={{ marginLeft: 10 }}>{notice}</span>}
          </form>
          {detail.reviewed_at && (
            <p className="small muted" style={{ marginTop: 8 }}>Last reviewed: {fmtDate(detail.reviewed_at)}</p>
          )}
        </div>
      </div>
    )
  }

  // ---------------- List view ----------------
  const reports = list?.reports || []
  return (
    <div>
      <div className="page-intro">
        <h2>Patient Medical Reports</h2>
        <p className="muted">
          Specialized reports uploaded by your assigned patients. Open a report to see the AI
          extraction, the AI explanation, the original document, and to record your own review.
        </p>
      </div>

      {reports.length === 0 ? (
        <div className="card">
          <EmptyState
            icon={IconStethoscope}
            title="No medical reports from your patients yet"
            text="When an assigned patient uploads a medical report, it will appear here for review."
          />
        </div>
      ) : (
        <div style={{ display: 'grid', gap: 10 }}>
          {reports.map((report) => (
            <div
              key={report.id}
              className="card card-hover"
              style={{ cursor: 'pointer' }}
              onClick={() => navigate(`/doctor/medical-reports/${report.id}`)}
            >
              <div className="flex-between" style={{ flexWrap: 'wrap', gap: 8 }}>
                <div>
                  <strong className="small">{report.file_name}</strong>
                  <div className="small muted">
                    {report.patient_name} · {report.report_type_label || report.report_type} · {fmtDate(report.report_date || report.uploaded_at)}
                  </div>
                </div>
                <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                  {report.review_status === 'REVIEWED' && <span className="badge badge-success">REVIEWED</span>}
                  {report.review_status === 'FLAGGED' && <span className="badge badge-danger">FLAGGED</span>}
                  <span className={STATUS_BADGES[report.status] || 'badge badge-muted'}>{report.status}</span>
                  <IconEye size={15} />
                </div>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
