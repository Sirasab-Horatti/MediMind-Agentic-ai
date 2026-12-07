/**
 * MediMind 6.0 - Medical Reports (/medical-reports).
 *
 * Upload (drag-drop or browse), list, preview and delete specialized
 * medical report documents. The backend owns ALL validation (size, MIME
 * via content sniffing, secure storage) and the analysis pipeline; this
 * page reflects the REAL processing states returned by the API and never
 * invents findings or durations.
 *
 * Only CARDIAC has specialized analysis in this release; other report
 * types are stored + classified with an honest "not yet available" note.
 */

import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { EmptyState, ErrorState, LoadingState } from '../components/States.jsx'
import { AudioPlayerBar, VoiceButton, TranscriptPreview } from '../components/VoiceControls.jsx'
import {
  IconActivity, IconArrowRight, IconCheck, IconEye, IconFileText, IconHeart,
  IconLayers, IconStethoscope, IconUpload, IconX,
} from '../components/Icons.jsx'
import { getErrorMessage, medicalReportsAPI } from '../services/api'
import { useVoice } from '../context/VoiceContext.jsx'

const SPECIALTY_ICONS = {
  CARDIAC: IconHeart,
  DIABETES: IconActivity,
  CBC: IconActivity,
  DIABETES: IconStethoscope,
  LIVER: IconStethoscope,
  RENAL: IconStethoscope,
  GENERAL_LAB: IconLayers,
  OTHER: IconFileText,
}

const STATUS_BADGES = {
  UPLOADED: 'badge badge-muted',
  PROCESSING: 'badge badge-warning',
  ANALYZED: 'badge badge-success',
  REVIEW_REQUIRED: 'badge badge-warning',
  FAILED: 'badge badge-danger',
}

function fmtDate(value) {
  if (!value) return '-'
  return new Date(value).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })
}

