import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Award, Download, Eye, FolderSync, Mail } from 'lucide-react'
import StatusBadge from './StatusBadge'
import CertificatePreviewModal from './CertificatePreviewModal'
import { EmptyState, LoadingState } from './States'
import { useToast } from '../context/ToastContext'
import { apiRequest } from '../services/api'
import { certDownload, certRequest } from '../services/certApi'

export default function EventCertificatesSection({ event }) {
  const { showToast } = useToast()

  const [mode, setMode] = useState('eligible') // eligible | approved | all
  const [candidates, setCandidates] = useState([])
  const [selectedRegIds, setSelectedRegIds] = useState([])
  const [batch, setBatch] = useState(null)
  const [certStudents, setCertStudents] = useState([])
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [previewStudent, setPreviewStudent] = useState(null)

  const loadSection = useCallback(async (targetMode = mode) => {
    if (!event?.id) return
    setLoading(true)
    try {
      const [eligRes, batchRes] = await Promise.all([
        apiRequest(`/certificate/events/${event.id}/eligible?mode=${targetMode}`),
        certRequest(`/integrations/event-manager/events/${event.id}/batch`).catch(() => ({ list: null, students: [] })),
      ])
      const list = eligRes.participants || []
      setCandidates(list)
      setSelectedRegIds(list.map((p) => p.registration_id))
      setBatch(batchRes.list || null)
      setCertStudents(batchRes.students || [])
    } catch (err) {
      showToast(err.message, 'error')
    } finally {
      setLoading(false)
    }
  }, [event?.id, mode, showToast])

  useEffect(() => {
    loadSection(mode)
  }, [event?.id, mode]) // eslint-disable-line react-hooks/exhaustive-deps

  const certByRegId = new Map()
  const certByEmail = new Map()
  certStudents.forEach((s) => {
    if (s.certificate_details?.source_registration_id) {
      certByRegId.set(String(s.certificate_details.source_registration_id), s)
    }
    if (s.email) certByEmail.set(s.email.toLowerCase(), s)
  })

  const findCertRecord = (p) =>
    certByRegId.get(String(p.registration_id)) || certByEmail.get((p.student_email || '').toLowerCase()) || null

  const handleSync = async () => {
    if (selectedRegIds.length === 0) {
      showToast('Select at least one participant to sync.', 'error')
      return
    }
    setBusy(true)
    try {
      const res = await certRequest('/integrations/event-manager/import', {
        method: 'POST',
        body: {
          event_id: event.id,
          eligibility_mode: mode,
          registration_ids: selectedRegIds,
        },
      })
      showToast(res.message || 'Participants synced to Certificate Automation.', 'success')
      await loadSection(mode)
    } catch (err) {
      showToast(err.message, 'error')
    } finally {
      setBusy(false)
    }
  }

  const handleBulkZip = async () => {
    if (!batch?.id) return
    setBusy(true)
    try {
      await certDownload(`/student-lists/${encodeURIComponent(batch.id)}/certificates`, { method: 'POST', body: { all: true } }, `certificates_event_${event.id}.zip`)
      showToast('Certificate ZIP downloaded.', 'success')
      await loadSection(mode)
    } catch (err) {
      showToast(err.message, 'error')
    } finally {
      setBusy(false)
    }
  }

  const handleSendAll = async () => {
    if (!batch?.id) return
    setBusy(true)
    try {
      await certRequest('/email/bulk', {
        method: 'POST',
        body: { mode: 'pending', list_id: batch.id },
      })
      showToast('Certificate emails queued! Track status in Email History.', 'success')
      await loadSection(mode)
    } catch (err) {
      showToast(err.message, 'error')
    } finally {
      setBusy(false)
    }
  }

  const handleSingleEmail = async (certRec) => {
    setBusy(true)
    try {
      await certRequest('/email/send', {
        method: 'POST',
        body: { student_id: certRec.id, list_id: certRec.list_id },
      })
      showToast(`Email queued for ${certRec.email}.`, 'success')
      await loadSection(mode)
    } catch (err) {
      showToast(err.message, 'error')
    } finally {
      setBusy(false)
    }
  }

  const handleSinglePdf = async (certRec) => {
    setBusy(true)
    try {
      await certDownload(
        `/student-lists/${encodeURIComponent(certRec.list_id)}/students/${encodeURIComponent(certRec.id)}/certificate.pdf`,
        { method: 'GET' },
        `${certRec.certificate_id}.pdf`
      )
      await loadSection(mode)
    } catch (err) {
      showToast(err.message, 'error')
    } finally {
      setBusy(false)
    }
  }

  const toggleAll = (checked) => {
    setSelectedRegIds(checked ? candidates.map((p) => p.registration_id) : [])
  }
  const toggleOne = (id) => {
    setSelectedRegIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]))
  }

  return (
    <div className="card">
      <div className="card-header" style={{ flexWrap: 'wrap', gap: 10 }}>
        <div>
          <h3 className="card-title" style={{ display: 'flex', alignItems: 'center', gap: 7 }}>
            <Award size={16} color="#1b365d" /> Event Certificates
          </h3>
          <div style={{ fontSize: 12, color: 'var(--color-text-muted)', marginTop: 2 }}>
            {batch
              ? `Synced batch: ${batch.filename} (${batch.student_count} in batch, ${batch.generated_count ?? 0} generated, ${batch.sent_count ?? 0} sent)`
              : 'Not yet synced to Certificate Automation'}
          </div>
        </div>
        <div className="header-actions" style={{ flexWrap: 'wrap' }}>
          <select className="form-select" style={{ width: 'auto', padding: '5px 8px', fontSize: 12.5 }} value={mode} onChange={(e) => setMode(e.target.value)}>
            <option value="eligible">Eligible (Default Rule)</option>
            <option value="approved">All Approved</option>
            <option value="all">All Registered</option>
          </select>
          <button type="button" className="btn btn-primary btn-sm" disabled={busy || selectedRegIds.length === 0} onClick={handleSync}>
            <FolderSync size={13} /> Sync Selected ({selectedRegIds.length})
          </button>
          {batch && (
            <>
              <button type="button" className="btn btn-secondary btn-sm" disabled={busy} onClick={handleBulkZip}>
                <Download size={13} /> Bulk ZIP
              </button>
              <button type="button" className="btn btn-success btn-sm" disabled={busy} onClick={handleSendAll}>
                <Mail size={13} /> Email Pending
              </button>
              <Link to={`/admin/certificates?batch=${encodeURIComponent(batch.id)}`} className="btn btn-ghost btn-sm">
                Open Full Batch
              </Link>
            </>
          )}
        </div>
      </div>

      {loading ? (
        <LoadingState message="Loading event certificate status..." />
      ) : candidates.length === 0 ? (
        <EmptyState
          title="No participants match this eligibility filter"
          description="Mark attendance as Present or switch the filter above to include Approved / All Registered participants."
        />
      ) : (
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th style={{ width: 38 }}>
                  <input
                    type="checkbox"
                    checked={selectedRegIds.length === candidates.length && candidates.length > 0}
                    onChange={(e) => toggleAll(e.target.checked)}
                  />
                </th>
                <th>Participant</th>
                <th>Reg / Attendance</th>
                <th>Certificate ID</th>
                <th>PDF Status</th>
                <th>Email Status</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {candidates.map((p) => {
                const certRec = findCertRecord(p)
                return (
                  <tr key={p.registration_id}>
                    <td>
                      <input
                        type="checkbox"
                        checked={selectedRegIds.includes(p.registration_id)}
                        onChange={() => toggleOne(p.registration_id)}
                      />
                    </td>
                    <td>
                      <div className="cell-primary">{p.student_name}</div>
                      <div className="cell-sub">{p.student_email} &middot; {p.prn}</div>
                    </td>
                    <td>
                      <StatusBadge status={p.registration_status} />{' '}
                      <StatusBadge status={p.attendance_status} />
                    </td>
                    <td style={{ fontFamily: 'monospace', fontSize: 12 }}>
                      {certRec ? certRec.certificate_id : <span style={{ color: 'var(--color-text-muted)' }}>Not synced</span>}
                    </td>
                    <td>{certRec ? <StatusBadge status={certRec.certificate_status || 'Not generated'} /> : '—'}</td>
                    <td>{certRec ? <StatusBadge status={certRec.email_status || 'Pending'} /> : '—'}</td>
                    <td>
                      {certRec ? (
                        <div className="table-actions">
                          <button type="button" className="btn btn-secondary btn-sm" title="Preview" onClick={() => setPreviewStudent(certRec)}>
                            <Eye size={13} />
                          </button>
                          <button type="button" className="btn btn-secondary btn-sm" title="Download PDF" disabled={busy} onClick={() => handleSinglePdf(certRec)}>
                            <Download size={13} />
                          </button>
                          <button type="button" className="btn btn-primary btn-sm" title="Send email" disabled={busy} onClick={() => handleSingleEmail(certRec)}>
                            <Mail size={13} />
                          </button>
                        </div>
                      ) : (
                        <span style={{ fontSize: 12, color: 'var(--color-text-muted)' }}>Click Sync</span>
                      )}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}

      <CertificatePreviewModal
        open={Boolean(previewStudent)}
        student={previewStudent}
        onClose={() => setPreviewStudent(null)}
        onError={(msg) => showToast(msg, 'error')}
      />
    </div>
  )
}
