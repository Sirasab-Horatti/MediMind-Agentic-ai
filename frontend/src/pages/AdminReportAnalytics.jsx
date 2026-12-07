/**
 * MediMind 6.0 - Admin: Medical Report Analytics (/admin/report-analytics).
 *
 * AGGREGATE system metrics only: counts by report type, status, file
 * type, analysis success/failure and processing time. Raw patient report
 * content is never exposed here (backend enforces the same shape).
 */

import { useEffect, useState } from 'react'
import { EmptyState, ErrorState, LoadingState } from '../components/States.jsx'
import { getErrorMessage, medicalReportsAPI } from '../services/api'
import { IconActivity, IconFileText } from '../components/Icons.jsx'

function StatRow({ title, entries, format }) {
  const total = Object.values(entries || {}).reduce((sum, value) => sum + value, 0)
  return (
    <div className="note-card">
      <strong className="small">{title} {total ? `(${total})` : ''}</strong>
      {total === 0 ? (
        <p className="small muted" style={{ margin: '4px 0 0' }}>No data yet.</p>
      ) : (
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginTop: 6 }}>
          {Object.entries(entries || {}).map(([key, value]) => (
            <span key={key} className="chip" style={{ cursor: 'default' }}>
              {format ? format(key) : key}: <strong>{value}</strong>
            </span>
          ))}
        </div>
      )}
    </div>
  )
}

export default function AdminReportAnalytics() {
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  useEffect(() => {
    let active = true
    medicalReportsAPI.adminAnalytics()
      .then((d) => { if (active) setData(d) })
      .catch((err) => { if (active) setError(getErrorMessage(err)) })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [])

  if (loading) return <LoadingState label="Loading report analytics…" />
  if (error) return <ErrorState title="Could not load report analytics" text={error} onRetry={() => window.location.reload()} />

  return (
    <div>
      <div className="page-intro">
        <h2>Medical Report Analytics</h2>
        <p className="muted">
          Aggregate, system-level metrics for the specialized report pipeline. Patient report
          content is never shown in analytics - only counts, types and processing outcomes.
        </p>
      </div>

      {!data || data.total_reports === 0 ? (
        <div className="card">
          <EmptyState
            icon={IconFileText}
            title="No medical reports uploaded yet"
            text="Once patients upload reports, aggregate usage and success metrics appear here."
          />
        </div>
      ) : (
        <>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: 12 }}>
            <div className="metric-card">
              <span className="metric-label">Total reports</span>
              <span className="metric-value">{data.total_reports}</span>
            </div>
            <div className="metric-card">
              <span className="metric-label">Reviewed by doctors</span>
              <span className="metric-value">{data.reviewed_count}</span>
            </div>
            <div className="metric-card">
              <span className="metric-label">Avg processing time</span>
              <span className="metric-value">
                {data.average_processing_ms != null ? `${(data.average_processing_ms / 1000).toFixed(2)}s` : '-'}
              </span>
            </div>
          </div>

          <div style={{ display: 'grid', gap: 10, marginTop: 14 }}>
            <StatRow title="By specialty (report type)" entries={data.by_report_type} />
            <StatRow title="By lifecycle status" entries={data.by_status} />
            <StatRow
              title="Specialized analysis outcomes"
              entries={data.by_specialist_status}
            />
            <StatRow title="By document format" entries={data.by_file_type} />
          </div>

          <p className="small muted" style={{ marginTop: 12 }}>
            <IconActivity size={13} /> These metrics are computed from real records. Success/failure
            means the pipeline's extraction and specialist stages completed, not any clinical outcome.
          </p>
        </>
      )}
    </div>
  )
}
