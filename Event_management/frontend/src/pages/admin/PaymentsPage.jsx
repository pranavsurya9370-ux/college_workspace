import { useCallback, useEffect, useState } from 'react'
import { Download, Check, X, RotateCcw, Receipt, Search, RefreshCw, ShieldCheck } from 'lucide-react'
import AdminLayout from '../../layouts/AdminLayout'
import StatusBadge from '../../components/StatusBadge'
import PaymentReceiptModal from '../../components/PaymentReceiptModal'
import { EmptyState, ErrorAlert, LoadingState } from '../../components/States'
import { useToast } from '../../context/ToastContext'
import { apiDownload, apiRequest } from '../../services/api'
import { formatDateTime } from '../../utils/formatters'

function formatStatusLabel(status) {
  return String(status || '')
    .replace('_', ' ')
    .replace(/\b\w/g, (c) => c.toUpperCase())
}

export default function PaymentsPage() {
  const { showToast } = useToast()

  const [events, setEvents] = useState([])
  const [payments, setPayments] = useState([])
  const [stats, setStats] = useState({})
  const [gatewayConfig, setGatewayConfig] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const [filters, setFilters] = useState({ event_id: '', status: '', provider: '', search: '' })
  const [actionTarget, setActionTarget] = useState(null) // { payment, status }
  const [remarks, setRemarks] = useState('')
  const [updating, setUpdating] = useState(false)
  const [receipt, setReceipt] = useState(null)

  useEffect(() => {
    apiRequest('/events?sort_by=event_date&sort_dir=desc')
      .then((res) => setEvents(res.events || []))
      .catch(() => {})
  }, [])

  const loadPayments = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const qs = new URLSearchParams()
      if (filters.event_id) qs.set('event_id', filters.event_id)
      if (filters.status) qs.set('status', filters.status)
      if (filters.provider) qs.set('provider', filters.provider)
      if (filters.search.trim()) qs.set('search', filters.search.trim())
      const res = await apiRequest(`/payments?${qs.toString()}`)
      setPayments(res.payments || [])
      setStats(res.stats || {})
      setGatewayConfig(res.config || null)
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }, [filters])

  useEffect(() => {
    loadPayments()
  }, [loadPayments])

  const openAction = (payment, status) => {
    setActionTarget({ payment, status })
    setRemarks(payment.admin_remarks || '')
  }

  const handleConfirmAction = async (e) => {
    e.preventDefault()
    if (!actionTarget) return
    setUpdating(true)
    try {
      const res = await apiRequest(`/payments/${actionTarget.payment.id}/verify`, {
        method: 'PATCH',
        body: { status: actionTarget.status, admin_remarks: remarks.trim() },
      })
      showToast(res.message || 'Payment updated.', 'success')
      setActionTarget(null)
      setRemarks('')
      await loadPayments()
    } catch (err) {
      showToast(err.message, 'error')
    } finally {
      setUpdating(false)
    }
  }

  const handleOpenReceipt = async (paymentId) => {
    try {
      const res = await apiRequest(`/payments/${paymentId}/receipt`)
      setReceipt(res.receipt)
    } catch (err) {
      showToast(err.message, 'error')
    }
  }

  const handleExport = async () => {
    try {
      const qs = new URLSearchParams()
      if (filters.event_id) qs.set('event_id', filters.event_id)
      if (filters.status) qs.set('status', filters.status)
      await apiDownload(`/payments/export?${qs.toString()}`, 'event_payments_report.xlsx')
      showToast('Payments report exported.', 'success')
    } catch (err) {
      showToast(err.message, 'error')
    }
  }

  return (
    <AdminLayout titleOverride="Payments">
      <div className="page-header">
        <div>
          <h2>Payment Gateway &amp; Transactions</h2>
          <p className="page-subtitle">
            Manage Razorpay online payments, verify College UPI UTR references, issue receipts, and export payment reports.
          </p>
        </div>
        <div className="header-actions">
          <button type="button" className="btn btn-secondary btn-sm" onClick={loadPayments} disabled={loading}>
            <RefreshCw size={14} /> Refresh
          </button>
          <button type="button" className="btn btn-primary btn-sm" onClick={handleExport}>
            <Download size={14} /> Export Excel
          </button>
        </div>
      </div>

      <div className="stack-20">
        {gatewayConfig && (
          <div className="card">
            <div className="card-body" style={{ display: 'flex', gap: 18, flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between' }}>
              <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap', alignItems: 'center' }}>
                <ShieldCheck size={18} color="var(--color-navy)" />
                <span style={{ fontSize: 13 }}>
                  <strong>Razorpay Gateway:</strong>{' '}
                  <span className={`badge ${gatewayConfig.razorpay_enabled ? 'badge-success' : 'badge-warning'}`}>
                    {gatewayConfig.razorpay_enabled ? `Active (${String(gatewayConfig.razorpay_mode).toUpperCase()})` : 'Env Keys Not Set'}
                  </span>
                </span>
                <span style={{ fontSize: 13 }}>
                  <strong>College UPI / Manual:</strong>{' '}
                  <span className={`badge ${gatewayConfig.upi_configured ? 'badge-success' : 'badge-neutral'}`}>
                    {gatewayConfig.upi_configured ? gatewayConfig.upi_id : 'Configure in Settings'}
                  </span>
                </span>
              </div>
              <span style={{ fontSize: 12, color: 'var(--color-text-muted)' }}>
                Online secrets are read securely from server environment variables only.
              </span>
            </div>
          </div>
        )}

        <div className="stats-grid-4" style={{ display: 'grid', gap: 12 }}>
          <div className="stat-card stat-success">
            <div className="stat-label">Total Collected</div>
            <div className="stat-value">₹{Number(stats.total_collected || 0).toFixed(2)}</div>
            <div className="stat-hint">{stats.paid_count ?? 0} verified paid</div>
          </div>
          <div className="stat-card stat-warning">
            <div className="stat-label">Pending Verification</div>
            <div className="stat-value">{stats.pending_verification_count ?? 0}</div>
            <div className="stat-hint">College UPI UTR awaiting check</div>
          </div>
          <div className="stat-card stat-info">
            <div className="stat-label">Initiated / Unpaid</div>
            <div className="stat-value">{stats.pending_count ?? 0}</div>
            <div className="stat-hint">Open checkout orders</div>
          </div>
          <div className="stat-card">
            <div className="stat-label">Failed / Refunded</div>
            <div className="stat-value">{(stats.failed_count ?? 0) + (stats.refunded_count ?? 0)}</div>
            <div className="stat-hint">₹{Number(stats.refunded_amount || 0).toFixed(2)} refunded</div>
          </div>
        </div>

        <div className="card">
          <div className="card-body" style={{ display: 'flex', gap: 12, flexWrap: 'wrap', alignItems: 'end' }}>
            <div className="form-group" style={{ flex: 1, minWidth: 200 }}>
              <label className="form-label">Search</label>
              <div style={{ position: 'relative' }}>
                <Search size={14} style={{ position: 'absolute', left: 10, top: 10, color: 'var(--color-text-muted)' }} />
                <input
                  type="text"
                  className="form-input"
                  style={{ paddingLeft: 30 }}
                  value={filters.search}
                  onChange={(e) => setFilters((p) => ({ ...p, search: e.target.value }))}
                  placeholder="Name, PRN, UTR, receipt no., Razorpay ID..."
                />
              </div>
            </div>
            <div className="form-group" style={{ minWidth: 180 }}>
              <label className="form-label">Event</label>
              <select
                className="form-select"
                value={filters.event_id}
                onChange={(e) => setFilters((p) => ({ ...p, event_id: e.target.value }))}
              >
                <option value="">All Events</option>
                {events.map((ev) => (
                  <option key={ev.id} value={ev.id}>{ev.title}</option>
                ))}
              </select>
            </div>
            <div className="form-group" style={{ minWidth: 160 }}>
              <label className="form-label">Status</label>
              <select
                className="form-select"
                value={filters.status}
                onChange={(e) => setFilters((p) => ({ ...p, status: e.target.value }))}
              >
                <option value="">All Statuses</option>
                <option value="pending_verification">Pending Verification</option>
                <option value="paid">Paid</option>
                <option value="pending">Pending</option>
                <option value="failed">Failed</option>
                <option value="rejected">Rejected</option>
                <option value="refunded">Refunded</option>
              </select>
            </div>
            <div className="form-group" style={{ minWidth: 160 }}>
              <label className="form-label">Method</label>
              <select
                className="form-select"
                value={filters.provider}
                onChange={(e) => setFilters((p) => ({ ...p, provider: e.target.value }))}
              >
                <option value="">All Methods</option>
                <option value="razorpay">Razorpay Online</option>
                <option value="upi_manual">College UPI / Manual</option>
              </select>
            </div>
          </div>
        </div>

        {error && <ErrorAlert message={error} onRetry={loadPayments} />}

        <div className="card">
          {loading ? (
            <LoadingState message="Loading transactions..." />
          ) : payments.length === 0 ? (
            <EmptyState
              title="No payment transactions yet"
              description="Set a Registration Fee (> ₹0) on any event to start collecting payments via Razorpay or College UPI."
            />
          ) : (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Receipt / Date</th>
                    <th>Participant</th>
                    <th>Event</th>
                    <th>Amount</th>
                    <th>Method &amp; Ref</th>
                    <th>Status</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {payments.map((p) => (
                    <tr key={p.id}>
                      <td>
                        <div className="cell-primary">{p.receipt_no || `#${p.id}`}</div>
                        <div className="cell-sub">{formatDateTime(p.created_at)}</div>
                      </td>
                      <td>
                        <div className="cell-primary">{p.student_name}</div>
                        <div className="cell-sub">{p.prn} &middot; {p.student_email}</div>
                      </td>
                      <td>{p.event?.title || '—'}</td>
                      <td><strong>₹{Number(p.amount).toFixed(2)}</strong></td>
                      <td>
                        <div style={{ fontSize: 12.5, fontWeight: 500 }}>{p.provider_label}</div>
                        <div className="cell-sub" style={{ wordBreak: 'break-all' }}>
                          {p.razorpay_payment_id || p.utr_reference || p.razorpay_order_id || '—'}
                        </div>
                      </td>
                      <td>
                        <StatusBadge status={p.status} label={formatStatusLabel(p.status)} />
                        {p.admin_remarks && <div className="cell-sub">{p.admin_remarks}</div>}
                      </td>
                      <td>
                        <div className="table-actions">
                          <button
                            type="button"
                            className="btn btn-secondary btn-sm"
                            onClick={() => handleOpenReceipt(p.id)}
                          >
                            <Receipt size={13} /> Receipt
                          </button>
                          {p.status !== 'paid' && (
                            <button
                              type="button"
                              className="btn btn-primary btn-sm"
                              onClick={() => openAction(p, 'paid')}
                            >
                              <Check size={13} /> Mark Paid
                            </button>
                          )}
                          {p.status === 'pending_verification' && (
                            <button
                              type="button"
                              className="btn btn-danger-outline btn-sm"
                              onClick={() => openAction(p, 'rejected')}
                            >
                              <X size={13} /> Reject
                            </button>
                          )}
                          {p.status === 'paid' && (
                            <button
                              type="button"
                              className="btn btn-secondary btn-sm"
                              onClick={() => openAction(p, 'refunded')}
                            >
                              <RotateCcw size={13} /> Refund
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
      </div>

      {actionTarget && (
        <div className="modal-backdrop" onClick={() => setActionTarget(null)}>
          <div className="modal" style={{ maxWidth: 440, width: '95%' }} onClick={(e) => e.stopPropagation()}>
            <div className="modal-header">
              <h3 className="modal-title">
                Update Payment: {formatStatusLabel(actionTarget.status)}
              </h3>
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => setActionTarget(null)}>
                <X size={16} />
              </button>
            </div>
            <form onSubmit={handleConfirmAction}>
              <div className="modal-body stack-16">
                <p style={{ fontSize: 13.5, color: 'var(--color-text-secondary)' }}>
                  Participant: <strong>{actionTarget.payment.student_name}</strong><br />
                  Amount: <strong>₹{Number(actionTarget.payment.amount).toFixed(2)}</strong><br />
                  Reference: <strong>{actionTarget.payment.utr_reference || actionTarget.payment.razorpay_payment_id || '—'}</strong>
                </p>
                <div className="form-group">
                  <label className="form-label">Admin Remarks (Optional)</label>
                  <input
                    type="text"
                    className="form-input"
                    value={remarks}
                    onChange={(e) => setRemarks(e.target.value)}
                    placeholder="e.g., Verified against bank statement"
                  />
                </div>
              </div>
              <div className="modal-footer" style={{ display: 'flex', justifyContent: 'flex-end', gap: 8, padding: '12px 20px', borderTop: '1px solid var(--color-border)' }}>
                <button type="button" className="btn btn-secondary btn-sm" onClick={() => setActionTarget(null)}>
                  Cancel
                </button>
                <button type="submit" className="btn btn-primary btn-sm" disabled={updating}>
                  {updating ? 'Saving...' : 'Confirm Update'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      <PaymentReceiptModal receipt={receipt} onClose={() => setReceipt(null)} />
    </AdminLayout>
  )
}
