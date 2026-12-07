/**
 * MediMind 4.0 - Personalized Health Summary (/health-summary).
 *
 * A patient-friendly digest assembled strictly from the caller's stored
 * data (timeline + monitoring + alerts + profile summary). Neutral
 * language throughout: reported facts, never inferred conditions.
 */

import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import Loading from '../components/Loading.jsx'
import { EmptyState, ErrorState } from '../components/States.jsx'
import { alertsAPI, getErrorMessage, monitoringAPI, profileAPI, timelineAPI } from '../services/api'
import { IconActivity, IconBell, IconBrain, IconFileText, IconStethoscope, IconTrendingUp } from '../components/Icons.jsx'

function fmt(value) {
  if (!value) return ''
  return new Date(value).toLocaleDateString(undefined, {
    day: 'numeric', month: 'short', year: 'numeric',
  })
}

export default function HealthSummary() {
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  useEffect(() => {
    let active = true
    async function load() {
      try {
        const [summary, timeline, monitoring, alerts, sections] = await Promise.all([
          profileAPI.summary(),
          timelineAPI.mine(300),
          monitoringAPI.summary(),
          alertsAPI.mine({ limit: 5 }),
          // 7.0 §19: real-data section details (recent reports,
          // assessments, monitoring, alerts, doctor reviews)
          profileAPI.summarySections().catch(() => null),
        ])
        if (active) setData({ summary, timeline, monitoring, alerts, sections })
      } catch (err) {
        if (active) setError(getErrorMessage(err))
      } finally {
        if (active) setLoading(false)
      }
    }
    load()
    return () => { active = false }
  }, [])

  if (loading) return <Loading message="Preparing your health summary…" />
  if (error) return <ErrorState title="Could not load your summary" text={error} onRetry={() => window.location.reload()} />

  const { summary, timeline, monitoring, alerts, sections } = data
  const sectionItems = sections?.sections || {}
  const events = timeline?.events || []
  const assessments = events.filter((e) => e.event_type === 'ai_assessment')
  const notes = events.filter((e) => e.event_type === 'doctor_note')
  const reports = events.filter((e) => e.event_type === 'report_generated')

  // Most frequently reported symptoms (from real assessment events)
  const symptomCounts = {}
  for (const event of assessments) {
    for (const s of event.details?.extracted_symptoms || []) {
      symptomCounts[s] = (symptomCounts[s] || 0) + 1
    }
  }
  const commonSymptoms = Object.entries(symptomCounts).sort((a, b) => b[1] - a[1]).slice(0, 8)

  const hasAnything =
    summary.total_assessments > 0 || (monitoring?.latest) || (alerts.alerts || []).length > 0

  return (
    <>
      <div className="card" style={{ marginBottom: 18 }}>
        <div className="card-head">
          <div>
            <h2>Your Health Summary</h2>
            <p className="card-sub mb-0">
              Member since {fmt(summary.member_since)} · {summary.total_assessments} assessment(s) ·{' '}
              {summary.total_reports} report(s). Assembled from your stored activity only.
            </p>
          </div>
        </div>
      </div>

      {!hasAnything ? (
        <div className="card">
          <EmptyState
            icon={IconStethoscope}
            title="Nothing to summarize yet"
            text="Run an assessment or save a monitoring observation and your summary will appear here."
            action={<Link to="/symptom-checker" className="btn btn-primary btn-sm">Start an assessment</Link>}
          />
        </div>
      ) : (
        <>
          <div className="grid-4">
            {[
              { label: 'Assessments', value: summary.total_assessments, icon: IconBrain },
              { label: 'Reports', value: summary.total_reports, icon: IconFileText },
              { label: 'Doctor notes', value: notes.length, icon: IconStethoscope },
              { label: 'Observations flagged', value: monitoring?.latest ? (monitoring.attention_count ?? 0) : 0, icon: IconActivity },
            ].map(({ label, value, icon: Icon }) => (
              <div key={label} className="card metric-card">
                <span className="metric-icon cyan"><Icon size={20} /></span>
                <div>
                  <div className="metric-value">{value}</div>
                  <div className="metric-label">{label}</div>
                </div>
              </div>
            ))}
          </div>

          <div className="grid-2 mt-24">
            {/* Recent assessments */}
            <div className="card">
              <div className="card-head">
                <div>
                  <h2>Recent Assessments</h2>
                  <p className="card-sub mb-0">Preliminary AI outputs you generated.</p>
                </div>
              </div>
              {assessments.length === 0 ? (
                <EmptyState icon={IconBrain} title="No assessments yet" text="Your assessment history will appear here." />
              ) : (
                assessments.slice(0, 5).map((event, i) => (
                  <div key={i} className="list-item">
                    <div>
                      <div className="list-title">{event.details?.condition}</div>
                      <div className="list-sub">{fmt(event.timestamp)} · {event.details?.model_name}</div>
                    </div>
                    {event.confidence != null && (
                      <span className="badge badge-teal">{(event.confidence * 100).toFixed(1)}%</span>
                    )}
                  </div>
                ))
              )}
            </div>

            {/* Common symptoms */}
            <div className="card">
              <div className="card-head">
                <div>
                  <h2>Commonly Reported Symptoms</h2>
                  <p className="card-sub mb-0">Symptoms you have reported most often.</p>
                </div>
                <span className="section-eyebrow"><IconTrendingUp size={13} /> real counts</span>
              </div>
              {commonSymptoms.length === 0 ? (
                <EmptyState icon={IconStethoscope} title="No symptoms recorded" text="Detected symptoms from your assessments will be counted here." />
              ) : (
                commonSymptoms.map(([symptom, count]) => (
                  <div key={symptom} className="list-item" style={{ padding: '9px 0' }}>
                    <span style={{ textTransform: 'capitalize', fontWeight: 600 }}>{symptom.replace(/_/g, ' ')}</span>
                    <span className="badge badge-muted">{count}×</span>
                  </div>
                ))
              )}
            </div>

            {/* Monitoring */}
            <div className="card">
              <div className="card-head">
                <div>
                  <h2>Recent Monitoring</h2>
                  <p className="card-sub mb-0">Your latest patient-entered observation.</p>
                </div>
              </div>
              {!monitoring?.latest ? (
                <EmptyState icon={IconActivity} title="No monitoring data available yet" text="Save an observation on the Monitoring page." />
              ) : (
                <div className="note-card">
                  <div className="flex-between">
                    <strong>{fmt(monitoring.latest.created_at)}</strong>
                    <span className="badge badge-muted">{monitoring.latest.agent_status}</span>
                  </div>
                  <div className="small muted" style={{ marginTop: 6 }}>
                    {[
                      monitoring.latest.temperature_c != null && `${monitoring.latest.temperature_c}°C`,
                      monitoring.latest.heart_rate != null && `${monitoring.latest.heart_rate} bpm`,
                      monitoring.latest.systolic_bp && `BP ${monitoring.latest.systolic_bp}/${monitoring.latest.diastolic_bp}`,
                      monitoring.latest.blood_glucose != null && `${monitoring.latest.blood_glucose} mg/dL`,
                    ].filter(Boolean).join(' · ') || 'No measurements recorded'}
                  </div>
                </div>
              )}
            </div>

            {/* Alerts + reviews */}
            <div className="card">
              <div className="card-head">
                <div>
                  <h2>Alerts &amp; Doctor Reviews</h2>
                  <p className="card-sub mb-0">Recent activity needing your attention.</p>
                </div>
                <span className="section-eyebrow"><IconBell size={13} /> {alerts.total} alert(s)</span>
              </div>
              {(alerts.alerts || []).length === 0 && notes.length === 0 ? (
                <EmptyState icon={IconBell} title="No recent alerts or reviews" text="Alerts and professional notes will appear here." />
              ) : (
                <>
                  {(alerts.alerts || []).slice(0, 3).map((a) => (
                    <div key={`alert-${a.id}`} className="list-item">
                      <div>
                        <div className="list-title">{a.title}</div>
                        <div className="list-sub">{fmt(a.created_at)} · {a.status}</div>
                      </div>
                    </div>
                  ))}
                  {notes.slice(0, 3).map((note, i) => (
                    <div key={`note-${i}`} className="list-item">
                      <div>
                        <div className="list-title">Note from {note.actor || 'your doctor'}</div>
                        <div className="list-sub">{(note.details?.note_text || '').slice(0, 80)}…</div>
                      </div>
                    </div>
                  ))}
                </>
              )}
            </div>
          </div>

          {reports.length > 0 && (
            <div className="card mt-24">
              <div className="card-head">
                <div>
                  <h2>Available Reports</h2>
                  <p className="card-sub mb-0">{reports.length} report(s) generated.</p>
                </div>
                <Link to="/reports" className="btn btn-secondary btn-sm">All reports</Link>
              </div>
              {reports.slice(0, 4).map((event, i) => (
                <div key={i} className="list-item">
                  <div>
                    <div className="list-title">{event.details?.condition || `Report #${event.resource_id}`}</div>
                    <div className="list-sub">{fmt(event.timestamp)}</div>
                  </div>
                  <Link to={`/reports/${event.resource_id}`} className="btn btn-secondary btn-sm">View</Link>
                </div>
              ))}
            </div>
          )}

          {/* MediMind 7.0 (§19): real-data sections - every item from
              stored patient data; empty lists stay empty (honest). */}
          {sectionItems.recent_reports?.length > 0 && (
            <div className="card mt-24">
              <div className="card-head">
                <div>
                  <h2>Recent Medical Reports</h2>
                  <p className="card-sub mb-0">Uploaded specialist documents and their review status.</p>
                </div>
                <Link to="/medical-reports" className="btn btn-secondary btn-sm">Open Medical Reports</Link>
              </div>
              {sectionItems.recent_reports.map((report) => (
                <Link key={report.id} to={`/medical-reports/${report.id}`} className="list-item" style={{ display: 'block' }}>
                  <div className="list-title">{report.report_type.replace('_', ' ')} report</div>
                  <div className="list-sub">{fmt(report.uploaded_at)} · {report.status} · review: {report.review_status}</div>
                </Link>
              ))}
            </div>
          )}

          {sectionItems.doctor_reviews?.length > 0 && (
            <div className="card mt-24">
              <div className="card-head">
                <div>
                  <h2>Doctor Reviews</h2>
                  <p className="card-sub mb-0">Professional review of your uploaded reports.</p>
                </div>
              </div>
              {sectionItems.doctor_reviews.map((review) => (
                <div key={review.report_id} className="list-item">
                  <div>
                    <div className="list-title">Report reviewed {fmt(review.reviewed_at)}</div>
                    <div className="list-sub">{review.review_notes_present ? 'Includes written notes from your doctor.' : 'Reviewed by your doctor.'}</div>
                  </div>
                  <Link to={`/medical-reports/${review.report_id}`} className="btn btn-secondary btn-sm">View</Link>
                </div>
              ))}
            </div>
          )}
        </>
      )}
    </>
  )
}
