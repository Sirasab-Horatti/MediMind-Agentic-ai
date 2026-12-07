/**
 * MediMind 6.0 - Medical Report Detail (/medical-reports/:id).
 *
 * Patient view. Section order per spec: header -> type -> dates ->
 * AI processing status -> extracted information -> key findings ->
 * explanation -> specialized suggestions -> questions for doctor ->
 * monitoring suggestions -> alerts -> doctor review -> original preview.
 *
 * Labels are explicit about information provenance:
 *   AI EXTRACTION   - fields read from the document
 *   AI EXPLANATION  - MediMind's source-attributed interpretation
 *   DOCTOR REVIEW   - the professional's own conclusion
 * Medical VALUES are never translated; Listen reads the explanation.
 */

import { useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { EmptyState, ErrorState, LoadingState } from '../components/States.jsx'
import { AudioPlayerBar } from '../components/VoiceControls.jsx'
import {
  IconAlertTriangle, IconArrowLeft, IconCheck, IconDownload, IconEye, IconFileText,
  IconHeart, IconInfo, IconShield, IconStethoscope, IconVolume,
} from '../components/Icons.jsx'
import { alertsAPI, getErrorMessage, medicalReportsAPI } from '../services/api'
import { downloadProtectedDocument, fetchProtectedDocument } from '../services/secureDownload'
import { useVoice } from '../context/VoiceContext.jsx'

const STATUS_BADGES = {
  UPLOADED: 'badge badge-muted',
  PROCESSING: 'badge badge-warning',
  ANALYZED: 'badge badge-success',
  REVIEW_REQUIRED: 'badge badge-warning',
  FAILED: 'badge badge-danger',
}

const SEVERITY_BADGES = {
  normal: 'badge badge-success',
  information: 'badge badge-muted',
  review: 'badge badge-warning',
  important_review: 'badge badge-warning',
  urgent: 'badge badge-danger',
}

const URGENCY_WORDING = 'This information may require urgent medical attention. Please contact a qualified healthcare professional or local emergency service.'

function fmtDate(value) {
  if (!value) return '-'
  return new Date(value).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })
}

function Section({ title, eyebrow, children }) {
  return (
    <div className="card" style={{ marginTop: 14 }}>
      <div className="card-head">
        <div>
          {eyebrow && <span className="section-eyebrow">{eyebrow}</span>}
          <h2>{title}</h2>
        </div>
      </div>
      {children}
    </div>
  )
}

/** Fetches the protected document as an authenticated blob and previews it inline. */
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
  if (!blobUrl) return <LoadingState label="Loading document preview…" />
  if (fileType === 'application/pdf') {
    return (
      <iframe
        src={blobUrl}
        title="Original report preview"
        style={{ width: '100%', height: 520, border: '1px solid var(--border, #e2e8f0)', borderRadius: 10 }}
      />
    )
  }
  return (
    <img
      src={blobUrl}
      alt="Uploaded medical report"
      style={{ maxWidth: '100%', borderRadius: 10, border: '1px solid var(--border, #e2e8f0)' }}
    />
  )
}

function EvidenceTag({ sourceKey, evidenceBy }) {
  const [open, setOpen] = useState(false)
  const source = sourceKey ? evidenceBy[sourceKey] : null
  if (!sourceKey) return null
  return (
    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
      <button
        type="button"
        className="btn btn-ghost btn-sm"
        onClick={() => setOpen((v) => !v)}
        title="Evidence source"
      >
        <IconInfo size={13} /> Why am I seeing this?
      </button>
      {open && (
        <span className="small muted" style={{ display: 'block', width: '100%' }}>
          {source ? (
            <>
              <strong>Evidence source:</strong> {source.source_name} — {source.organization}
              {source.version ? ` (v${source.version})` : ''}. {source.section ? `${source.section}. ` : ''}
              {source.url && (
                <> <a href={source.url} target="_blank" rel="noreferrer">Reference</a>.</>
              )}
              {' '}Reference ranges depend on context (age, assay, clinical history) and are provided for
              decision support only - they are not universally applicable.
            </>
          ) : (
            <>Attributed source: {sourceKey}. Open the Evidence Library for full metadata.</>
          )}
        </span>
      )}
    </span>
  )
}

