/**
 * MediMind 13.1 - clinical reviewer workspace (/doctor/clinical-review).
 *
 * Reviewers see the complete basis for each evidence rule: the condition, the
 * finding and direction, the registered source, supporting evidence, risk
 * factors, contradictions, differentials, missing information and the audit
 * history. Only a DOCTOR whose credential an administrator has verified can
 * approve. Everything else (reject, retire, needs revision) is a documented
 * safety action, never a silent edit.
 */

import { useEffect, useMemo, useState } from 'react'
import api, { getErrorMessage } from '../services/api'
import { ErrorState, LoadingState } from '../components/States.jsx'

const FILTERS = [
  { key: 'pending', label: 'Pending review' },
  { key: 'approved', label: 'Approved' },
  { key: 'needs_revision', label: 'Needs revision' },
  { key: 'rejected', label: 'Rejected' },
  { key: 'retired', label: 'Retired' },
  { key: 'all', label: 'All' },
]

const BAND_TONE = {
  high: { color: '#b42318', background: '#fef3f2', border: '#fecdca' },
  medium: { color: '#b54708', background: '#fffaeb', border: '#fedf89' },
  routine: { color: '#475467', background: '#f9fafb', border: '#e4e7ec' },
}

function Badge({ children, tone }) {
  return <span className="badge" style={tone}>{children}</span>
}

function ReviewAction({ label, tone, disabled, onRun }) {
  return (
    <button
      type="button"
      className={`btn btn-sm ${tone === 'primary' ? 'btn-primary' : 'btn-secondary'}`}
      disabled={disabled}
      onClick={onRun}
    >
      {label}
    </button>
  )
}

