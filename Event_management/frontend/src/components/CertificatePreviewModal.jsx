import { useEffect, useState } from 'react'
import { Download, X } from 'lucide-react'
import { certDownload, certRequest } from '../services/certApi'
import { LoadingState, ErrorAlert } from './States'

export default function CertificatePreviewModal({ open, student, onClose, onError }) {
  const [html, setHtml] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [downloading, setDownloading] = useState(false)

  useEffect(() => {
    if (!open || !student) return
    let active = true
    setLoading(true)
    setError('')
    setHtml('')
    certRequest(
      `/student-lists/${encodeURIComponent(student.list_id)}/students/${encodeURIComponent(student.id)}/preview`
    )
      .then((res) => {
        if (active) setHtml(res.html || '')
      })
      .catch((err) => {
        if (active) setError(err.message || 'Could not load certificate preview.')
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [open, student])

  if (!open || !student) return null

  const handleDownload = async () => {
    setDownloading(true)
    try {
      await certDownload(
        `/student-lists/${encodeURIComponent(student.list_id)}/students/${encodeURIComponent(student.id)}/certificate.pdf`,
        { method: 'GET' },
        `${student.certificate_id || 'certificate'}.pdf`
      )
    } catch (err) {
      if (onError) onError(err.message)
      else setError(err.message)
    } finally {
      setDownloading(false)
    }
  }

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="Certificate Preview">
      <div className="modal" style={{ maxWidth: 980, width: '95%' }}>
        <div className="modal-header">
          <div>
            <h3 className="modal-title">Certificate Preview — {student.name}</h3>
            <div style={{ fontSize: 12, color: 'var(--color-text-muted)', marginTop: 2 }}>
              Certificate ID: <code>{student.certificate_id}</code> &middot; {student.email || 'No email'}
            </div>
          </div>
          <button type="button" className="btn btn-ghost btn-sm" onClick={onClose} aria-label="Close">
            <X size={16} />
          </button>
        </div>
        <div className="modal-body" style={{ background: '#e5e9f0', padding: 16 }}>
          {loading ? (
            <LoadingState message="Rendering certificate preview..." />
          ) : error ? (
            <ErrorAlert message={error} />
          ) : (
            <div style={{ background: '#fff', border: '1px solid var(--color-border)', borderRadius: 4, overflow: 'hidden' }}>
              <iframe
                title="Certificate Live Preview"
                srcDoc={html}
                sandbox="allow-same-origin"
                style={{ width: '100%', height: 540, border: 'none', display: 'block' }}
              />
            </div>
          )}
        </div>
        <div className="modal-footer">
          <button type="button" className="btn btn-secondary btn-sm" onClick={onClose}>
            Close
          </button>
          <button
            type="button"
            className="btn btn-primary btn-sm"
            onClick={handleDownload}
            disabled={downloading || loading}
          >
            <Download size={14} /> {downloading ? 'Generating PDF...' : 'Download PDF'}
          </button>
        </div>
      </div>
    </div>
  )
}
