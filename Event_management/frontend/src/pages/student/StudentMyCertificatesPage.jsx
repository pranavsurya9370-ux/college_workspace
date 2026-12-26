import { useCallback, useEffect, useState } from 'react'
import { Download, Award } from 'lucide-react'
import StudentLayout from '../../layouts/StudentLayout'
import StatusBadge from '../../components/StatusBadge'
import { EmptyState, ErrorAlert, LoadingState } from '../../components/States'
import { useToast } from '../../context/ToastContext'
import { certDownload, certRequest } from '../../services/certApi'

export default function StudentMyCertificatesPage() {
  const { showToast } = useToast()
  const [certs, setCerts] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [busyId, setBusyId] = useState(null)

  const loadCerts = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const res = await certRequest('/my-certificates')
      setCerts(res.certificates || [])
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    loadCerts()
  }, [loadCerts])

  const handleDownload = async (c) => {
    setBusyId(c.id)
    try {
      await certDownload(
        `/my-certificates/${encodeURIComponent(c.id)}/pdf`,
        { method: 'GET' },
        `${c.certificate_id || 'certificate'}.pdf`
      )
    } catch (err) {
      showToast(err.message, 'error')
    } finally {
      setBusyId(null)
    }
  }

  return (
    <StudentLayout>
      <div className="page-header">
        <div>
          <h2>My Certificates</h2>
          <p className="page-subtitle">View and download certificates issued to your registered college email address.</p>
        </div>
      </div>

      {error && (
        <div style={{ marginBottom: 16 }}>
          <ErrorAlert message={error} onRetry={loadCerts} />
        </div>
      )}

      <div className="card">
        {loading ? (
          <LoadingState message="Loading your certificates..." />
        ) : certs.length === 0 ? (
          <EmptyState
            title="No issued certificates yet"
            description="Once you attend an eligible event and your certificate is generated, it will appear here for download."
          />
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Event / Course</th>
                  <th>Certificate ID</th>
                  <th>Issue Date</th>
                  <th>Status</th>
                  <th>Download</th>
                </tr>
              </thead>
              <tbody>
                {certs.map((c) => (
                  <tr key={c.id}>
                    <td>
                      <div className="cell-primary" style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                        <Award size={15} color="#1b365d" />
                        {c.event_name || c.course}
                      </div>
                      {c.organization_name && <div className="cell-sub">{c.organization_name}</div>}
                    </td>
                    <td style={{ fontFamily: 'monospace', fontSize: 12 }}>{c.certificate_id}</td>
                    <td>{c.issue_date || '—'}</td>
                    <td><StatusBadge status={c.email_status === 'Sent' ? 'Sent' : c.generation_status} label={c.email_status === 'Sent' ? 'Issued' : c.generation_status} /></td>
                    <td>
                      {c.has_pdf ? (
                        <button
                          type="button"
                          className="btn btn-primary btn-sm"
                          disabled={busyId === c.id}
                          onClick={() => handleDownload(c)}
                        >
                          <Download size={13} /> {busyId === c.id ? 'Downloading...' : 'Download PDF'}
                        </button>
                      ) : (
                        <span style={{ fontSize: 12, color: 'var(--color-text-muted)' }}>Pending PDF</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </StudentLayout>
  )
}