export default function ClinicalReview() {
  const [queue, setQueue] = useState(null)
  const [filter, setFilter] = useState('pending')
  const [query, setQuery] = useState('')
  const [rules, setRules] = useState(null)
  const [detail, setDetail] = useState(null)
  const [loadingList, setLoadingList] = useState(true)
  const [loadingDetail, setLoadingDetail] = useState(false)
  const [error, setError] = useState(null)
  const [actionError, setActionError] = useState(null)
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState('')

  const loadQueue = () => {
    api.get('/admin/clinical-knowledge/review-queue')
      .then((r) => setQueue(r.data))
      .catch(() => setQueue(null))
  }

  const loadRules = () => {
    setLoadingList(true)
    setError(null)
    api.get('/admin/clinical-knowledge/rules', {
      params: { status: filter, q: query.trim() || undefined, limit: 100 },
    })
      .then((r) => setRules(r.data))
      .catch((err) => setError(getErrorMessage(err)))
      .finally(() => setLoadingList(false))
  }

  useEffect(loadQueue, [])
  useEffect(() => {
    const timer = setTimeout(loadRules, 250)
    return () => clearTimeout(timer)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [filter, query])

  const openRule = (id) => {
    setLoadingDetail(true)
    setActionError(null)
    setNote('')
    api.get(`/admin/clinical-knowledge/rules/${id}`)
      .then((r) => setDetail(r.data))
      .catch((err) => setActionError(getErrorMessage(err)))
      .finally(() => setLoadingDetail(false))
  }

  const decide = (decision) => {
    if (!detail) return
    setBusy(true)
    setActionError(null)
    api.post(`/admin/clinical-knowledge/rules/${detail.id}/review`, {
      decision,
      note: note.trim(),
    })
      .then(() => {
        setDetail(null)
        loadQueue()
        loadRules()
      })
      .catch((err) => setActionError(getErrorMessage(err)))
      .finally(() => setBusy(false))
  }

  const canApprove = Boolean(detail?.permissions?.can_approve)
  const noteValid = note.trim().length >= 10
  const counts = queue?.rules

  const summary = useMemo(() => ([
    { label: 'Pending', value: counts?.pending_review ?? '–' },
    { label: 'Approved', value: counts?.approved ?? '–' },
    { label: 'Needs revision', value: counts?.needs_revision ?? '–' },
    { label: 'Rejected', value: counts?.rejected ?? '–' },
    { label: 'Retired', value: counts?.retired ?? '–' },
  ]), [counts])

  return (
    <div>
      <div className="flex-between" style={{ flexWrap: 'wrap', gap: 12, marginBottom: 16 }}>
        <div>
          <h1 style={{ margin: 0 }}>Clinical Review</h1>
          <p className="muted" style={{ margin: '4px 0 0' }}>
            Review the evidence behind each clinical rule. Pending rules are never
            treated as authoritative evidence, and approval requires a verified
            clinical reviewer.
          </p>
        </div>
        <button type="button" className="btn btn-secondary btn-sm" onClick={() => { loadQueue(); loadRules() }}>
          Refresh
        </button>
      </div>

      <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginBottom: 16 }}>
        {summary.map((item) => (
          <div className="card" key={item.label} style={{ flex: '1 1 120px', padding: '12px 14px' }}>
            <div className="small muted">{item.label}</div>
            <div style={{ fontSize: 22, fontWeight: 750 }}>{item.value}</div>
          </div>
        ))}
      </div>

      <div className="card" style={{ marginBottom: 16 }}>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 10 }}>
          {FILTERS.map((item) => (
            <button
              key={item.key}
              type="button"
              className={`btn btn-sm ${filter === item.key ? 'btn-primary' : 'btn-secondary'}`}
              onClick={() => setFilter(item.key)}
            >
              {item.label}
            </button>
          ))}
        </div>
        <input
          className="input"
          placeholder="Search condition, finding, key or rationale"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
        />
        <p className="small muted" style={{ margin: '8px 0 0' }}>
          Ordered by review priority, a documentation statistic for common and
          safety-critical conditions. It is not a clinical judgement.
        </p>
      </div>

      {error && <ErrorState text={error} onRetry={loadRules} />}
      {loadingList && !rules && <LoadingState label="Loading review queue…" />}

      {rules && (
        <div className="card" style={{ marginBottom: 16 }}>
          <div className="card-head">
            <div>
              <h2 style={{ margin: 0 }}>Evidence rules</h2>
              <p className="card-sub mb-0">{rules.total} rule(s) in this filter</p>
            </div>
            <Badge>{rules.can_approve ? 'Verified reviewer' : 'Review access only'}</Badge>
          </div>
          <div style={{ display: 'grid', gap: 8 }}>
            {rules.rules.map((rule) => (
              <button
                key={rule.id}
                type="button"
                onClick={() => openRule(rule.id)}
                style={{
                  textAlign: 'left', background: '#fff', border: '1px solid var(--border)',
                  borderRadius: 10, padding: '10px 12px', cursor: 'pointer',
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap' }}>
                  <strong style={{ fontSize: 14 }}>{rule.disease}</strong>
                  <span style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                    <Badge tone={BAND_TONE[rule.priority?.band]}>
                      {rule.priority?.band || 'routine'} priority
                    </Badge>
                    <Badge>{rule.review_status}</Badge>
                  </span>
                </div>
                <div className="small" style={{ marginTop: 4 }}>
                  {rule.finding_label} · {rule.direction.replaceAll('_', ' ').toLowerCase()}
                  {rule.source_name ? ` · ${rule.source_name}` : ' · no source linked'}
                </div>
              </button>
            ))}
            {rules.rules.length === 0 && (
              <p className="small muted" style={{ margin: 0 }}>No rules in this filter.</p>
            )}
          </div>
        </div>
      )}

      {loadingDetail && <LoadingState label="Loading rule detail…" />}
      {actionError && <ErrorState text={actionError} onRetry={() => setActionError(null)} />}

      {detail && (
        <div className="card">
          <div className="card-head">
            <div>
              <p className="section-eyebrow" style={{ marginBottom: 4 }}>Rule #{detail.id}</p>
              <h2 style={{ margin: 0 }}>{detail.condition?.canonical_name}</h2>
              <p className="card-sub mb-0">{detail.finding?.label}</p>
            </div>
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => setDetail(null)}>
              Close
            </button>
          </div>

          <div className="small" style={{ display: 'grid', gap: 4, marginBottom: 12 }}>
            <div><strong>Direction:</strong> {detail.finding?.direction_meaning}</div>
            <div><strong>Weight:</strong> {detail.finding?.weight}</div>
            <div><strong>Review status:</strong> {detail.review?.status}</div>
            <div><strong>Condition profile:</strong> {detail.condition?.profile_status}</div>
            <div><strong>Priority:</strong> {detail.priority?.band} ({detail.priority?.score})</div>
          </div>

          {detail.finding?.rationale && (
            <section style={{ marginBottom: 12 }}>
              <p className="section-eyebrow">Clinical reasoning</p>
              <p className="small" style={{ margin: 0 }}>{detail.finding.rationale}</p>
            </section>
          )}

          <section style={{ marginBottom: 12 }}>
            <p className="section-eyebrow">Registered source</p>
            {detail.source ? (
              <p className="small" style={{ margin: 0 }}>
                {detail.source.url ? (
                  <a href={detail.source.url} target="_blank" rel="noreferrer">{detail.source.name}</a>
                ) : detail.source.name}
                {detail.source.organization ? ` · ${detail.source.organization}` : ''}
                {detail.source.publication_date ? ` · published ${detail.source.publication_date}` : ''}
                {detail.source.url_valid ? '' : ' · URL not verified'}
              </p>
            ) : (
              <p className="small" style={{ margin: 0, color: '#b42318' }}>
                No registered source. This rule cannot be approved.
              </p>
            )}
          </section>

          <section style={{ marginBottom: 12 }}>
            <p className="section-eyebrow">Supporting clinical evidence</p>
            {detail.supporting_evidence?.length ? (
              <ul className="small" style={{ margin: 0, paddingLeft: 18 }}>
                {detail.supporting_evidence.map((item, index) => (
                  <li key={index}>
                    {item.type === 'guideline'
                      ? `${item.title}${item.summary ? ` - ${item.summary}` : ''}`
                      : `${item.topic}: ${item.note}`}
                    {item.url ? <> · <a href={item.url} target="_blank" rel="noreferrer">source</a></> : null}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="small muted" style={{ margin: 0 }}>No condition-level evidence note or guideline is registered.</p>
            )}
          </section>

          <section style={{ marginBottom: 12 }}>
            <p className="section-eyebrow">Supporting symptoms and risk factors</p>
            <p className="small" style={{ margin: 0 }}>
              {(detail.supporting_symptoms || []).map((item) => item.symptom).join(', ')
                || 'No documented symptoms.'}
            </p>
            <p className="small muted" style={{ margin: '4px 0 0' }}>
              Risk factors: {(detail.risk_factors || []).map((item) => item.factor).join(', ')
                || 'none documented'}
            </p>
          </section>

          <section style={{ marginBottom: 12 }}>
            <p className="section-eyebrow">Contradictory findings and differentials</p>
            <p className="small" style={{ margin: 0 }}>
              {(detail.contradictory_findings || []).length
                ? detail.contradictory_findings.map((item) => `${item.disease}: ${item.direction}`).join('; ')
                : 'No stored rule contradicts this finding for the same condition.'}
            </p>
            <p className="small muted" style={{ margin: '4px 0 0' }}>
              Similar presentations: {(detail.differential_considerations || [])
                .map((item) => item.condition).join(', ') || 'none recorded'}
            </p>
          </section>

          <section style={{ marginBottom: 12 }}>
            <p className="section-eyebrow">Missing information</p>
            <p className="small" style={{ margin: 0 }}>
              {(detail.missing_information || []).join('; ') || 'None identified by the stored checklist.'}
            </p>
          </section>

          <section style={{ marginBottom: 12 }}>
            <p className="section-eyebrow">Review history</p>
            {(detail.review_history || []).length ? (
              <ul className="small" style={{ margin: 0, paddingLeft: 18 }}>
                {detail.review_history.map((item, index) => (
                  <li key={index}>
                    {item.previous_status || 'NEW'} → {item.new_status}
                    {item.reviewer_email ? ` · ${item.reviewer_email}` : ''}
                    {item.timestamp ? ` · ${new Date(item.timestamp).toLocaleString()}` : ''}
                    {item.note ? ` - ${item.note}` : ''}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="small muted" style={{ margin: 0 }}>No review decisions recorded.</p>
            )}
          </section>

          <section>
            <p className="section-eyebrow">Decision note (required, at least 10 characters)</p>
            <textarea
              className="input"
              rows={3}
              value={note}
              onChange={(event) => setNote(event.target.value)}
              placeholder="Record why this relationship is supported, rejected or needs revision."
            />
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginTop: 10 }}>
              <ReviewAction
                label={busy ? 'Saving…' : 'Approve'}
                tone="primary"
                disabled={busy || !canApprove || !noteValid}
                onRun={() => decide('APPROVE')}
              />
              <ReviewAction
                label="Needs revision"
                disabled={busy || !noteValid}
                onRun={() => decide('NEEDS_REVISION')}
              />
              <ReviewAction
                label="Reject"
                disabled={busy || !noteValid}
                onRun={() => decide('REJECT')}
              />
              <ReviewAction
                label="Retire"
                disabled={busy || !noteValid}
                onRun={() => decide('RETIRE')}
              />
            </div>
            {!canApprove && (
              <p className="small muted" style={{ margin: '8px 0 0' }}>
                Approval is limited to a DOCTOR account whose professional credential
                an administrator has verified. Administrators can reject, retire or
                request revision, but cannot approve.
              </p>
            )}
          </section>
        </div>
      )}
    </div>
  )
}