function fmtSize(bytes) {
  if (!bytes && bytes !== 0) return ''
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

function fmtMime(mime) {
  return {
    'application/pdf': 'PDF',
    'text/plain': 'Text',
    'image/png': 'PNG image',
    'image/jpeg': 'JPEG image',
  }[mime] || mime
}

function ReportCard({ report, onDelete }) {
  const navigate = useNavigate()
  const Icon = SPECIALTY_ICONS[report.report_type] || IconFileText
  return (
    <div className="card card-hover" style={{ cursor: 'pointer' }} onClick={() => navigate(`/medical-reports/${report.id}`)}>
      <div className="flex-between">
        <div style={{ display: 'flex', gap: 12, alignItems: 'center' }}>
          <span className="card-icon"><Icon size={20} /></span>
          <div>
            <strong>{report.file_name}</strong>
            <div className="small muted">
              {report.report_type_label || report.report_type} · {fmtMime(report.file_type)} · {fmtSize(report.file_size)} · {fmtDate(report.report_date || report.uploaded_at)}
            </div>
          </div>
        </div>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <span className={STATUS_BADGES[report.status] || 'badge badge-muted'}>{report.status}</span>
          <button
            type="button"
            className="icon-btn"
            aria-label={`Delete ${report.file_name}`}
            onClick={(e) => { e.stopPropagation(); onDelete(report) }}
          >
            <IconX size={15} />
          </button>
        </div>
      </div>
      {report.status === 'FAILED' && report.processing_error && (
        <p className="small muted" style={{ marginTop: 8 }}>{report.processing_error}</p>
      )}
      {report.status === 'REVIEW_REQUIRED' && (
        <p className="small" style={{ marginTop: 8, color: 'var(--warning-600, #b45309)' }}>
          Findings require professional review - open the report for details.
        </p>
      )}
    </div>
  )
}

function UploadPanel({ onUploaded, meta, notice, setNotice }) {
  const { t } = useVoice()
  const inputRef = useRef(null)
  const [dragOver, setDragOver] = useState(false)
  const [file, setFile] = useState(null)
  const [uploading, setUploading] = useState(false)
  const [progress, setProgress] = useState(0)
  const [stage, setStage] = useState('') // real stages from the pipeline
  const [reportTypeHint, setReportTypeHint] = useState('')

  const maxMb = meta?.max_size_mb || 10
  const implemented = new Set((meta?.specialties || []).filter((s) => s.implemented).map((s) => s.report_type))

  function accept(f) {
    setNotice(null)
    if (!f) return
    if (f.size > maxMb * 1024 * 1024) {
      setNotice(`File is larger than the ${maxMb} MB limit.`)
      return
    }
    const okTypes = ['application/pdf', 'text/plain', 'image/png', 'image/jpeg']
    if (f.type && !okTypes.includes(f.type)) {
      setNotice('Unsupported format. Supported: PDF, plain text, PNG, JPEG (images are stored and previewable; text extraction is not available for images yet).')
      return
    }
    setFile(f)
  }

  async function upload() {
    if (!file) return
    setUploading(true)
    setNotice(null)
    setProgress(0)
    try {
      setStage('Uploading…')
      const data = await medicalReportsAPI.upload(
        file,
        { reportTypeHint: reportTypeHint || undefined },
        (e) => { if (e.total) setProgress(Math.round((e.loaded / e.total) * 100)) },
      )
      setStage(data.extraction_status === 'UNAVAILABLE'
        ? 'Document stored - text extraction not available for this format.'
        : 'Extracting text… Identifying report type… Analyzing…')
      onUploaded(data)
      setFile(null)
      if (inputRef.current) inputRef.current.value = ''
      setStage('')
    } catch (err) {
      setNotice(getErrorMessage(err))
    } finally {
      setUploading(false)
    }
  }

  return (
    <div className="card">
      <div className="card-head">
        <h2><IconUpload size={18} /> Upload a medical report</h2>
      </div>
      <p className="small muted">
        PDF or plain text reports are analyzed (cardiac reports get specialized analysis).
        Images are stored and previewable, but automated text extraction is not available for them yet.
        Maximum size {maxMb} MB. Documents are stored securely and are never shared via public links.
      </p>

      <div
        role="button"
        tabIndex={0}
        className={`card upload-dropzone${dragOver ? ' dragover' : ''}`}
        style={{
          border: '2px dashed var(--border, #cbd5e1)', borderRadius: 12, padding: 28,
          textAlign: 'center', cursor: 'pointer', background: dragOver ? 'rgba(13,148,136,0.04)' : 'transparent',
          outline: dragOver ? '2px solid var(--teal, #0d9488)' : 'none',
        }}
        onClick={() => inputRef.current?.click()}
        onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') inputRef.current?.click() }}
        onDragOver={(e) => { e.preventDefault(); setDragOver(true) }}
        onDragLeave={() => setDragOver(false)}
        onDrop={(e) => {
          e.preventDefault()
          setDragOver(false)
          accept(e.dataTransfer.files?.[0])
        }}
      >
        <IconUpload size={26} />
        <p style={{ margin: '8px 0 0', fontWeight: 600 }}>Drag &amp; drop your report here, or click to browse</p>
        <p className="small muted" style={{ margin: '4px 0 0' }}>
          Supported: PDF · Text · PNG · JPEG (extraction for images coming later)
        </p>
      </div>
      <input
        ref={inputRef}
        type="file"
        accept=".pdf,.txt,.png,.jpg,.jpeg,application/pdf,text/plain,image/png,image/jpeg"
        style={{ display: 'none' }}
        onChange={(e) => accept(e.target.files?.[0])}
      />

      {file && (
        <div className="note-card" style={{ marginTop: 12 }}>
          <div className="flex-between">
            <strong className="small">{file.name} · {fmtSize(file.size)}</strong>
            <button type="button" className="icon-btn" aria-label="Remove selected file" onClick={() => { setFile(null); if (inputRef.current) inputRef.current.value = '' }}>
              <IconX size={14} />
            </button>
          </div>
          <div className="form-row" style={{ marginTop: 10 }}>
            <label htmlFor="mrt-hint">Report specialty (optional - auto-detected when left blank)</label>
            <select id="mrt-hint" className="input" value={reportTypeHint} onChange={(e) => setReportTypeHint(e.target.value)}>
              <option value="">Auto-detect from document</option>
              {(meta?.specialties || []).map((s) => (
                <option key={s.report_type} value={s.report_type}>
                  {s.label}{s.implemented ? '' : ' (analysis not yet available)'}
                </option>
              ))}
            </select>
            {reportTypeHint && !implemented.has(reportTypeHint) && (
              <p className="small muted" style={{ marginTop: 6 }}>
                Specialized analysis for this specialty is not yet available - the document will still be stored securely and classified.
              </p>
            )}
          </div>
          <button type="button" className="btn btn-primary" style={{ marginTop: 10 }} onClick={upload} disabled={uploading}>
            {uploading ? 'Uploading…' : 'Upload report'}
          </button>
        </div>
      )}

      {uploading && (
        <div style={{ marginTop: 12 }}>
          <div className="processing-head small">{stage || 'Uploading…'}</div>
          <div style={{ height: 6, background: 'var(--border, #e2e8f0)', borderRadius: 4 }}>
            <div style={{ height: '100%', width: `${progress}%`, background: 'var(--teal, #0d9488)', borderRadius: 4, transition: 'width 0.2s' }} />
          </div>
          <p className="small muted" style={{ marginTop: 6 }}>
            Processing usually takes a few seconds - the status shown is the real pipeline state.
          </p>
        </div>
      )}

      {notice && <div className="alert alert-danger" style={{ marginTop: 12 }}>{notice}</div>}
      {/* Voice: tap-to-speak is available on this page through the global mic in Voice Assessment;
          this localized hint keeps the affordance discoverable. */}
      <p className="small muted" style={{ marginTop: 10 }}>
        {t?.tapToSpeak ? '' : ''}Tip: you can ask the AI Assistant &ldquo;Explain my cardiac report&rdquo; or &ldquo;Explain my diabetes report&rdquo; after uploading.
      </p>
    </div>
  )
}

export default function MedicalReports() {
  const [data, setData] = useState(null)
  const [meta, setMeta] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [notice, setNotice] = useState(null)
  const [filter, setFilter] = useState('ALL')
  const [deleting, setDeleting] = useState(null)
  const [confirming, setConfirming] = useState(null)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [list, specialties] = await Promise.all([
        medicalReportsAPI.list(),
        medicalReportsAPI.specialties(),
      ])
      setData(list)
      setMeta(specialties)
    } catch (err) {
      setError(getErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { load() }, [load])

  async function doDelete(report) {
    setDeleting(report.id)
    try {
      await medicalReportsAPI.remove(report.id)
      setNotice(`Deleted ${report.file_name} - the stored document was removed.`)
      setConfirming(null)
      await load()
    } catch (err) {
      setNotice(getErrorMessage(err))
    } finally {
      setDeleting(null)
    }
  }

  const reports = (data?.reports || []).filter(
    (r) =>
      filter === 'ALL' ||
      (filter === 'CARDIAC' && r.report_type === 'CARDIAC') ||
      (filter === 'DIABETES' && r.report_type === 'DIABETES') ||
      (filter === 'OTHER' && r.report_type !== 'CARDIAC' && r.report_type !== 'DIABETES'),
  )
  const cardiacCount = data?.cardiac_count || 0
  const diabetesCount = data?.diabetes_count || 0

  return (
    <div>
      <div className="page-intro">
        <h2>Medical Reports</h2>
        <p className="muted">
          Upload specialist reports (ECG, echo, lab panels). Cardiac reports receive specialized,
          source-attributed analysis; every document stays private to you and your authorized doctor.
        </p>
      </div>

      {error && <ErrorState title="Could not load your reports" text={error} onRetry={load} />}

      {loading && <LoadingState label="Loading your medical reports…" />}

      {!loading && !error && (
        <>
          <div className="grid-2">
            <UploadPanel onUploaded={() => { setNotice(null); load() }} meta={meta} notice={notice} setNotice={setNotice} />
            <div>
              <div className="grid-2">
                <Link to="/cardiac" className="card card-hover" style={{ textDecoration: 'none' }}>
                  <span className="card-icon"><IconHeart size={20} /></span>
                  <strong>Cardiac Dashboard</strong>
                  <p className="small muted" style={{ margin: 0 }}>
                    {cardiacCount} cardiac report{cardiacCount === 1 ? '' : 's'} · findings, trends and reviews
                  </p>
                </Link>
                <Link to="/diabetes" className="card card-hover" style={{ textDecoration: 'none' }}>
                  <span className="card-icon"><IconActivity size={20} /></span>
                  <strong>Diabetes Dashboard</strong>
                  <p className="small muted" style={{ margin: 0 }}>
                    {diabetesCount} diabetes report{diabetesCount === 1 ? '' : 's'} · HbA1c, glucose and reviews
                  </p>
                </Link>
                <Link to="/assistant" className="card card-hover" style={{ textDecoration: 'none' }}>
                  <span className="card-icon"><IconActivity size={20} /></span>
                  <strong>Ask about a report</strong>
                  <p className="small muted" style={{ margin: 0 }}>
                    &ldquo;Explain my cardiac report&rdquo; · &ldquo;What changed from my previous report?&rdquo;
                  </p>
                </Link>
              </div>
              <div className="card" style={{ marginTop: 12 }}>
                <strong className="small">Report processing states</strong>
                <p className="small muted" style={{ margin: '6px 0 0' }}>
                  Upload &rarr; Extraction &rarr; Type identification &rarr; Specialized analysis &rarr; Complete.
                  Statuses shown on each report are the real pipeline states - nothing is simulated.
                </p>
              </div>
            </div>
          </div>

          <div className="flex-between" style={{ margin: '20px 0 10px' }}>
            <h2 style={{ margin: 0 }}>Your reports {data ? `(${data.total})` : ''}</h2>
            <div style={{ display: 'flex', gap: 8 }}>
              {['ALL', 'CARDIAC', 'DIABETES', 'OTHER'].map((key) => (
                <button
                  key={key}
                  type="button"
                  className={`btn btn-sm ${filter === key ? 'btn-primary' : 'btn-secondary'}`}
                  onClick={() => setFilter(key)}
                >
                  {key === 'ALL' ? 'All Reports' : key === 'CARDIAC' ? 'Cardiac' : key === 'DIABETES' ? 'Diabetes' : 'Other Reports'}
                </button>
              ))}
            </div>
          </div>

          {confirming && (
            <div className="alert alert-warning">
              Delete <strong>{confirming.file_name}</strong>? The stored document and its analysis are permanently removed.
              <div style={{ display: 'flex', gap: 8, marginTop: 10 }}>
                <button type="button" className="btn btn-danger btn-sm" disabled={deleting === confirming.id} onClick={() => doDelete(confirming)}>
                  {deleting === confirming.id ? 'Deleting…' : 'Yes, delete'}
                </button>
                <button type="button" className="btn btn-secondary btn-sm" onClick={() => setConfirming(null)}>Cancel</button>
              </div>
            </div>
          )}

          {notice && <div className="alert alert-success" style={{ marginTop: 10 }}>{notice}</div>}

          {reports.length === 0 ? (
            <div className="card" style={{ marginTop: 10 }}>
              <EmptyState
                icon={IconFileText}
                title={filter === 'CARDIAC' ? 'No cardiac reports yet' : filter === 'DIABETES' ? 'No diabetes reports yet' : 'No medical reports yet'}
                text="Upload your first specialist report above. PDF and text reports are analyzed; cardiac and diabetes reports get the full specialized workflow."
              />
            </div>
          ) : (
            <div style={{ display: 'grid', gap: 10 }}>
              {reports.map((report) => (
                <div key={report.id}>
                  <ReportCard report={report} onDelete={setConfirming} />
                </div>
              ))}
            </div>
          )}
        </>
      )}
    </div>
  )
}
