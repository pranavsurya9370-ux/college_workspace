import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { ArrowLeft, Calendar, Clock, MapPin, User, Phone, Users, CreditCard, Receipt } from 'lucide-react'
import StudentLayout from '../../layouts/StudentLayout'
import StatusBadge from '../../components/StatusBadge'
import ConfirmModal from '../../components/ConfirmModal'
import PaymentReceiptModal from '../../components/PaymentReceiptModal'
import UpiQrCard from '../../components/UpiQrCard'
import { ErrorAlert, LoadingState } from '../../components/States'
import { useAuth } from '../../context/AuthContext'
import { useConfig } from '../../context/ConfigContext'
import { useToast } from '../../context/ToastContext'
import { apiRequest, resolvePosterUrl } from '../../services/api'
import { formatDate, formatFee, formatTime } from '../../utils/formatters'

export default function StudentEventDetailPage() {
  const { eventId } = useParams()
  const { user, isStaff } = useAuth()
  const { config } = useConfig()
  const { showToast } = useToast()
  const navigate = useNavigate()

  const [event, setEvent] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const [form, setForm] = useState({
    student_name: '',
    prn: '',
    student_email: '',
    department: '',
    academic_year: '',
    contact_number: '',
  })
  const [fieldErrors, setFieldErrors] = useState({})
  const [submitError, setSubmitError] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [confirmCancel, setConfirmCancel] = useState(false)
  const [cancelling, setCancelling] = useState(false)
  const [paymentConfig, setPaymentConfig] = useState(null)
  const [myPayment, setMyPayment] = useState(null)
  const [utrInput, setUtrInput] = useState('')
  const [utrNote, setUtrNote] = useState('')
  const [paying, setPaying] = useState(false)
  const [copiedUpi, setCopiedUpi] = useState(false)
  const [receipt, setReceipt] = useState(null)

  const loadEvent = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const res = await apiRequest(`/events/${eventId}`)
      setEvent(res.event)
      if (Number(res.event?.registration_fee || 0) > 0) {
        apiRequest('/payments/config').then(setPaymentConfig).catch(() => {})
        if (user && !isStaff) {
          apiRequest('/payments/my')
            .then((pRes) => {
              const matched = (pRes.payments || []).find((p) => p.event_id === Number(eventId))
              setMyPayment(matched || null)
            })
            .catch(() => {})
        }
      }
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }, [eventId, user, isStaff])

  useEffect(() => {
    loadEvent()
  }, [loadEvent])

  useEffect(() => {
    if (user) {
      setForm({
        student_name: user.full_name || '',
        prn: user.prn || '',
        student_email: user.email || '',
        department: user.department || '',
        academic_year: user.academic_year || '',
        contact_number: user.contact_number || '',
      })
    }
  }, [user])

  const handleRegister = async (e) => {
    e.preventDefault()
    setSubmitError('')
    const errs = {}
    if (!form.student_name.trim()) errs.student_name = 'Student name is required.'
    if (!form.prn.trim()) errs.prn = 'PRN / Student ID is required.'
    if (!form.student_email.trim()) errs.student_email = 'College email is required.'
    if (!form.department.trim()) errs.department = 'Department is required.'
    if (!form.academic_year.trim()) errs.academic_year = 'Academic year / class is required.'
    if (!form.contact_number.trim()) errs.contact_number = 'Contact number is required.'
    if (Object.keys(errs).length) {
      setFieldErrors(errs)
      return
    }

    setSubmitting(true)
    try {
      const res = await apiRequest('/registrations', {
        method: 'POST',
        body: { event_id: Number(eventId), ...form },
      })
      showToast(res.message || 'Registered successfully!', 'success')
      await loadEvent()
      // 1-step smooth checkout: auto-open Razorpay if enabled for paid events
      if (Number(event?.registration_fee || 0) > 0 && paymentConfig?.razorpay_enabled) {
        handleRazorpayPay()
      }
    } catch (err) {
      setSubmitError(err.message)
      if (err.fields) setFieldErrors(err.fields)
    } finally {
      setSubmitting(false)
    }
  }

  const handleCancelRegistration = async () => {
    if (!event?.my_registration) return
    setCancelling(true)
    try {
      const res = await apiRequest(`/registrations/${event.my_registration.id}/cancel`, { method: 'POST' })
      showToast(res.message || 'Registration cancelled.', 'success')
      setConfirmCancel(false)
      await loadEvent()
    } catch (err) {
      showToast(err.message, 'error')
    } finally {
      setCancelling(false)
    }
  }

  const loadRazorpayScript = () => new Promise((resolve) => {
    if (window.Razorpay) {
      resolve(true)
      return
    }
    const script = document.createElement('script')
    script.src = 'https://checkout.razorpay.com/v1/checkout.js'
    script.onload = () => resolve(true)
    script.onerror = () => resolve(false)
    document.body.appendChild(script)
  })

  const handleRazorpayPay = async () => {
    setPaying(true)
    try {
      const loaded = await loadRazorpayScript()
      if (!loaded) {
        showToast('Unable to load Razorpay checkout. Please try UPI / Manual payment.', 'error')
        return
      }
      const order = await apiRequest(`/payments/events/${eventId}/create-order`, { method: 'POST' })
      const rz = new window.Razorpay({
        key: order.key_id,
        amount: order.amount_paise,
        currency: order.currency,
        name: order.institution_name,
        description: order.event_title,
        order_id: order.order_id,
        prefill: order.prefill,
        theme: { color: '#1b365d' },
        handler: async (response) => {
          try {
            const verified = await apiRequest('/payments/verify', {
              method: 'POST',
              body: response,
            })
            setMyPayment(verified.payment)
            showToast(verified.message || 'Payment verified!', 'success')
          } catch (err) {
            showToast(err.message || 'Payment verification failed.', 'error')
          }
        },
      })
      rz.on('payment.failed', (resp) => {
        showToast(resp?.error?.description || 'Payment was not completed.', 'error')
      })
      rz.open()
    } catch (err) {
      showToast(err.message || 'Unable to start online payment.', 'error')
    } finally {
      setPaying(false)
    }
  }

  const handleSubmitUpi = async (e) => {
    e.preventDefault()
    if (!utrInput.trim()) {
      showToast('Please enter your UTR / Transaction Reference ID.', 'warning')
      return
    }
    setPaying(true)
    try {
      const res = await apiRequest(`/payments/events/${eventId}/submit-upi`, {
        method: 'POST',
        body: { utr_reference: utrInput.trim(), payment_note: utrNote.trim() },
      })
      setMyPayment(res.payment)
      setUtrInput('')
      setUtrNote('')
      showToast(res.message || 'Payment reference submitted!', 'success')
    } catch (err) {
      showToast(err.message, 'error')
    } finally {
      setPaying(false)
    }
  }

  const handleViewReceipt = async () => {
    if (!myPayment) return
    try {
      const res = await apiRequest(`/payments/${myPayment.id}/receipt`)
      setReceipt(res.receipt)
    } catch (err) {
      showToast(err.message, 'error')
    }
  }

  const handleCopyUpi = async () => {
    if (!paymentConfig?.upi_id) return
    try {
      await navigator.clipboard.writeText(paymentConfig.upi_id)
      setCopiedUpi(true)
      showToast('College UPI ID copied!', 'success')
      setTimeout(() => setCopiedUpi(false), 2000)
    } catch {
      window.prompt('Copy UPI ID:', paymentConfig.upi_id)
    }
  }

  const poster = resolvePosterUrl(event?.poster_url)
  const myReg = event?.my_registration
  const hasActiveReg = myReg && myReg.status !== 'Cancelled'

  return (
    <StudentLayout>
      <div style={{ marginBottom: 14 }}>
        <Link to="/events" className="btn btn-ghost btn-sm" style={{ paddingLeft: 0 }}>
          <ArrowLeft size={15} />
          Back to Events
        </Link>
      </div>

      {loading ? (
        <div className="card"><LoadingState message="Loading event details..." /></div>
      ) : error || !event ? (
        <ErrorAlert message={error || 'Event not found.'} onRetry={loadEvent} />
      ) : (
        <div className="grid-2" style={{ alignItems: 'start', gridTemplateColumns: 'minmax(0, 1.4fr) minmax(0, 1fr)' }}>
          <div className="card">
            {poster && (
              <img
                src={poster}
                alt={event.title}
                style={{ width: '100%', maxHeight: 300, objectFit: 'cover', borderBottom: '1px solid var(--color-border)' }}
              />
            )}
            <div className="card-body stack-16">
              <div>
                <div className="event-card-badges" style={{ marginBottom: 8 }}>
                  <span className="badge badge-neutral">{event.category}</span>
                  <StatusBadge status={event.event_status} />
                  <StatusBadge status={event.registration_status} label={`Registration: ${event.registration_status}`} />
                </div>
                <h2 style={{ fontSize: 21, fontWeight: 700, color: 'var(--color-navy)' }}>{event.title}</h2>
                <p style={{ fontSize: 13, color: 'var(--color-text-muted)', marginTop: 4 }}>
                  Organized by {event.organizer}
                </p>
              </div>

              <div>
                <div className="detail-item-label" style={{ marginBottom: 4 }}>Event Description</div>
                <p style={{ whiteSpace: 'pre-wrap', color: 'var(--color-text-secondary)', fontSize: 13.5 }}>
                  {event.description}
                </p>
              </div>

              <div className="detail-grid" style={{ paddingTop: 12, borderTop: '1px solid var(--color-border)' }}>
                <div>
                  <div className="detail-item-label"><Calendar size={12} style={{ verticalAlign: -1 }} /> Event Date</div>
                  <div className="detail-item-value">{formatDate(event.event_date)}</div>
                </div>
                <div>
                  <div className="detail-item-label"><Clock size={12} style={{ verticalAlign: -1 }} /> Timing</div>
                  <div className="detail-item-value">{formatTime(event.start_time)} – {formatTime(event.end_time)}</div>
                </div>
                <div>
                  <div className="detail-item-label"><MapPin size={12} style={{ verticalAlign: -1 }} /> Venue</div>
                  <div className="detail-item-value">{event.venue}</div>
                </div>
                <div>
                  <div className="detail-item-label"><Users size={12} style={{ verticalAlign: -1 }} /> Seats</div>
                  <div className="detail-item-value">
                    {event.available_seats} available / {event.max_capacity} total ({event.registered_count} registered)
                  </div>
                </div>
                <div>
                  <div className="detail-item-label"><User size={12} style={{ verticalAlign: -1 }} /> Coordinator</div>
                  <div className="detail-item-value">{event.coordinator_name}</div>
                </div>
                <div>
                  <div className="detail-item-label"><Phone size={12} style={{ verticalAlign: -1 }} /> Contact</div>
                  <div className="detail-item-value">{event.coordinator_contact}</div>
                </div>
                <div>
                  <div className="detail-item-label">Registration Window</div>
                  <div className="detail-item-value">
                    {formatDate(event.registration_start_date)} – {formatDate(event.registration_end_date)}
                  </div>
                </div>
                <div>
                  <div className="detail-item-label">Registration Fee</div>
                  <div className="detail-item-value">{formatFee(event.registration_fee)}</div>
                </div>
              </div>
            </div>
          </div>

          <div className="card">
            <div className="card-header">
              <h3 className="card-title">Event Registration</h3>
              {event.requires_approval && <span className="badge badge-warning">Approval Required</span>}
            </div>
            <div className="card-body">
              {isStaff ? (
                <div className="stack-16">
                  <div className="alert alert-info">
                    You are signed in as {user.role}. Use the Admin Portal to manage this event and participants.
                  </div>
                  <button
                    type="button"
                    className="btn btn-primary"
                    onClick={() => navigate(`/admin/events/${event.id}`)}
                  >
                    Manage Event in Admin Portal
                  </button>
                </div>
              ) : hasActiveReg ? (
                <div className="stack-16">
                  <div className={`alert ${myReg.status === 'Approved' ? 'alert-success' : myReg.status === 'Rejected' ? 'alert-error' : 'alert-warning'}`}>
                    <div>
                      <strong>Registration Status: {myReg.status}</strong>
                      <div style={{ marginTop: 3 }}>
                        {myReg.status === 'Approved' && 'Your registration is confirmed for this event.'}
                        {myReg.status === 'Pending' && 'Your registration is awaiting administrator approval.'}
                        {myReg.status === 'Rejected' && 'Your registration was rejected. Contact the event coordinator for details.'}
                      </div>
                    </div>
                  </div>
                  <div className="detail-grid" style={{ gridTemplateColumns: '1fr 1fr' }}>
                    <div>
                      <div className="detail-item-label">PRN / Student ID</div>
                      <div className="detail-item-value">{myReg.prn}</div>
                    </div>
                    <div>
                      <div className="detail-item-label">Attendance</div>
                      <div className="detail-item-value"><StatusBadge status={myReg.attendance_status} /></div>
                    </div>
                  </div>

                  {Number(event.registration_fee || 0) > 0 && (
                    <div style={{ border: '1px solid var(--color-border-strong)', borderRadius: 6, padding: 14, background: 'var(--color-surface-alt)' }} className="stack-16">
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                        <strong style={{ fontSize: 13.5, display: 'flex', alignItems: 'center', gap: 6, color: 'var(--color-navy)' }}>
                          <CreditCard size={15} /> Event Fee: {formatFee(event.registration_fee)}
                        </strong>
                        {myPayment && (
                          <StatusBadge
                            status={myPayment.status}
                            label={String(myPayment.status).replace('_', ' ').replace(/\b\w/g, (c) => c.toUpperCase())}
                          />
                        )}
                      </div>

                      {myPayment?.status === 'paid' ? (
                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
                          <span style={{ fontSize: 12.5, color: '#15803d', fontWeight: 600 }}>
                            Payment verified! Receipt: {myPayment.receipt_no}
                          </span>
                          <button type="button" className="btn btn-secondary btn-sm" onClick={handleViewReceipt}>
                            <Receipt size={13} /> View Receipt
                          </button>
                        </div>
                      ) : (
                        <>
                          {myPayment?.status === 'pending_verification' && (
                            <div className="alert alert-warning" style={{ fontSize: 12.5 }}>
                              UTR <strong>{myPayment.utr_reference}</strong> submitted and awaiting organizer verification.
                            </div>
                          )}

                          {paymentConfig?.razorpay_enabled && (
                            <button
                              type="button"
                              className="btn btn-primary"
                              style={{ width: '100%' }}
                              disabled={paying}
                              onClick={handleRazorpayPay}
                            >
                              <CreditCard size={15} /> {paying ? 'Opening Checkout...' : `Pay ${formatFee(event.registration_fee)} via Razorpay`}
                            </button>
                          )}

                          {(paymentConfig?.upi_configured || !paymentConfig?.razorpay_enabled) && (
                            <form onSubmit={handleSubmitUpi} className="stack-16">
                              {paymentConfig?.upi_id && (
                                <UpiQrCard
                                  upiId={paymentConfig.upi_id}
                                  payeeName={paymentConfig.upi_payee_name}
                                  amount={event.registration_fee}
                                  note={`Event: ${event.title}`}
                                  instructions={paymentConfig.payment_instructions}
                                  onCopy={handleCopyUpi}
                                  copied={copiedUpi}
                                  label="Scan & Pay Exact Event Fee"
                                />
                              )}
                              <div className="form-group">
                                <label className="form-label" style={{ fontSize: 12 }}>
                                  Enter UTR / Transaction Reference ID
                                </label>
                                <input
                                  type="text"
                                  className="form-input"
                                  value={utrInput}
                                  onChange={(e) => setUtrInput(e.target.value)}
                                  placeholder="e.g., 436123456789"
                                />
                              </div>
                              <div className="form-group">
                                <input
                                  type="text"
                                  className="form-input"
                                  value={utrNote}
                                  onChange={(e) => setUtrNote(e.target.value)}
                                  placeholder="Optional note (e.g., Paid via GPay)"
                                />
                              </div>
                              <button type="submit" className="btn btn-secondary btn-sm" disabled={paying} style={{ width: '100%' }}>
                                {paying ? 'Submitting...' : myPayment?.status === 'pending_verification' ? 'Update UTR Reference' : 'Submit Payment Reference'}
                              </button>
                            </form>
                          )}
                        </>
                      )}
                    </div>
                  )}

                  {myReg.status !== 'Rejected' && event.allow_cancellation && event.event_status !== 'Completed' && event.event_status !== 'Cancelled' && (
                    <button
                      type="button"
                      className="btn btn-danger-outline"
                      onClick={() => setConfirmCancel(true)}
                    >
                      Cancel My Registration
                    </button>
                  )}
                </div>
              ) : !event.can_register ? (
                <div className="alert alert-warning">
                  <div>
                    <strong>Registration Unavailable</strong>
                    <div style={{ marginTop: 3 }}>
                      {event.event_status === 'Completed' || event.event_status === 'Cancelled'
                        ? `This event is ${event.event_status.toLowerCase()}.`
                        : event.registration_status !== 'Open'
                        ? 'Registration is currently closed by the organizer.'
                        : event.available_seats <= 0
                        ? 'All seats for this event are currently full.'
                        : 'Registration is outside the active registration date window.'}
                    </div>
                  </div>
                </div>
              ) : !user ? (
                <div className="stack-16">
                  <p style={{ fontSize: 13.5, color: 'var(--color-text-secondary)' }}>
                    Please sign in with your student account (or create one in a minute) to register for this event and track your status.
                  </p>
                  <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                    <Link to="/login" state={{ from: { pathname: `/events/${event.id}` } }} className="btn btn-primary">
                      Sign In to Register
                    </Link>
                    <Link to="/register" className="btn btn-secondary">
                      Create Student Account
                    </Link>
                  </div>
                </div>
              ) : (
                <form onSubmit={handleRegister} className="stack-16" noValidate>
                  {submitError && <ErrorAlert message={submitError} />}

                  <div className="form-group">
                    <label className="form-label">Student Full Name <span className="req">*</span></label>
                    <input
                      type="text"
                      className={`form-input ${fieldErrors.student_name ? 'invalid' : ''}`}
                      value={form.student_name}
                      onChange={(e) => {
                        setForm((p) => ({ ...p, student_name: e.target.value }))
                        setFieldErrors((p) => ({ ...p, student_name: undefined }))
                      }}
                    />
                    {fieldErrors.student_name && <span className="form-error">{fieldErrors.student_name}</span>}
                  </div>

                  <div className="form-group">
                    <label className="form-label">PRN / Student ID <span className="req">*</span></label>
                    <input
                      type="text"
                      className={`form-input ${fieldErrors.prn ? 'invalid' : ''}`}
                      value={form.prn}
                      onChange={(e) => {
                        setForm((p) => ({ ...p, prn: e.target.value }))
                        setFieldErrors((p) => ({ ...p, prn: undefined }))
                      }}
                    />
                    {fieldErrors.prn && <span className="form-error">{fieldErrors.prn}</span>}
                  </div>

                  <div className="form-group">
                    <label className="form-label">College Email <span className="req">*</span></label>
                    <input
                      type="email"
                      className={`form-input ${fieldErrors.student_email ? 'invalid' : ''}`}
                      value={form.student_email}
                      onChange={(e) => {
                        setForm((p) => ({ ...p, student_email: e.target.value }))
                        setFieldErrors((p) => ({ ...p, student_email: undefined }))
                      }}
                    />
                    {fieldErrors.student_email && <span className="form-error">{fieldErrors.student_email}</span>}
                  </div>

                  <div className="form-group">
                    <label className="form-label">Department <span className="req">*</span></label>
                    <input
                      type="text"
                      list="reg-dept-options"
                      className={`form-input ${fieldErrors.department ? 'invalid' : ''}`}
                      value={form.department}
                      onChange={(e) => {
                        setForm((p) => ({ ...p, department: e.target.value }))
                        setFieldErrors((p) => ({ ...p, department: undefined }))
                      }}
                    />
                    <datalist id="reg-dept-options">
                      {config.departments.map((d) => (
                        <option key={d} value={d} />
                      ))}
                    </datalist>
                    {fieldErrors.department && <span className="form-error">{fieldErrors.department}</span>}
                  </div>

                  <div className="form-group">
                    <label className="form-label">Academic Year / Class <span className="req">*</span></label>
                    <input
                      type="text"
                      list="reg-year-options"
                      className={`form-input ${fieldErrors.academic_year ? 'invalid' : ''}`}
                      value={form.academic_year}
                      onChange={(e) => {
                        setForm((p) => ({ ...p, academic_year: e.target.value }))
                        setFieldErrors((p) => ({ ...p, academic_year: undefined }))
                      }}
                    />
                    <datalist id="reg-year-options">
                      {config.academic_years.map((y) => (
                        <option key={y} value={y} />
                      ))}
                    </datalist>
                    {fieldErrors.academic_year && <span className="form-error">{fieldErrors.academic_year}</span>}
                  </div>

                  <div className="form-group">
                    <label className="form-label">Contact Number <span className="req">*</span></label>
                    <input
                      type="tel"
                      className={`form-input ${fieldErrors.contact_number ? 'invalid' : ''}`}
                      value={form.contact_number}
                      onChange={(e) => {
                        setForm((p) => ({ ...p, contact_number: e.target.value }))
                        setFieldErrors((p) => ({ ...p, contact_number: undefined }))
                      }}
                    />
                    {fieldErrors.contact_number && <span className="form-error">{fieldErrors.contact_number}</span>}
                  </div>

                  <button type="submit" className="btn btn-primary" disabled={submitting} style={{ width: '100%' }}>
                    {submitting
                      ? 'Submitting Registration...'
                      : Number(event.registration_fee || 0) > 0
                      ? `Register & Pay ${formatFee(event.registration_fee)}`
                      : 'Register Now'}
                  </button>
                  {Number(event.registration_fee || 0) > 0 && (
                    <div style={{ fontSize: 12, color: 'var(--color-text-muted)', textAlign: 'center' }}>
                      {paymentConfig?.razorpay_enabled
                        ? 'After registering, Razorpay checkout will open automatically.'
                        : paymentConfig?.upi_configured
                        ? 'Right after clicking above, your UPI QR code & payment options will appear here.'
                        : 'Registration fee applies. Payment instructions will appear right after submission.'}
                    </div>
                  )}
                </form>
              )}
            </div>
          </div>
        </div>
      )}

      <ConfirmModal
        open={confirmCancel}
        title="Cancel Registration"
        message={`Are you sure you want to cancel your registration for "${event?.title}"?`}
        confirmLabel="Cancel Registration"
        loading={cancelling}
        onConfirm={handleCancelRegistration}
        onCancel={() => setConfirmCancel(false)}
      />
      <PaymentReceiptModal receipt={receipt} onClose={() => setReceipt(null)} />
    </StudentLayout>
  )
}