export default function MedicalReportDetail() {
  const { id } = useParams()
  const navigate = useNavigate()
  const { language } = useVoice()
  const [report, setReport] = useState(null)
  const [evidenceBy, setEvidenceBy] = useState({})
  const [reportAlerts, setReportAlerts] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [showPreview, setShowPreview] = useState(false)

  useEffect(() => {
    let active = true
    setLoading(true)
    setError(null)
    Promise.all([
      medicalReportsAPI.get(id),
      medicalReportsAPI.evidence().catch(() => ({ sources: [] })),
      alertsAPI.mine({ limit: 50 }).catch(() => ({ alerts: [] })),
    ])
      .then(([detail, evidence, alerts]) => {
        if (!active) return
        setReport(detail)
        setEvidenceBy(Object.fromEntries((evidence.sources || []).map((s) => [s.source_key, s])))
        setReportAlerts((alerts.alerts || []).filter((a) => a.medical_report_id === Number(id)))
      })
      .catch((err) => { if (active) setError(getErrorMessage(err)) })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [id])

  const specialty = report?.specialty_analysis || {}
  const extracted = report?.extracted_data || {}
  const suggestions = specialty.suggestions || {}
  const findings = specialty.findings || []
  const explanations = specialty.explanations || []

  const availabilityList = useMemo(() => {
    const map = extracted.field_availability || {}
    return Object.entries(map)
      .filter(([, value]) => value !== 'present')
      .map(([field]) => field.replace(/_/g, ' '))
  }, [extracted])

  if (loading) return <LoadingState label="Loading report…" />
  if (error) {
    return (
      <div>
        <button type="button" className="btn btn-secondary btn-sm" style={{ marginBottom: 12 }} onClick={() => navigate('/medical-reports')}>
          <IconArrowLeft size={14} /> Back to Medical Reports
        </button>
        <ErrorState title="Report unavailable" text={error} onRetry={() => navigate('/medical-reports')} />
      </div>
    )
  }
  if (!report) return null

  const isCardiac = report.report_type === 'CARDIAC' && specialty.available
  const isDiabetes = report.report_type === 'DIABETES' && specialty.available
  const downloadPath = medicalReportsAPI.downloadPath(report.id)

  return (
    <div>
      <button type="button" className="btn btn-secondary btn-sm" style={{ marginBottom: 12 }} onClick={() => navigate('/medical-reports')}>
        <IconArrowLeft size={14} /> Back to Medical Reports
      </button>

      {/* ---------------- Report header ---------------- */}
      <div className="card">
        <div className="flex-between" style={{ flexWrap: 'wrap', gap: 12 }}>
          <div>
            <h2 style={{ margin: 0, display: 'flex', gap: 10, alignItems: 'center' }}>
              <IconFileText size={20} /> {report.file_name}
            </h2>
            <p className="small muted" style={{ margin: '6px 0 0' }}>
              {report.report_type_label || report.report_type}
              {' '}· Uploaded {fmtDate(report.uploaded_at)}
              {report.report_date ? ` · Report date ${fmtDate(report.report_date)}` : ''}
            </p>
          </div>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
            <span className={STATUS_BADGES[report.status] || 'badge badge-muted'}>{report.status}</span>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => downloadProtectedDocument(downloadPath, report.file_name)}
            >
              <IconDownload size={14} /> Download
            </button>
          </div>
        </div>

        {/* AI processing status */}
        <div className="detail-table" style={{ marginTop: 12 }}>
          <div className="small" style={{ display: 'flex', gap: 14, flexWrap: 'wrap' }}>
            <span>Text extraction: <strong>{report.extraction_status}</strong></span>
            <span>Specialized analysis: <strong>{report.specialist_status}</strong></span>
            <span>Doctor review: <strong>{report.review_status}</strong></span>
          </div>
        </div>

        {report.extraction_status === 'UNAVAILABLE' && report.processing_error && (
          <div className="alert alert-warning" style={{ marginTop: 10 }}>{report.processing_error}</div>
        )}
        {report.status === 'FAILED' && report.processing_error && (
          <div className="alert alert-danger" style={{ marginTop: 10 }}>{report.processing_error}</div>
        )}
      </div>

      {/* ---------------- Emergency wording (when justified) ---------------- */}
      {specialty.overall_flag === 'URGENT' && (
        <div className="alert alert-danger" style={{ marginTop: 14 }} role="alert">
          <strong>{URGENCY_WORDING}</strong>
        </div>
      )}
      {(suggestions.emergency_warnings || []).map((warning, index) => (
        <div key={index} className="alert alert-danger" role="alert">{warning}</div>
      ))}

      {/* ---------------- Not-yet-available specialties ---------------- */}
      {!isCardiac && specialty.available === false && (
        <Section title="Specialized analysis" eyebrow="AI EXPLANATION">
          <div className="alert alert-warning">{specialty.message}</div>
        </Section>
      )}

      {/* ---------------- Extracted information ---------------- */}
      {(isCardiac || isDiabetes) && (extracted.parameters || []).length > 0 && (
        <Section title="Extracted information" eyebrow="AI EXTRACTION">
          <p className="small muted" style={{ marginTop: 0 }}>
            Values below were read from the uploaded document exactly as written. Absent fields are
            listed as unavailable - MediMind never invents a value.
          </p>
          <div className="detail-table">
            <table>
              <thead>
                <tr><th>Parameter</th><th>Reported value</th><th>Unit</th><th>Reference (from report)</th><th>Location</th></tr>
              </thead>
              <tbody>
                {extracted.parameters.map((row) => (
                  <tr key={row.parameter}>
                    <td>{row.label}</td>
                    <td><strong>{row.display_value}</strong></td>
                    <td>{row.unit || '-'}</td>
                    <td>{row.reference_range || '-'}</td>
                    <td className="small muted">{row.source_section || ''}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {availabilityList.length > 0 && (
            <p className="small muted" style={{ marginTop: 8 }}>
              Not available in the uploaded report: {availabilityList.join(', ')}.
            </p>
          )}
        </Section>
      )}

      {/* ---------------- Key findings + professional review ---------------- */}
      {(isCardiac || isDiabetes) && findings.length > 0 && (
        <Section title="Key findings" eyebrow="AI EXPLANATION">
          <div style={{ display: 'grid', gap: 10 }}>
            {findings.map((finding, index) => (
              <div key={index} className="note-card">
                <div className="flex-between" style={{ flexWrap: 'wrap', gap: 8 }}>
                  <strong className="small">{finding.finding}</strong>
                  <span className={SEVERITY_BADGES[finding.severity] || 'badge badge-muted'}>
                    {finding.severity === 'urgent' ? 'URGENT - professional review' : `${finding.severity.replace('_', ' ')}`}
                  </span>
                </div>
                <p className="small" style={{ margin: '6px 0' }}>{finding.reason}</p>
                <p className="small muted" style={{ margin: '0 0 4px' }}>
                  <strong>Recommended:</strong> {finding.recommended_action}
                </p>
                <EvidenceTag sourceKey={finding.source} evidenceBy={evidenceBy} />
              </div>
            ))}
          </div>
          {specialty.flag_wording && (
            <p className="small" style={{ marginTop: 10 }}><strong>Status:</strong> {specialty.flag_wording}</p>
          )}
        </Section>
      )}

      {/* ---------------- Explanation table ---------------- */}
      {(isCardiac || isDiabetes) && explanations.length > 0 && (
        <Section title="Report explanation" eyebrow="AI EXPLANATION">
          <div style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap', marginBottom: 8 }}>
            <AudioPlayerBar
              text={`Report explanation. ${explanations
                .map((row) => `${row.label}. Reported value ${row.reported_value}. ${row.explanation}`)
                .join(' ')}`}
              label={`Listen (${language})`}
            />
            <span className="small muted">
              Explanation audio follows your selected language; medical values are always read exactly as reported.
            </span>
          </div>
          <div className="detail-table">
            <table>
              <thead>
                <tr><th>Parameter</th><th>Reported value</th><th>Unit</th><th>Ref. range</th><th>Status</th><th>Simple explanation</th><th>Source</th></tr>
              </thead>
              <tbody>
                {explanations.map((row) => (
                  <tr key={row.parameter}>
                    <td>{row.label}</td>
                    <td><strong>{row.reported_value}</strong>{row.unit ? ` ${row.unit}` : ''}</td>
                    <td>{row.unit || '-'}</td>
                    <td>{row.reference_range || '-'}</td>
                    <td className="small">{row.status}</td>
                    <td className="small">{row.explanation}</td>
                    <td className="small muted">
                      {row.source_attribution || 'Source document'}
                      <EvidenceTag sourceKey={row.source} evidenceBy={evidenceBy} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Section>
      )}

      {/* ---------------- Specialized suggestions ---------------- */}
      {(isCardiac || isDiabetes) && (
        <Section title={isDiabetes ? 'Specialized diabetes decision support' : 'Specialized cardiac decision support'} eyebrow="AI EXPLANATION">
          <p className="small muted" style={{ marginTop: 0 }}>
            Generated only from the extracted report information, configured evidence rules and
            your authorized history. Not a diagnosis and not treatment advice.
          </p>
          <div className="grid-2">
            {(suggestions.key_findings || []).length > 0 && (
              <div className="note-card">
                <strong className="small">1. Key findings</strong>
                <ul className="small" style={{ margin: '6px 0 0', paddingLeft: 18 }}>
                  {suggestions.key_findings.map((item, index) => <li key={index}>{item}</li>)}
                </ul>
              </div>
            )}
            {(suggestions.items_for_professional_review || []).length > 0 && (
              <div className="note-card">
                <strong className="small">2. Items for professional review</strong>
                <ul className="small" style={{ margin: '6px 0 0', paddingLeft: 18 }}>
                  {suggestions.items_for_professional_review.map((item, index) => <li key={index}>{item}</li>)}
                </ul>
              </div>
            )}
            {(suggestions.follow_up_discussion || []).length > 0 && (
              <div className="note-card">
                <strong className="small">3. Suggested follow-up discussion</strong>
                <ul className="small" style={{ margin: '6px 0 0', paddingLeft: 18 }}>
                  {suggestions.follow_up_discussion.map((item, index) => <li key={index}>{item}</li>)}
                </ul>
              </div>
            )}
            {(suggestions.monitoring_suggestions || []).length > 0 && (
              <div className="note-card">
                <strong className="small">4. Monitoring suggestions</strong>
                <ul className="small" style={{ margin: '6px 0 0', paddingLeft: 18 }}>
                  {suggestions.monitoring_suggestions.map((item, index) => <li key={index}>{item}</li>)}
                </ul>
              </div>
            )}
          </div>

          {/* 6. Report comparison */}
          <div className="note-card" style={{ marginTop: 10 }}>
            <strong className="small">6. Report comparison</strong>
            {(suggestions.comparison_notes || []).map((note, index) => (
              <p key={index} className="small" style={{ margin: '6px 0 0' }}>{note}</p>
            ))}
          </div>

          {/* 7. Emergency warning (only when justified - already shown above) */}
        </Section>
      )}

      {/* ---------------- Questions for doctor ---------------- */}
      {(isCardiac || isDiabetes) && (suggestions.questions_to_ask || []).length > 0 && (
        <Section title="Questions to ask a doctor" eyebrow="AI EXPLANATION">
          <ul className="small" style={{ margin: 0, paddingLeft: 18 }}>
            {suggestions.questions_to_ask.map((question, index) => <li key={index} style={{ marginBottom: 4 }}>{question}</li>)}
          </ul>
        </Section>
      )}

      {/* ---------------- Alerts for this report ---------------- */}
      {reportAlerts.length > 0 && (
        <Section title="Alerts from this report">
          <div style={{ display: 'grid', gap: 8 }}>
            {reportAlerts.map((alert) => (
              <div key={alert.id} className={`alert ${alert.severity === 'critical' ? 'alert-danger' : 'alert-warning'}`}>
                <strong className="small">{alert.title}</strong>
                <p className="small" style={{ margin: '4px 0 0' }}>{alert.message}</p>
              </div>
            ))}
          </div>
          <p className="small muted" style={{ marginTop: 8 }}>
            Manage all alerts on the <Link to="/alerts">Alerts</Link> page.
          </p>
        </Section>
      )}

      {/* ---------------- Doctor review ---------------- */}
      <Section title="Doctor review" eyebrow="DOCTOR REVIEW">
        {report.review_status === 'REVIEWED' || report.review_status === 'FLAGGED' ? (
          <div className="note-card">
            <p className="small" style={{ margin: 0 }}>
              <strong>Review status:</strong> {report.review_status}
              {report.reviewed_at ? ` · ${fmtDate(report.reviewed_at)}` : ''}
            </p>
            {report.review_notes && <p className="small" style={{ margin: '8px 0 0' }}>{report.review_notes}</p>}
            <p className="small muted" style={{ margin: '8px 0 0' }}>
              This is a healthcare professional's own conclusion recorded in MediMind. It is separate
              from the AI extraction and AI explanation shown above.
            </p>
          </div>
        ) : (
          <EmptyState
            icon={IconStethoscope}
            title="Not yet reviewed by a doctor"
            text="When a healthcare professional who is authorized for your account reviews this report, their professional notes will appear here."
          />
        )}
      </Section>

      {/* ---------------- Original report preview ---------------- */}
      <Section title="Original report" eyebrow="SOURCE DOCUMENT">
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => setShowPreview((v) => !v)}
            disabled={report.file_type === 'text/plain'}
          >
            <IconEye size={14} /> {showPreview ? 'Hide preview' : 'Show preview'}
          </button>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => downloadProtectedDocument(downloadPath, report.file_name)}
          >
            <IconDownload size={14} /> Download original
          </button>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => viewProtectedDocument(`${downloadPath}?inline=1`)}
          >
            <IconFileText size={14} /> Open in new tab
          </button>
        </div>
        {showPreview && (
          <div style={{ marginTop: 10 }}>
            {(report.file_type === 'application/pdf' || report.file_type === 'image/png' || report.file_type === 'image/jpeg') && (
              <AuthenticatedPreview url={`${downloadPath}?inline=1`} fileType={report.file_type} />
            )}
            {report.file_type === 'text/plain' && (
              <pre className="small" style={{ background: 'var(--bg, #f8fafc)', padding: 14, borderRadius: 10, overflow: 'auto', maxHeight: 420 }}>
                {report.extracted_text || 'Stored text document.'}
              </pre>
            )}
            <p className="small muted" style={{ marginTop: 8 }}>
              The original document is served only to you (and your authorized doctor) through an
              authenticated endpoint - never a public link. Every access is audited.
            </p>
          </div>
        )}
      </Section>

      <p className="small muted" style={{ marginTop: 16 }}>{report.disclaimer}</p>
    </div>
  )
}
