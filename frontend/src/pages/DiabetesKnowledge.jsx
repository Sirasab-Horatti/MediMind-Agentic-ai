/**
 * MediMind 8.5 - Diabetes Knowledge (/diabetes/knowledge, §17).
 *
 * Accessible patient-education topics (HbA1c, glucose, urine findings,
 * insulin, diabetes-related lipids and blood pressure), each answered
 * ONLY from the curated knowledge sources with citations.
 *
 * Education is fully separated from patient-specific interpretation:
 * nothing on this page reads your reports.
 */

import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { aiAPI } from '../services/api'
import { ErrorState, LoadingState } from '../components/States.jsx'
import { EvidenceCard } from '../components/Evidence.jsx'
import { IconActivity } from '../components/Icons.jsx'

export default function DiabetesKnowledge() {
  const [topics, setTopics] = useState(null)
  const [openTopic, setOpenTopic] = useState(null)
  const [detail, setDetail] = useState(null)
  const [loadingDetail, setLoadingDetail] = useState(false)
  const [error, setError] = useState(null)

  useEffect(() => {
    aiAPI.topics('DIABETES')
      .then((data) => setTopics(data.topics || []))
      .catch((err) => setError(err?.message || 'Could not load topics'))
  }, [])

  const open = (topicId) => {
    if (openTopic === topicId) {
      setOpenTopic(null)
      setDetail(null)
      return
    }
    setOpenTopic(topicId)
    setDetail(null)
    setLoadingDetail(true)
    aiAPI.topic(topicId)
      .then(setDetail)
      .catch(() => setDetail(null))
      .finally(() => setLoadingDetail(false))
  }

  if (error) return <ErrorState title="Could not load knowledge topics" text={error} onRetry={() => setError(null)} />

  return (
    <>
      <p className="page-intro">
        Plain-language diabetes education from cited medical guidelines. This page is
        educational only — it never reads your reports or interprets your results.
      </p>

      {!topics && !error && <LoadingState label="Loading topics…" />}

      {topics && (
        <div className="grid-2 mt-16">
          {topics.map((topic) => (
            <div className="card" key={topic.topic_id} style={{ padding: 18 }}>
              <div className="section-card-head" style={{ marginBottom: 6 }}>
                <span className="section-icon"><IconActivity size={17} /></span>
                <div>
                  <h3 style={{ margin: 0, fontSize: 16 }}>{topic.title}</h3>
                </div>
              </div>
              <p className="small muted" style={{ margin: '4px 0 10px' }}>{topic.summary}</p>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => open(topic.topic_id)}
              >
                {openTopic === topic.topic_id ? 'Hide explanation' : 'Learn more'}
              </button>

              {openTopic === topic.topic_id && (
                <div style={{ marginTop: 10 }}>
                  {loadingDetail && <LoadingState label="Loading…" />}
                  {detail && (
                    <>
                      {Object.entries(detail.explanations || {}).map(([parameter, text]) => (
                        <p key={parameter} className="small" style={{ margin: '8px 0' }}>{text}</p>
                      ))}
                      <EvidenceCard
                        sources={detail.source ? [detail.source] : []}
                        why="This education content comes only from the cited medical reference - it does not use your personal data."
                      />
                    </>
                  )}
                </div>
              )}
            </div>
          ))}
        </div>
      )}

      <div className="card mt-24" style={{ padding: 18 }}>
        <p className="small muted" style={{ margin: 0 }}>
          Want this explained against your own values? Upload your report in{' '}
          <Link to="/medical-reports">Medical Reports</Link> and ask the assistant —
          patient-specific answers always combine your authorized report with the same
          cited evidence.
        </p>
      </div>
    </>
  )
}
