/**
 * MediMind 4.0 - Model Laboratory (/model-lab).
 *
 * Displays the REAL evaluation metrics stored in the training artifacts
 * (ml/models/model_comparison.json) for every candidate classifier, plus
 * the deployed model's identity and the model version registry.
 * Metrics are never hardcoded and never invented.
 */

import { useCallback, useEffect, useState } from 'react'
import Loading from '../components/Loading.jsx'
import { EmptyState, ErrorState } from '../components/States.jsx'
import { getErrorMessage, modelAPI } from '../services/api'
import { IconCpu, IconLayers } from '../components/Icons.jsx'

const METRIC_LABELS = [
  ['accuracy', 'Accuracy'],
  ['precision', 'Precision'],
  ['recall', 'Recall'],
  ['f1', 'F1-score'],
]

function pct(v) {
  return v != null ? `${(v * 100).toFixed(2)}%` : '—'
}

function prettyModel(name) {
  return (name || '').replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase())
}

export default function ModelLab() {
  const [catalog, setCatalog] = useState(null)
  const [versions, setVersions] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [notice, setNotice] = useState(null)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [cat, vers] = await Promise.all([
        modelAPI.catalog(),
        modelAPI.versions().catch(() => ({ versions: [] })),
      ])
      setCatalog(cat)
      setVersions(vers)
    } catch (err) {
      setError(getErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { load() }, [load])

  async function registerVersion(e) {
    e.preventDefault()
    const form = e.target
    try {
      await modelAPI.registerVersion({
        version: form.version.value,
        algorithm: form.algorithm.value,
      })
      setNotice('Version registered as CANDIDATE (deployment is a separate, explicit decision).')
      form.reset()
      await load()
    } catch (err) {
      setNotice(getErrorMessage(err))
    }
  }

  if (loading) return <Loading message="Loading model laboratory…" />
  if (error) return <ErrorState title="Could not load model data" text={error} onRetry={load} />
  if (!catalog || !catalog.models?.length) {
    return (
      <EmptyState
        icon={IconCpu}
        title="No model artifacts found"
        text="Train the models first with `python ml/train.py`."
      />
    )
  }

  const best = Math.max(...catalog.models.map((m) => m.metrics?.f1 ?? 0))
  const dataset = catalog.dataset || {}

  return (
    <>
      <div className="alert alert-warning" style={{ marginBottom: 18 }}>
        Metrics were computed during training on a held-out test split of the symptom dataset.
        They measure text-classification performance — not clinical effectiveness. The deployed
        model is never switched automatically.
      </div>

      {/* Deployed model banner */}
      <div className="card" style={{ marginBottom: 18 }}>
        <div className="card-head">
          <div>
            <h2>Deployed Model</h2>
            <p className="card-sub mb-0">{catalog.feature_representation}</p>
          </div>
          <span className="badge badge-success">ACTIVE</span>
        </div>
        <div className="grid-4" style={{ gap: 12 }}>
          {catalog.models
            .filter((m) => m.deployed)
            .flatMap((m) =>
              METRIC_LABELS.map(([key, label]) => (
                <div key={label} className="metric-card" style={{ padding: '12px 14px' }}>
                  <div className="metric-value" style={{ fontSize: 24 }}>{pct(m.metrics?.[key])}</div>
                  <div className="metric-label">{label} · {prettyModel(m.model)}</div>
                </div>
              )),
            )}
        </div>
      </div>

      {/* Comparison */}
      <div className="card" style={{ marginBottom: 18 }}>
        <div className="card-head">
          <div>
            <h2>Model Comparison</h2>
            <p className="card-sub mb-0">
              All five candidate classifiers share the same TF-IDF feature representation, so
              their metrics are directly comparable.
            </p>
          </div>
          <span className="section-eyebrow"><IconLayers size={13} /> held-out test set</span>
        </div>

        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', minWidth: 640 }}>
            <thead>
              <tr style={{ textAlign: 'left', borderBottom: '1px solid var(--border)' }}>
                <th style={th}>Model</th>
                <th style={th}>Status</th>
                {METRIC_LABELS.map(([, label]) => <th key={label} style={th}>{label}</th>)}
                <th style={th}>F1 vs best</th>
              </tr>
            </thead>
            <tbody>
              {catalog.models.map((m) => (
                <tr key={m.model} style={{ borderBottom: '1px solid var(--border)' }}>
                  <td style={td}>
                    <strong>{prettyModel(m.model)}</strong>
                    {m.train_seconds != null && (
                      <div className="small muted">trained in {m.train_seconds}s</div>
                    )}
                  </td>
                  <td style={td}>
                    <span className={`badge ${m.deployed ? 'badge-success' : 'badge-muted'}`}>
                      {m.status}
                    </span>
                  </td>
                  {METRIC_LABELS.map(([key]) => (
                    <td key={key} style={td}>{pct(m.metrics?.[key])}</td>
                  ))}
                  <td style={{ ...td, minWidth: 140 }}>
                    <div style={{ background: 'var(--bg-soft)', borderRadius: 6, height: 8, overflow: 'hidden' }}>
                      <div
                        style={{
                          width: `${((m.metrics?.f1 ?? 0) / (best || 1)) * 100}%`,
                          height: '100%',
                          background: m.deployed ? 'var(--teal-500, #14b8a6)' : 'var(--blue-600, #2f74e5)',
                          borderRadius: 6,
                        }}
                      />
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Dataset + versions */}
      <div className="grid-2">
        <div className="card">
          <div className="card-head">
            <div>
              <h2>Training Dataset</h2>
              <p className="card-sub mb-0">Stored dataset inspection from training time.</p>
            </div>
          </div>
          {dataset.total_records ? (
            <div className="detail-table">
              {[
                ['Total records', dataset.total_records],
                ['Disease classes', dataset.disease_classes],
                ['Unique symptoms', dataset.unique_symptoms],
                ['Min class samples', dataset.min_class_samples],
                ['Max class samples', dataset.max_class_samples],
              ].map(([k, v]) => (
                <div key={k} style={{ display: 'flex', justifyContent: 'space-between', padding: '7px 0', borderBottom: '1px dashed var(--border)' }}>
                  <span className="muted small">{k}</span>
                  <span style={{ fontWeight: 650, fontSize: 13 }}>{v ?? '—'}</span>
                </div>
              ))}
            </div>
          ) : (
            <EmptyState title="Dataset inspection unavailable" text="Run `python ml/train.py` to (re)generate artifacts." />
          )}
        </div>

        <div className="card">
          <div className="card-head">
            <div>
              <h2>Version Registry</h2>
              <p className="card-sub mb-0">Metadata only — registering never switches the deployed model.</p>
            </div>
          </div>

          {notice && <div className="alert alert-success" style={{ marginBottom: 10 }}>{notice}</div>}

          <form onSubmit={registerVersion} style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 12 }}>
            <input name="version" className="input" placeholder="Version (e.g. v1.1-tuned)" required maxLength={60} style={{ flex: '1 1 140px' }} />
            <input name="algorithm" className="input" placeholder="Algorithm" required maxLength={80} style={{ flex: '1 1 140px' }} />
            <button type="submit" className="btn btn-secondary btn-sm">Register</button>
          </form>

          {(versions?.versions || []).length === 0 ? (
            <EmptyState
              icon={IconCpu}
              title="No versions registered yet"
              text="The deployed model is tracked in the training artifact; register candidate versions here."
            />
          ) : (
            versions.versions.map((v) => (
              <div key={v.id} className="list-item">
                <div>
                  <div className="list-title">{v.version}</div>
                  <div className="list-sub">{v.algorithm} · {v.status}</div>
                </div>
                <span className={`badge ${v.status === 'ACTIVE' ? 'badge-success' : v.status === 'RETIRED' ? 'badge-muted' : 'badge-teal'}`}>
                  {v.status}
                </span>
              </div>
            ))
          )}
        </div>
      </div>
    </>
  )
}

const th = { padding: '11px 14px', fontSize: 12, textTransform: 'uppercase', letterSpacing: '0.04em', color: 'var(--text-soft)' }
const td = { padding: '11px 14px' }
