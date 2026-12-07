/**
 * MediMind - reports page.
 *
 * Two modes:
 *   - /reports          -> professional report center (cards + stats + timeline)
 *   - /reports/:id      -> digital health assessment document w/ PDF download
 *
 * Backend contracts unchanged: reportAPI.list / get / pdfPath / generate.
 * Protected PDFs are fetched through the shared authenticated client.
 */

import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import Loading from '../components/Loading.jsx'
import Logo from '../components/Logo.jsx'
import {
  IconArrowLeft,
  IconBrain,
  IconCalendar,
  IconDownload,
  IconEye,
  IconFileText,
  IconLayers,
  IconPulse,
  IconStethoscope,
} from '../components/Icons.jsx'
import { getErrorMessage, reportAPI } from '../services/api'
import { downloadProtectedDocument } from '../services/secureDownload'

function formatDateTime(value) {
  if (!value) return '-'
  return new Date(value).toLocaleString(undefined, {
    day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit',
  })
}

function formatDate(value) {
  if (!value) return '-'
  return new Date(value).toLocaleDateString(undefined, {
    day: 'numeric', month: 'short', year: 'numeric',
  })
}

export default function Reports() {
  const { id } = useParams()
  const navigate = useNavigate()

  if (id) return <ReportDetail reportId={id} onBack={() => navigate('/reports')} />
  return <ReportList />
}

// ----------------------------------------------------------------------
// List view - report center
// ----------------------------------------------------------------------

