/**
 * MediMind 4.0 - Admin User Management (/admin/users).
 *
 * Real user directory from GET /admin/users with search, role filter and
 * pagination. Role changes and deletion are admin-only operations the
 * backend audits.
 */

import { useCallback, useEffect, useState } from 'react'
import Loading from '../components/Loading.jsx'
import { EmptyState, ErrorState } from '../components/States.jsx'
import { adminAPI, getErrorMessage } from '../services/api'
import { IconSearch, IconUsers } from '../components/Icons.jsx'
import { useAuth } from '../context/AuthContext.jsx'

const ROLE_BADGES = {
  PATIENT: 'badge badge-muted',
  DOCTOR: 'badge badge-teal',
  ADMIN: 'badge badge-success',
}

function formatDate(value) {
  if (!value) return '-'
  return new Date(value).toLocaleDateString(undefined, {
    day: 'numeric', month: 'short', year: 'numeric',
  })
}

export default function AdminUsers() {
  const { user: me } = useAuth()
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [search, setSearch] = useState('')
  const [role, setRole] = useState('')
  const [page, setPage] = useState(0)
  const [busyId, setBusyId] = useState(null)
  const [notice, setNotice] = useState(null)
  const limit = 15

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const params = { skip: page * limit, limit }
      if (search.trim()) params.search = search.trim()
      if (role) params.role = role
      setData(await adminAPI.users(params))
    } catch (err) {
      setError(getErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }, [page, search, role])

  useEffect(() => { load() }, [load])

  async function changeRole(userId, newRole) {
    setBusyId(userId)
    setNotice(null)
    try {
      await adminAPI.changeRole(userId, newRole)
      setNotice(`Role updated to ${newRole}.`)
      await load()
    } catch (err) {
      setNotice(getErrorMessage(err))
    } finally {
      setBusyId(null)
    }
  }

  async function removeUser(userId, email) {
    if (!window.confirm(`Delete the account for ${email}? This permanently removes their data.`)) return
    setBusyId(userId)
    setNotice(null)
    try {
      await adminAPI.deleteUser(userId)
      setNotice(`Account ${email} deleted.`)
      await load()
    } catch (err) {
      setNotice(getErrorMessage(err))
    } finally {
      setBusyId(null)
    }
  }

  const users = data?.users || []
  const total = data?.total || 0
  const totalPages = Math.max(1, Math.ceil(total / limit))

  return (
    <>
      <div className="card" style={{ marginBottom: 18 }}>
        <div className="card-head">
          <div>
            <h2>User Management</h2>
            <p className="card-sub mb-0">{total} account{total === 1 ? '' : 's'} registered.</p>
          </div>
        </div>
        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
          <div style={{ position: 'relative', flex: '1 1 240px', maxWidth: 360 }}>
            <span style={{ position: 'absolute', left: 12, top: 12, opacity: 0.5 }}><IconSearch size={16} /></span>
            <input
              className="input"
              style={{ paddingLeft: 38 }}
              placeholder="Search name or email…"
              value={search}
              onChange={(e) => { setSearch(e.target.value); setPage(0) }}
            />
          </div>
          <select
            className="input"
            style={{ maxWidth: 180 }}
            value={role}
            onChange={(e) => { setRole(e.target.value); setPage(0) }}
            aria-label="Filter by role"
          >
            <option value="">All roles</option>
            <option value="PATIENT">Patients</option>
            <option value="DOCTOR">Doctors</option>
            <option value="ADMIN">Admins</option>
          </select>
        </div>
      </div>

      {notice && <div className="alert alert-success" style={{ marginBottom: 14 }}>{notice}</div>}
      {error && <ErrorState title="Could not load users" text={error} onRetry={load} />}
      {loading && !data && <Loading message="Loading users…" />}

      {data && !loading && users.length === 0 && (
        <div className="card">
          <EmptyState
            icon={IconUsers}
            title="No accounts match"
            text="Try a different search term or role filter."
          />
        </div>
      )}

      {data && users.length > 0 && (
        <div className="card" style={{ padding: 0, overflow: 'hidden' }}>
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', minWidth: 720 }}>
              <thead>
                <tr style={{ textAlign: 'left', borderBottom: '1px solid var(--border)' }}>
                  <th style={th}>User</th>
                  <th style={th}>Role</th>
                  <th style={th}>Assessments</th>
                  <th style={th}>Joined</th>
                  <th style={{ ...th, textAlign: 'right' }}>Actions</th>
                </tr>
              </thead>
              <tbody>
                {users.map((u) => (
                  <tr key={u.id} style={{ borderBottom: '1px solid var(--border)' }}>
                    <td style={td}>
                      <div style={{ fontWeight: 650 }}>{u.name}{me?.id === u.id && <span className="muted small"> (you)</span>}</div>
                      <div className="small muted">{u.email}</div>
                    </td>
                    <td style={td}>
                      <span className={ROLE_BADGES[u.role] || 'badge badge-muted'}>{u.role}</span>
                    </td>
                    <td style={td}>{u.assessment_count ?? 0}</td>
                    <td style={td} className="small muted">{formatDate(u.created_at)}</td>
                    <td style={{ ...td, textAlign: 'right', whiteSpace: 'nowrap' }}>
                      <select
                        className="input btn-sm"
                        style={{ padding: '6px 10px', maxWidth: 130, display: 'inline-block' }}
                        value={u.role}
                        disabled={busyId === u.id || u.id === me?.id}
                        onChange={(e) => changeRole(u.id, e.target.value)}
                        aria-label={`Role for ${u.name}`}
                      >
                        <option value="PATIENT">PATIENT</option>
                        <option value="DOCTOR">DOCTOR</option>
                        <option value="ADMIN">ADMIN</option>
                      </select>
                      <button
                        type="button"
                        className="btn btn-danger btn-sm"
                        style={{ marginLeft: 8 }}
                        disabled={busyId === u.id || u.id === me?.id}
                        onClick={() => removeUser(u.id, u.email)}
                      >
                        Delete
                      </button>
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
              <span className="small muted">Page {page + 1} of {totalPages}</span>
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
const td = { padding: '12px 18px', verticalAlign: 'middle' }
