/**
 * MediMind 4.0 - Health Monitoring (/monitoring).
 *
 * Patients record their OWN observations (symptoms, optional vitals).
 * Every value is patient-entered - the platform has no device integration
 * and never fabricates readings. The Monitoring Agent reviews each record
 * against reference rules and may create alerts (never diagnoses).
 */

import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import Loading from '../components/Loading.jsx'
import { EmptyState, ErrorState } from '../components/States.jsx'
import { getErrorMessage, monitoringAPI } from '../services/api'
import { IconActivity, IconHeart, IconPulse, IconThermometer } from '../components/Icons.jsx'

const STATUS_BADGES = {
  OK: 'badge badge-success',
  ATTENTION: 'badge badge-warning',
  URGENT: 'badge badge-danger',
}

function fmt(value) {
  if (!value) return ''
  return new Date(value).toLocaleString(undefined, {
    day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit',
  })
}

function VitalsForm({ onSaved, setNotice }) {
  const [saving, setSaving] = useState(false)
  const [form, setForm] = useState({
    symptom_note: '', severity: '', temperature_c: '', heart_rate: '',
    systolic_bp: '', diastolic_bp: '', blood_glucose: '',
  })

  const set = (key) => (e) => setForm((f) => ({ ...f, [key]: e.target.value }))

  async function submit(e) {
    e.preventDefault()
    setSaving(true)
    setNotice(null)
    const payload = {}
    if (form.symptom_note.trim()) payload.symptom_note = form.symptom_note.trim()
    if (form.severity) payload.severity = form.severity
    for (const key of ['temperature_c', 'heart_rate', 'systolic_bp', 'diastolic_bp', 'blood_glucose']) {
      if (form[key] !== '') payload[key] = Number(form[key])
    }
    try {
      const data = await monitoringAPI.create(payload)
      setForm({ symptom_note: '', severity: '', temperature_c: '', heart_rate: '', systolic_bp: '', diastolic_bp: '', blood_glucose: '' })
      if (data.alerts_created?.length) {
        setNotice(
          `Observation saved. The Monitoring Agent created ${data.alerts_created.length} alert(s) - see your alerts page.`
        )
      } else {
        setNotice('Observation saved. All values reviewed by the Monitoring Agent.')
      }
      onSaved()
    } catch (err) {
      setNotice(getErrorMessage(err))
    } finally {
      setSaving(false)
    }
  }

  return (
    <form onSubmit={submit}>
      <div className="form-row">
        <label htmlFor="mon-note">Symptom note (optional)</label>
        <textarea
          id="mon-note"
          className="input"
          rows={2}
          maxLength={2000}
          placeholder="Describe what you're feeling right now…"
          value={form.symptom_note}
          onChange={set('symptom_note')}
        />
      </div>

      <div className="form-row">
        <label htmlFor="mon-sev">Severity</label>
        <select id="mon-sev" className="input" value={form.severity} onChange={set('severity')}>
          <option value="">Not specified</option>
          <option value="mild">Mild</option>
          <option value="moderate">Moderate</option>
          <option value="severe">Severe</option>
        </select>
      </div>

      <div className="monitor-grid">
        <div className="form-row" style={{ margin: 0 }}>
          <label htmlFor="mon-temp">Temperature °C</label>
          <input id="mon-temp" type="number" step="0.1" min="30" max="45" className="input" placeholder="36.8" value={form.temperature_c} onChange={set('temperature_c')} />
        </div>
        <div className="form-row" style={{ margin: 0 }}>
          <label htmlFor="mon-hr">Heart rate bpm</label>
          <input id="mon-hr" type="number" min="25" max="250" className="input" placeholder="72" value={form.heart_rate} onChange={set('heart_rate')} />
        </div>
        <div className="form-row" style={{ margin: 0 }}>
          <label htmlFor="mon-sys">Systolic BP</label>
          <input id="mon-sys" type="number" min="50" max="260" className="input" placeholder="120" value={form.systolic_bp} onChange={set('systolic_bp')} />
        </div>
        <div className="form-row" style={{ margin: 0 }}>
          <label htmlFor="mon-dia">Diastolic BP</label>
          <input id="mon-dia" type="number" min="30" max="160" className="input" placeholder="80" value={form.diastolic_bp} onChange={set('diastolic_bp')} />
        </div>
        <div className="form-row" style={{ margin: 0 }}>
          <label htmlFor="mon-gluc">Glucose mg/dL</label>
          <input id="mon-gluc" type="number" step="0.1" min="20" max="600" className="input" placeholder="95" value={form.blood_glucose} onChange={set('blood_glucose')} />
        </div>
      </div>

      <p className="field-hint">All fields optional. Values marked as patient-entered.</p>
      <button type="submit" className="btn btn-primary" disabled={saving || (form.symptom_note.trim() === '' && ['temperature_c','heart_rate','systolic_bp','diastolic_bp','blood_glucose'].every((k) => form[k] === ''))}>
        {saving ? 'Saving…' : 'Save observation'}
      </button>
    </form>
  )
}

