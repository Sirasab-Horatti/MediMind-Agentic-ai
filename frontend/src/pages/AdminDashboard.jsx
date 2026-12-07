/**
 * MediMind 4.0 - Admin Dashboard (/admin).
 *
 * Every figure comes from the live database via GET /admin/overview
 * (require_admin enforced server-side). No fabricated statistics: if the
 * platform has no data, the numbers are honest zeros.
 */

import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import Loading from '../components/Loading.jsx'
import { EmptyState, ErrorState } from '../components/States.jsx'
import { getErrorMessage, adminAPI, systemAPI } from '../services/api'
import {
  IconActivity,
  IconBrain,
  IconCpu,
  IconDatabase,
  IconFileText,
  IconLock,
  IconSmile,
  IconStethoscope,
  IconUsers,
} from '../components/Icons.jsx'

export default function AdminDashboard() {
  const [overview, setOverview] = useState(null)
  const [health, setHealth] = useState(null)
  const [model, setModel] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  useEffect(() => {
    let active = true
    async function load() {
      try {
        const data = await adminAPI.overview()
        if (active) setOverview(data)
      } catch (err) {
        if (active) setError(getErrorMessage(err))
      } finally {
        if (active) setLoading(false)
      }
    }
    load()
    systemAPI.health().then(setHealth).catch(() => setHealth(null))
    systemAPI.modelInfo().then(setModel).catch(() => setModel(null))
    return () => { active = false }
  }, [])

  if (loading) return <Loading message="Loading administration dashboard…" />
  if (error) return <ErrorState title="Could not load system statistics" text={error} onRetry={() => window.location.reload()} />
  if (!overview) return <EmptyState title="No data available" />

  const u = overview.users || {}
  const metrics = [
    { label: 'Total Users', value: u.total ?? 0, icon: IconUsers, tone: '', trend: `${u.patients ?? 0} patients · ${u.doctors ?? 0} doctors · ${u.admins ?? 0} admins` },
    { label: 'Assessments', value: overview.assessments ?? 0, icon: IconStethoscope, tone: 'cyan', trend: 'symptom records submitted' },
    { label: 'AI Predictions', value: overview.predictions ?? 0, icon: IconBrain, tone: 'teal', trend: 'model outputs stored' },
    { label: 'Reports', value: overview.reports ?? 0, icon: IconFileText, tone: 'navy', trend: 'generated documents' },
  ]

  const secondary = [
    { label: 'Doctor Notes', value: overview.doctor_notes ?? 0, icon: IconStethoscope, to: '/admin/doctors' },
    { label: 'Doctor Assignments', value: overview.assignments ?? 0, icon: IconUsers, to: '/admin/doctors' },
    { label: 'Audit Events', value: overview.audit_events ?? 0, icon: IconLock, to: '/admin/audit-logs' },
  ]

  const aiRows = [
    { name: 'API Server', icon: IconActivity, ok: !!health },
    { name: 'ML Prediction Model', icon: IconBrain, ok: !!health?.model_loaded },
    { name: 'Database', icon: IconDatabase, ok: health?.database === 'connected' },
    { name: 'Deployed Model', icon: IconCpu, ok: !!model?.model_name, detail: model?.model_name },
  ]

  return (
    <>
      <section className="hero" style={{ minHeight: 'auto', padding: '28px 32px' }}>
        <span className="hero-badge">
          <span className={`status-dot${health ? ' pulse' : health === null ? '' : ' offline'}`} />
          System {health?.status === 'ok' ? 'Operational' : health === null ? 'Checking…' : 'Degraded'}
        </span>
        <h1>Administration Console</h1>
        <p className="hero-sub">
          Real-time platform statistics, user management, and system oversight for the
          MediMind decision-support platform.
        </p>
      </section>

      <section className="grid-4">
        {metrics.map(({ label, value, icon: Icon, tone, trend }) => (
          <div key={label} className="card card-hover metric-card">
            <span className={`metric-icon ${tone}`}><Icon size={22} /></span>
            <div>
              <div className="metric-value">{value}</div>
              <div className="metric-label">{label}</div>
              <div className="metric-trend">{trend}</div>
            </div>
          </div>
        ))}
      </section>

      <section className="grid-2 mt-24" style={{ gridTemplateColumns: '1.2fr 1fr', gap: 18 }}>
        <div className="card">
          <div className="card-head">
            <div>
              <h2>Workflow Statistics</h2>
              <p className="card-sub mb-0">Clinical workflow records stored in the database.</p>
            </div>
          </div>
          <div className="grid-3" style={{ gap: 12 }}>
            {secondary.map(({ label, value, icon: Icon, to }) => (
              <Link key={label} to={to} className="card card-hover" style={{ padding: 16, textDecoration: 'none', color: 'inherit' }}>
                <span className="metric-icon cyan"><Icon size={18} /></span>
                <div className="metric-value" style={{ fontSize: 26 }}>{value}</div>
                <div className="metric-label">{label}</div>
              </Link>
            ))}
          </div>

          <div className="section-eyebrow" style={{ marginTop: 18 }}>
            <IconSmile size={13} /> Quick actions
          </div>
          <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
            <Link to="/admin/users" className="btn btn-secondary btn-sm">Manage users</Link>
            <Link to="/admin/doctors" className="btn btn-secondary btn-sm">Doctor assignments</Link>
            <Link to="/admin/audit-logs" className="btn btn-secondary btn-sm">Audit logs</Link>
            <Link to="/model-lab" className="btn btn-secondary btn-sm">Model lab</Link>
          </div>
        </div>

        <div className="card">
          <div className="section-card-head" style={{ marginBottom: 10 }}>
            <span className="section-icon"><IconActivity size={18} /></span>
            <div>
              <h3>System Health</h3>
              <p className="section-sub">Live component availability</p>
            </div>
          </div>
          {aiRows.map(({ name, icon: Icon, ok, detail }) => (
            <div className="status-row" key={name}>
              <span className="status-name"><Icon size={15} />{name}</span>
              <span className="status-chip">
                <span className={`status-dot${ok ? ' pulse' : ' offline'}`} />
                {detail || (ok ? 'Operational' : 'Offline')}
              </span>
            </div>
          ))}
          {model?.metrics?.accuracy != null && (
            <div className="detail-table" style={{ marginTop: 14 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', padding: '7px 0' }}>
                <span className="muted small">Measured model accuracy</span>
                <span style={{ fontWeight: 650, fontSize: 13, color: 'var(--success)' }}>
                  {(model.metrics.accuracy * 100).toFixed(2)}%
                </span>
              </div>
            </div>
          )}
        </div>
      </section>
    </>
  )
}
