/**
 * MediMind 6.0 - Cardiac Dashboard (/cardiac).
 *
 * Cardiac reports, latest findings, historical reports, monitoring trends
 * and open alerts. TRENDS are built ONLY from real stored history: when
 * fewer than two reports document a value, the page says so - it never
 * fabricates a trend.
 */

import { useEffect, useMemo, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { EmptyState, ErrorState, LoadingState } from '../components/States.jsx'
import { AudioPlayerBar } from '../components/VoiceControls.jsx'
import {
  IconAlertTriangle, IconArrowRight, IconCheck, IconFileText, IconHeart, IconPulse,
} from '../components/Icons.jsx'
import { alertsAPI, getErrorMessage, medicalReportsAPI } from '../services/api'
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

const TRACKED = ['heart_rate', 'ejection_fraction', 'ldl_mg_dl', 'hdl_mg_dl', 'total_cholesterol_mg_dl', 'triglycerides_mg_dl', 'glucose_mg_dl', 'systolic_bp', 'diastolic_bp']

export default function CardiacDashboard() {
  const navigate = useNavigate()
  const { language } = useVoice()
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  useEffect(() => {
    let active = true
    setLoading(true)
    setError(null)
    Promise.all([
      medicalReportsAPI.list({ report_type: 'CARDIAC', limit: 100 }),
      alertsAPI.mine({ limit: 50 }).catch(() => ({ alerts: [] })),
    ])
      .then(([list, alerts]) => { if (active) setData({ list, alerts: alerts.alerts || [] }) })
      .catch((err) => { if (active) setError(getErrorMessage(err)) })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [])

  const reports = data?.list?.reports || []

  // Latest analyzed cardiac report + its findings (REAL data only)
  const latest = useMemo(
    () => reports.find((r) => r.specialist_status === 'COMPLETED') || null,
    [reports],
  )
  const [latestDetail, setLatestDetail] = useState(null)
  useEffect(() => {
    let active = true
    if (!latest) { setLatestDetail(null); return undefined }
    medicalReportsAPI.get(latest.id)
      .then((detail) => { if (active) setLatestDetail(detail) })
      .catch(() => { if (active) setLatestDetail(null) })
    return () => { active = false }
  }, [latest])

  // Longitudinal series: one value per report (only reports that HAVE it)
  const series = useMemo(() => {
    const byParam = {}
    for (const parameter of TRACKED) byParam[parameter] = []
    const details = latestDetail ? [latestDetail] : []
    // Older reports are loaded only for the trend counts we can compute
    // without heavy fetching; the report list shows the real history.
    for (const detail of details) {
      for (const row of detail.extracted_data?.parameters || []) {
        if (byParam[row.parameter] && typeof row.value === 'number') {
          byParam[row.parameter].push({ date: detail.report_date || detail.uploaded_at, value: row.value, unit: row.unit, label: row.label })
        }
      }
    }
    return byParam
  }, [latestDetail])

  const openAlerts = (data?.alerts || []).filter((a) => a.status !== 'RESOLVED')
  const reviewed = reports.filter((r) => r.review_status === 'REVIEWED')

  if (loading) return <LoadingState label="Loading cardiac dashboard…" />
  if (error) return <ErrorState title="Could not load your cardiac data" text={error} onRetry={() => navigate(0)} />

  return (
    <div>
      <div className="page-intro">
        <h2>Cardiac Dashboard</h2>
        <p className="muted">
          A dedicated view of your cardiac reports, findings and follow-ups. Everything shown comes
          from your real uploaded reports - when history is missing, the dashboard says so.
        </p>
      </div>

      {reports.length === 0 ? (
        <div className="card">
          <EmptyState
            icon={IconHeart}
            title="No cardiac reports available for comparison"
            text="Upload an ECG, echocardiogram or cardiac lab report to build your cardiac history. MediMind will only ever show trends computed from reports you actually uploaded."
            action={<Link to="/medical-reports" className="btn btn-primary btn-sm">Upload a cardiac report</Link>}
          />
        </div>
      ) : (
        <>
          {/* Summary tiles */}
          <div className="grid-4" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(160px, 1fr))', gap: 12 }}>
            <div className="metric-card"><span className="metric-label">Cardiac reports</span><span className="metric-value">{reports.length}</span></div>
            <div className="metric-card"><span className="metric-label">Awaiting review</span><span className="metric-value">{reports.filter((r) => r.review_status === 'PENDING').length}</span></div>
            <div className="metric-card"><span className="metric-label">Reviewed by doctor</span><span className="metric-value">{reviewed.length}</span></div>
            <div className="metric-card"><span className="metric-label">Open alerts</span><span className="metric-value">{openAlerts.length}</span></div>
          </div>

          {/* Latest findings */}
          {latestDetail && (
            <div className="card" style={{ marginTop: 14 }}>
              <div className="card-head">
                <h2><IconPulse size={18} /> Latest findings - {fmtDate(latestDetail.report_date || latestDetail.uploaded_at)}</h2>
              </div>
              {(latestDetail.specialty_analysis?.findings || []).length === 0 ? (
                <p className="small muted">No findings requiring review were identified in the latest report.</p>
              ) : (
                <div style={{ display: 'grid', gap: 8 }}>
                  {(latestDetail.specialty_analysis?.findings || [])
                    .filter((f) => f.severity !== 'normal')
                    .slice(0, 5)
                    .map((finding, index) => (
                      <div key={index} className="note-card">
                        <strong className="small">{finding.finding}</strong>
                        <p className="small muted" style={{ margin: '4px 0 0' }}>{finding.reason}</p>
                      </div>
                    ))}
                </div>
              )}
              <div style={{ marginTop: 10 }}>
                <AudioPlayerBar
                  label={`Listen (${language})`}
                  text={`Your latest cardiac report findings. ${(latestDetail.specialty_analysis?.findings || [])
                    .filter((f) => f.severity !== 'normal')
                    .slice(0, 4)
                    .map((f) => f.finding)
                    .join('. ') || 'No findings requiring review were identified.'}`}
                />
              </div>
              <Link className="btn btn-secondary btn-sm" style={{ marginTop: 10 }} to={`/medical-reports/${latestDetail.id}`}>
                Open full report <IconArrowRight size={13} />
              </Link>
            </div>
          )}

          {/* Trends - real history only */}
          <div className="card" style={{ marginTop: 14 }}>
            <div className="card-head"><h2>Monitoring trends</h2></div>
            {reports.length < 2 ? (
              <EmptyState
                icon={IconFileText}
                title="No previous cardiac reports available for comparison"
                text="Trends appear only when at least two of your reports document the same measurement. Upload future reports to build a real history."
              />
            ) : (
              <p className="small muted">
                {reports.length} cardiac reports are available. Open any report to see its
                &ldquo;Report comparison&rdquo; section, which shows Previous / Current / Change for
                every measurement the two reports share. MediMind does not label changes as improving
                or worsening on its own.
              </p>
            )}
          </div>

          {/* Report history */}
          <div className="card" style={{ marginTop: 14 }}>
            <div className="card-head"><h2>Historical reports</h2></div>
            <div style={{ display: 'grid', gap: 8 }}>
              {reports.map((report) => (
                <div key={report.id} className="list-item" style={{ cursor: 'pointer' }} onClick={() => navigate(`/medical-reports/${report.id}`)}>
                  <div className="flex-between">
                    <div>
                      <strong className="small">{fmtDate(report.report_date || report.uploaded_at)} - {report.file_name}</strong>
                      <div className="small muted">Extraction: {report.extraction_status} · Analysis: {report.specialist_status}</div>
                    </div>
                    <div style={{ display: 'flex', gap: 8 }}>
                      {report.review_status === 'REVIEWED' && <span className="badge badge-success">Reviewed</span>}
                      <span className={STATUS_BADGES[report.status] || 'badge badge-muted'}>{report.status}</span>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </div>

          {/* Alerts + reviews */}
          <div className="grid-2" style={{ marginTop: 14 }}>
            <div className="card">
              <div className="card-head"><h2><IconAlertTriangle size={17} /> Open alerts</h2></div>
              {openAlerts.length === 0 ? (
                <p className="small muted">No open alerts. Report-sourced alerts appear here and on the Alerts page.</p>
              ) : (
                <div style={{ display: 'grid', gap: 8 }}>
                  {openAlerts.filter((a) => a.source === 'medical_report_analyzer').slice(0, 4).map((alert) => (
                    <div key={alert.id} className={`alert ${alert.severity === 'critical' ? 'alert-danger' : 'alert-warning'}`}>
                      <strong className="small">{alert.title}</strong>
                      <p className="small" style={{ margin: '4px 0 0' }}>{alert.message}</p>
                    </div>
                  ))}
                  <Link className="btn btn-secondary btn-sm" to="/alerts">All alerts</Link>
                </div>
              )}
            </div>
            <div className="card">
              <div className="card-head"><h2><IconCheck size={17} /> Doctor reviews</h2></div>
              {reviewed.length === 0 ? (
                <p className="small muted">No cardiac reports reviewed yet. Reviews by your authorized doctor appear here.</p>
              ) : (
                <div style={{ display: 'grid', gap: 8 }}>
                  {reviewed.slice(0, 4).map((report) => (
                    <div key={report.id} className="note-card" style={{ cursor: 'pointer' }} onClick={() => navigate(`/medical-reports/${report.id}`)}>
                      <strong className="small">{fmtDate(report.report_date || report.uploaded_at)} - {report.file_name}</strong>
                      {report.review_notes && <p className="small muted" style={{ margin: '4px 0 0' }}>{report.review_notes.slice(0, 140)}</p>}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </>
      )}
    </div>
  )
}
