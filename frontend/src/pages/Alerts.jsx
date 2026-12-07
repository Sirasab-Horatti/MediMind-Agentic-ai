/**
 * MediMind 4.0 - Health Alerts (/alerts).
 *
 * The patient's own alerts raised by the monitoring agent, emergency
 * red-flag detection and the review workflow. Emergency alerts always
 * display clear professional-care instructions (never treatment advice).
 */

import { useCallback, useEffect, useState } from 'react'
import Loading from '../components/Loading.jsx'
import { EmptyState, ErrorState } from '../components/States.jsx'
import { alertsAPI, getErrorMessage } from '../services/api'
import { IconAlertTriangle, IconBell } from '../components/Icons.jsx'

const SEVERITY_BADGES = {
  critical: 'badge badge-danger',
  high: 'badge badge-danger',
  medium: 'badge badge-warning',
  low: 'badge badge-muted',
}

const STATUS_BADGES = {
  UNREAD: 'badge badge-teal',
  READ: 'badge badge-muted',
  ACKNOWLEDGED: 'badge badge-navy',
  RESOLVED: 'badge badge-success',
}

const TYPE_LABELS = {
  emergency: 'Emergency',
  abnormal: 'Abnormal observation',
  follow_up: 'Follow-up reminder',
  assessment_review: 'Assessment review',
  monitoring_concern: 'Monitoring concern',
  system: 'System notification',
}

function fmt(value) {
  if (!value) return ''
  return new Date(value).toLocaleString(undefined, {
    day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit',
  })
}

export default function Alerts() {
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [statusFilter, setStatusFilter] = useState('')
  const [busyId, setBusyId] = useState(null)

  const load = useCallback(async () => {
    setError(null)
    try {
      const params = {}
      if (statusFilter) params.alert_status = statusFilter
      setData(await alertsAPI.mine(params))
    } catch (err) {
      setError(getErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }, [statusFilter])

  useEffect(() => { load() }, [load])

  async function transition(id, action) {
    setBusyId(id)
    try {
      await alertsAPI[action](id)
      await load()
    } catch (err) {
      setError(getErrorMessage(err))
    } finally {
      setBusyId(null)
    }
  }

  if (loading && !data) return <Loading message="Loading your alerts…" />
  if (error && !data) return <ErrorState title="Could not load alerts" text={error} onRetry={load} />

  const alerts = data?.alerts || []
  const unread = alerts.filter((a) => a.status === 'UNREAD').length

  return (
    <>
      <div className="card" style={{ marginBottom: 18 }}>
        <div className="card-head">
          <div>
            <h2>Health Alerts</h2>
            <p className="card-sub mb-0">
              {data?.total ?? 0} alert(s) · {unread} unread. Raised by the monitoring agent and
              assessment workflow — never a diagnosis.
            </p>
          </div>
          <select
            className="input"
            style={{ maxWidth: 180 }}
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            aria-label="Filter by status"
          >
            <option value="">All statuses</option>
            <option value="UNREAD">Unread</option>
            <option value="READ">Read</option>
            <option value="ACKNOWLEDGED">Acknowledged</option>
            <option value="RESOLVED">Resolved</option>
          </select>
        </div>
      </div>

      {alerts.length === 0 ? (
        <div className="card">
          <EmptyState
            icon={IconBell}
            title="No alerts"
            text="You have no alerts with this filter. Alerts appear when a monitoring observation needs attention or a follow-up is due."
          />
        </div>
      ) : (
        alerts.map((alert) => (
          <div key={alert.id} className={`card${alert.severity === 'critical' ? ' emergency-banner' : ''}`} style={{ marginBottom: 12, padding: 16 }}>
            <div className="flex-between" style={{ marginBottom: 6 }}>
              <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                <span className={SEVERITY_BADGES[alert.severity] || 'badge badge-muted'}>{alert.severity}</span>
                <span className="badge badge-muted">{TYPE_LABELS[alert.alert_type] || alert.alert_type}</span>
                <span className={STATUS_BADGES[alert.status] || 'badge badge-muted'}>{alert.status}</span>
              </div>
              <span className="small muted">{fmt(alert.created_at)}</span>
            </div>

            <div style={{ display: 'flex', gap: 10 }}>
              {alert.alert_type === 'emergency' && <IconAlertTriangle size={20} style={{ color: '#dc2626', flexShrink: 0, marginTop: 2 }} />}
              <div>
                <strong>{alert.title}</strong>
                <p className="small" style={{ margin: '4px 0 8px' }}>{alert.message}</p>
                <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                  {alert.status === 'UNREAD' && (
                    <button type="button" className="btn btn-ghost btn-sm" disabled={busyId === alert.id} onClick={() => transition(alert.id, 'markRead')}>
                      Mark read
                    </button>
                  )}
                  {(alert.status === 'UNREAD' || alert.status === 'READ') && (
                    <button type="button" className="btn btn-secondary btn-sm" disabled={busyId === alert.id} onClick={() => transition(alert.id, 'acknowledge')}>
                      Acknowledge
                    </button>
                  )}
                  {alert.status !== 'RESOLVED' && (
                    <button type="button" className="btn btn-primary btn-sm" disabled={busyId === alert.id} onClick={() => transition(alert.id, 'resolve')}>
                      Mark resolved
                    </button>
                  )}
                </div>
              </div>
            </div>
          </div>
        ))
      )}
    </>
  )
}
