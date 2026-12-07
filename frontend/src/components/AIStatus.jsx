/**
 * MediMind 6.5 - AI status components.
 *
 * AIStatusBadge       - compact online / limited / unavailable indicator
 * AIUnavailableBanner - explains that ONLY the assistant is affected
 * AIRetryButton       - re-checks AI availability on demand
 * FallbackNotice      - marks deterministic local responses
 *
 * Design rules (spec sections 5, 22, 34):
 *   - clear, non-alarming language;
 *   - a conversational-AI failure must never make the whole app look down;
 *   - status always reflects actual health - never a fake "AI online".
 */

import { IconRefresh } from './Icons.jsx'

const STATUS_META = {
  available: { dot: 'ok', label: 'MediMind AI Online', cls: 'available' },
  degraded: { dot: 'warn', label: 'MediMind AI Limited Mode', cls: 'degraded' },
  fallback: { dot: 'warn', label: 'MediMind AI Limited Mode', cls: 'fallback' },
  unavailable: { dot: 'off', label: 'MediMind AI Assistant temporarily unavailable', cls: 'unavailable' },
  loading: { dot: 'idle', label: 'Checking AI status…', cls: 'loading' },
}

export function AIStatusBadge({ status, detail, compact = false }) {
  const meta = STATUS_META[status] || STATUS_META.loading
  return (
    <div className={`ai-status-badge ${meta.cls}${compact ? ' compact' : ''}`} role="status">
      <span className={`ai-status-dot ${meta.dot}`} aria-hidden="true" />
      <span>{meta.label}</span>
      {status === 'fallback' && !compact && (
        <span className="small muted">· structured assistant active</span>
      )}
      {status === 'degraded' && !compact && detail?.primary_configured && (
        <span className="small muted">· recovering</span>
      )}
    </div>
  )
}

export function AIUnavailableBanner({ status = 'unavailable', detail, onRetry, children }) {
  if (status === 'available') return null
  const degraded = status === 'degraded' || status === 'fallback'
  return (
    <div
      className={degraded ? 'alert alert-warning ai-banner' : 'alert alert-danger ai-banner'}
      role="status"
    >
      <strong>
        {degraded
          ? 'MediMind AI Assistant is running in Limited Mode.'
          : 'MediMind AI Assistant is temporarily unavailable.'}
      </strong>
      <p className="small" style={{ margin: '4px 0 0' }}>
        Your health assessment, report analysis and all other MediMind features remain
        available. {degraded
          ? 'The structured assistant is answering with verified, deterministic responses.'
          : 'The structured assistant will answer with verified, deterministic responses.'}
      </p>
      {children}
      {onRetry && (
        <div style={{ marginTop: 8 }}>
          <AIRetryButton onRetry={onRetry} />
        </div>
      )}
    </div>
  )
}

export function AIRetryButton({ onRetry, label = 'Check AI status', busy = false }) {
  return (
    <button type="button" className="btn btn-secondary btn-sm" onClick={onRetry} disabled={busy}>
      <IconRefresh size={14} />
      {label}
    </button>
  )
}

export function FallbackNotice({ source, tone = 'info' }) {
  if (!source || source === 'ai_assistant') return null
  const meta = {
    structured_assistant: {
      label: 'Structured MediMind Assistant',
      text: 'Answered deterministically from your data and MediMind\'s rules — no external AI involved.',
    },
    evidence_based_explanation: {
      label: 'Evidence-Based Explanation',
      text: 'Composed from your authorized report data and cited medical evidence sources.',
    },
    cardiac_report_analyzer: {
      label: 'Cardiac Report Analyzer',
      text: 'Produced by the specialized cardiac analysis pipeline with source attribution.',
    },
    ml_assessment: {
      label: 'ML Assessment',
      text: 'Computed locally by the trained prediction model.',
    },
    doctor_review: {
      label: 'Doctor Review',
      text: 'Written by your reviewing clinician.',
    },
  }[source]
  if (!meta) return null
  return (
    <div className={`fallback-notice ${tone}`} title={meta.text}>
      <span className="fallback-notice-label">{meta.label}</span>
    </div>
  )
}
