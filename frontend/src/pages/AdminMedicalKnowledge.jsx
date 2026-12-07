/**
 * MediMind 7.0 - Admin Medical Knowledge (/admin/medical-knowledge, §15).
 *
 * Registry of curated knowledge sources: specialties, versions, status,
 * last update. Admins can activate/deactivate sources and register new
 * source metadata. Patients can never modify sources (server-enforced).
 */

import { useEffect, useState } from 'react'
import { adminAPI, aiAPI, getErrorMessage } from '../services/api'
import { ErrorState, LoadingState } from '../components/States.jsx'

export default function AdminMedicalKnowledge() {
  const [data, setData] = useState(null)
  const [stats, setStats] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [busyKey, setBusyKey] = useState(null)

  const load = () => {
    setLoading(true)
    setError(null)
    Promise.all([aiAPI.adminSources(), aiAPI.knowledgeStats()])
      .then(([sources, stats]) => {
        setData(sources.sources || [])
        setStats(stats)
      })
      .catch((err) => setError(getErrorMessage(err)))
      .finally(() => setLoading(false))
  }

  useEffect(load, [])

  const toggle = async (source) => {
    setBusyKey(source.source_key)
    try {
      const next = source.status === 'ACTIVE' ? 'INACTIVE' : 'ACTIVE'
      await aiAPI.setSourceStatus(source.source_key, next)
      load()
    } catch (err) {
      setError(getErrorMessage(err))
    } finally {
      setBusyKey(null)
    }
  }

  if (loading) return <LoadingState label="Loading knowledge sources…" />
  if (error && !data) return <ErrorState title="Could not load knowledge sources" text={error} onRetry={load} />

  return (
    <>
      <p className="page-intro">
        Curated medical knowledge sources used for evidence-grounded answers. Only
        ACTIVE sources can be cited by the assistant; content is authored from the
        cited documents — never web-scraped.
      </p>

      {stats && (
        <div className="card" style={{ padding: 18, marginBottom: 18 }}>
          <strong>Knowledge index:</strong> {stats.sources} sources · {stats.chunks} chunks ·{' '}
          {stats.topics} education topics · retriever: {stats.retriever}
        </div>
      )}

      {error && <div className="alert alert-danger">{error}</div>}

      <div className="card" style={{ padding: 0, overflowX: 'auto' }}>
        <table className="table" style={{ width: '100%', fontSize: 14 }}>
          <thead>
            <tr>
              <th>Source</th><th>Organization</th><th>Version</th><th>Specialty</th>
              <th>Status</th><th>Updated</th><th></th>
            </tr>
          </thead>
          <tbody>
            {(data || []).map((source) => (
              <tr key={source.source_key}>
                <td>
                  <strong>{source.source_name}</strong>
                  <div className="small muted">{source.title}</div>
                  {source.url && (
                    <a className="small" href={source.url} target="_blank" rel="noreferrer">[reference]</a>
                  )}
                </td>
                <td className="small">{source.organization}</td>
                <td className="small">{source.version || '—'}</td>
                <td><span className="badge">{source.specialty}</span></td>
                <td>
                  <span className={`badge ${source.status === 'ACTIVE' ? 'badge-teal' : ''}`}>
                    {source.status}
                  </span>
                </td>
                <td className="small muted">
                  {source.updated_at ? new Date(source.updated_at).toLocaleDateString() : '—'}
                </td>
                <td>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    disabled={busyKey === source.source_key}
                    onClick={() => toggle(source)}
                  >
                    {source.status === 'ACTIVE' ? 'Deactivate' : 'Activate'}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  )
}
