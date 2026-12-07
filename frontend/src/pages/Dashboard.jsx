/**
 * MediMind - dashboard.
 *
 * All numbers come from real backend data:
 *   - profileAPI.summary()  -> assessments / reports / symptom records
 *   - predictionAPI.history -> recent predictions
 *   - systemAPI.health()    -> live AI system status (real booleans)
 *   - systemAPI.modelInfo() -> deployed model name + REAL measured metrics
 * Nothing is fabricated; the accuracy figure comes from the model artifact.
 */

import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import Loading from '../components/Loading.jsx'
import HowItWorks from '../components/HowItWorks.jsx'
import { useAuth } from '../context/AuthContext.jsx'
import { getErrorMessage, predictionAPI, profileAPI, reportAPI, systemAPI } from '../services/api'
import {
  IconArrowRight,
  IconBot,
  IconBrain,
  IconDatabase,
  IconFileText,
  IconPulse,
  IconSparkles,
  IconStethoscope,
  IconTrendingUp,
} from '../components/Icons.jsx'

function greeting() {
  const hour = new Date().getHours()
  if (hour < 12) return 'Good morning'
  if (hour < 17) return 'Good afternoon'
  return 'Good evening'
}

function formatDate(value) {
  if (!value) return '-'
  return new Date(value).toLocaleString(undefined, {
    day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit',
  })
}

/** Abstract neural network visualization for the assessment CTA card. */
function NeuralViz() {
  const nodes = [
    [40, 40], [130, 18], [210, 64], [110, 96], [252, 130], [60, 140],
  ]
  const links = [[0, 1], [1, 2], [0, 3], [3, 2], [2, 4], [3, 5], [4, 5]]
  return (
    <svg className="cta-neural" viewBox="0 0 300 190" aria-hidden="true">
      {links.map(([a, b], i) => (
        <line
          key={i}
          x1={nodes[a][0]} y1={nodes[a][1]}
          x2={nodes[b][0]} y2={nodes[b][1]}
          stroke="rgba(47,116,229,0.18)" strokeWidth="1.2"
        />
      ))}
      {nodes.map(([x, y], i) => (
        <circle key={i} className="neu-node" cx={x} cy={y} r={i % 2 ? 4 : 5.5}
          fill={i % 2 ? '#2dd4bf' : '#2f74e5'} />
      ))}
    </svg>
  )
}