export default function Monitoring() {
  const [records, setRecords] = useState(null)
  const [summary, setSummary] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [notice, setNotice] = useState(null)

  const load = useCallback(async () => {
    setError(null)
    try {
      const [hist, sum] = await Promise.all([monitoringAPI.mine({ limit: 30 }), monitoringAPI.summary()])
      setRecords(hist)
      setSummary(sum)
    } catch (err) {
      setError(getErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { load() }, [load])

  if (loading) return <Loading message="Loading your monitoring data…" />
  if (error) return <ErrorState title="Could not load monitoring" text={error} onRetry={load} />

  const list = records?.records || []
  const latest = summary?.latest

  return (
    <>
      <div className="alert alert-warning" style={{ marginBottom: 18 }}>
        <strong>Patient-entered observations only.</strong> MediMind has no wearable/device
        integration - every value below was entered by you. The Monitoring Agent compares values
        with common reference ranges and never provides a diagnosis.
      </div>

      <div className="grid-2" style={{ gridTemplateColumns: '1.1fr 1fr', gap: 18 }}>
        <div className="card">
          <div className="card-head">
            <div>
              <h2>Record an Observation</h2>
              <p className="card-sub mb-0">Log how you feel or a measurement you took.</p>
            </div>
          </div>
          <VitalsForm onSaved={load} setNotice={setNotice} />
          {notice && <div className="alert alert-success" style={{ marginTop: 12 }}>{notice}</div>}
        </div>

        {/* Latest snapshot + trends */}
        <div className="card">
          <div className="card-head">
            <div>
              <h2>Current Snapshot</h2>
              <p className="card-sub mb-0">Latest patient-entered values.</p>
            </div>
          </div>

          {!latest ? (
            <EmptyState
              icon={IconActivity}
              title="No monitoring data available yet"
              text="Save your first observation to see your current snapshot and trends here."
            />
          ) : (
            <>
              <div className="monitor-grid">
                {[
                  { label: 'Temperature', value: latest.temperature_c != null ? `${latest.temperature_c}°C` : '—', icon: IconThermometer },
                  { label: 'Heart rate', value: latest.heart_rate != null ? `${latest.heart_rate} bpm` : '—', icon: IconHeart },
                  { label: 'Blood pressure', value: latest.systolic_bp && latest.diastolic_bp ? `${latest.systolic_bp}/${latest.diastolic_bp}` : '—', icon: IconPulse },
                  { label: 'Glucose', value: latest.blood_glucose != null ? `${latest.blood_glucose} mg/dL` : '—', icon: IconActivity },
                ].map(({ label, value, icon: Icon }) => (
                  <div key={label} className="metric-card" style={{ padding: 12 }}>
                    <span className="metric-icon cyan"><Icon size={16} /></span>
                    <div className="metric-value" style={{ fontSize: 19 }}>{value}</div>
                    <div className="metric-label">{label}</div>
                  </div>
                ))}
              </div>
              <div style={{ marginTop: 10 }}>
                <span className={`badge ${STATUS_BADGES[latest.agent_status] || 'badge-muted'}`}>
                  Agent review: {latest.agent_status}
                </span>
                <span className="small muted" style={{ marginLeft: 8 }}>{fmt(latest.created_at)}</span>
              </div>

              {Object.entries(summary?.trends || {}).length > 0 && (
                <div style={{ marginTop: 16, paddingTop: 12, borderTop: '1px solid var(--border)' }}>
                  <div className="section-eyebrow">Recent trends</div>
                  {Object.entries(summary.trends).map(([key, series]) => {
                    const values = series.map((s) => s.value)
                    const min = Math.min(...values)
                    const max = Math.max(...values)
                    return (
                      <div key={key} style={{ marginTop: 10 }}>
                        <div className="flex-between small">
                          <span className="muted">{key.replace(/_/g, ' ')}</span>
                          <span>{min} → {max}</span>
                        </div>
                        <div className="trend-line">
                          {series.map((s, i) => (
                            <span
                              key={i}
                              className="trend-bar"
                              title={`${fmt(s.created_at)}: ${s.value}`}
                              style={{ height: `${20 + ((s.value - min) / Math.max(max - min, 0.001)) * 80}%` }}
                            />
                          ))}
                        </div>
                      </div>
                    )
                  })}
                </div>
              )}

              <Link to="/alerts" className="btn btn-secondary btn-sm" style={{ marginTop: 14 }}>
                View alerts
              </Link>
            </>
          )}
        </div>
      </div>

      {/* History */}
      <div className="card mt-24">
        <div className="card-head">
          <div>
            <h2>Observation History</h2>
            <p className="card-sub mb-0">{records?.total ?? 0} record(s) stored.</p>
          </div>
        </div>

        {list.length === 0 ? (
          <EmptyState
            icon={IconActivity}
            title="No monitoring data available yet"
            text="Observations you save will appear here with the Monitoring Agent's rule-based review."
          />
        ) : (
          list.map((r) => (
            <div key={r.id} className="list-item">
              <div>
                <div className="flex-between">
                  <span className={STATUS_BADGES[r.agent_status] || 'badge-muted'} style={{ fontWeight: 650 }}>
                    {r.agent_status === 'OK' ? 'Within ranges' : r.agent_status}
                  </span>
                  <span className="small muted">{fmt(r.created_at)}</span>
                </div>
                <div className="small" style={{ marginTop: 4 }}>
                  {[
                    r.temperature_c != null && `${r.temperature_c}°C`,
                    r.heart_rate != null && `${r.heart_rate} bpm`,
                    r.systolic_bp && r.diastolic_bp && `BP ${r.systolic_bp}/${r.diastolic_bp}`,
                    r.blood_glucose != null && `${r.blood_glucose} mg/dL`,
                    r.severity && `Severity: ${r.severity}`,
                  ].filter(Boolean).join(' · ') || 'No measurements'}
                </div>
                {r.symptom_note && <div className="small muted">“{r.symptom_note}”</div>}
                {r.agent_notes && <div className="small" style={{ color: 'var(--warning)' }}>{r.agent_notes}</div>}
              </div>
            </div>
          ))
        )}
      </div>
    </>
  )
}
