/**
 * MediMind 6.5 - Admin AI Health dashboard (/admin/ai-health).
 *
 * Aggregate operational metrics for the AI gateway: availability,
 * request outcome counts, fallback usage, latencies, circuit-breaker
 * state and recent error categories.
 *
 * Privacy: NO message content, NO patient data, NO provider keys -
 * only counts, categories and timestamps (same policy as voice
 * analytics). The failure-simulation switch is reported only as an
 * on/off boolean, never its value.
 */

import { useEffect, useState } from 'react'
import { adminAPI, getErrorMessage } from '../services/api'
import { EmptyState, ErrorState, LoadingState } from '../components/States.jsx'
import { AIStatusBadge } from '../components/AIStatus.jsx'
import {
  IconActivity,
  IconBot,
  IconRefresh,
} from '../components/Icons.jsx'

function StatCard({ label, value, tone }) {
  return (
    <div className="card" style={{ padding: 16, flex: '1 1 150px' }}>
      <span className="small muted">{label}</span>
      <div style={{ fontSize: 26, fontWeight: 700, color: tone || 'var(--text)' }}>{value}</div>
    </div>
  )
}

export default function AdminAIHealth() {
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  const load = () => {
    setLoading(true)
    setError(null)
    adminAPI
      .aiHealth()
      .then(setData)
      .catch((err) => setError(getErrorMessage(err)))
      .finally(() => setLoading(false))
  }

  useEffect(load, [])

  const availability = data?.availability
  const stats = availability?.stats || {}
  const breaker = availability?.breaker_state || 'CLOSED'
  const byKind = data?.by_kind || {}

  return (
    <>
      <p className="page-intro">
        Operational health of the AI gateway: availability, fallback usage and failure
        categories. This page never shows message content or provider credentials.
      </p>

      {loading && <LoadingState label="Loading AI health metrics…" />}

      {error && (
        <ErrorState title="Could not load AI health metrics" text={error} onRetry={load} />
      )}

      {!loading && !error && !availability && (
        <EmptyState title="No AI telemetry yet" text="Metrics appear once the assistant is used." />
      )}

      {!loading && !error && availability && (
        <>
          <div className="card" style={{ padding: 20, marginBottom: 18 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
              <span className="section-icon"><IconActivity size={18} /></span>
              <h3 style={{ fontSize: 17, margin: 0, flex: 1 }}>AI gateway availability</h3>
              <button type="button" className="btn btn-secondary btn-sm" onClick={load}>
                <IconRefresh size={14} />
                Refresh
              </button>
            </div>
            <div style={{ marginTop: 12, display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
              <AIStatusBadge
                status={String(availability.status || 'AVAILABLE').toLowerCase()}
                detail={availability}
              />
            </div>
            <div className="small muted" style={{ marginTop: 10 }}>
              Provider: <strong>{availability.provider}</strong> · Primary provider configured:{' '}
              <strong>{availability.primary_configured ? 'yes' : 'no (local engines)'}</strong> ·
              Circuit breaker: <strong>{breaker}</strong> · Fallback available:{' '}
              <strong>{availability.fallback_available ? 'yes' : 'no'}</strong>
            </div>
          </div>

          <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', marginBottom: 18 }}>
            <StatCard label="Total operations" value={stats.total_requests ?? 0} />
            <StatCard label="Successful" value={stats.successful ?? 0} tone="var(--teal-600, #0d9488)" />
            <StatCard label="Fallback used" value={stats.fallback_used ?? 0} tone="#d97706" />
            <StatCard label="Failed" value={stats.failed ?? 0} tone="#dc2626" />
            <StatCard label="Timeouts" value={stats.timeouts ?? 0} tone="#dc2626" />
            <StatCard
              label="Avg response"
              value={stats.avg_response_ms != null ? `${stats.avg_response_ms} ms` : '—'}
            />
          </div>

          <div className="card" style={{ padding: 20, marginBottom: 18 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
              <span className="section-icon"><IconBot size={18} /></span>
              <h3 style={{ fontSize: 17, margin: 0 }}>Timeline</h3>
            </div>
            <div className="small" style={{ marginTop: 10 }}>
              Last successful operation: <strong>{stats.last_success || '—'}</strong>
              <br />
              Last failed operation: <strong>{stats.last_failure || '—'}</strong>
            </div>
          </div>

          {Object.keys(byKind).length > 0 && (
            <div className="card mt-24" style={{ padding: 20 }}>
              <h3 style={{ fontSize: 17, marginTop: 0 }}>Operations by type</h3>
              <div style={{ overflowX: 'auto' }}>
                <table className="table" style={{ width: '100%', fontSize: 14 }}>
                  <thead>
                    <tr>
                      <th>Type</th><th>Total</th><th>Success</th><th>Fallback</th><th>Failed</th><th>Avg latency</th>
                    </tr>
                  </thead>
                  <tbody>
                    {Object.entries(byKind).map(([kind, row]) => (
                      <tr key={kind}>
                        <td>{kind}</td>
                        <td>{row.total}</td>
                        <td>{row.success}</td>
                        <td>{row.fallback}</td>
                        <td>{row.failed}</td>
                        <td>{row.avg_latency_ms != null ? `${row.avg_latency_ms} ms` : '—'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {data?.recent_errors?.length > 0 && (
            <div className="card mt-24" style={{ padding: 20 }}>
              <h3 style={{ fontSize: 17, marginTop: 0 }}>Recent error categories</h3>
              <ul className="small" style={{ margin: '8px 0 0', paddingLeft: 18 }}>
                {data.recent_errors.map((entry, index) => (
                  <li key={index}>
                    {entry.at || '—'} · {entry.kind} · {entry.provider} ·{' '}
                    <strong>{entry.error_category}</strong> ({entry.latency_ms} ms)
                  </li>
                ))}
              </ul>
            </div>
          )}

          {data?.error_taxonomy && (
            <div className="card mt-24" style={{ padding: 20 }}>
              <h3 style={{ fontSize: 17, marginTop: 0 }}>Error taxonomy → user-facing wording</h3>
              <div style={{ overflowX: 'auto' }}>
                <table className="table" style={{ width: '100%', fontSize: 14 }}>
                  <thead>
                    <tr><th>Category</th><th>Message shown to users</th></tr>
                  </thead>
                  <tbody>
                    {Object.entries(data.error_taxonomy).map(([category, message]) => (
                      <tr key={category}>
                        <td>{category}</td>
                        <td>{message}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {data?.failure_simulation && (
                <p className="small muted" style={{ marginTop: 10 }}>
                  Dev failure simulation:{' '}
                  <strong>{data.failure_simulation.enabled_in_this_environment ? 'ENABLED' : 'disabled'}</strong>{' '}
                  (never available in production).
                </p>
              )}
            </div>
          )}
        </>
      )}
    </>
  )
}
