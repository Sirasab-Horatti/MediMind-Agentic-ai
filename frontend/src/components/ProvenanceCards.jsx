/**
 * MediMind 9.0 - Provenance / evidence card (§34/§45).
 *
 * Answers "Why this recommendation?" and "Evidence used" for the ML
 * assessment: shows the linked disease knowledge (ICD-11 code, guideline
 * sources, tests commonly discussed) with source attribution. The ML
 * prediction itself is never overridden - this card is context only.
 *
 * Also renders the 9.0 evidence-grounded assessment provenance when a
 * /clinical/recommendations/assess result is provided: patient data,
 * report data, disease knowledge, evidence sources with tier, date and
 * jurisdiction.
 */

import { IconInfo } from './Icons.jsx'

function TierBadge({ tier }) {
  if (!tier) return null
  const tone = { 1: '#047857', 2: '#1d4ed8', 3: '#7c3aed', 4: '#92400e' }
  return (
    <span
      className="badge"
      style={{ color: tone[tier], borderColor: tone[tier] }}
      title={
        tier === 1
          ? 'Tier 1: official / national / international guideline'
          : tier === 2
            ? 'Tier 2: specialty professional organization'
            : tier === 3
              ? 'Tier 3: peer-reviewed evidence'
              : 'Tier 4: academic hospital education (supplementary only)'
      }
    >
      Tier {tier}
    </span>
  )
}

export function DiseaseKnowledgeCard({ link }) {
  if (!link || !link.disease) return null
  const { disease, codes = [], tests_commonly_discussed: tests = [], guidelines = [] } = link

  return (
    <div className="card" style={{ borderColor: 'var(--border, #e2e8f0)' }}>
      <div className="card-head">
        <div>
          <h2>
            <IconInfo size={16} style={{ verticalAlign: '-2px', marginRight: 6 }} />
            Why this knowledge?
          </h2>
          <p className="card-sub mb-0">
            Based on: <strong>ML prediction</strong> (shown unchanged above) +{' '}
            <strong>provenanced disease knowledge</strong>. Knowledge never re-scores or
            overrides the model result.
          </p>
        </div>
      </div>

      <p className="small" style={{ margin: '8px 0' }}>
        <strong>{disease.canonical_name}</strong>
        {disease.common_name && disease.common_name !== disease.canonical_name && (
          <span className="muted"> · {disease.common_name}</span>
        )}
        {codes.map((c) => (
          <span key={`${c.code_system}-${c.code}`} className="badge" style={{ marginLeft: 6 }}>
            {c.code_system} {c.code}
          </span>
        ))}
      </p>
      {disease.description && <p className="small muted" style={{ marginTop: 0 }}>{disease.description}</p>}

      {guidelines.length > 0 && (
        <>
          <strong className="small">Evidence used</strong>
          <ul className="small" style={{ margin: '4px 0 8px', paddingLeft: 18 }}>
            {guidelines.map((g, index) => (
              <li key={index}>
                {g.title}
                {g.version ? ` (v${g.version})` : ''} · jurisdiction {g.jurisdiction}
              </li>
            ))}
          </ul>
        </>
      )}

      {tests.length > 0 && (
        <>
          <strong className="small">Tests commonly discussed</strong>
          <p className="small muted" style={{ margin: '4px 0 0' }}>
            {tests.map((t) => t.test_name).join(' · ')} — discussion material for a
            professional visit, never an order.
          </p>
        </>
      )}

      <p className="small muted" style={{ margin: '10px 0 0' }}>{link.limitations}</p>
    </div>
  )
}

export function EvidenceProvenanceCard({ assessment }) {
  if (!assessment) return null
  const a = assessment.assessment || assessment
  const evidence = a.evidence || {}
  const sources = evidence.sources || []
  const conflict = evidence.conflict_disclosure
  const jurisdiction = assessment.jurisdiction
  const reported = a.supporting_information?.reported_symptoms || []

  return (
    <div className="card">
      <div className="card-head">
        <div>
          <h2>Why this recommendation? · Evidence used</h2>
          <p className="card-sub mb-0">
            Every suggestion is traceable: patient data → disease knowledge → clinical
            rule → evidence source. {jurisdiction ? `Jurisdiction: ${jurisdiction}.` : ''}
          </p>
        </div>
      </div>

      {reported.length > 0 && (
        <p className="small" style={{ margin: '8px 0' }}>
          <strong>Basis:</strong> reported symptoms ({reported.join(', ')}) matched against
          provenanced disease knowledge.
        </p>
      )}

      {sources.length > 0 ? (
        <>
          <strong className="small">Evidence sources (authority tier order)</strong>
          <ul className="small" style={{ margin: '4px 0 8px', paddingLeft: 18 }}>
            {sources.slice(0, 8).map((s, index) => (
              <li key={s.source_key || index}>
                {s.name}
                {s.organization ? ` — ${s.organization}` : ''}{' '}
                <TierBadge tier={s.authority_tier} />{' '}
                {s.publication_date && (
                  <span className="muted">· source date {s.publication_date}</span>
                )}
                {s.jurisdiction && <span className="muted"> · {s.jurisdiction}</span>}
              </li>
            ))}
          </ul>
        </>
      ) : (
        <p className="small muted" style={{ margin: '8px 0' }}>
          No verified source is available for this item — nothing was invented.
        </p>
      )}

      {conflict && (
        <p className="small" style={{ margin: 0 }}>
          <strong>Guidance differs by organization/jurisdiction/date:</strong> {conflict.topic}.
          {conflict.resolution_note ? ` ${conflict.resolution_note}` : ''}
        </p>
      )}

      {a.missing_information?.length > 0 && (
        <p className="small muted" style={{ margin: '8px 0 0' }}>
          Missing information that would improve the assessment: {a.missing_information.join('; ')}.
        </p>
      )}
    </div>
  )
}

export default { DiseaseKnowledgeCard, EvidenceProvenanceCard }
