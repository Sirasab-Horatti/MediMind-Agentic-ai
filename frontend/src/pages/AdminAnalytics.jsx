/**
 * MediMind 4.0 - System Analytics (/admin/analytics).
 *
 * Per-day activity charts rendered from REAL database series returned by
 * /admin/analytics. Empty platforms show honest zero-filled charts - no
 * fabricated numbers anywhere.
 */

import { useCallback, useEffect, useState } from 'react'
import Loading from '../components/Loading.jsx'
import { ErrorState } from '../components/States.jsx'
import { analyticsAPI, getErrorMessage } from '../services/api'
import { IconActivity } from '../components/Icons.jsx'

const SERIES = [
  { key: 'assessments', label: 'Assessments', color: 'var(--blue-600, #2f74e5)' },
  { key: 'predictions', label: 'AI Predictions', color: 'var(--teal-500, #14b8a6)' },
  { key: 'reports', label: 'Reports', color: '#8b5cf6' },
  { key: 'registrations', label: 'New Users', color: '#f59e0b' },
  { key: 'feedback', label: 'Feedback', color: '#ec4899' },
  { key: 'audit_events', label: 'Audit Events', color: '#64748b' },
]

function BarChart({ data, color, label }) {
  const max = Math.max(...data.map((d) => d.count), 1)
  const total = data.reduce((sum, d) => sum + d.count, 0)
  const nonEmpty = data.some((d) => d.count > 0)

  return (
    <div className="card">
      <div className="flex-between" style={{ marginBottom: 10 }}>
        <h3 style={{ margin: 0 }}>{label}</h3>
        <span className="small muted">{total} in window</span>
      </div>
      {nonEmpty ? (
        <div style={{ display: 'flex', alignItems: 'flex-end', gap: 2, height: 110 }}>
          {data.map((d) => (
            <div
              key={d.date}
              title={`${d.date}: ${d.count}`}
              style={{
                flex: 1,
                minWidth: 4,
                height: `${Math.max(3, (d.count / max) * 100)}%`,
                background: color,
                borderRadius: '4px 4px 2px 2px',
                opacity: 0.85,
              }}
            />
          ))}
        </div>
      ) : (
        <div className="history-empty">
          <span>No activity recorded in this window yet.</span>
        </div>
      )}
      <div className="flex-between small muted" style={{ marginTop: 6 }}>
        <span>{data[0]?.date || ''}</span>
        <span>{data[data.length - 1]?.date || ''}</span>
      </div>
    </div>
  )
}

export default function AdminAnalytics() {
  const [data, setData] = useState(null)
  const [days, setDays] = useState(30)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      setData(await analyticsAPI.overview(days))
    } catch (err) {
      setError(getErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }, [days])

  useEffect(() => { load() }, [load])

  if (loading && !data) return <Loading message="Computing analytics…" />
  if (error) return <ErrorState title="Could not load analytics" text={error} onRetry={load} />

  return (
    <>
      <div className="card" style={{ marginBottom: 18 }}>
        <div className="card-head">
          <div>
            <h2>System Analytics</h2>
            <p className="card-sub mb-0">
              Real per-day activity computed from database records. Nothing is simulated.
            </p>
          </div>
          <select
            className="input"
            style={{ maxWidth: 170 }}
            value={days}
            onChange={(e) => setDays(Number(e.target.value))}
            aria-label="Time window"
          >
            <option value={7}>Last 7 days</option>
            <option value={30}>Last 30 days</option>
            <option value={90}>Last 90 days</option>
          </select>
        </div>
      </div>

      <div className="grid-2">
        {SERIES.map(({ key, label, color }) => (
          <BarChart key={key} data={data?.[key] || []} color={color} label={label} />
        ))}
      </div>
    </>
  )
}
