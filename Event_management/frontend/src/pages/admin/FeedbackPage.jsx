import { useCallback, useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { Mail, Send, Download, Copy, Check, RefreshCw, Star, Link2, MessageSquare } from 'lucide-react'
import AdminLayout from '../../layouts/AdminLayout'
import StatusBadge from '../../components/StatusBadge'
import { EmptyState, ErrorAlert, LoadingState } from '../../components/States'
import { useToast } from '../../context/ToastContext'
import { apiDownload, apiRequest } from '../../services/api'
import { formatDate, formatDateTime } from '../../utils/formatters'

export default function FeedbackPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const { showToast } = useToast()

  const [events, setEvents] = useState([])
  const [selectedEventId, setSelectedEventId] = useState(searchParams.get('event_id') || '')
  const [mode, setMode] = useState('attended')
  const [detail, setDetail] = useState(null)
  const [loadingEvents, setLoadingEvents] = useState(true)
  const [loadingDetail, setLoadingDetail] = useState(false)
  const [error, setError] = useState('')

  const [selectedIds, setSelectedIds] = useState([])
  const [subject, setSubject] = useState('')
  const [message, setMessage] = useState('')
  const [sending, setSending] = useState(false)
  const [creatingLinks, setCreatingLinks] = useState(false)
  const [resendingId, setResendingId] = useState(null)
  const [copiedToken, setCopiedToken] = useState('')
  const [activeTab, setActiveTab] = useState('send') // send | responses | invitations

  useEffect(() => {
    setLoadingEvents(true)
    apiRequest('/events?sort_by=event_date&sort_dir=desc')
      .then((res) => {
        const list = res.events || []
        setEvents(list)
        if (!selectedEventId && list.length > 0) {
          const preferred = list.find((e) => e.event_status === 'Completed') || list[0]
          setSelectedEventId(String(preferred.id))
        }
      })
      .catch((err) => setError(err.message))
      .finally(() => setLoadingEvents(false))
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  const loadFeedback = useCallback(async () => {
    if (!selectedEventId) return
    setLoadingDetail(true)
    setError('')
    try {
      const res = await apiRequest(`/feedback/events/${selectedEventId}?mode=${mode}`)
      setDetail(res)
      const pendingIds = (res.participants || [])
        .filter((p) => !p.feedback_request?.submitted)
        .map((p) => p.registration_id)
      setSelectedIds(pendingIds)
      if (!subject) {
        setSubject(`We value your feedback — ${res.event.title}`)
      }
    } catch (err) {
      setError(err.message)
    } finally {
      setLoadingDetail(false)
    }
  }, [selectedEventId, mode]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (selectedEventId) {
      setSearchParams({ event_id: selectedEventId }, { replace: true })
      setSubject('')
      loadFeedback()
    }
  }, [selectedEventId, mode]) // eslint-disable-line react-hooks/exhaustive-deps

  const toggleSelect = (regId) => {
    setSelectedIds((prev) =>
      prev.includes(regId) ? prev.filter((id) => id !== regId) : [...prev, regId]
    )
  }

  const toggleAll = () => {
    const allIds = (detail?.participants || []).map((p) => p.registration_id)
    setSelectedIds(selectedIds.length === allIds.length ? [] : allIds)
  }

  const handleSend = async ({ linksOnly = false, resend = false } = {}) => {
    if (!selectedEventId) return
    if (selectedIds.length === 0) {
      showToast('Select at least one participant first.', 'warning')
      return
    }
    if (linksOnly) setCreatingLinks(true)
    else setSending(true)
    try {
      const res = await apiRequest(`/feedback/events/${selectedEventId}/send`, {
        method: 'POST',
        body: {
          mode,
          registration_ids: selectedIds,
          resend,
          links_only: linksOnly,
          subject: subject.trim() || undefined,
          message: message.trim() || undefined,
        },
      })
      showToast(res.message || 'Done!', 'success')
      await loadFeedback()
      if (linksOnly) setActiveTab('invitations')
    } catch (err) {
      showToast(err.message || 'Action failed.', 'error')
    } finally {
      setSending(false)
      setCreatingLinks(false)
    }
  }

  const handleResendOne = async (reqId) => {
    setResendingId(reqId)
    try {
      const res = await apiRequest(`/feedback/requests/${reqId}/resend`, { method: 'POST' })
      showToast(res.message || 'Feedback email sent.', 'success')
      await loadFeedback()
    } catch (err) {
      showToast(err.message, 'error')
    } finally {
      setResendingId(null)
    }
  }

  const handleCopyLink = async (token) => {
    const url = `${window.location.origin}/feedback/${token}`
    try {
      await navigator.clipboard.writeText(url)
      setCopiedToken(token)
      showToast('Feedback link copied!', 'success')
      setTimeout(() => setCopiedToken(''), 2000)
    } catch {
      window.prompt('Copy this feedback link:', url)
    }
  }

  const handleExport = async () => {
    if (!selectedEventId) return
    try {
      await apiDownload(`/feedback/events/${selectedEventId}/export`, `feedback_event_${selectedEventId}.xlsx`)
      showToast('Feedback Excel exported.', 'success')
    } catch (err) {
      showToast(err.message, 'error')
    }
  }

  const stats = detail?.stats || {}

  return (
    <AdminLayout titleOverride="Event Feedback">
      <div className="page-header">
        <div>
          <h2>Post-Event Feedback</h2>
          <p className="page-subtitle">
            Send 5-question feedback emails with a genuine participant note after competitions end, and track live ratings.
          </p>
        </div>
        <div className="header-actions">
          {selectedEventId && (
            <button type="button" className="btn btn-secondary btn-sm" onClick={handleExport}>
              <Download size={14} /> Export Feedback Excel
            </button>
          )}
        </div>
      </div>

      {loadingEvents ? (
        <div className="card"><LoadingState message="Loading events..." /></div>
      ) : events.length === 0 ? (
        <div className="card">
          <EmptyState title="No events available" description="Create an event first to collect participant feedback." />
        </div>
      ) : (
        <div className="stack-20">
          <div className="card">
            <div className="card-body" style={{ display: 'flex', gap: 14, flexWrap: 'wrap', alignItems: 'end' }}>
              <div className="form-group" style={{ minWidth: 280, flex: 1 }}>
                <label className="form-label">Select Event / Competition</label>
                <select
                  className="form-select"
                  value={selectedEventId}
                  onChange={(e) => setSelectedEventId(e.target.value)}
                >
                  {events.map((ev) => (
                    <option key={ev.id} value={ev.id}>
                      {ev.title} — {formatDate(ev.event_date)} ({ev.event_status})
                    </option>
                  ))}
                </select>
              </div>
              <div className="form-group" style={{ minWidth: 200 }}>
                <label className="form-label">Participant Filter</label>
                <select className="form-select" value={mode} onChange={(e) => setMode(e.target.value)}>
                  <option value="attended">Attended (Present) Only</option>
                  <option value="approved">All Approved</option>
                  <option value="all">All Registered</option>
                </select>
              </div>
              <button type="button" className="btn btn-secondary btn-sm" onClick={loadFeedback} disabled={loadingDetail}>
                <RefreshCw size={14} /> Refresh
              </button>
            </div>
          </div>

          {error && <ErrorAlert message={error} onRetry={loadFeedback} />}

          {detail && !detail.email?.configured && (
            <div className="alert alert-warning">
              <div>
                <strong>Email delivery is not configured yet.</strong> Set <code>RESEND_API_KEY</code> + <code>RESEND_FROM_EMAIL</code> (or <code>EMAIL_ADDRESS</code> + <code>EMAIL_APP_PASSWORD</code>) in Coolify Runtime Environment Variables to send feedback emails directly. You can still click <strong>Generate Links Only</strong> to copy and share unique feedback links manually via WhatsApp/notice!
              </div>
            </div>
          )}

          {loadingDetail ? (
            <div className="card"><LoadingState message="Loading feedback data..." /></div>
          ) : detail && (
            <>
              <div className="stats-grid-4" style={{ display: 'grid', gap: 12 }}>
                <div className="stat-card">
                  <div className="stat-label">Emails Sent</div>
                  <div className="stat-value">{stats.emails_sent ?? 0}</div>
                  <div className="stat-hint">{stats.emails_failed ?? 0} failed &middot; {stats.total_invited ?? 0} invited</div>
                </div>
                <div className="stat-card stat-success">
                  <div className="stat-label">Responses Received</div>
                  <div className="stat-value">{stats.response_count ?? 0}</div>
                  <div className="stat-hint">{stats.response_rate ?? 0}% response rate</div>
                </div>
                <div className="stat-card stat-info">
                  <div className="stat-label">Overall Avg Rating</div>
                  <div className="stat-value">
                    {stats.overall_average ? `${stats.overall_average} / 5` : '—'}
                  </div>
                  <div className="stat-hint">Across all 5 questions</div>
                </div>
                <div className="stat-card stat-warning">
                  <div className="stat-label">Email Service</div>
                  <div className="stat-value" style={{ fontSize: 16 }}>
                    {detail.email?.configured ? `Active (${detail.email.provider.toUpperCase()})` : 'Not Set'}
                  </div>
                  <div className="stat-hint">{detail.event.event_status} event</div>
                </div>
              </div>

              {(stats.question_stats || []).length > 0 && (
                <div className="card">
                  <div className="card-header">
                    <h3 className="card-title">5-Question Rating Summary</h3>
                  </div>
                  <div className="card-body stack-16">
                    {stats.question_stats.map((q) => {
                      const pct = Math.min(100, Math.round((q.average / 5) * 100))
                      return (
                        <div key={q.key}>
                          <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 13, marginBottom: 4 }}>
                            <span><strong>Q{q.number}.</strong> {q.label}</span>
                            <span style={{ fontWeight: 600, color: 'var(--color-navy)' }}>
                              <Star size={12} fill="#eab308" color="#eab308" style={{ verticalAlign: -1, marginRight: 3 }} />
                              {q.count > 0 ? `${q.average} / 5` : 'No responses yet'}
                            </span>
                          </div>
                          <div style={{ height: 8, background: '#e2e8f0', borderRadius: 4, overflow: 'hidden' }}>
                            <div style={{ height: '100%', width: `${pct}%`, background: 'var(--color-navy)', borderRadius: 4 }} />
                          </div>
                        </div>
                      )
                    })}
                  </div>
                </div>
              )}

              <div className="card">
                <div className="card-header" style={{ flexWrap: 'wrap', gap: 10 }}>
                  <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                    <button
                      type="button"
                      className={`btn btn-sm ${activeTab === 'send' ? 'btn-primary' : 'btn-secondary'}`}
                      onClick={() => setActiveTab('send')}
                    >
                      <Mail size={14} /> Send Feedback ({detail.participants.length})
                    </button>
                    <button
                      type="button"
                      className={`btn btn-sm ${activeTab === 'responses' ? 'btn-primary' : 'btn-secondary'}`}
                      onClick={() => setActiveTab('responses')}
                    >
                      <MessageSquare size={14} /> Responses &amp; Notes ({detail.responses.length})
                    </button>
                    <button
                      type="button"
                      className={`btn btn-sm ${activeTab === 'invitations' ? 'btn-primary' : 'btn-secondary'}`}
                      onClick={() => setActiveTab('invitations')}
                    >
                      <Link2 size={14} /> Email Log &amp; Links ({detail.requests.length})
                    </button>
                  </div>
                </div>

                {activeTab === 'send' && (
                  <div className="card-body stack-16">
                    <div className="form-grid">
                      <div className="form-group">
                        <label className="form-label">Email Subject</label>
                        <input
                          type="text"
                          className="form-input"
                          value={subject}
                          onChange={(e) => setSubject(e.target.value)}
                          placeholder={`We value your feedback — ${detail.event.title}`}
                        />
                      </div>
                      <div className="form-group form-full">
                        <label className="form-label">Optional Intro Message</label>
                        <textarea
                          className="form-textarea"
                          rows={2}
                          value={message}
                          onChange={(e) => setMessage(e.target.value)}
                          placeholder="Leave blank to use the clean default message inviting participants to answer 5 quick questions + 1 genuine note."
                        />
                      </div>
                    </div>

                    <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
                      <button
                        type="button"
                        className="btn btn-primary btn-sm"
                        disabled={sending || creatingLinks || selectedIds.length === 0}
                        onClick={() => handleSend({ linksOnly: false, resend: false })}
                      >
                        <Send size={14} /> {sending ? 'Sending...' : `Send Feedback Email (${selectedIds.length})`}
                      </button>
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        disabled={sending || creatingLinks || selectedIds.length === 0}
                        onClick={() => handleSend({ linksOnly: true })}
                      >
                        <Link2 size={14} /> {creatingLinks ? 'Generating...' : 'Generate Links Only'}
                      </button>
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        disabled={sending || creatingLinks || selectedIds.length === 0}
                        onClick={() => handleSend({ linksOnly: false, resend: true })}
                      >
                        <RefreshCw size={14} /> Resend to Selected (Skip Submitted)
                      </button>
                    </div>

                    {detail.participants.length === 0 ? (
                      <EmptyState
                        title="No eligible participants in this filter"
                        description="Try switching Participant Filter to 'All Approved' or 'All Registered', or mark attendance first."
                      />
                    ) : (
                      <div className="table-wrap">
                        <table className="data-table">
                          <thead>
                            <tr>
                              <th style={{ width: 38 }}>
                                <input
                                  type="checkbox"
                                  checked={selectedIds.length === detail.participants.length && detail.participants.length > 0}
                                  onChange={toggleAll}
                                />
                              </th>
                              <th>Participant</th>
                              <th>PRN / Dept</th>
                              <th>Attendance</th>
                              <th>Email Status</th>
                              <th>Feedback</th>
                            </tr>
                          </thead>
                          <tbody>
                            {detail.participants.map((p) => (
                              <tr key={p.registration_id}>
                                <td>
                                  <input
                                    type="checkbox"
                                    checked={selectedIds.includes(p.registration_id)}
                                    onChange={() => toggleSelect(p.registration_id)}
                                  />
                                </td>
                                <td>
                                  <div className="cell-primary">{p.student_name}</div>
                                  <div className="cell-sub">{p.student_email}</div>
                                </td>
                                <td>
                                  <div>{p.prn}</div>
                                  <div className="cell-sub">{p.department}</div>
                                </td>
                                <td><StatusBadge status={p.attendance_status} /></td>
                                <td>
                                  {p.feedback_request ? (
                                    <StatusBadge status={p.feedback_request.email_status} />
                                  ) : (
                                    <span style={{ fontSize: 12, color: 'var(--color-text-muted)' }}>Not sent</span>
                                  )}
                                </td>
                                <td>
                                  {p.feedback_request?.submitted ? (
                                    <StatusBadge status="Submitted" label={`Submitted (${p.feedback_request.overall_rating}/5)`} />
                                  ) : (
                                    <span style={{ fontSize: 12, color: 'var(--color-text-muted)' }}>Pending</span>
                                  )}
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}
                  </div>
                )}

                {activeTab === 'responses' && (
                  detail.responses.length === 0 ? (
                    <div className="card-body">
                      <EmptyState
                        title="No feedback responses yet"
                        description="Once participants submit their email feedback link, ratings and genuine notes will appear here."
                      />
                    </div>
                  ) : (
                    <div className="table-wrap">
                      <table className="data-table">
                        <thead>
                          <tr>
                            <th>Participant</th>
                            <th>Q1</th>
                            <th>Q2</th>
                            <th>Q3</th>
                            <th>Q4</th>
                            <th>Q5</th>
                            <th>Avg</th>
                            <th>Genuine Note</th>
                            <th>Submitted</th>
                          </tr>
                        </thead>
                        <tbody>
                          {detail.responses.map((r) => (
                            <tr key={r.id}>
                              <td>
                                <div className="cell-primary">{r.student_name}</div>
                                <div className="cell-sub">{r.department || r.student_email}</div>
                              </td>
                              <td>{r.q1_organization}</td>
                              <td>{r.q2_content_quality}</td>
                              <td>{r.q3_arrangements}</td>
                              <td>{r.q4_support}</td>
                              <td>{r.q5_recommendation}</td>
                              <td><strong>{r.overall_rating}</strong></td>
                              <td style={{ maxWidth: 300, whiteSpace: 'pre-wrap' }}>
                                {r.note || <span style={{ color: 'var(--color-text-muted)' }}>—</span>}
                              </td>
                              <td className="cell-sub">{formatDateTime(r.submitted_at)}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )
                )}

                {activeTab === 'invitations' && (
                  detail.requests.length === 0 ? (
                    <div className="card-body">
                      <EmptyState
                        title="No feedback invitations created yet"
                        description="Use the Send Feedback tab to send emails or generate shareable participant links."
                      />
                    </div>
                  ) : (
                    <div className="table-wrap">
                      <table className="data-table">
                        <thead>
                          <tr>
                            <th>Recipient</th>
                            <th>Email Status</th>
                            <th>Attempts</th>
                            <th>Submitted</th>
                            <th>Actions</th>
                          </tr>
                        </thead>
                        <tbody>
                          {detail.requests.map((req) => (
                            <tr key={req.id}>
                              <td>
                                <div className="cell-primary">{req.recipient_name}</div>
                                <div className="cell-sub">{req.recipient_email}</div>
                                {req.email_error && (
                                  <div style={{ fontSize: 11.5, color: '#b91c1c', marginTop: 2 }}>{req.email_error}</div>
                                )}
                              </td>
                              <td>
                                <StatusBadge status={req.email_status} />
                                {req.email_sent_at && <div className="cell-sub">{formatDateTime(req.email_sent_at)}</div>}
                              </td>
                              <td>{req.send_attempts}</td>
                              <td>
                                {req.submitted ? (
                                  <StatusBadge status="Submitted" />
                                ) : (
                                  <span style={{ fontSize: 12, color: 'var(--color-text-muted)' }}>Pending</span>
                                )}
                              </td>
                              <td>
                                <div className="table-actions">
                                  <button
                                    type="button"
                                    className="btn btn-secondary btn-sm"
                                    onClick={() => handleCopyLink(req.token)}
                                  >
                                    {copiedToken === req.token ? <Check size={13} /> : <Copy size={13} />}
                                    {copiedToken === req.token ? 'Copied' : 'Copy Link'}
                                  </button>
                                  {!req.submitted && (
                                    <button
                                      type="button"
                                      className="btn btn-primary btn-sm"
                                      disabled={resendingId === req.id}
                                      onClick={() => handleResendOne(req.id)}
                                    >
                                      <RefreshCw size={13} />
                                      {resendingId === req.id ? 'Sending...' : 'Send / Retry'}
                                    </button>
                                  )}
                                </div>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )
                )}
              </div>
            </>
          )}
        </div>
      )}
    </AdminLayout>
  )
}
