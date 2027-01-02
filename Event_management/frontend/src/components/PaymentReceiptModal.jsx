import { Printer, X, CheckCircle2 } from 'lucide-react'
import { formatDate, formatDateTime } from '../utils/formatters'

export default function PaymentReceiptModal({ receipt, onClose }) {
  if (!receipt) return null

  const handlePrint = () => {
    window.print()
  }

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div
        className="modal"
        style={{ maxWidth: 560, width: '95%' }}
        onClick={(e) => e.stopPropagation()}
      >
        <div className="modal-header">
          <h3 className="modal-title">Payment Receipt</h3>
          <div style={{ display: 'flex', gap: 8 }}>
            <button type="button" className="btn btn-secondary btn-sm" onClick={handlePrint}>
              <Printer size={14} /> Print
            </button>
            <button type="button" className="btn btn-ghost btn-sm" onClick={onClose} aria-label="Close">
              <X size={16} />
            </button>
          </div>
        </div>

        <div className="modal-body stack-16">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', borderBottom: '2px solid var(--color-navy)', paddingBottom: 12 }}>
            <div>
              <div style={{ fontSize: 16, fontWeight: 700, color: 'var(--color-navy)' }}>
                {receipt.institution_name || 'College Event Portal'}
              </div>
              <div style={{ fontSize: 12, color: 'var(--color-text-muted)' }}>
                Official Event Registration Payment Receipt
              </div>
            </div>
            <div style={{ textAlign: 'right' }}>
              <div style={{ fontSize: 12, color: 'var(--color-text-muted)' }}>Receipt No.</div>
              <div style={{ fontWeight: 700, fontSize: 13.5 }}>{receipt.receipt_no || `#${receipt.id}`}</div>
            </div>
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '10px 12px', background: receipt.status === 'paid' ? '#f0fdf4' : '#fefce8', border: `1px solid ${receipt.status === 'paid' ? '#bbf7d0' : '#fef08a'}`, borderRadius: 4 }}>
            <CheckCircle2 size={18} color={receipt.status === 'paid' ? '#15803d' : '#a16207'} />
            <div style={{ fontSize: 13 }}>
              <strong>Status: {String(receipt.status || '').replace('_', ' ').toUpperCase()}</strong>
              {receipt.paid_at && (
                <span style={{ color: 'var(--color-text-secondary)', marginLeft: 8 }}>
                  ({formatDateTime(receipt.paid_at)})
                </span>
              )}
            </div>
          </div>

          <div className="detail-grid">
            <div>
              <div className="detail-item-label">Participant Name</div>
              <div className="detail-item-value">{receipt.student_name}</div>
            </div>
            <div>
              <div className="detail-item-label">PRN / Student ID</div>
              <div className="detail-item-value">{receipt.prn}</div>
            </div>
            <div>
              <div className="detail-item-label">Email</div>
              <div className="detail-item-value">{receipt.student_email}</div>
            </div>
            <div>
              <div className="detail-item-label">Event</div>
              <div className="detail-item-value">{receipt.event?.title || '—'}</div>
            </div>
            <div>
              <div className="detail-item-label">Event Date</div>
              <div className="detail-item-value">{formatDate(receipt.event?.event_date)}</div>
            </div>
            <div>
              <div className="detail-item-label">Payment Method</div>
              <div className="detail-item-value">{receipt.provider_label}</div>
            </div>
            <div>
              <div className="detail-item-label">Transaction / UTR ID</div>
              <div className="detail-item-value" style={{ wordBreak: 'break-all' }}>
                {receipt.razorpay_payment_id || receipt.utr_reference || '—'}
              </div>
            </div>
            <div>
              <div className="detail-item-label">Amount Paid</div>
              <div className="detail-item-value" style={{ fontSize: 16, fontWeight: 700, color: 'var(--color-navy)' }}>
                ₹{Number(receipt.amount || 0).toFixed(2)} {receipt.currency || 'INR'}
              </div>
            </div>
          </div>

          {receipt.verified_by_name && (
            <div style={{ fontSize: 12, color: 'var(--color-text-muted)', borderTop: '1px solid var(--color-border)', paddingTop: 10 }}>
              Verified by: <strong>{receipt.verified_by_name}</strong>
              {receipt.admin_remarks ? ` — ${receipt.admin_remarks}` : ''}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
