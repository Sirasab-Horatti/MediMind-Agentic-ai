/**
 * MediMind 7.0 - evidence components (§11/§12/§20).
 *
 * SourceBadge        - compact citation chip (source name + org)
 * EvidenceCard       - "Evidence used" block + "Why am I seeing this?"
 * ProvenanceBadge    - response source label (never mixed)
 * MedicalKnowledgeCard - education answer with citation
 *
 * These extend the 6.5 AIStatus design language; nothing is redesigned.
 */

import { IconInfo } from './Icons.jsx'

export function SourceBadge({ source }) {
  if (!source) return null
  const name = source.source_name || source.source || 'Source'
  return (
    <a
      className="source-badge"
      href={source.url || undefined}
      target={source.url ? '_blank' : undefined}
      rel="noreferrer"
      title={[source.document_title, source.section].filter(Boolean).join(' · ')}
      onClick={source.url ? undefined : (e) => e.preventDefault()}
    >
      <span className="source-badge-name">{name}</span>
      {source.organization && <span className="source-badge-org">{source.organization}</span>}
    </a>
  )
}

export function EvidenceCard({ sources, why, relevance }) {
  if (!sources || sources.length === 0) return null
  return (
    <div className="evidence-card" role="group" aria-label="Evidence used">
      <div className="evidence-card-title">Evidence used</div>
      <div className="evidence-card-sources">
        {sources.map((source, index) => (
          <SourceBadge key={source.source_key || index} source={source} />
        ))}
      </div>
      {relevance != null && (
        <div className="small muted evidence-relevance">
          Match relevance: {Math.round(relevance * 100)}%
        </div>
      )}
      {why && (
        <details className="evidence-why">
          <summary className="small">Why am I seeing this?</summary>
          <p className="small muted" style={{ margin: '4px 0 0' }}>{why}</p>
        </details>
      )}
    </div>
  )
}

const PROVENANCE_META = {
  'AI Assistant': { tone: 'blue' },
  'Structured MediMind Assistant': { tone: 'slate' },
  'Medical Evidence Answer': { tone: 'green' },
  'Cardiac Report Analyzer': { tone: 'red' },
  'Patient Report Analysis': { tone: 'teal' },
  'ML Assessment': { tone: 'violet' },
  'Doctor Review': { tone: 'amber' },
}

export function ProvenanceBadge({ label }) {
  if (!label) return null
  const meta = PROVENANCE_META[label] || { tone: 'slate' }
  return (
    <span className={`provenance-badge tone-${meta.tone}`} title={label}>
      {label}
    </span>
  )
}

export function MedicalKnowledgeCard({ question, answer, sources, why, disclaimer, relevance }) {
  return (
    <div className="medical-knowledge-card">
      {question && <div className="mkc-question">{question}</div>}
      <div className="mkc-answer">{answer}</div>
      <EvidenceCard sources={sources} why={why} relevance={relevance} />
      {disclaimer && <div className="small muted mkc-disclaimer">{disclaimer}</div>}
    </div>
  )
}
