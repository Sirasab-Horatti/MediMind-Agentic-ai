/**
 * MediMind 9.0 - Admin Clinical Knowledge Center (/admin/clinical-knowledge,
 * spec §38/§39).
 *
 * One dashboard over the global clinical knowledge layer: source registry
 * (tier-grouped §39 dashboard), disease master, clinical rules, reference
 * ranges, guideline conflicts, pending ingestion reviews, outdated sources
 * and knowledge-quality checks.
 *
 * Admins approve/retire/review/version - they never silently edit source
 * documents (§20/§38). WHO population statistics are labelled POPULATION
 * STATISTICS and never treated as personal data (§41).
 */

import { useEffect, useState } from 'react'
import api, { getErrorMessage, medicineReviewAPI } from '../services/api'
import { ErrorState, LoadingState } from '../components/States.jsx'
import { IconRefresh } from '../components/Icons.jsx'

const TIER_LABELS = {
  1: 'Tier 1 — Official / National / International Guidelines',
  2: 'Tier 2 — Specialty Professional Organizations',
  3: 'Tier 3 — Peer-reviewed Evidence',
  4: 'Tier 4 — Academic / Tertiary Medical Centers (education-only)',
}

const STATUS_TONE = {
  ACTIVE: '#047857',
  APPROVED: '#047857',
  OUTDATED: '#b45309',
  REVIEW_REQUIRED: '#b45309',
  RETIRED: '#6b7280',
  NEW: '#2563eb',
  QUALITY_CHECK: '#2563eb',
  REJECTED: '#b91c1c',
}

function Badge({ children, tone }) {
  return (
    <span className="badge" style={tone ? { color: tone, borderColor: tone } : undefined}>
      {children}
    </span>
  )
}

function Section({ title, subtitle, children }) {
  return (
    <div className="card" style={{ padding: 20, marginBottom: 18 }}>
      <h3 style={{ fontSize: 17, margin: 0 }}>{title}</h3>
      {subtitle && (
        <p className="small muted" style={{ margin: '4px 0 12px' }}>{subtitle}</p>
      )}
      {children}
    </div>
  )
}

