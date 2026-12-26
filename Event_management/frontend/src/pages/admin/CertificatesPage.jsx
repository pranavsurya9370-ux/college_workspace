import { useCallback, useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import {
  Award,
  Download,
  Edit2,
  Eye,
  FileSpreadsheet,
  FolderSync,
  Mail,
  Pencil,
  Search,
  Trash2,
} from 'lucide-react'
import AdminLayout from '../../layouts/AdminLayout'
import StatusBadge from '../../components/StatusBadge'
import ConfirmModal from '../../components/ConfirmModal'
import CertificatePreviewModal from '../../components/CertificatePreviewModal'
import UniversalImportWizard from '../../components/UniversalImportWizard'
import { EmptyState, ErrorAlert, LoadingState } from '../../components/States'
import { useToast } from '../../context/ToastContext'
import { certDownload, certRequest } from '../../services/certApi'

export default function CertificatesPage() {
  const { showToast } = useToast()
  const [searchParams, setSearchParams] = useSearchParams()
  const initialTab = searchParams.get('tab') || 'manage'
  const initialBatch = searchParams.get('batch') || 'all'

  const [tab, setTab] = useState(initialTab) // manage | event-import | excel-import
  const [batches, setBatches] = useState([])
  const [totals, setTotals] = useState({})
  const [batchFilter, setBatchFilter] = useState(initialBatch)
  const [students, setStudents] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  // Search, filter, sort
  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState('All')
  const [sortBy, setSortBy] = useState('name')
  const [selectedIds, setSelectedIds] = useState([])

  // Modals
  const [previewStudent, setPreviewStudent] = useState(null)
  const [editStudent, setEditStudent] = useState(null)
  const [editForm, setEditForm] = useState({ name: '', email: '', course: '', event_name: '', issue_date: '' })
  const [renameTarget, setRenameTarget] = useState(null)
  const [renameValue, setRenameValue] = useState('')
  const [deleteBatchTarget, setDeleteBatchTarget] = useState(null)
  const [removeSelectedOpen, setRemoveSelectedOpen] = useState(false)

  // Event Manager direct import tab
  const [emEvents, setEmEvents] = useState([])
  const [emLoading, setEmLoading] = useState(false)
  const [selectedEmEventId, setSelectedEmEventId] = useState('')
  const [emMode, setEmMode] = useState('eligible')

  const loadData = useCallback(async (targetBatch = batchFilter) => {
    setLoading(true)
    setError('')
    try {
      const listsRes = await certRequest('/student-lists')
      const list = listsRes.lists || []
      setBatches(list)
      setTotals(listsRes.totals || {})
      const resolved = targetBatch !== 'all' && !list.some((b) => b.id === targetBatch) ? 'all' : targetBatch
      if (resolved !== batchFilter) setBatchFilter(resolved)
      const q = resolved === 'all' ? 'list_id=all' : `list_id=${encodeURIComponent(resolved)}`
      const stuRes = await certRequest(`/students?${q}`)
      setStudents(stuRes.students || [])
      setSelectedIds([])
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }, [batchFilter])

  useEffect(() => {
    loadData(batchFilter)
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  const loadEmEvents = useCallback(async () => {
    setEmLoading(true)
    try {
      const res = await certRequest('/integrations/event-manager/events')
      const list = res.events || []
      setEmEvents(list)
      if (!selectedEmEventId && list.length > 0) {
        setSelectedEmEventId(String(list[0].event_id))
      }
    } catch (err) {
      showToast(err.message, 'error')
    } finally {
      setEmLoading(false)
    }
  }, [selectedEmEventId, showToast])

  useEffect(() => {
    if (tab === 'event-import') loadEmEvents()
  }, [tab, loadEmEvents])

  const filteredStudents = useMemo(() => {
    const q = search.trim().toLowerCase()
    const filtered = students.filter((s) => {
      const matchStatus =
        statusFilter === 'All' ||
        (statusFilter === 'Generated' ? s.certificate_status === 'Generated' : s.email_status === statusFilter)
      const matchQuery =
        !q ||
        [s.name, s.email, s.certificate_id, s.course, s.certificate_details?.event_name, s.list_filename]
          .some((val) => String(val || '').toLowerCase().includes(q))
      return matchStatus && matchQuery
    })
    return [...filtered].sort((a, b) => {
      if (sortBy === 'cert_id') return String(a.certificate_id).localeCompare(String(b.certificate_id))
      if (sortBy === 'email') return String(a.email).localeCompare(String(b.email))
      if (sortBy === 'status') return String(a.email_status).localeCompare(String(b.email_status))
      return String(a.name).localeCompare(String(b.name))
    })
  }, [students, search, statusFilter, sortBy])

  const toggleAll = (checked) => {
    setSelectedIds(checked ? filteredStudents.map((s) => s.id) : [])
  }
  const toggleOne = (id) => {
    setSelectedIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]))
  }

  const handleBatchSwitch = (next) => {
    setBatchFilter(next)
    setSearchParams(next === 'all' ? {} : { batch: next })
    loadData(next)
  }

  const handleDownloadSinglePdf = async (s) => {
    setBusy(true)
    try {
      await certDownload(
        `/student-lists/${encodeURIComponent(s.list_id)}/students/${encodeURIComponent(s.id)}/certificate.pdf`,
        { method: 'GET' },
        `${s.certificate_id}.pdf`
      )
      showToast(`Certificate ${s.certificate_id} downloaded.`, 'success')
      await loadData(batchFilter)
    } catch (err) {
      showToast(err.message, 'error')
    } finally {
      setBusy(false)
    }
  }

  const handleBulkZip = async (allFlag = false) => {
    if (!allFlag && selectedIds.length === 0) return
    setBusy(true)
    try {
      const payload = allFlag ? { all: true } : { student_ids: selectedIds }
      const url = batchFilter !== 'all'
        ? `/student-lists/${encodeURIComponent(batchFilter)}/certificates`
        : '/certificates/bulk'
      const res = await certDownload(url, { method: 'POST', body: payload }, 'certificates.zip')
      showToast(`Generated ${res.generated || ''} certificate PDF(s) into ZIP.`, 'success')
      await loadData(batchFilter)
    } catch (err) {
      showToast(err.message, 'error')
    } finally {
      setBusy(false)
    }
  }

  const handleSendEmail = async (mode, singleId = null) => {
    setBusy(true)
    try {
      const body = mode === 'single'
        ? { student_id: singleId, list_id: batchFilter === 'all' ? undefined : batchFilter }
        : { mode: 'selected', student_ids: selectedIds, list_id: batchFilter === 'all' ? undefined : batchFilter }
      const path = mode === 'single' ? '/email/send' : '/email/bulk'
      const res = await certRequest(path, { method: 'POST', body })
      showToast(`Email job queued (ID: ${res.job?.id?.slice(0, 8)}). Track progress in Email History.`, 'success')
      await loadData(batchFilter)
    } catch (err) {
      showToast(err.message, 'error')
    } finally {
      setBusy(false)
    }
  }

  const openEditStudent = (s) => {
    setEditStudent(s)
    setEditForm({
      name: s.name || '',
      email: s.email || '',
      course: s.course || '',
      event_name: s.certificate_details?.event_name || '',
      issue_date: s.certificate_details?.issue_date || '',
    })
  }

  const saveEditStudent = async (e) => {
    e.preventDefault()
    if (!editStudent) return
    setBusy(true)
    try {
      await certRequest(
        `/student-lists/${encodeURIComponent(editStudent.list_id)}/students/${encodeURIComponent(editStudent.id)}`,
        {
          method: 'PUT',
          body: {
            name: editForm.name,
            email: editForm.email,
            course: editForm.course,
            certificate_details: {
              event_name: editForm.event_name,
              issue_date: editForm.issue_date,
            },
          },
        }
      )
      showToast('Participant record updated.', 'success')
      setEditStudent(null)
      await loadData(batchFilter)
    } catch (err) {
      showToast(err.message, 'error')
    } finally {
      setBusy(false)
    }
  }

  const handleRenameBatch = async (e) => {
    e.preventDefault()
    if (!renameTarget) return
    setBusy(true)
    try {
      await certRequest(`/student-lists/${encodeURIComponent(renameTarget.id)}/rename`, {
        method: 'PUT',
        body: { name: renameValue },
      })
      showToast('Batch renamed.', 'success')
      setRenameTarget(null)
      await loadData(batchFilter)
    } catch (err) {
      showToast(err.message, 'error')
    } finally {
      setBusy(false)
    }
  }

  const handleDeleteBatch = async () => {
    if (!deleteBatchTarget) return
    setBusy(true)
    try {
      await certRequest(`/student-lists/${encodeURIComponent(deleteBatchTarget.id)}`, { method: 'DELETE' })
      showToast('Batch deleted.', 'success')
      const next = batchFilter === deleteBatchTarget.id ? 'all' : batchFilter
      setDeleteBatchTarget(null)
      await loadData(next)
    } catch (err) {
      showToast(err.message, 'error')
    } finally {
      setBusy(false)
    }
  }

  const handleRemoveSelected = async () => {
    if (selectedIds.length === 0 || batchFilter === 'all') return
    setBusy(true)
    try {
      await certRequest(`/student-lists/${encodeURIComponent(batchFilter)}/students/remove`, {
        method: 'POST',
        body: { student_ids: selectedIds },
      })
      showToast(`Removed ${selectedIds.length} participant(s) from batch.`, 'success')
      setRemoveSelectedOpen(false)
      await loadData(batchFilter)
    } catch (err) {
      showToast(err.message, 'error')
    } finally {
      setBusy(false)
    }
  }

  const handleEmImport = async () => {
    if (!selectedEmEventId) return
    setBusy(true)
    try {
      const res = await certRequest('/integrations/event-manager/import', {
        method: 'POST',
        body: { event_id: Number(selectedEmEventId), eligibility_mode: emMode },
      })
      showToast(res.message || 'Participants synced from Event Manager.', 'success')
      const nextId = res.list?.id || 'all'
      setTab('manage')
      setBatchFilter(nextId)
      await loadData(nextId)
    } catch (err) {
      showToast(err.message, 'error')
    } finally {
      setBusy(false)
    }
  }

  return (
    <AdminLayout titleOverride="Certificates">
      <div className="page-header">
        <div>
          <h2>Certificate Management</h2>
          <p className="page-subtitle">Generate, preview, download, and distribute certificates from Event Manager events or imported Excel/CSV batches.</p>
        </div>
        <div className="header-actions">
          <button type="button" className={`btn btn-sm ${tab === 'manage' ? 'btn-primary' : 'btn-secondary'}`} onClick={() => setTab('manage')}>
            <Award size={14} /> Manage &amp; Generate
          </button>
          <button type="button" className={`btn btn-sm ${tab === 'event-import' ? 'btn-primary' : 'btn-secondary'}`} onClick={() => setTab('event-import')}>
            <FolderSync size={14} /> Import from Event
          </button>
          <button type="button" className={`btn btn-sm ${tab === 'excel-import' ? 'btn-primary' : 'btn-secondary'}`} onClick={() => setTab('excel-import')}>
            <FileSpreadsheet size={14} /> Import Excel / CSV
          </button>
        </div>
      </div>

      {error && (
        <div style={{ marginBottom: 16 }}>
          <ErrorAlert message={error} onRetry={() => loadData(batchFilter)} />
        </div>
      )}

      {tab === 'excel-import' && (
        <UniversalImportWizard
          onImported={(newList) => {
            setTab('manage')
            const id = newList?.id || 'all'
            setBatchFilter(id)
            loadData(id)
          }}
        />
      )}

      {tab === 'event-import' && (
        <div className="card">
          <div className="card-header">
            <h3 className="card-title">Import Participants Directly from an Event</h3>
          </div>
          <div className="card-body stack-16">
            <p style={{ fontSize: 13, color: 'var(--color-text-secondary)' }}>
              Transfers participant records securely from Event Manager to Certificate Automation over the backend API — no Excel export or re-upload needed. Re-importing updates the same batch without duplicating already-sent certificates.
            </p>
            {emLoading ? (
              <LoadingState message="Loading events from Event Manager..." />
            ) : emEvents.length === 0 ? (
              <EmptyState title="No events available" description="Create an event first in Event Manager." />
            ) : (
              <div className="form-grid" style={{ maxWidth: 680 }}>
                <div className="form-group">
                  <label className="form-label">Select Event</label>
                  <select className="form-select" value={selectedEmEventId} onChange={(e) => setSelectedEmEventId(e.target.value)}>
                    {emEvents.map((ev) => (
                      <option key={ev.event_id} value={ev.event_id}>
                        {ev.event_name} ({ev.eligible_participants_count} eligible · {ev.event_date || 'No date'})
                      </option>
                    ))}
                  </select>
                </div>
                <div className="form-group">
                  <label className="form-label">Eligibility Rule</label>
                  <select className="form-select" value={emMode} onChange={(e) => setEmMode(e.target.value)}>
                    <option value="eligible">Event Rule (Default: Approved + Present)</option>
                    <option value="approved">All Approved Registrations</option>
                    <option value="all">All Registered (Pending &amp; Approved)</option>
                  </select>
                </div>
              </div>
            )}
            <div>
              <button type="button" className="btn btn-primary" disabled={busy || emLoading || !selectedEmEventId} onClick={handleEmImport}>
                <FolderSync size={15} /> {busy ? 'Syncing...' : 'Sync Participants to Certificate Batch'}
              </button>
            </div>
          </div>
        </div>
      )}

      {tab === 'manage' && (
        <div className="stack-20">
          <div className="stats-grid">
            <div className="stat-card"><div className="stat-label">Batches</div><div className="stat-value">{totals.batches ?? 0}</div></div>
            <div className="stat-card"><div className="stat-label">Total Participants</div><div className="stat-value">{totals.students ?? 0}</div></div>
            <div className="stat-card stat-info"><div className="stat-label">PDFs Generated</div><div className="stat-value">{totals.generated ?? 0}</div></div>
            <div className="stat-card stat-success"><div className="stat-label">Emails Sent</div><div className="stat-value">{totals.sent ?? 0}</div></div>
            <div className="stat-card stat-warning"><div className="stat-label">Pending Delivery</div><div className="stat-value">{totals.pending ?? 0}</div></div>
          </div>

          {/* Batch selector & management */}
          <div className="card">
            <div className="card-header"><h3 className="card-title">Batches ({batches.length})</h3></div>
            <div className="card-body-flush">
              {batches.length === 0 ? (
                <EmptyState
                  title="No certificate batches yet"
                  description="Import participants directly from an event or upload an Excel/CSV file."
                />
              ) : (
                <div className="table-wrap">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Batch Name</th>
                        <th>Total</th>
                        <th>Generated</th>
                        <th>Sent</th>
                        <th>Pending</th>
                        <th>Actions</th>
                      </tr>
                    </thead>
                    <tbody>
                      {batches.map((b) => (
                        <tr key={b.id} style={batchFilter === b.id ? { background: 'var(--color-navy-light)' } : undefined}>
                          <td>
                            <div className="cell-primary">{b.filename}</div>
                            <div className="cell-sub">{b.id.slice(0, 12)}</div>
                          </td>
                          <td>{b.student_count}</td>
                          <td>{b.generated_count ?? 0}</td>
                          <td>{b.sent_count ?? 0}</td>
                          <td>{b.pending_count ?? 0}</td>
                          <td>
                            <div className="table-actions">
                              <button type="button" className="btn btn-secondary btn-sm" onClick={() => handleBatchSwitch(b.id)}>
                                Open
                              </button>
                              <button
                                type="button"
                                className="btn btn-ghost btn-sm"
                                title="Rename batch"
                                onClick={() => { setRenameTarget(b); setRenameValue(b.filename) }}
                              >
                                <Pencil size={13} />
                              </button>
                              <button
                                type="button"
                                className="btn btn-danger-outline btn-sm"
                                title="Delete batch"
                                onClick={() => setDeleteBatchTarget(b)}
                              >
                                <Trash2 size={13} />
                              </button>
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </div>

          {/* Participant Roster & Actions */}
          <div className="card">
            <div className="toolbar" style={{ flexWrap: 'wrap', gap: 10 }}>
              <select className="form-select" style={{ maxWidth: 260 }} value={batchFilter} onChange={(e) => handleBatchSwitch(e.target.value)}>
                <option value="all">All Batches ({totals.students ?? 0})</option>
                {batches.map((b) => (
                  <option key={b.id} value={b.id}>{b.filename} ({b.student_count})</option>
                ))}
              </select>

              <div className="toolbar-search">
                <Search size={15} />
                <input
                  type="text"
                  className="form-input"
                  placeholder="Search name, email, cert ID..."
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                />
              </div>

              <select className="form-select" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
                <option value="All">All Statuses</option>
                <option value="Generated">PDF Generated</option>
                <option value="Pending">Email Pending</option>
                <option value="Sent">Email Sent</option>
                <option value="Failed">Email Failed</option>
              </select>

              <select className="form-select" value={sortBy} onChange={(e) => setSortBy(e.target.value)}>
                <option value="name">Sort: Name</option>
                <option value="cert_id">Sort: Certificate ID</option>
                <option value="email">Sort: Email</option>
                <option value="status">Sort: Email Status</option>
              </select>
            </div>

            <div style={{ padding: '10px 16px', borderBottom: '1px solid var(--color-border)', display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between' }}>
              <span style={{ fontSize: 12.5, color: 'var(--color-text-muted)' }}>
                {selectedIds.length} selected of {filteredStudents.length} shown
              </span>
              <div className="quick-actions">
                <button type="button" className="btn btn-primary btn-sm" disabled={busy || selectedIds.length === 0} onClick={() => handleBulkZip(false)}>
                  <Download size={13} /> Download Selected ZIP
                </button>
                <button type="button" className="btn btn-secondary btn-sm" disabled={busy || filteredStudents.length === 0} onClick={() => handleBulkZip(true)}>
                  <Download size={13} /> Download All ZIP
                </button>
                <button type="button" className="btn btn-success btn-sm" disabled={busy || selectedIds.length === 0} onClick={() => handleSendEmail('selected')}>
                  <Mail size={13} /> Email Selected
                </button>
                {batchFilter !== 'all' && selectedIds.length > 0 && (
                  <button type="button" className="btn btn-danger-outline btn-sm" disabled={busy} onClick={() => setRemoveSelectedOpen(true)}>
                    <Trash2 size={13} /> Remove Selected
                  </button>
                )}
              </div>
            </div>

            {loading ? (
              <LoadingState message="Loading certificate records..." />
            ) : filteredStudents.length === 0 ? (
              <EmptyState title="No matching records" description="Try changing filters or import a batch." />
            ) : (
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th style={{ width: 38 }}>
                        <input
                          type="checkbox"
                          checked={selectedIds.length === filteredStudents.length && filteredStudents.length > 0}
                          onChange={(e) => toggleAll(e.target.checked)}
                        />
                      </th>
                      <th>Participant</th>
                      <th>Certificate ID</th>
                      <th>Event / Course</th>
                      <th>PDF</th>
                      <th>Email</th>
                      <th>Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filteredStudents.map((s) => (
                      <tr key={s.id}>
                        <td><input type="checkbox" checked={selectedIds.includes(s.id)} onChange={() => toggleOne(s.id)} /></td>
                        <td>
                          <div className="cell-primary">{s.name}</div>
                          <div className="cell-sub">{s.email || 'No email'}</div>
                        </td>
                        <td style={{ fontFamily: 'monospace', fontSize: 12 }}>{s.certificate_id}</td>
                        <td>
                          <div>{s.certificate_details?.event_name || s.course || '—'}</div>
                          <div className="cell-sub">{s.list_filename}</div>
                        </td>
                        <td><StatusBadge status={s.certificate_status || 'Not generated'} /></td>
                        <td><StatusBadge status={s.email_status || 'Pending'} /></td>
                        <td>
                          <div className="table-actions">
                            <button type="button" className="btn btn-secondary btn-sm" title="Preview" onClick={() => setPreviewStudent(s)}>
                              <Eye size={13} />
                            </button>
                            <button type="button" className="btn btn-secondary btn-sm" title="Download PDF" disabled={busy} onClick={() => handleDownloadSinglePdf(s)}>
                              <Download size={13} />
                            </button>
                            <button type="button" className="btn btn-secondary btn-sm" title="Edit record" onClick={() => openEditStudent(s)}>
                              <Edit2 size={13} />
                            </button>
                            <button type="button" className="btn btn-primary btn-sm" title="Send email" disabled={busy || !s.email} onClick={() => handleSendEmail('single', s.id)}>
                              <Mail size={13} />
                            </button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}

      <CertificatePreviewModal
        open={Boolean(previewStudent)}
        student={previewStudent}
        onClose={() => setPreviewStudent(null)}
        onError={(msg) => showToast(msg, 'error')}
      />

      {/* Edit Student Modal */}
      {editStudent && (
        <div className="modal-backdrop" role="dialog" aria-modal="true">
          <div className="modal" style={{ maxWidth: 520 }}>
            <div className="modal-header"><h3 className="modal-title">Edit Certificate Participant</h3></div>
            <form onSubmit={saveEditStudent}>
              <div className="modal-body stack-16">
                <div className="form-group">
                  <label className="form-label">Participant Name</label>
                  <input className="form-input" required value={editForm.name} onChange={(e) => setEditForm((p) => ({ ...p, name: e.target.value }))} />
                </div>
                <div className="form-group">
                  <label className="form-label">Email Address</label>
                  <input type="email" className="form-input" required value={editForm.email} onChange={(e) => setEditForm((p) => ({ ...p, email: e.target.value }))} />
                </div>
                <div className="form-group">
                  <label className="form-label">Course Name</label>
                  <input className="form-input" value={editForm.course} onChange={(e) => setEditForm((p) => ({ ...p, course: e.target.value }))} />
                </div>
                <div className="form-grid">
                  <div className="form-group">
                    <label className="form-label">Event Name</label>
                    <input className="form-input" value={editForm.event_name} onChange={(e) => setEditForm((p) => ({ ...p, event_name: e.target.value }))} />
                  </div>
                  <div className="form-group">
                    <label className="form-label">Issue Date</label>
                    <input type="date" className="form-input" value={editForm.issue_date} onChange={(e) => setEditForm((p) => ({ ...p, issue_date: e.target.value }))} />
                  </div>
                </div>
              </div>
              <div className="modal-footer">
                <button type="button" className="btn btn-secondary" onClick={() => setEditStudent(null)}>Cancel</button>
                <button type="submit" className="btn btn-primary" disabled={busy}>Save Changes</button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Rename Batch Modal */}
      {renameTarget && (
        <div className="modal-backdrop" role="dialog" aria-modal="true">
          <div className="modal" style={{ maxWidth: 440 }}>
            <div className="modal-header"><h3 className="modal-title">Rename Batch</h3></div>
            <form onSubmit={handleRenameBatch}>
              <div className="modal-body">
                <div className="form-group">
                  <label className="form-label">New Batch Name</label>
                  <input className="form-input" required value={renameValue} onChange={(e) => setRenameValue(e.target.value)} />
                </div>
              </div>
              <div className="modal-footer">
                <button type="button" className="btn btn-secondary" onClick={() => setRenameTarget(null)}>Cancel</button>
                <button type="submit" className="btn btn-primary" disabled={busy}>Rename</button>
              </div>
            </form>
          </div>
        </div>
      )}

      <ConfirmModal
        open={Boolean(deleteBatchTarget)}
        title="Delete Certificate Batch"
        message={`Remove batch "${deleteBatchTarget?.filename}"? Existing email history remains preserved.`}
        confirmLabel="Delete Batch"
        loading={busy}
        onConfirm={handleDeleteBatch}
        onCancel={() => setDeleteBatchTarget(null)}
      />

      <ConfirmModal
        open={removeSelectedOpen}
        title="Remove Selected Participants"
        message={`Remove ${selectedIds.length} selected participant(s) from this batch?`}
        confirmLabel="Remove"
        loading={busy}
        onConfirm={handleRemoveSelected}
        onCancel={() => setRemoveSelectedOpen(false)}
      />
    </AdminLayout>
  )
}
