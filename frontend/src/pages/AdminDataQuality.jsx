/**
 * MediMind 8.0 - Admin Data Quality (/admin/data-quality, §46).
 *
 * Aggregate clinical data-quality status: report/observation/measurement
 * counts, extraction failures, duplicates, unmapped parameters and review
 * warnings. Metadata only - no patient content.
 */

import { useEffect, useState } from 'react'
import api, { getErrorMessage } from '../services/api'
import { ErrorState, LoadingState } from '../components/States.jsx'
import { IconRefresh } from '../components/Icons.jsx'

function Stat({ label, value, tone }) {
  return (
    <div className="card" style={{ padding: 16, flex: '1 1 150px' }}>
      <span className="small muted">{label}</span>
      <div style={{ fontSize: 26, fontWeight: 700, color: tone || 'var(--text)' }}>{value}</div>
    </div>
  )
}

const STATUS_TONE = {
  HEALTHY: '#047857',
  REVIEW_RECOMMENDED: '#b45309',
  NEEDS_ATTENTION: '#b91c1c',
}

export default function AdminDataQuality() {
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  const load = () => {
    setLoading(true)
    setError(null)
    api.get('/admin/data-quality')
      .then((r) => setData(r.data))
      .catch((err) => setError(getErrorMessage(err)))
      .finally(() => setLoading(false))
  }

  useEffect(load, [])

  if (loading) return <LoadingState label="Running data quality checks…" />
  if (error) return <ErrorState title="Could not load data quality" text={error} onRetry={load} />

  const totals = data?.totals || {}

  return (
    <>
      <p className="page-intro">
        Aggregate quality of the structured clinical data layer. MediMind flags
        questionable records for review — it never silently alters clinical values.
      </p>

      <div className="card" style={{ padding: 20, marginBottom: 18 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
          <h3 style={{ fontSize: 17, margin: 0, flex: 1 }}>
            Data quality status:{' '}
            <span style={{ color: STATUS_TONE[data?.status] || 'inherit' }}>{data?.status}</span>
          </h3>
          <button type="button" className="btn btn-secondary btn-sm" onClick={load}>
            <IconRefresh size={14} />
            Re-run checks
          </button>
        </div>
        <p className="small muted" style={{ margin: '8px 0 0' }}>
          {data?.warning_count} warning(s) · generated {new Date(data?.generated_at).toLocaleString()}
        </p>
      </div>

      <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', marginBottom: 18 }}>
        <Stat label="Reports" value={totals.reports ?? 0} />
        <Stat label="Structured" value={totals.structured_reports ?? 0} tone="#047857" />
        <Stat label="Failed extraction" value={totals.failed_extraction ?? 0} tone="#b91c1c" />
        <Stat label="Soft-deleted" value={totals.soft_deleted_reports ?? 0} />
        <Stat label="Observations" value={totals.observations ?? 0} />
        <Stat label="Measurements" value={totals.measurements ?? 0} />
        <Stat label="Monitoring linked" value={totals.monitoring_linked_measurements ?? 0} />
        <Stat label="Unmapped parameters" value={totals.unmapped_parameters ?? 0} tone={totals.unmapped_parameters ? '#b45309' : undefined} />
      </div>

      {(data?.warnings || []).length > 0 ? (
        <div className="card" style={{ padding: 20 }}>
          <h3 style={{ fontSize: 17, marginTop: 0 }}>Warnings</h3>
          <ul className="small" style={{ margin: '8px 0 0', paddingLeft: 18 }}>
            {data.warnings.map((warning, index) => (
              <li key={index}>
                <strong>{warning.kind}</strong>{' '}
                <span className={warning.severity === 'error' ? '' : 'muted'}>
                  ({warning.severity})
                </span>{' '}
                — {warning.detail}
              </li>
            ))}
          </ul>
        </div>
      ) : (
        <div className="card" style={{ padding: 20 }}>
          <p className="small muted" style={{ margin: 0 }}>
            No warnings — all checks passed.
          </p>
        </div>
      )}

      {(totals.unmapped_parameter_codes || []).length > 0 && (
        <div className="card mt-24" style={{ padding: 20 }}>
          <h3 style={{ fontSize: 17, marginTop: 0 }}>Unmapped parameter codes</h3>
          <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 8 }}>
            {totals.unmapped_parameter_codes.map((code) => (
              <span key={code} className="badge">{code}</span>
            ))}
          </div>
        </div>
      )}
    </>
  )
}
