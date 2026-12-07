/**
 * MediMind 4.0 - Feedback Review (/admin/feedback).
 *
 * Admin review of assessment feedback with real submission statistics.
 * Feedback is advisory: it never retrains the production model.
 */

import { useCallback, useEffect, useState } from 'react'
import Loading from '../components/Loading.jsx'
import { EmptyState, ErrorState } from '../components/States.jsx'
import { feedbackAPI, getErrorMessage } from '../services/api'
import { IconSmile } from '../components/Icons.jsx'

const RATING_BADGES = {
  HELPFUL: 'badge badge-success',
  NOT_HELPFUL: 'badge badge-warning',
  INCORRECT: 'badge badge-danger',
  OTHER: 'badge badge-muted',
}

export default function AdminFeedback() {
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [rating, setRating] = useState('')
  const [page, setPage] = useState(0)
  const limit = 20

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const params = { skip: page * limit, limit }
      if (rating) params.rating = rating
      setData(await feedbackAPI.adminList(params))
    } catch (err) {
      setError(getErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }, [page, rating])

  useEffect(() => { load() }, [load])

  if (loading && !data) return <Loading message="Loading feedback…" />
  if (error) return <ErrorState title="Could not load feedback" text={error} onRetry={load} />

  const items = data?.feedback || []
  const total = data?.total || 0
  const stats = data?.statistics || {}
  const totalPages = Math.max(1, Math.ceil(total / limit))

  return (
    <>
      <div className="grid-4" style={{ marginBottom: 18 }}>
        {[
          { label: 'Helpful', value: stats.helpful ?? 0, cls: 'badge-success' },
          { label: 'Not Helpful', value: stats.not_helpful ?? 0, cls: 'badge-warning' },
          { label: 'Incorrect', value: stats.incorrect ?? 0, cls: 'badge-danger' },
          { label: 'Other', value: stats.other ?? 0, cls: 'badge-muted' },
        ].map(({ label, value, cls }) => (
          <div key={label} className="card metric-card">
            <span className={`metric-icon ${label === 'Helpful' ? '' : 'cyan'}`}>{value}</span>
            <div>
              <div className="metric-label">{label}</div>
              <span className={`badge ${cls}`} style={{ marginTop: 6 }}>of {total} total</span>
            </div>
          </div>
        ))}
      </div>

      <div className="alert alert-warning" style={{ marginBottom: 18 }}>
        Feedback is reviewed manually. It is never used to automatically retrain the
        production model — candidate training data is curated offline.
      </div>

      <div className="card">
        <div className="card-head">
          <div>
            <h2>Feedback Submissions</h2>
            <p className="card-sub mb-0">{total} submission{total === 1 ? '' : 's'} recorded.</p>
          </div>
          <select
            className="input"
            style={{ maxWidth: 190 }}
            value={rating}
            onChange={(e) => { setRating(e.target.value); setPage(0) }}
            aria-label="Filter by rating"
          >
            <option value="">All ratings</option>
            <option value="HELPFUL">Helpful</option>
            <option value="NOT_HELPFUL">Not helpful</option>
            <option value="INCORRECT">Incorrect</option>
            <option value="OTHER">Other</option>
          </select>
        </div>

        {items.length === 0 ? (
          <EmptyState
            icon={IconSmile}
            title="No feedback yet"
            text="Patients can rate assessments from their results page; submissions appear here."
          />
        ) : (
          items.map((f) => (
            <div key={f.id} className="list-item">
              <div style={{ flex: 1 }}>
                <div className="flex-between">
                  <span className={RATING_BADGES[f.rating] || 'badge badge-muted'}>{f.rating.replace('_', ' ')}</span>
                  <span className="small muted">{f.created_at ? new Date(f.created_at).toLocaleString() : ''}</span>
                </div>
                {f.comment && <p style={{ margin: '8px 0 4px' }}>{f.comment}</p>}
                <div className="small muted">
                  {f.user_name || 'Deleted user'}
                  {f.prediction && ` · on AI assessment: ${f.prediction.condition} (${f.prediction.confidence != null ? `${(f.prediction.confidence * 100).toFixed(1)}%` : 'n/a'})`}
                </div>
              </div>
            </div>
          ))
        )}

        {totalPages > 1 && (
          <div className="flex-between" style={{ padding: '12px 0 4px' }}>
            <button type="button" className="btn btn-secondary btn-sm" disabled={page === 0} onClick={() => setPage(page - 1)}>Previous</button>
            <span className="small muted">Page {page + 1} of {totalPages}</span>
            <button type="button" className="btn btn-secondary btn-sm" disabled={page + 1 >= totalPages} onClick={() => setPage(page + 1)}>Next</button>
          </div>
        )}
      </div>
    </>
  )
}
