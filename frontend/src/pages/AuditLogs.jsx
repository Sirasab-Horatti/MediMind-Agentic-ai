/**
 * MediMind 4.0 - Audit Log viewer (/admin/audit-logs).
 *
 * Security-relevant action trail with search, action / date / user filters
 * and pagination. Data comes from GET /admin/audit-logs (admin-only).
 * The backend never stores passwords or tokens in these logs.
 */

import { useCallback, useEffect, useState } from 'react'
import Loading from '../components/Loading.jsx'
import { EmptyState, ErrorState } from '../components/States.jsx'
import { adminAPI, getErrorMessage } from '../services/api'
import { IconLock, IconSearch } from '../components/Icons.jsx'

const ACTION_TONES = {
  login: 'badge badge-success',
  login_failed: 'badge badge-danger',
  logout: 'badge badge-muted',
  register: 'badge badge-teal',
  role_change: 'badge badge-warning',
  admin_action: 'badge badge-navy',
}

function formatTime(value) {
  if (!value) return '-'
  return new Date(value).toLocaleString(undefined, {
    day: 'numeric', month: 'short', year: 'numeric',
    hour: '2-digit', minute: '2-digit', second: '2-digit',
  })
}

export default function AuditLogs() {
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [search, setSearch] = useState('')
  const [action, setAction] = useState('')
  const [dateFrom, setDateFrom] = useState('')
  const [dateTo, setDateTo] = useState('')
  const [userId, setUserId] = useState('')
  const [page, setPage] = useState(0)
  const limit = 25

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const params = { skip: page * limit, limit }
      if (search.trim()) params.search = search.trim()
      if (action) params.action = action
      if (dateFrom) params.date_from = dateFrom
      if (dateTo) params.date_to = dateTo
      if (userId.trim()) params.user_id = userId.trim()
      setData(await adminAPI.auditLogs(params))
    } catch (err) {
      setError(getErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }, [page, search, action, dateFrom, dateTo, userId])

  useEffect(() => { load() }, [load])

  const logs = data?.logs || []
  const total = data?.total || 0
  const totalPages = Math.max(1, Math.ceil(total / limit))

  return (
    <>
      <div className="card" style={{ marginBottom: 18 }}>
        <div className="card-head">
          <div>
            <h2>Security Audit Trail</h2>
            <p className="card-sub mb-0">
              {total} event{total === 1 ? '' : 's'} recorded. Logs never contain passwords or tokens.
            </p>
          </div>
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(160px, 1fr))', gap: 10 }}>
          <div style={{ position: 'relative' }}>
            <span style={{ position: 'absolute', left: 12, top: 12, opacity: 0.5 }}><IconSearch size={16} /></span>
            <input
              className="input"
              style={{ paddingLeft: 38 }}
              placeholder="Search action / email / resource…"
              value={search}
              onChange={(e) => { setSearch(e.target.value); setPage(0) }}
            />
          </div>
          <select className="input" value={action} onChange={(e) => { setAction(e.target.value); setPage(0) }} aria-label="Filter by action">
            <option value="">All actions</option>
            {(data?.actions_available || []).map((a) => (
              <option key={a} value={a}>{a}</option>
            ))}
          </select>
          <input
            className="input"
            type="date"
            value={dateFrom}
            onChange={(e) => { setDateFrom(e.target.value); setPage(0) }}
            aria-label="From date"
          />
          <input
            className="input"
            type="date"
            value={dateTo}
            onChange={(e) => { setDateTo(e.target.value); setPage(0) }}
            aria-label="To date"
          />
          <input
            className="input"
            placeholder="User ID"
            value={userId}
            onChange={(e) => { setUserId(e.target.value); setPage(0) }}
            aria-label="Filter by user ID"
          />
        </div>
      </div>

      {error && <ErrorState title="Could not load audit logs" text={error} onRetry={load} />}
      {loading && !data && <Loading message="Loading audit trail…" />}

      {data && !loading && logs.length === 0 && (
        <div className="card">
          <EmptyState
            icon={IconLock}
            title="No audit events match"
            text="Adjust the filters or widen the date range."
          />
        </div>
      )}

      {data && logs.length > 0 && (
        <div className="card" style={{ padding: 0, overflow: 'hidden' }}>
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', minWidth: 860 }}>
              <thead>
                <tr style={{ textAlign: 'left', borderBottom: '1px solid var(--border)' }}>
                  <th style={th}>Time</th>
                  <th style={th}>Actor</th>
                  <th style={th}>Action</th>
                  <th style={th}>Resource</th>
                  <th style={th}>IP</th>
                  <th style={th}>Details</th>
                </tr>
              </thead>
              <tbody>
                {logs.map((entry) => (
                  <tr key={entry.id} style={{ borderBottom: '1px solid var(--border)' }}>
                    <td style={td} className="small">{formatTime(entry.timestamp)}</td>
                    <td style={td}>
                      <div style={{ fontWeight: 600 }}>{entry.user_email || '—'}</div>
                      <div className="small muted">{entry.user_role || (entry.user_id ? `user #${entry.user_id}` : 'anonymous')}</div>
                    </td>
                    <td style={td}>
                      <span className={ACTION_TONES[entry.action] || 'badge badge-muted'}>{entry.action}</span>
                    </td>
                    <td style={td} className="small">
                      {entry.resource_type ? `${entry.resource_type}${entry.resource_id ? ` #${entry.resource_id}` : ''}` : '—'}
                    </td>
                    <td style={td} className="small muted">{entry.ip_address || '—'}</td>
                    <td style={{ ...td, fontSize: 12, color: 'var(--text-soft)', maxWidth: 260 }}>
                      {entry.metadata ? JSON.stringify(entry.metadata) : '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {totalPages > 1 && (
            <div className="flex-between" style={{ padding: '12px 18px' }}>
              <button type="button" className="btn btn-secondary btn-sm" disabled={page === 0} onClick={() => setPage(page - 1)}>
                Previous
              </button>
              <span className="small muted">Page {page + 1} of {totalPages} · {total} events</span>
              <button type="button" className="btn btn-secondary btn-sm" disabled={page + 1 >= totalPages} onClick={() => setPage(page + 1)}>
                Next
              </button>
            </div>
          )}
        </div>
      )}
    </>
  )
}

const th = { padding: '12px 18px', fontSize: 12, textTransform: 'uppercase', letterSpacing: '0.04em', color: 'var(--text-soft)' }
const td = { padding: '11px 18px', verticalAlign: 'top' }
