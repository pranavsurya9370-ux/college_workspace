import { useCallback, useEffect, useMemo, useState } from 'react'
import { Download, Mail, RefreshCw, RotateCcw, Save, Search, Send } from 'lucide-react'
import AdminLayout from '../../layouts/AdminLayout'
import StatusBadge from '../../components/StatusBadge'
import ConfirmModal from '../../components/ConfirmModal'
import { EmptyState, ErrorAlert, LoadingState } from '../../components/States'
import { useToast } from '../../context/ToastContext'
import { certDownload, certRequest } from '../../services/certApi'
import { formatDateTime } from '../../utils/formatters'

export default function EmailHistoryPage() {
  const { showToast } = useToast()

  const [tab, setTab] = useState('pending') // pending | history | template
  const [batches, setBatches] = useState([])
  const [students, setStudents] = useState([])
  const [history, setHistory] = useState([])
  const [emailStatus, setEmailStatus] = useState({ configured: false, configuration_message: '' })
  const [template, setTemplate] = useState({ subject: '', body: '' })

  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState('All')
  const [selectedIds, setSelectedIds] = useState([])
  const [activeJob, setActiveJob] = useState(null)
  const [resendTarget, setResendTarget] = useState(null)

  const loadData = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const [statusRes, tplRes, listsRes, stuRes, histRes] = await Promise.all([
        certRequest('/email/status'),
        certRequest('/email/template'),
        certRequest('/student-lists'),
        certRequest('/students?list_id=all'),
        certRequest('/email/history?limit=500'),
      ])
      setEmailStatus(statusRes)
      setTemplate(tplRes.template || { subject: '', body: '' })
      setBatches(listsRes.lists || [])
      setStudents(stuRes.students || [])
      setHistory(histRes.history || [])
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    loadData()
  }, [loadData])

  // Poll active email job
  useEffect(() => {
    if (!activeJob?.id || ['completed', 'completed_with_errors', 'failed'].includes(activeJob.status)) return
    const timer = setTimeout(async () => {
      try {
        const res = await certRequest(`/email/jobs/${encodeURIComponent(activeJob.id)}`)
        setActiveJob(res.job)
        if (['completed', 'completed_with_errors', 'failed'].includes(res.job.status)) {
          showToast(`Job finished: ${res.job.sent} sent, ${res.job.failed} failed.`, res.job.failed ? 'error' : 'success')
          loadData()
        }
      } catch {
        // ignore transient poll error
      }
    }, 1000)
    return () => clearTimeout(timer)
  }, [activeJob, loadData, showToast])

  // Pending queue excludes Sent students automatically (they remain in original batch & appear in History!)
  const pendingStudents = useMemo(() => {
    const q = search.trim().toLowerCase()
    return students.filter((s) => {
      if (s.email_status === 'Sent') return false
      if (!q) return true
      return [s.name, s.email, s.certificate_id, s.list_filename]
        .some((v) => String(v || '').toLowerCase().includes(q))
    })
  }, [students, search])

  const filteredHistory = useMemo(() => {
    const q = search.trim().toLowerCase()
    return history.filter((h) => {
      const matchStatus = statusFilter === 'All' || h.status === statusFilter
      const matchQuery = !q || [h.student_name, h.student_email, h.certificate_id, h.event_name, h.list_name]
        .some((v) => String(v || '').toLowerCase().includes(q))
      return matchStatus && matchQuery
    })
  }, [history, search, statusFilter])

  const triggerBulk = async (mode) => {
    setBusy(true)
    try {
      const body = mode === 'selected' ? { mode: 'selected', student_ids: selectedIds } : { mode }
      const res = await certRequest('/email/bulk', { method: 'POST', body })
      setActiveJob(res.job)
      setSelectedIds([])
      showToast('Email delivery job started.', 'success')
    } catch (err) {
      showToast(err.message, 'error')
    } finally {
      setBusy(false)
    }
  }

  const handleResend = async () => {
    if (!resendTarget?.student_id) return
    setBusy(true)
    try {
      const res = await certRequest('/email/send', {
        method: 'POST',
        body: { student_id: resendTarget.student_id, list_id: resendTarget.list_id || undefined, resend: true },
      })
      setActiveJob(res.job)
      setResendTarget(null)
      showToast('Resend job started.', 'success')
    } catch (err) {
      showToast(err.message, 'error')
    } finally {
      setBusy(false)
    }
  }

  const saveEmailTemplate = async (e) => {
    e.preventDefault()
    setBusy(true)
    try {
      const res = await certRequest('/email/template', { method: 'PUT', body: template })
      setTemplate(res.template)
      showToast('Email template saved.', 'success')
    } catch (err) {
      showToast(err.message, 'error')
    } finally {
      setBusy(false)
    }
  }

  const sampleSubject = (template.subject || '').replaceAll('{{COURSE_NAME}}', 'AI Workshop').replaceAll('{{STUDENT_NAME}}', 'Sample Student')
  const sampleBody = (template.body || '').replaceAll('{{COURSE_NAME}}', 'AI Workshop').replaceAll('{{STUDENT_NAME}}', 'Sample Student').replaceAll('{{COLLEGE_NAME}}', 'College Name')

  return (
    <AdminLayout titleOverride="Email History">
      <div className="page-header">
        <div>
          <h2>Email Distribution &amp; History</h2>
          <p className="page-subtitle">Send certificates individually or in bulk, retry failed deliveries, and track persistent email logs.</p>
        </div>
        <div className="header-actions">
          <button type="button" className={`btn btn-sm ${tab === 'pending' ? 'btn-primary' : 'btn-secondary'}`} onClick={() => setTab('pending')}>
            <Send size={14} /> Pending Queue ({pendingStudents.length})
          </button>
          <button type="button" className={`btn btn-sm ${tab === 'history' ? 'btn-primary' : 'btn-secondary'}`} onClick={() => setTab('history')}>
            <Mail size={14} /> Delivery History ({history.length})
          </button>
          <button type="button" className={`btn btn-sm ${tab === 'template' ? 'btn-primary' : 'btn-secondary'}`} onClick={() => setTab('template')}>
            <Save size={14} /> Email Message
          </button>
          <button type="button" className="btn btn-secondary btn-sm" onClick={loadData}>
            <RefreshCw size={14} />
          </button>
        </div>
      </div>

      {!loading && !emailStatus.configured && (
        <div className="alert alert-warning" style={{ marginBottom: 16 }}>
          <strong>Email delivery not configured:</strong> {emailStatus.configuration_message || 'Configure SMTP or Resend API credentials in environment variables.'}
        </div>
      )}

      {activeJob && (
        <div className="alert alert-info" style={{ marginBottom: 16, display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
          <span>
            <strong>Job {activeJob.id?.slice(0, 8)}:</strong> {activeJob.status} — Sent: {activeJob.sent}, Failed: {activeJob.failed}, Pending: {activeJob.pending}
          </span>
        </div>
      )}

      {error && (
        <div style={{ marginBottom: 16 }}>
          <ErrorAlert message={error} onRetry={loadData} />
        </div>
      )}

      {loading ? (
        <div className="card"><LoadingState message="Loading email distribution data..." /></div>
      ) : tab === 'template' ? (
        <div className="grid-2" style={{ alignItems: 'start' }}>
          <form className="card" onSubmit={saveEmailTemplate}>
            <div className="card-header"><h3 className="card-title">Customize Email Message</h3></div>
            <div className="card-body stack-16">
              <div className="form-group">
                <label className="form-label">Subject</label>
                <input className="form-input" required value={template.subject} onChange={(e) => setTemplate((p) => ({ ...p, subject: e.target.value }))} />
              </div>
              <div className="form-group">
                <label className="form-label">Message Body</label>
                <textarea rows={9} className="form-input" required value={template.body} onChange={(e) => setTemplate((p) => ({ ...p, body: e.target.value }))} />
                <span className="form-hint">Placeholders: <code>{'{{STUDENT_NAME}}'}</code>, <code>{'{{COURSE_NAME}}'}</code>, <code>{'{{COLLEGE_NAME}}'}</code></span>
              </div>
              <button type="submit" className="btn btn-primary" disabled={busy}>
                <Save size={14} /> Save Email Template
              </button>
            </div>
          </form>

          <div className="card">
            <div className="card-header"><h3 className="card-title">Live Message Preview</h3></div>
            <div className="card-body stack-16">
              <div>
                <div className="detail-item-label">Subject</div>
                <div style={{ fontWeight: 600, marginTop: 4 }}>{sampleSubject}</div>
              </div>
              <div style={{ borderTop: '1px solid var(--color-border)', paddingTop: 12 }}>
                <div className="detail-item-label">Body</div>
                <pre style={{ whiteSpace: 'pre-wrap', fontFamily: 'inherit', margin: '6px 0 0', color: 'var(--color-text-secondary)' }}>
                  {sampleBody}
                </pre>
              </div>
              <div style={{ fontSize: 12, color: 'var(--color-text-muted)' }}>
                The participant&apos;s generated PDF certificate is automatically attached.
              </div>
            </div>
          </div>
        </div>
      ) : tab === 'pending' ? (
        <div className="card">
          <div className="toolbar" style={{ justifyContent: 'space-between', flexWrap: 'wrap', gap: 10 }}>
            <div className="toolbar-search">
              <Search size={15} />
              <input className="form-input" placeholder="Search pending queue..." value={search} onChange={(e) => setSearch(e.target.value)} />
            </div>
            <div className="quick-actions">
              <button type="button" className="btn btn-primary btn-sm" disabled={busy || selectedIds.length === 0} onClick={() => triggerBulk('selected')}>
                <Send size={13} /> Send Selected ({selectedIds.length})
              </button>
              <button type="button" className="btn btn-secondary btn-sm" disabled={busy || pendingStudents.length === 0} onClick={() => triggerBulk('pending')}>
                Send All Pending
              </button>
              <button type="button" className="btn btn-danger-outline btn-sm" disabled={busy} onClick={() => triggerBulk('failed')}>
                Retry Failed
              </button>
            </div>
          </div>

          {pendingStudents.length === 0 ? (
            <EmptyState title="No pending deliveries" description="All active certificates have been sent! Check Delivery History for sent logs." />
          ) : (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th style={{ width: 38 }}>
                      <input
                        type="checkbox"
                        checked={selectedIds.length === pendingStudents.length && pendingStudents.length > 0}
                        onChange={(e) => setSelectedIds(e.target.checked ? pendingStudents.map((s) => s.id) : [])}
                      />
                    </th>
                    <th>Participant</th>
                    <th>Certificate ID</th>
                    <th>Batch</th>
                    <th>Status</th>
                    <th>Last Error</th>
                  </tr>
                </thead>
                <tbody>
                  {pendingStudents.map((s) => (
                    <tr key={s.id}>
                      <td>
                        <input
                          type="checkbox"
                          checked={selectedIds.includes(s.id)}
                          onChange={() => setSelectedIds((p) => (p.includes(s.id) ? p.filter((x) => x !== s.id) : [...p, s.id]))}
                        />
                      </td>
                      <td>
                        <div className="cell-primary">{s.name}</div>
                        <div className="cell-sub">{s.email || 'No email'}</div>
                      </td>
                      <td style={{ fontFamily: 'monospace', fontSize: 12 }}>{s.certificate_id}</td>
                      <td>{s.list_filename}</td>
                      <td><StatusBadge status={s.email_status || 'Pending'} /></td>
                      <td style={{ fontSize: 12, color: 'var(--color-danger-text)' }}>{s.last_error || '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      ) : (
        <div className="card">
          <div className="toolbar" style={{ flexWrap: 'wrap', gap: 10 }}>
            <div className="toolbar-search">
              <Search size={15} />
              <input className="form-input" placeholder="Search sent history..." value={search} onChange={(e) => setSearch(e.target.value)} />
            </div>
            <select className="form-select" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
              <option value="All">All Statuses</option>
              <option value="Sent">Sent</option>
              <option value="Failed">Failed</option>
              <option value="Pending">Pending</option>
              <option value="Processing">Processing</option>
            </select>
            <span style={{ fontSize: 12.5, color: 'var(--color-text-muted)', marginLeft: 'auto' }}>
              {batches.length} active batch(es)
            </span>
          </div>

          {filteredHistory.length === 0 ? (
            <EmptyState title="No delivery logs found" description="Email deliveries will be recorded here with timestamp, status, and error details." />
          ) : (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Participant</th>
                    <th>Certificate ID</th>
                    <th>Event / Batch</th>
                    <th>Attempted</th>
                    <th>Status</th>
                    <th>Error</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredHistory.map((h) => (
                    <tr key={h.id}>
                      <td>
                        <div className="cell-primary">{h.student_name}</div>
                        <div className="cell-sub">{h.student_email}</div>
                      </td>
                      <td style={{ fontFamily: 'monospace', fontSize: 12 }}>{h.certificate_id}</td>
                      <td>{h.event_name || h.course_name || h.list_name || '—'}</td>
                      <td style={{ whiteSpace: 'nowrap' }}>{formatDateTime(h.attempted_at)}</td>
                      <td><StatusBadge status={h.status} /></td>
                      <td style={{ fontSize: 12, color: 'var(--color-danger-text)' }}>{h.error || '—'}</td>
                      <td>
                        <div className="table-actions">
                          {h.pdf_filename && (
                            <button
                              type="button"
                              className="btn btn-secondary btn-sm"
                              title="Download archived PDF"
                              onClick={() => certDownload(`/email/history/${h.id}/certificate`, {}, `${h.certificate_id}.pdf`)}
                            >
                              <Download size={13} />
                            </button>
                          )}
                          {h.student_id && (
                            <button
                              type="button"
                              className="btn btn-ghost btn-sm"
                              title="Resend certificate"
                              onClick={() => setResendTarget(h)}
                            >
                              <RotateCcw size={13} />
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      <ConfirmModal
        open={Boolean(resendTarget)}
        title="Resend Certificate Email"
        message={`Explicitly resend certificate ${resendTarget?.certificate_id} to ${resendTarget?.student_email}?`}
        confirmLabel="Resend Email"
        loading={busy}
        onConfirm={handleResend}
        onCancel={() => setResendTarget(null)}
      />
    </AdminLayout>
  )
}
