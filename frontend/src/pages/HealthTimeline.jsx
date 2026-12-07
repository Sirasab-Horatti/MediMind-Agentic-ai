/**
 * MediMind 4.0 - Health Timeline (/health-timeline).
 *
 * Chronological view of the patient's REAL stored events: symptom
 * submissions, AI assessments, reports, and doctor notes. Empty accounts
 * show an honest empty state - nothing is ever fabricated.
 */

import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import Loading from '../components/Loading.jsx'
import { EmptyState, ErrorState } from '../components/States.jsx'
import { getErrorMessage, timelineAPI } from '../services/api'
import {
  IconBrain,
  IconCalendar,
  IconFileText,
  IconStickyNote,
  IconStethoscope,
} from '../components/Icons.jsx'

const EVENT_META = {
  symptoms_submitted: { icon: IconStethoscope, cls: 'metric-icon cyan', label: 'Symptoms' },
  ai_assessment: { icon: IconBrain, cls: 'metric-icon', label: 'AI Assessment' },
  report_generated: { icon: IconFileText, cls: 'metric-icon navy', label: 'Report' },
  doctor_note: { icon: IconStickyNote, cls: 'metric-icon teal', label: 'Doctor Note' },
  monitoring: { icon: IconCalendar, cls: 'metric-icon', label: 'Monitoring' },
}

const STATUS_BADGES = {
  PENDING: 'badge badge-warning',
  REVIEWED: 'badge badge-success',
  FLAGGED: 'badge badge-danger',
  clinical_review: 'badge badge-navy',
  follow_up: 'badge badge-teal',
}

function fmt(value) {
  if (!value) return ''
  return new Date(value).toLocaleString(undefined, {
    day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit',
  })
}

export default function HealthTimeline() {
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [expanded, setExpanded] = useState(null)

  useEffect(() => {
    let active = true
    timelineAPI
      .mine()
      .then((d) => active && setData(d))
      .catch((err) => active && setError(getErrorMessage(err)))
      .finally(() => active && setLoading(false))
    return () => { active = false }
  }, [])

  if (loading) return <Loading message="Building your timeline…" />
  if (error) return <ErrorState title="Could not load your timeline" text={error} onRetry={() => window.location.reload()} />

  const events = data?.events || []

  return (
    <>
      <div className="card" style={{ marginBottom: 18 }}>
        <div className="card-head">
          <div>
            <h2>Your Health Timeline</h2>
            <p className="card-sub mb-0">
              Every recorded event from your MediMind history, newest first.
            </p>
          </div>
          <span className="badge badge-teal">{events.length} events</span>
        </div>
      </div>

      {events.length === 0 ? (
        <div className="card">
          <EmptyState
            icon={IconCalendar}
            title="No health events yet"
            text="Your timeline will fill in as you run assessments, generate reports, and receive professional notes."
            action={<Link to="/symptom-checker" className="btn btn-primary btn-sm">Start your first assessment</Link>}
          />
        </div>
      ) : (
        <div className="timeline">
          {events.map((event, idx) => {
            const meta = EVENT_META[event.event_type] || EVENT_META.symptoms_submitted
            const Icon = meta.icon
            const isOpen = expanded === event.resource_id + event.event_type
            return (
              <div key={`${event.event_type}-${event.resource_id}-${idx}`} className="timeline-item">
                <span className={`metric-icon ${meta.cls}`} style={{ width: 38, height: 38, borderRadius: 12, flexShrink: 0 }}>
                  <Icon size={17} />
                </span>
                <div style={{ flex: 1, minWidth: 0 }}>
                  <div className="flex-between">
                    <strong>{event.title}</strong>
                    <span className="small muted">{fmt(event.timestamp)}</span>
                  </div>
                  <p className="small" style={{ margin: '4px 0' }}>{event.description}</p>
                  <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
                    <span className="badge badge-muted">{meta.label}</span>
                    {event.status && (
                      <span className={STATUS_BADGES[event.status] || 'badge badge-muted'}>
                        {String(event.status).replace('_', ' ')}
                      </span>
                    )}
                    {event.confidence != null && (
                      <span className="badge badge-teal">
                        {(event.confidence * 100).toFixed(1)}% confidence
                      </span>
                    )}
                    {event.actor && <span className="small muted">by {event.actor}</span>}
                  </div>

                  {Object.keys(event.details || {}).length > 0 && (
                    <>
                      <button
                        type="button"
                        className="btn btn-ghost btn-sm"
                        style={{ marginTop: 8 }}
                        onClick={() => setExpanded(isOpen ? null : event.resource_id + event.event_type)}
                      >
                        {isOpen ? 'Hide details' : 'View details'}
                      </button>
                      {isOpen && (
                        <pre className="note-card small" style={{ whiteSpace: 'pre-wrap', margin: '8px 0 0', fontFamily: 'inherit' }}>
                          {JSON.stringify(event.details, null, 2)}
                        </pre>
                      )}
                    </>
                  )}
                </div>
              </div>
            )
          })}
        </div>
      )}
    </>
  )
}
