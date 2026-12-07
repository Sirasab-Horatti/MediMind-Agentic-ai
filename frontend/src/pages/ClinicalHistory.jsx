/**
 * MediMind 8.0 - Clinical History (/clinical-history).
 *
 * The patient's structured clinical data at a glance: latest cardiac
 * values, per-parameter trend graphs (only when >= 2 real observations),
 * repeated symptom facts and report history. Everything comes from the
 * 8.0 clinical APIs - nothing is fabricated.
 */

import { useEffect, useState } from 'react'
import api, { getErrorMessage } from '../services/api'
import { useAuth } from '../context/AuthContext.jsx'
import { ErrorState, LoadingState } from '../components/States.jsx'
import { TrendGraph } from '../components/TrendGraph.jsx'

const PARAMETER_LABELS = {
  heart_rate: 'Heart rate', rhythm: 'Rhythm', pr_interval_ms: 'PR interval',
  qrs_duration_ms: 'QRS duration', qt_ms: 'QT interval', qtc_ms: 'QTc interval',
  axis: 'Cardiac axis', ejection_fraction: 'Ejection fraction', troponin: 'Troponin',
  total_cholesterol_mg_dl: 'Total cholesterol', ldl_mg_dl: 'LDL cholesterol',
  hdl_mg_dl: 'HDL cholesterol', triglycerides_mg_dl: 'Triglycerides',
  glucose_mg_dl: 'Glucose', systolic_bp: 'Systolic BP', diastolic_bp: 'Diastolic BP',
  blood_glucose: 'Blood glucose', temperature_c: 'Temperature',
}

export default function ClinicalHistory() {
  const { user } = useAuth()
  const [data, setData] = useState(null)
  const [error, setError] = useState(null)

  useEffect(() => {
    if (!user?.id) return undefined
    let active = true
    Promise.all([
      api.get(`/clinical/patient/${user.id}/measurements`),
      api.get(`/clinical/patient/${user.id}/symptoms`),
      api.get(`/clinical/patient/${user.id}/trends`),
    ])
      .then(([measurements, symptoms, trends]) => {
        if (active) setData({ measurements: measurements.data, symptoms: symptoms.data, trends: trends.data })
      })
      .catch((err) => active && setError(getErrorMessage(err)))
    return () => { active = false }
  }, [user?.id])

  if (error) return <ErrorState title="Could not load clinical history" text={error} onRetry={() => setError(null)} />
  if (!data) return <LoadingState label="Loading your clinical history…" />

  const measurements = data.measurements?.measurements || []
  const byParameter = {}
  for (const m of measurements) {
    byParameter[m.parameter] = byParameter[m.parameter] || []
    byParameter[m.parameter].push(m)
  }
  const repeated = data.symptoms?.repeated || []
  const trends = data.trends?.trends || {}

  return (
    <>
      <p className="page-intro">
        Your structured clinical history — every value is stored exactly as reported,
        with its source. Trends are shown as recorded; interpretation belongs to
        your doctor.
      </p>

      <div className="card mt-16" style={{ padding: 20 }}>
        <h3 style={{ fontSize: 17, marginTop: 0 }}>Latest values</h3>
        {Object.keys(byParameter).length === 0 ? (
          <p className="small muted">No measurements yet — upload a report or add monitoring entries.</p>
        ) : (
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10 }}>
            {Object.entries(byParameter).map(([parameter, points]) => {
              const latest = points[0]
              return (
                <div key={parameter} className="card" style={{ padding: 12, flex: '1 1 160px', background: 'var(--bg-soft, #f8fafc)' }}>
                  <div className="small muted">{PARAMETER_LABELS[parameter] || parameter}</div>
                  <div style={{ fontSize: 20, fontWeight: 700 }}>
                    {latest.value} <span className="small muted">{latest.unit || ''}</span>
                  </div>
                  <div className="small muted">
                    {latest.source === 'PATIENT_ENTERED' ? 'Patient-entered' :
                     latest.source === 'REPORT_EXTRACTED' ? 'From your report' : latest.source}
                    {' · '}{new Date(latest.observed_at).toLocaleDateString()}
                  </div>
                </div>
              )
            })}
          </div>
        )}
      </div>

      <div className="grid-2 mt-16">
        {Object.entries(byParameter)
          .filter(([, points]) => points.length >= 2)
          .map(([parameter, points]) => (
            <div className="card" key={`trend-${parameter}`} style={{ padding: 16 }}>
              <TrendGraph
                points={points}
                unit={points[0].unit}
                parameterName={PARAMETER_LABELS[parameter] || parameter}
              />
              {trends[parameter] && (
                <p className="small muted" style={{ margin: '8px 0 0' }}>
                  Previous {trends[parameter].previous.value} {trends[parameter].previous.unit} →{' '}
                  current {trends[parameter].current.value} {trends[parameter].current.unit}{' '}
                  (change {trends[parameter].change > 0 ? '+' : ''}{trends[parameter].change})
                </p>
              )}
            </div>
          ))}
      </div>

      <div className="card mt-24" style={{ padding: 20 }}>
        <h3 style={{ fontSize: 17, marginTop: 0 }}>Repeatedly reported symptoms</h3>
        {repeated.length === 0 ? (
          <p className="small muted">No repeated symptom reports yet.</p>
        ) : (
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            {repeated.map((row) => (
              <span key={row.symptom} className="badge">
                {row.symptom} × {row.times_reported}
              </span>
            ))}
          </div>
        )}
        <p className="small muted" style={{ marginTop: 8 }}>
          Frequency is shown as a fact — MediMind never infers a condition from it.
        </p>
      </div>
    </>
  )
}