export default function AdminClinicalKnowledge() {
  const [data, setData] = useState(null)
  const [reviewDashboard, setReviewDashboard] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [busyDoc, setBusyDoc] = useState(null)
  const [actionError, setActionError] = useState(null)
  const [medicines, setMedicines] = useState([])
  const [medBusy, setMedBusy] = useState(null)
  const [medError, setMedError] = useState(null)
  const [medComments, setMedComments] = useState({})
  const [openMedicine, setOpenMedicine] = useState(null)
  const [medHistory, setMedHistory] = useState({})

  const load = () => {
    setLoading(true)
    setError(null)
    api.get('/admin/clinical-knowledge')
      .then((r) => setData(r.data))
      .catch((err) => setError(getErrorMessage(err)))
      .finally(() => setLoading(false))
  }

  useEffect(load, [])

  useEffect(() => {
    api.get('/admin/clinical-knowledge/review-dashboard')
      .then((r) => setReviewDashboard(r.data))
      .catch(() => setReviewDashboard(null))
  }, [])

  const loadMedicines = () => {
    medicineReviewAPI.list()
      .then((r) => setMedicines(r.medicines || []))
      .catch((err) => setMedError(getErrorMessage(err)))
  }

  useEffect(loadMedicines, [])

  const reviewMedicine = (id, decision) => {
    setMedBusy(id)
    setMedError(null)
    medicineReviewAPI.review(id, decision, medComments[id] || null)
      .then(loadMedicines)
      .catch((err) => setMedError(getErrorMessage(err)))
      .finally(() => setMedBusy(null))
  }

  const toggleMedicine = (id) => {
    const next = openMedicine === id ? null : id
    setOpenMedicine(next)
    if (next && !medHistory[next]) {
      medicineReviewAPI.history(next)
        .then((r) => setMedHistory((current) => ({ ...current, [next]: r })))
        .catch((err) => setMedError(getErrorMessage(err)))
    }
  }

  const submitMedicine = (id) => {
    setMedBusy(id)
    setMedError(null)
    medicineReviewAPI.submit(id)
      .then(loadMedicines)
      .catch((err) => setMedError(getErrorMessage(err)))
      .finally(() => setMedBusy(null))
  }

  const transitionDocument = (documentId, action) => {
    setBusyDoc(documentId)
    setActionError(null)
    api.post(`/admin/clinical-knowledge/documents/${documentId}/transition`, { action })
      .then(load)
      .catch((err) => setActionError(getErrorMessage(err)))
      .finally(() => setBusyDoc(null))
  }

  if (loading) return <LoadingState label="Loading clinical knowledge center…" />
  if (error) return <ErrorState title="Could not load clinical knowledge" text={error} onRetry={load} />

  const quality = data?.data_quality || {}
  const totals = quality.totals || {}

  return (
    <>
      <p className="page-intro">
        Global clinical knowledge registry — sources, diseases, guidelines, rules,
        ranges and conflicts. Admins approve, retire, review and version knowledge;
        they never silently edit source documents. New clinical guidance always
        passes the approval chain before it becomes active.
      </p>

      {/* ---------------- Clinical review & evidence quality (11.0) ---------------- */}
      {reviewDashboard?.summary && (
        <Section
          title="Clinical review & evidence quality (11.0)"
          subtitle="Read-only. Only a verified clinician can approve a rule or profile; approval remains a separate audited action."
        >
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: 10 }}>
            {[
              ['Profiles pending review', reviewDashboard.summary.profiles_pending_review],
              ['Rules pending review', reviewDashboard.summary.rules_pending_review],
              ['Rules approved', reviewDashboard.summary.rules_approved],
              ['Investigations incomplete', reviewDashboard.summary.tests_incomplete],
              ['Outdated sources', reviewDashboard.summary.sources_outdated],
              ['Profiles with relationship gaps', reviewDashboard.summary.profiles_with_relationship_gaps],
              ['Open guideline conflicts', reviewDashboard.summary.open_guideline_conflicts],
              ['Unresolvable rule keys', reviewDashboard.summary.unresolvable_rule_keys],
            ].map(([label, value]) => (
              <div key={label} style={{ border: '1px solid var(--border, #ddd)', borderRadius: 8, padding: 10 }}>
                <div style={{ fontSize: 22, fontWeight: 700 }}>{value}</div>
                <div className="small muted">{label}</div>
              </div>
            ))}
          </div>
          {(reviewDashboard.profiles.pending_review || []).length > 0 && (
            <div style={{ marginTop: 14 }}>
              <strong className="small">Profiles awaiting review (lowest completeness first)</strong>
              <ul className="small muted" style={{ margin: '6px 0 0', paddingLeft: 18 }}>
                {reviewDashboard.profiles.pending_review.slice(0, 8).map((profile) => (
                  <li key={profile.disease_id}>
                    {profile.canonical_name}
                    {profile.completeness != null && ` — ${Math.round(profile.completeness * 100)}% of the documented checklist`}
                    {profile.gaps && profile.gaps !== '[]' && ` · missing ${profile.gaps}`}
                  </li>
                ))}
              </ul>
            </div>
          )}
          {(reviewDashboard.conflicts.contradictory_rules || []).length > 0 && (
            <p className="small" style={{ margin: '10px 0 0', color: '#b54708' }}>
              {reviewDashboard.conflicts.contradictory_rules.length} rule(s) support and weaken the same finding.
            </p>
          )}
        </Section>
      )}

      {/* ---------------- Source dashboard (§39) ---------------- */}
      <Section
        title="Source dashboard"
        subtitle="Tiered authority registry. Academic-hospital material is supplementary education and never guideline-equivalent (§1)."
      >
        {(data.sources || []).length === 0 && (
          <p className="small muted" style={{ margin: 0 }}>No sources registered.</p>
        )}
        {[1, 2, 3, 4].map((tier) => {
          const rows = (data.sources || []).filter((s) => s.authority_tier === tier)
          if (rows.length === 0) return null
          return (
            <div key={tier} style={{ marginBottom: 14 }}>
              <strong className="small">{TIER_LABELS[tier]}</strong>
              <table style={{ width: '100%', borderCollapse: 'collapse', marginTop: 6 }} className="small">
                <thead>
                  <tr style={{ textAlign: 'left', borderBottom: '1px solid var(--border, #ddd)' }}>
                    <th style={{ padding: '4px 8px' }}>Source</th>
                    <th style={{ padding: '4px 8px' }}>Type</th>
                    <th style={{ padding: '4px 8px' }}>Country</th>
                    <th style={{ padding: '4px 8px' }}>Jurisdiction</th>
                    <th style={{ padding: '4px 8px' }}>Version</th>
                    <th style={{ padding: '4px 8px' }}>Verified</th>
                    <th style={{ padding: '4px 8px' }}>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((s) => (
                    <tr key={s.source_key} style={{ borderBottom: '1px solid var(--border, #eee)' }}>
                      <td style={{ padding: '4px 8px' }}>
                        {s.name}
                        <span className="muted"> · {s.organization}</span>
                      </td>
                      <td style={{ padding: '4px 8px' }}>{s.source_type}</td>
                      <td style={{ padding: '4px 8px' }}>{s.country || '—'}</td>
                      <td style={{ padding: '4px 8px' }}>{s.jurisdiction}</td>
                      <td style={{ padding: '4px 8px' }}>{s.version || '—'}</td>
                      <td style={{ padding: '4px 8px' }}>
                        {s.last_verified ? new Date(s.last_verified).toLocaleDateString() : '—'}
                      </td>
                      <td style={{ padding: '4px 8px' }}>
                        <Badge tone={STATUS_TONE[s.status]}>{s.status}</Badge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )
        })}
      </Section>

      {/* ---------------- Pending ingestion reviews (§20) ---------------- */}
      <Section
        title="Pending reviews"
        subtitle="NEW → QUALITY_CHECK → REVIEW_REQUIRED → APPROVED → ACTIVE. Nothing becomes active without explicit approval."
      >
        {(data.pending_reviews || []).length === 0 ? (
          <p className="small muted" style={{ margin: 0 }}>No documents awaiting review.</p>
        ) : (
          <ul className="small" style={{ margin: 0, paddingLeft: 0, listStyle: 'none' }}>
            {data.pending_reviews.map((doc) => (
              <li key={doc.id} style={{ display: 'flex', alignItems: 'center', gap: 10, padding: '8px 0', borderBottom: '1px solid var(--border, #eee)', flexWrap: 'wrap' }}>
                <Badge tone={STATUS_TONE[doc.status]}>{doc.status}</Badge>
                <strong>{doc.title}</strong>
                <span className="muted">{doc.document_type}{doc.version ? ` · v${doc.version}` : ''}</span>
                <span style={{ flex: 1 }} />
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  disabled={busyDoc === doc.id}
                  onClick={() => transitionDocument(doc.id, 'advance')}
                >
                  Advance
                </button>
                {doc.status === 'REVIEW_REQUIRED' && (
                  <button
                    type="button"
                    className="btn btn-primary btn-sm"
                    disabled={busyDoc === doc.id}
                    onClick={() => transitionDocument(doc.id, 'approve')}
                  >
                    Approve
                  </button>
                )}
                {(doc.status === 'APPROVED' || doc.status === 'ACTIVE') && (
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    disabled={busyDoc === doc.id}
                    onClick={() => transitionDocument(doc.id, 'retire')}
                  >
                    Retire
                  </button>
                )}
              </li>
            ))}
          </ul>
        )}
        {actionError && <p className="small" style={{ color: '#b91c1c', marginTop: 8 }}>{actionError}</p>}
      </Section>

      {/* ---------------- Medicine guidance review (9.2) ---------------- */}
      <Section
        title="Medicine guidance review (9.3)"
        subtitle="Only APPROVED entries can appear in patient-facing guidance. Seeded entries are pending on purpose. Approval requires a DOCTOR account verified as a clinical reviewer — administrator permissions alone are never clinical authority."
      >
        {medError && <p className="small" style={{ color: '#b91c1c' }}>{medError}</p>}
        {medicines.length === 0 ? (
          <p className="small muted" style={{ margin: 0 }}>No medicine entries.</p>
        ) : (
          <ul className="small" style={{ margin: 0, paddingLeft: 0, listStyle: 'none' }}>
            {medicines.map((m) => (
              <li key={m.id} style={{ padding: '10px 0', borderBottom: '1px solid var(--border, #eee)' }}>
                <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'center' }}>
                  <strong>{m.generic_name}</strong>
                  <span className="muted">{m.medicine_id}</span>
                  <Badge tone={STATUS_TONE[m.approval_status]}>{m.approval_status}</Badge>
                  {m.clinical_validation && (
                    <Badge tone={m.clinical_validation.status === 'PASS' ? '#047857' : '#b45309'}>
                      evidence {m.clinical_validation.status === 'PASS'
                        ? 'complete' : 'needs attention'}
                    </Badge>
                  )}
                  <span className="muted">{(m.condition_keys || []).join(', ')}</span>
                  <span style={{ flex: 1 }} />
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={() => toggleMedicine(m.id)}
                  >
                    {openMedicine === m.id ? 'Hide details' : 'Details'}
                  </button>
                  {m.approval_status === 'DRAFT' && (
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      disabled={medBusy === m.id}
                      onClick={() => submitMedicine(m.id)}
                    >
                      Submit for review
                    </button>
                  )}
                  {m.approval_status === 'PENDING_CLINICAL_REVIEW' && (
                    <>
                      <input
                        className="input"
                        style={{ maxWidth: 260 }}
                        placeholder="Review comment (required to reject)"
                        value={medComments[m.id] || ''}
                        onChange={(e) => setMedComments((c) => ({ ...c, [m.id]: e.target.value }))}
                      />
                      <button
                        type="button"
                        className="btn btn-primary btn-sm"
                        disabled={medBusy === m.id}
                        onClick={() => reviewMedicine(m.id, 'APPROVED')}
                      >
                        Approve
                      </button>
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        disabled={medBusy === m.id}
                        onClick={() => reviewMedicine(m.id, 'REJECTED')}
                      >
                        Reject
                      </button>
                    </>
                  )}
                  {m.approval_status === 'APPROVED' && (
                    <>
                      <input
                        className="input"
                        style={{ maxWidth: 260 }}
                        placeholder="Retirement reason (required)"
                        value={medComments[m.id] || ''}
                        onChange={(e) => setMedComments((c) => ({ ...c, [m.id]: e.target.value }))}
                      />
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        disabled={medBusy === m.id}
                        onClick={() => reviewMedicine(m.id, 'RETIRED')}
                      >
                        Retire
                      </button>
                    </>
                  )}
                </div>
                <div className="muted" style={{ marginTop: 4 }}>
                  Source: {m.source?.name || m.source_organization || '—'}
                  {m.official_source_url ? ` · ${m.official_source_url}` : ''}
                  {m.reviewed_at ? ` · reviewed ${new Date(m.reviewed_at).toLocaleDateString()}` : ''}
                </div>

                {openMedicine === m.id && (
                  <div
                    className="small"
                    style={{
                      marginTop: 10, padding: 12, borderRadius: 10,
                      border: '1px solid var(--border)', background: 'var(--surface-2, #f8fafc)',
                    }}
                  >
                    <p style={{ margin: '0 0 6px' }}>
                      <strong>Active ingredient:</strong> {m.active_ingredient || '—'}
                    </p>
                    <p style={{ margin: '0 0 6px' }}>
                      <strong>Intended population:</strong> {m.intended_population || '—'}
                    </p>
                    <p style={{ margin: '0 0 6px' }}>
                      <strong>Approved usage:</strong> {m.approved_usage || '—'}
                    </p>
                    <p style={{ margin: '0 0 6px' }}>
                      <strong>May relieve:</strong> {(m.symptoms_relieved || []).join(', ') || '—'}
                    </p>
                    <p style={{ margin: '0 0 6px' }}>
                      <strong>Evidence:</strong>{' '}
                      {m.source?.organization || m.source_organization || '—'}
                      {m.evidence_publication_date ? ` · published ${m.evidence_publication_date}` : ''}
                      {m.official_source_url ? (
                        <>
                          {' · '}
                          <a href={m.official_source_url} target="_blank" rel="noreferrer">
                            official source
                          </a>
                        </>
                      ) : null}
                    </p>
                    <p style={{ margin: '0 0 6px' }}>
                      <strong>Pregnancy:</strong> {m.pregnancy_precaution || '—'}
                    </p>
                    <p style={{ margin: '0 0 6px' }}>
                      <strong>Breastfeeding:</strong> {m.breastfeeding_precaution || '—'}
                    </p>
                    <p style={{ margin: '0 0 6px' }}>
                      <strong>Liver:</strong> {m.liver_precaution || '—'}
                    </p>
                    <p style={{ margin: '0 0 6px' }}>
                      <strong>Kidney:</strong> {m.kidney_precaution || '—'}
                    </p>
                    <p style={{ margin: '0 0 6px' }}>
                      <strong>Age:</strong> {m.age_restriction || '—'}
                    </p>
                    <p style={{ margin: '0 0 6px' }}>
                      <strong>Dosage:</strong>{' '}
                      {m.dosage_information
                        ? `${m.dosage_information} (verified: ${m.dosage_verified ? 'yes' : 'no'})`
                        : 'No dose recorded - no dose is generated.'}
                    </p>

                    <p style={{ margin: '10px 0 4px', fontWeight: 650 }}>
                      Contraindication rules
                    </p>
                    {(m.contraindication_rows || []).length === 0
                      ? <p className="muted" style={{ margin: 0 }}>None recorded.</p>
                      : (
                        <ul style={{ margin: 0, paddingLeft: 18 }}>
                          {m.contraindication_rows.map((row, index) => (
                            <li key={index}>
                              <strong>{row.kind}</strong>: {row.term} — {row.description}
                            </li>
                          ))}
                        </ul>
                      )}

                    <p style={{ margin: '10px 0 4px', fontWeight: 650 }}>
                      Interaction rules
                    </p>
                    {(m.interaction_rows || []).length === 0
                      ? <p className="muted" style={{ margin: 0 }}>No interaction rules recorded.</p>
                      : (
                        <ul style={{ margin: 0, paddingLeft: 18 }}>
                          {m.interaction_rows.map((row, index) => (
                            <li key={index}>
                              <strong>{row.substance}</strong>: {row.warning}
                            </li>
                          ))}
                        </ul>
                      )}

                    {m.clinical_validation && (
                      <>
                        <p style={{ margin: '10px 0 4px', fontWeight: 650 }}>
                          Evidence completeness ({m.clinical_validation.status})
                        </p>
                        <ul style={{ margin: 0, paddingLeft: 18 }}>
                          {m.clinical_validation.checks.map((check) => (
                            <li key={check.key} style={{ color: check.passed ? 'inherit' : '#b45309' }}>
                              {check.passed ? '✓' : '!'} {check.label}
                            </li>
                          ))}
                        </ul>
                      </>
                    )}

                    <p style={{ margin: '10px 0 4px', fontWeight: 650 }}>Review history</p>
                    {!medHistory[m.id] ? (
                      <p className="muted" style={{ margin: 0 }}>Loading…</p>
                    ) : medHistory[m.id].reviews.length === 0 ? (
                      <p className="muted" style={{ margin: 0 }}>No reviews recorded yet.</p>
                    ) : (
                      <ul style={{ margin: 0, paddingLeft: 18 }}>
                        {medHistory[m.id].reviews.map((row, index) => (
                          <li key={index}>
                            {row.previous_status} → {row.new_status}
                            {' · '}{row.reviewer_role || 'reviewer'} #{row.reviewer_id}
                            {row.review_date ? ` · ${new Date(row.review_date).toLocaleString()}` : ''}
                            {row.comments ? ` — ${row.comments}` : ''}
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
      </Section>

      {/* ---------------- Outdated sources (§18) ---------------- */}
      <Section
        title="Outdated sources"
        subtitle="Freshness flags from the update service. Historical versions are never deleted."
      >
        {(data.outdated_sources || []).length === 0 ? (
          <p className="small muted" style={{ margin: 0 }}>All sources are fresh.</p>
        ) : (
          <ul className="small" style={{ margin: '8px 0 0', paddingLeft: 18 }}>
            {data.outdated_sources.map((s) => (
              <li key={s.id}>
                <strong>{s.name}</strong> — {s.status} (Tier {s.tier})
              </li>
            ))}
          </ul>
        )}
      </Section>

      {/* ---------------- Diseases ---------------- */}
      <Section
        title={`Disease master (${(data.diseases || []).length})`}
        subtitle="Controlled seed batches with ICD-11 backbone and multilingual aliases."
      >
        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
          {(data.diseases || []).map((d) => (
            <span key={d.id} className="badge">
              {d.canonical_name}
              {d.icd11_code ? ` · ${d.icd11_code}` : ''}
            </span>
          ))}
        </div>
      </Section>

      {/* ---------------- Conflicts (§16) ---------------- */}
      <Section
        title="Guideline conflicts"
        subtitle="Conflicting guidance is disclosed and jurisdiction-resolved — never silently merged."
      >
        {(data.conflicts || []).length === 0 ? (
          <p className="small muted" style={{ margin: 0 }}>No active conflicts registered.</p>
        ) : (
          <ul className="small" style={{ margin: '8px 0 0', paddingLeft: 18 }}>
            {data.conflicts.map((c) => (
              <li key={c.id} style={{ marginBottom: 8 }}>
                <strong>{c.topic}</strong> — <Badge>{c.resolution_status}</Badge>
                <div className="muted">{c.difference}</div>
                <div className="muted">Jurisdiction: {c.jurisdiction}</div>
              </li>
            ))}
          </ul>
        )}
      </Section>

      {/* ---------------- Rules & ranges ---------------- */}
      <Section title="Clinical rules & reference ranges">
        <p className="small" style={{ margin: 0 }}>
          <strong>{(data.clinical_rules || []).length}</strong> active clinical rules ·{' '}
          <strong>{(data.reference_ranges || []).length}</strong> context-specific reference
          ranges (population/age/sex scoped — never one universal range).
        </p>
      </Section>

      {/* ---------------- Knowledge quality (§27) ---------------- */}
      <Section
        title="Knowledge data quality"
        subtitle="Duplicate diseases/sources, unprovenanced relationships, unmapped ICD, invalid units, unsupported recommendations."
      >
        <p className="small" style={{ margin: 0 }}>
          Status: <strong style={{ color: quality.status === 'HEALTHY' ? '#047857' : '#b45309' }}>
            {quality.status}
          </strong>{' '}
          · {quality.warning_count} warning(s)
          {totals.knowledge_missing_provenance ? ` · ${totals.knowledge_missing_provenance} unprovenanced relationships` : ''}
          {totals.knowledge_unsupported_recommendations ? ` · ${totals.knowledge_unsupported_recommendations} unsupported recommendations` : ''}
        </p>
        {(quality.warnings || []).filter((w) => w.kind.startsWith('KNOWLEDGE')).length > 0 && (
          <ul className="small" style={{ margin: '8px 0 0', paddingLeft: 18 }}>
            {quality.warnings
              .filter((w) => w.kind.startsWith('KNOWLEDGE'))
              .map((w, index) => (
                <li key={index}>
                  <strong>{w.kind}</strong> — {w.detail}
                </li>
              ))}
          </ul>
        )}
      </Section>
    </>
  )
}