export default function Dashboard() {
  const { user } = useAuth()
  const [summary, setSummary] = useState(null)
  const [recent, setRecent] = useState([])
  const [reports, setReports] = useState([])
  const [health, setHealth] = useState(null)
  const [model, setModel] = useState(null)
  const [loadingData, setLoadingData] = useState(true)
  const [error, setError] = useState(null)

  useEffect(() => {
    let active = true
    async function load() {
      try {
        const [summaryData, historyData, reportData] = await Promise.all([
          profileAPI.summary(),
          predictionAPI.history(8),
          reportAPI.list(),
        ])
        if (!active) return
        setSummary(summaryData)
        setRecent(historyData.predictions || [])
        setReports((reportData.reports || []).slice(0, 5))
      } catch (err) {
        if (active) setError(getErrorMessage(err))
      } finally {
        if (active) setLoadingData(false)
      }
    }
    load()
    systemAPI.health().then(setHealth).catch(() => setHealth(null))
    systemAPI.modelInfo().then(setModel).catch(() => setModel(null))
    return () => { active = false }
  }, [])

  if (loadingData) return <Loading message="Loading your dashboard…" />

  const accuracy = model?.metrics?.accuracy

  const metrics = [
    {
      label: 'Total Assessments',
      value: summary?.total_assessments ?? 0,
      icon: IconStethoscope,
      tone: '',
      trend: 'AI preliminary assessments',
    },
    {
      label: 'AI Conversations',
      value: summary?.total_symptom_records ?? 0,
      icon: IconBot,
      tone: 'cyan',
      trend: 'symptom sessions with the assistant',
    },
    {
      label: 'Saved Reports',
      value: summary?.total_reports ?? 0,
      icon: IconFileText,
      tone: 'navy',
      trend: 'available to download',
    },
    {
      label: 'Recent Predictions',
      value: recent.length,
      icon: IconBrain,
      tone: 'teal',
      trend: 'in the current view',
    },
  ]

  const aiRows = [
    { name: 'NLP Engine', icon: IconPulse, ok: !!health },
    { name: 'ML Prediction', icon: IconBrain, ok: !!health?.model_loaded },
    { name: 'Agent Workflow', icon: IconBot, ok: !!health },
    { name: 'Database', icon: IconDatabase, ok: health?.database === 'connected' },
  ]

  const latest = recent[0]

  // Spark bars from real history only (max 8, newest last)
  const chartData = [...(recent || [])].slice(0, 8).reverse()
  const maxConf = Math.max(...chartData.map((p) => p.confidence ?? 0), 0.01)

  return (
    <>
      {/* HERO */}
      <section className="hero">
        <span className="hero-badge">
          <span className={`status-dot${health ? ' pulse' : health === null ? '' : ' offline'}`} />
          AI Systems {health ? 'Operational' : health === null ? 'Checking…' : 'Degraded'}
        </span>
        <h1>{greeting()}, {user?.name?.split(' ')[0]}</h1>
        <p className="hero-sub">
          Your intelligent health assessment workspace. Analyze symptoms, review previous
          assessments, and interact with MediMind AI.
        </p>
        <div className="hero-actions">
          <Link to="/symptom-checker" className="btn btn-secondary btn-lg">
            Start Health Assessment
            <IconArrowRight size={17} />
          </Link>
          <Link to="/assistant" className="btn btn-ghost-light btn-lg">
            <IconBot size={17} />
            Talk to MediMind AI
          </Link>
        </div>
      </section>

      {error && <div className="alert alert-danger">{error}</div>}

      {/* METRICS */}
      <section className="grid-4">
        {metrics.map(({ label, value, icon: Icon, tone, trend }) => (
          <div key={label} className="card card-hover metric-card">
            <span className={`metric-icon ${tone}`}>
              <Icon size={22} />
            </span>
            <div>
              <div className="metric-value">{value}</div>
              <div className="metric-label">{label}</div>
              <div className="metric-trend">{trend}</div>
            </div>
          </div>
        ))}
      </section>

      <section className="grid-2 mt-24" style={{ gridTemplateColumns: '1.6fr 1fr', gap: 18 }}>
        {/* MAIN ASSESSMENT CARD */}
        <div className="card cta-card" style={{ marginBottom: 0 }}>
          <NeuralViz />
          <div className="card-icon" style={{ marginBottom: 12 }}>
            <IconStethoscope size={20} />
          </div>
          <h2>AI Health Assessment</h2>
          <p className="card-sub" style={{ maxWidth: 460 }}>
            Describe what you&apos;re experiencing in your own words. MediMind will analyze the
            symptoms using NLP, machine learning and its multi-agent reasoning workflow.
          </p>

          <Link to="/symptom-checker" style={{ display: 'block', textDecoration: 'none', color: 'inherit' }}>
            <div className="cta-input" role="button" tabIndex={0} aria-label="Describe your symptoms">
              <IconPulse size={19} />
              Describe your symptoms — e.g. “fever and headache for two days…”
            </div>
          </Link>

          <Link to="/symptom-checker" className="btn btn-primary btn-lg">
            Start Assessment
            <IconArrowRight size={17} />
          </Link>
        </div>

        {/* AI SYSTEM STATUS */}
        <div className="card" style={{ marginBottom: 0 }}>
          <div className="section-card-head" style={{ marginBottom: 10 }}>
            <span className="section-icon"><IconBot size={18} /></span>
            <div>
              <h3>MediMind AI Engine</h3>
              <p className="section-sub">Live system availability</p>
            </div>
          </div>

          {aiRows.map(({ name, icon: Icon, ok }) => (
            <div className="status-row" key={name}>
              <span className="status-name">
                <Icon size={15} />
                {name}
              </span>
              <span className="status-chip">
                <span className={`status-dot${ok ? ' pulse' : ' offline'}`} />
                {ok ? 'Operational' : 'Offline'}
              </span>
            </div>
          ))}

          {model?.model_name && (
            <div className="detail-table" style={{ marginTop: 14 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', padding: '7px 0', borderBottom: '1px dashed var(--border)' }}>
                <span className="muted small">Deployed model</span>
                <span style={{ fontWeight: 650, fontSize: 13 }}>{model.model_name}</span>
              </div>
              {accuracy != null && (
                <div style={{ display: 'flex', justifyContent: 'space-between', padding: '7px 0' }}>
                  <span className="muted small">Measured accuracy</span>
                  <span style={{ fontWeight: 650, fontSize: 13, color: 'var(--success)' }}>
                    {(accuracy * 100).toFixed(2)}%
                  </span>
                </div>
              )}
            </div>
          )}
        </div>
      </section>

      <section className="grid-2 mt-24">
        {/* RECENT ASSESSMENT */}
        <div className="card">
          <div className="card-head">
            <div>
              <h2>Recent Assessment</h2>
              <p className="card-sub mb-0">Your latest AI preliminary assessment.</p>
            </div>
            <Link to="/symptom-checker" className="btn btn-secondary btn-sm">
              New <IconArrowRight size={14} />
            </Link>
          </div>

          {latest ? (
            <>
              <div className="detected-panel" style={{ margin: '0 0 14px' }}>
                <div className="detected-head">
                  <IconBrain size={15} />
                  Latest assessment
                </div>
                <div className="flex-between">
                  <div>
                    <div className="small muted">Possible condition</div>
                    <div style={{ fontSize: 19, fontWeight: 750 }}>{latest.predicted_condition}</div>
                    <div className="small muted">{formatDate(latest.created_at)}</div>
                  </div>
                  <span className="badge badge-teal" style={{ fontSize: 13, padding: '5px 13px' }}>
                    {latest.confidence != null
                      ? `${(latest.confidence * 100).toFixed(1)}% model score`
                      : 'Evidence-gated result'}
                  </span>
                </div>
              </div>
              <div className="list-item" style={{ borderBottom: 'none', paddingTop: 2 }}>
                <div>
                  <div className="list-sub" style={{ fontWeight: 600, color: 'var(--text-soft)' }}>
                    Symptoms analyzed
                  </div>
                  <div className="small muted">
                    {(latest.symptoms || []).slice(0, 5).join(', ') || '—'}
                    {(latest.symptoms || []).length > 5 && ` +${latest.symptoms.length - 5} more`}
                  </div>
                </div>
                <Link to="/prediction" className="btn btn-secondary btn-sm">View results</Link>
              </div>
            </>
          ) : (
            <div className="empty-state">
              <div className="empty-icon"><IconStethoscope size={30} /></div>
              <h2>No health assessments yet</h2>
              <p>Start your first assessment to see your AI-generated results here.</p>
              <Link to="/symptom-checker" className="btn btn-primary btn-sm">Start Assessment</Link>
            </div>
          )}

          {/* Confidence history chart - only when enough real history exists */}
          {chartData.length > 1 ? (
            <div style={{ marginTop: 18, paddingTop: 16, borderTop: '1px solid var(--border)' }}>
              <div className="flex-between">
                <span className="section-eyebrow">
                  <IconTrendingUp size={13} />
                  Assessment history
                </span>
                <span className="small muted">last {chartData.length} assessments</span>
              </div>
              <div className="mini-chart" aria-hidden="true">
                {chartData.map((p) => (
                  <div
                    key={p.id}
                    className="bar"
                    title={`${p.predicted_condition} — ${((p.confidence ?? 0) * 100).toFixed(1)}%`}
                    style={{ height: `${Math.max(8, ((p.confidence ?? 0) / maxConf) * 100)}%` }}
                  />
                ))}
              </div>
            </div>
          ) : (
            <div className="history-empty">
              <div className="he-bars" aria-hidden="true">
                <span style={{ height: '60%' }} />
                <span style={{ height: '90%' }} />
                <span style={{ height: '45%' }} />
              </div>
              <span>Assessment trends will appear after more assessments.</span>
            </div>
          )}
        </div>

        {/* RECENT REPORTS */}
        <div className="card">
          <div className="card-head">
            <div>
              <h2>Recent Reports</h2>
              <p className="card-sub mb-0">Saved assessment reports you can review or download.</p>
            </div>
            {reports.length > 0 && (
              <Link to="/reports" className="btn btn-secondary btn-sm">All reports</Link>
            )}
          </div>

          {reports.length === 0 ? (
            <div className="empty-state">
              <div className="empty-icon"><IconFileText size={30} /></div>
              <h2>No reports available</h2>
              <p>Generate a report after your next assessment.</p>
            </div>
          ) : (
            reports.map((report) => (
              <div key={report.id} className="list-item">
                <div>
                  <div className="list-title">{report.condition || `Report #${report.id}`}</div>
                  <div className="list-sub">{formatDate(report.created_at)}</div>
                </div>
                <Link to={`/reports/${report.id}`} className="btn btn-secondary btn-sm">
                  View
                </Link>
              </div>
            ))
          )}
        </div>
      </section>

      {/* TRANSPARENCY */}
      <div className="mt-24">
        <HowItWorks />
      </div>
    </>
  )
}
