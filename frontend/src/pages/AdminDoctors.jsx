/**
 * MediMind 4.0 - Admin Doctor Management (/admin/doctors).
 *
 * Doctor directory with real assignment counts plus the doctor-patient
 * authorization matrix (the backbone of doctor access control).
 */

import { useCallback, useEffect, useState } from 'react'
import Loading from '../components/Loading.jsx'
import { EmptyState, ErrorState } from '../components/States.jsx'
import { adminAPI, getErrorMessage } from '../services/api'
import { IconStethoscope, IconUsers, IconX } from '../components/Icons.jsx'

export default function AdminDoctors() {
  const [doctors, setDoctors] = useState(null)
  const [assignments, setAssignments] = useState(null)
  const [patients, setPatients] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [notice, setNotice] = useState(null)
  const [selectedDoctor, setSelectedDoctor] = useState('')
  const [selectedPatient, setSelectedPatient] = useState('')
  const [busy, setBusy] = useState(false)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [docData, assignData, patientData] = await Promise.all([
        adminAPI.doctors(),
        adminAPI.assignments(),
        adminAPI.users({ role: 'PATIENT', limit: 100 }),
      ])
      setDoctors(docData)
      setAssignments(assignData)
      setPatients(patientData)
    } catch (err) {
      setError(getErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { load() }, [load])

  async function createAssignment(e) {
    e.preventDefault()
    if (!selectedDoctor || !selectedPatient) return
    setBusy(true)
    setNotice(null)
    try {
      const res = await adminAPI.createAssignment({
        doctor_id: Number(selectedDoctor),
        patient_id: Number(selectedPatient),
      })
      setNotice(res.message || 'Assignment saved.')
      setSelectedDoctor('')
      setSelectedPatient('')
      await load()
    } catch (err) {
      setNotice(getErrorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  async function revoke(id) {
    setBusy(true)
    setNotice(null)
    try {
      await adminAPI.deleteAssignment(id)
      setNotice('Authorization revoked.')
      await load()
    } catch (err) {
      setNotice(getErrorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  if (loading) return <Loading message="Loading doctor management…" />
  if (error) return <ErrorState title="Could not load doctors" text={error} onRetry={load} />

  const doctorList = doctors?.doctors || []
  const assignmentList = assignments?.assignments || []
  const patientList = patients?.users || []

  return (
    <>
      {notice && <div className="alert alert-success" style={{ marginBottom: 14 }}>{notice}</div>}

      <section className="grid-2" style={{ gridTemplateColumns: '1fr 1.4fr', gap: 18 }}>
        {/* Doctor directory */}
        <div className="card">
          <div className="card-head">
            <div>
              <h2>Doctors</h2>
              <p className="card-sub mb-0">{doctorList.length} healthcare professional{doctorList.length === 1 ? '' : 's'} on the platform.</p>
            </div>
          </div>

          {doctorList.length === 0 ? (
            <EmptyState
              icon={IconStethoscope}
              title="No doctors registered yet"
              text="Doctors join through invite-code registration or can be created here via User Management."
            />
          ) : (
            doctorList.map((d) => (
              <div key={d.id} className="list-item">
                <div>
                  <div className="list-title">{d.name}</div>
                  <div className="list-sub">{d.email}</div>
                </div>
                <span className="badge badge-teal">{d.assigned_patients} patient{d.assigned_patients === 1 ? '' : 's'}</span>
              </div>
            ))
          )}
        </div>

        {/* New authorization */}
        <div className="card">
          <div className="card-head">
            <div>
              <h2>Authorize Doctor Access</h2>
              <p className="card-sub mb-0">
                Grant a doctor access to one patient's records. This is the security boundary
                enforced by the backend on every clinical request.
              </p>
            </div>
          </div>

          {doctorList.length === 0 || patientList.length === 0 ? (
            <EmptyState
              icon={IconUsers}
              title="Need both a doctor and a patient"
              text="Create at least one doctor account and one patient account to set up authorizations."
            />
          ) : (
            <form onSubmit={createAssignment}>
              <div className="form-row">
                <label className="field-hint" htmlFor="assign-doctor">Doctor</label>
                <select
                  id="assign-doctor"
                  className="input"
                  value={selectedDoctor}
                  onChange={(e) => setSelectedDoctor(e.target.value)}
                  required
                >
                  <option value="">Select a doctor…</option>
                  {doctorList.map((d) => (
                    <option key={d.id} value={d.id}>{d.name} ({d.email})</option>
                  ))}
                </select>
              </div>
              <div className="form-row">
                <label className="field-hint" htmlFor="assign-patient">Patient</label>
                <select
                  id="assign-patient"
                  className="input"
                  value={selectedPatient}
                  onChange={(e) => setSelectedPatient(e.target.value)}
                  required
                >
                  <option value="">Select a patient…</option>
                  {patientList.map((p) => (
                    <option key={p.id} value={p.id}>{p.name} ({p.email})</option>
                  ))}
                </select>
              </div>
              <button type="submit" className="btn btn-primary" disabled={busy}>
                Grant access
              </button>
            </form>
          )}
        </div>
      </section>

      {/* Existing authorizations */}
      <div className="card mt-24">
        <div className="card-head">
          <div>
            <h2>Active Authorizations</h2>
            <p className="card-sub mb-0">{assignmentList.length} doctor-patient link{assignmentList.length === 1 ? '' : 's'}.</p>
          </div>
        </div>

        {assignmentList.length === 0 ? (
          <EmptyState
            icon={IconUsers}
            title="No authorizations yet"
            text="Doctors can only access patients who are explicitly authorized here."
          />
        ) : (
          assignmentList.map((a) => (
            <div key={a.id} className="list-item">
              <div>
                <div className="list-title">
                  {a.doctor_name || `Doctor #${a.doctor_id}`} <span className="muted">→</span> {a.patient_name || `Patient #${a.patient_id}`}
                </div>
                <div className="list-sub">
                  Authorized {a.created_at ? new Date(a.created_at).toLocaleDateString() : ''}
                </div>
              </div>
              <button
                type="button"
                className="btn btn-danger btn-sm"
                disabled={busy}
                onClick={() => revoke(a.id)}
                aria-label={`Revoke access for ${a.doctor_name} to ${a.patient_name}`}
              >
                <IconX size={14} /> Revoke
              </button>
            </div>
          ))
        )}
      </div>
    </>
  )
}