function ReportList() {
  const [reports, setReports] = useState(null)
  const [error, setError] = useState(null)
  const [fileError, setFileError] = useState(null)

  // Protected PDF: fetched with the JWT by the shared client. A plain
  // <a href> never sent the Authorization header and always returned 401.
  async function downloadPdf(report) {
    setFileError(null)
    try {
      await downloadProtectedDocument(
        reportAPI.pdfPath(report.id),
        `medimind_report_${report.id}.pdf`,
      )
    } catch (err) {
      setFileError(getErrorMessage(err))
    }
  }

  useEffect(() => {
    let active = true
    reportAPI.list()
      .then((data) => { if (active) setReports(data.reports || []) })
      .catch((err) => { if (active) setError(getErrorMessage(err)) })
    return () => { active = false }
  }, [])

  if (error) return <div className="alert alert-danger">{error}</div>
  if (!reports) return <Loading message="Loading your reports…" />

  const latest = reports[0]
  const conditions = new Set(reports.map((r) => r.condition).filter(Boolean))

  const stats = [
    { label: 'Total Reports', value: reports.length, icon: IconFileText },
    {
      label: 'Latest Assessment',
      value: latest ? latest.condition || `Report #${latest.id}` : 'None yet',
      icon: IconStethoscope,
      isText: true,
    },
    {
      label: 'Last Assessment Date',
      value: latest ? formatDate(latest.created_at) : '—',
      icon: IconCalendar,
      isText: true,
    },
  ]

  return (
    <>
      {fileError && <div className="alert alert-danger" role="alert">{fileError}</div>}

      {/* Stats row */}
      <section className="grid-3">
        {stats.map(({ label, value, icon: Icon, isText }) => (
          <div key={label} className="card card-hover metric-card" style={{ marginBottom: 0 }}>
            <span className={`metric-icon${isText ? ' teal' : ''}`}>
              <Icon size={22} />
            </span>
            <div style={{ minWidth: 0 }}>
              <div
                className="metric-value"
                style={isText ? { fontSize: 17, lineHeight: 1.3, paddingTop: 6 } : undefined}
              >
                {value}
              </div>
              <div className="metric-label">{label}</div>
            </div>
          </div>
        ))}
      </section>

      {reports.length === 0 ? (
        <div className="card empty-state mt-24">
          <div className="empty-icon"><IconFileText size={30} /></div>
          <h2>No reports available</h2>
          <p>Run an assessment and generate a report to see it here.</p>
          <Link to="/symptom-checker" className="btn btn-primary">Start Your First Assessment</Link>
        </div>
      ) : (
        <section className="grid-2 mt-24">
          {reports.map((report) => (
            <div key={report.id} className="card card-hover report-card" style={{ marginBottom: 0 }}>
              <div className="report-head">
                <div style={{ display: 'flex', gap: 12, alignItems: 'center', minWidth: 0 }}>
                  <span className="card-icon"><IconFileText size={20} /></span>
                  <div style={{ minWidth: 0 }}>
                    <div className="report-condition">{report.condition || `Report #${report.id}`}</div>
                    <div className="report-date">{formatDateTime(report.created_at)}</div>
                  </div>
                </div>
                <span className="badge badge-teal">
                  {report.confidence != null ? `${(report.confidence * 100).toFixed(1)}%` : 'N/A'}
                </span>
              </div>

              {(report.symptoms || []).length > 0 && (
                <div className="report-symptoms">
                  {report.symptoms.slice(0, 4).map((symptom) => (
                    <span key={symptom} className="badge badge-muted" style={{ textTransform: 'capitalize' }}>
                      {symptom}
                    </span>
                  ))}
                  {report.symptoms.length > 4 && (
                    <span className="badge badge-muted">+{report.symptoms.length - 4} more</span>
                  )}
                </div>
              )}

              <div className="report-actions">
                <Link to={`/reports/${report.id}`} className="btn btn-secondary btn-sm">
                  <IconEye size={15} />
                  View Report
                </Link>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={() => downloadPdf(report)}
                >
                  <IconDownload size={15} />
                  Download PDF
                </button>
              </div>
            </div>
          ))}
        </section>
      )}

      {/* Assessment history timeline (real records only) */}
      {reports.length > 1 && (
        <div className="card mt-24">
          <div className="card-head">
            <div>
              <h2>Assessment History</h2>
              <p className="card-sub mb-0">Chronological view of your generated reports.</p>
            </div>
          </div>
          <div className="timeline">
            {reports.map((report) => (
              <div key={report.id} className="timeline-item">
                <div className="flex-between">
                  <div>
                    <div style={{ fontWeight: 650, fontSize: 14 }}>
                      {report.condition || `Report #${report.id}`}
                    </div>
                    <div className="small muted">
                      {formatDate(report.created_at)}
                      {(report.symptoms || []).length > 0 && <> · {report.symptoms.length} symptoms</>}
                    </div>
                  </div>
                  <Link to={`/reports/${report.id}`} className="btn btn-ghost btn-sm">
                    View <IconEye size={14} />
                  </Link>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </>
  )
}

// ----------------------------------------------------------------------
// Detail view - digital assessment document
// ----------------------------------------------------------------------

function ReportDetail({ reportId, onBack }) {
  const [report, setReport] = useState(null)
  const [error, setError] = useState(null)
  const [fileError, setFileError] = useState(null)

  async function downloadPdf(current) {
    setFileError(null)
    try {
      await downloadProtectedDocument(
        reportAPI.pdfPath(current.id),
        `medimind_report_${current.id}.pdf`,
      )
    } catch (err) {
      setFileError(getErrorMessage(err))
    }
  }

  useEffect(() => {
    let active = true
    reportAPI.get(reportId)
      .then(setReport)
      .catch((err) => { if (active) setError(getErrorMessage(err)) })
    return () => { active = false }
  }, [reportId])

  if (error) {
    return (
      <>
        <div className="alert alert-danger">{error}</div>
        <button className="btn btn-secondary" onClick={onBack}>
          <IconArrowLeft size={15} />
          Back to reports
        </button>
      </>
    )
  }
  if (!report) return <Loading message="Loading report…" />

  const content = report.report_content || {}
  const patient = content.patient || {}
  const assessment = content.assessment || {}
  const prediction = content.prediction || {}

  return (
    <>
      <button className="btn btn-ghost btn-sm mb-0" onClick={onBack} style={{ marginBottom: 14 }}>
        <IconArrowLeft size={15} />
        Back to reports
      </button>

      {fileError && <div className="alert alert-danger" role="alert">{fileError}</div>}

      <div className="card" style={{ padding: 0, overflow: 'hidden' }}>
        {/* Document header */}
        <div className="report-doc-head">
          <div className="flex-between" style={{ gap: 16 }}>
            <div style={{ display: 'flex', gap: 14, alignItems: 'center' }}>
              <Logo size={44} radius={12} />
              <div>
                <h2 style={{ fontSize: 20 }}>{content.report_title || 'MediMind Health Assessment'}</h2>
                <p>
                  Patient: <strong style={{ color: '#e6eefb' }}>{patient.name || '-'}</strong>
                  {' '}· Report #{report.id} · Generated {formatDateTime(content.generated_at)}
                </p>
              </div>
            </div>
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() => downloadPdf(report)}
            >
              <IconDownload size={16} />
              Download PDF
            </button>
          </div>
        </div>

        <div style={{ padding: '0 26px 26px' }}>
          <div className="grid-2">
            {/* Patient & assessment metadata */}
            <div>
              <div className="section-card-head">
                <span className="section-icon"><IconCalendar size={17} /></span>
                <div>
                  <h3>Assessment Details</h3>
                  <p className="section-sub">When & for whom</p>
                </div>
              </div>
              <table className="detail-table">
                <tbody>
                  <tr><td>Patient</td><td>{patient.name || '-'}</td></tr>
                  <tr><td>Age</td><td>{patient.age || 'Not provided'}</td></tr>
                  <tr><td>Gender</td><td>{patient.gender || 'Not provided'}</td></tr>
                  <tr><td>Assessment Date</td><td>{formatDateTime(content.generated_at)}</td></tr>
                </tbody>
              </table>
            </div>

            {/* AI analysis summary */}
            <div>
              <div className="section-card-head">
                <span className="section-icon"><IconBrain size={17} /></span>
            <div>
              <h3>AI Assessment</h3>
              <p className="section-sub">Model assessment summary</p>
            </div>
              </div>
              <table className="detail-table">
                <tbody>
                  <tr><td>Primary Prediction</td><td>{prediction.condition || '-'}</td></tr>
                  <tr>
                    <td>Confidence</td>
                    <td>
                      {prediction.confidence != null
                        ? <span className="badge badge-teal">{(prediction.confidence * 100).toFixed(1)}%</span>
                        : 'N/A'}
                    </td>
                  </tr>
                  <tr><td>Model</td><td>{prediction.model_name || '-'}</td></tr>
                  <tr>
                    <td>Predicted At</td>
                    <td>{prediction.predicted_at ? formatDateTime(prediction.predicted_at) : '-'}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>

          {/* Symptoms reported */}
          <div className="mt-24">
            <div className="section-card-head">
              <span className="section-icon"><IconStethoscope size={17} /></span>
              <div>
                <h3>Symptoms Reported</h3>
                <p className="section-sub">Your description and session context</p>
              </div>
            </div>
            <table className="detail-table">
              <tbody>
                <tr><td>Description</td><td>{assessment.symptom_text || '-'}</td></tr>
                <tr><td>Duration</td><td>{assessment.duration || 'Not specified'}</td></tr>
                <tr><td>Severity</td><td>{assessment.severity ? assessment.severity.charAt(0).toUpperCase() + assessment.severity.slice(1) : 'Not specified'}</td></tr>
              </tbody>
            </table>
          </div>

          {/* Symptoms identified by NLP */}
          <div className="mt-24">
            <div className="section-card-head">
              <span className="section-icon"><IconPulse size={17} /></span>
              <div>
                <h3>Symptoms Identified by NLP</h3>
                <p className="section-sub">Extracted by the natural-language processing module</p>
              </div>
            </div>
            {(assessment.extracted_symptoms || []).length > 0 ? (
              <div className="chip-container">
                {assessment.extracted_symptoms.map((symptom) => (
                  <span key={symptom} className="chip" style={{ textTransform: 'capitalize' }}>{symptom}</span>
                ))}
              </div>
            ) : (
              <p className="muted">No structured symptoms recorded.</p>
            )}
          </div>

          {/* Alternative predictions */}
          {prediction.alternatives?.length > 0 && (
            <div className="mt-24">
              <div className="section-card-head">
                <span className="section-icon"><IconLayers size={17} /></span>
              <div>
                <h3>Alternative Model Outputs</h3>
                <p className="section-sub">Other conditions the model considered</p>
              </div>
              </div>
              {prediction.alternatives.map((alt, index) => (
                <div key={alt.condition} className="alt-row">
                  <span className="alt-rank">{index + 1}</span>
                  <span className="alt-name">{alt.condition}</span>
                  <span className="alt-bar">
                    <span style={{ display: 'block', width: `${Math.min(alt.probability * 100, 100)}%` }} />
                  </span>
                  <span className="alt-pct">{(alt.probability * 100).toFixed(1)}%</span>
                </div>
              ))}
            </div>
          )}

          {/* Agent processing trail */}
          <div className="mt-24">
            <div className="section-card-head">
              <span className="section-icon"><IconPulse size={17} /></span>
              <div>
                <h3>AI Agent Processing Trail</h3>
                <p className="section-sub">The five-agent workflow that produced this assessment</p>
              </div>
            </div>
            <div className="agent-trail" style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
              {[
                'Interaction Agent',
                'Symptom Analysis Agent',
                'Preprocessing Agent',
                'Diagnosis Agent (ML)',
                'Recommendation Agent',
              ].map((agent, index) => (
                <span key={agent} className="badge badge-teal">
                  {index + 1}. {agent}
                </span>
              ))}
            </div>
          </div>

          {/* General recommendations */}
          <div className="mt-24">
            <div className="section-card-head">
              <span className="section-icon"><IconFileText size={17} /></span>
              <div>
                <h3>General Recommendations</h3>
                <p className="section-sub">General guidance — not a prescription</p>
              </div>
            </div>
            <ul style={{ margin: 0, paddingLeft: 20, color: 'var(--text-soft)', fontSize: 14 }}>
              <li style={{ marginBottom: 6 }}>
                Consult a qualified doctor to confirm or rule out {prediction.condition || 'this condition'}.
              </li>
              <li style={{ marginBottom: 6 }}>Monitor your symptoms and note any changes.</li>
              <li>Seek urgent care if symptoms suddenly worsen.</li>
            </ul>
          </div>

          {/* Disclaimer */}
          <div className="disclaimer mt-24" style={{ marginBottom: 0 }}>
            <span className="disclaimer-icon"><IconPulse size={16} /></span>
            <span>{content.disclaimer || 'MediMind provides an AI-based preliminary health assessment and is not a substitute for professional medical diagnosis, treatment, or emergency care.'}</span>
          </div>
        </div>
      </div>
    </>
  )
}
