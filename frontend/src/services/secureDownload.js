/**
 * MediMind 6.0 / 13.2 - authenticated downloads for protected documents.
 *
 * Medical report documents must NOT be served through plain <a href>:
 * browsers do not attach the Authorization header, and the backend
 * (correctly) rejects such requests with 401. These helpers fetch the
 * document through the ONE shared API client (services/api.js), so:
 *   - the current valid JWT is attached exactly like every other call
 *   - an expired session is handled centrally (one redirect, not a 401
 *     rendered as a page error)
 * Object URLs are revoked after use so blobs never linger.
 *
 * `path` is API-relative, e.g. medicalReportsAPI.downloadPath(id).
 */

import api from './api'

export async function fetchProtectedDocument(path) {
  // The shared client adds the Authorization header; blob responses are
  // requested so PDFs/images are not parsed as JSON.
  const response = await api.get(path, { responseType: 'blob', timeout: 60000 })
  return response.data
}

export async function viewProtectedDocument(path) {
  const blob = await fetchProtectedDocument(path)
  const objectUrl = URL.createObjectURL(blob)
  const win = window.open(objectUrl, '_blank')
  // Give the tab a moment to load, then release the blob URL
  setTimeout(() => URL.revokeObjectURL(objectUrl), 60000)
  if (!win) {
    // Popup blocked - fall back to a download
    const link = document.createElement('a')
    link.href = objectUrl
    link.download = ''
    document.body.appendChild(link)
    link.click()
    link.remove()
  }
  return win
}

export async function downloadProtectedDocument(path, filename) {
  const blob = await fetchProtectedDocument(path)
  const objectUrl = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = objectUrl
  link.download = filename || 'report'
  document.body.appendChild(link)
  link.click()
  link.remove()
  setTimeout(() => URL.revokeObjectURL(objectUrl), 10000)
}
