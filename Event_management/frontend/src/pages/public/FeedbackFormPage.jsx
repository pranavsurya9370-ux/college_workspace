import { useCallback, useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { CheckCircle2, Star, Calendar, MapPin, MessageSquareHeart } from 'lucide-react'
import { ErrorAlert, LoadingState } from '../../components/States'
import { apiRequest } from '../../services/api'
import { formatDate } from '../../utils/formatters'

const RATING_LABELS = {
  1: 'Poor',
  2: 'Fair',
  3: 'Good',
  4: 'Very Good',
  5: 'Excellent',
}

export default function FeedbackFormPage() {
  const { token } = useParams()
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [ratings, setRatings] = useState({})
  const [note, setNote] = useState('')
  const [fieldErrors, setFieldErrors] = useState({})
  const [submitError, setSubmitError] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [submitted, setSubmitted] = useState(false)

  const loadForm = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const res = await apiRequest(`/feedback/form/${token}`)
      setData(res)
      if (res.already_submitted) setSubmitted(true)
    } catch (err) {
      setError(err.message || 'Unable to load feedback form.')
    } finally {
      setLoading(false)
    }
  }, [token])

  useEffect(() => {
    loadForm()
  }, [loadForm])

  const handleSubmit = async (e) => {
    e.preventDefault()
    setSubmitError('')
    const errs = {}
    for (const q of data?.questions || []) {
      if (!ratings[q.key]) {
        errs[q.key] = `Please select a rating for question ${q.number}.`
      }
    }
    if (Object.keys(errs).length > 0) {
      setFieldErrors(errs)
      setSubmitError('Please answer all 5 quick rating questions before submitting.')
      return
    }

    setSubmitting(true)
    try {
      await apiRequest(`/feedback/form/${token}`, {
        method: 'POST',
        body: { ...ratings, note: note.trim() },
      })
      setSubmitted(true)
    } catch (err) {
      setSubmitError(err.message || 'Failed to submit feedback.')
      if (err.fields) setFieldErrors(err.fields)
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div style={{ minHeight: '100vh', background: 'var(--color-bg)', padding: '32px 16px' }}>
      <div style={{ maxWidth: 680, margin: '0 auto' }}>
        {loading ? (
          <div className="card"><LoadingState message="Loading your feedback form..." /></div>
        ) : error ? (
          <div className="card">
            <div className="card-body stack-16">
              <ErrorAlert message={error} />
              <Link to="/events" className="btn btn-secondary btn-sm" style={{ width: 'fit-content' }}>
                Back to College Events
              </Link>
            </div>
          </div>
        ) : submitted ? (
          <div className="card">
            <div className="card-body" style={{ textAlign: 'center', padding: '44px 28px' }}>
              <CheckCircle2 size={48} color="#15803d" style={{ marginBottom: 14 }} />
              <h2 style={{ fontSize: 22, fontWeight: 700, color: 'var(--color-navy)', marginBottom: 8 }}>
                Thank You for Your Feedback!
              </h2>
              <p style={{ fontSize: 14, color: 'var(--color-text-secondary)', maxWidth: 460, margin: '0 auto 20px' }}>
                Your genuine response for <strong>{data?.event?.title}</strong> has been recorded.
                It helps the organizers improve future competitions and events.
              </p>
              <Link to="/events" className="btn btn-primary">
                Explore Upcoming Events
              </Link>
            </div>
          </div>
        ) : (
          <div className="card" style={{ overflow: 'hidden' }}>
            <div style={{ background: 'var(--color-navy)', color: '#fff', padding: '24px 28px' }}>
              <div style={{ fontSize: 12, opacity: 0.85, letterSpacing: '0.4px' }}>
                {data.event.institution_name}
              </div>
              <h1 style={{ fontSize: 22, fontWeight: 700, margin: '6px 0 4px', color: '#fff' }}>
                Event Feedback Form
              </h1>
              <div style={{ fontSize: 14, opacity: 0.92 }}>{data.event.title}</div>
              <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap', marginTop: 10, fontSize: 12.5, opacity: 0.85 }}>
                <span><Calendar size={13} style={{ verticalAlign: -2, marginRight: 4 }} />{formatDate(data.event.event_date)}</span>
                <span><MapPin size={13} style={{ verticalAlign: -2, marginRight: 4 }} />{data.event.venue}</span>
              </div>
            </div>

            <form onSubmit={handleSubmit} className="card-body stack-20" noValidate>
              <div style={{ fontSize: 13.5, color: 'var(--color-text-secondary)', background: 'var(--color-surface-alt)', padding: '12px 14px', borderRadius: 4, border: '1px solid var(--color-border)' }}>
                Hi <strong>{data.participant.name}</strong> — please take under 1 minute to answer these <strong>5 simple questions</strong> (1 = Poor, 5 = Excellent) and leave a genuine note if you&apos;d like.
              </div>

              {submitError && <ErrorAlert message={submitError} />}

              {data.questions.map((q) => {
                const currentVal = ratings[q.key] || 0
                return (
                  <div
                    key={q.key}
                    style={{
                      padding: 16,
                      border: `1px solid ${fieldErrors[q.key] ? '#dc2626' : 'var(--color-border)'}`,
                      borderRadius: 6,
                      background: '#fff',
                    }}
                  >
                    <div style={{ fontWeight: 600, fontSize: 14, color: 'var(--color-navy)', marginBottom: 4 }}>
                      {q.number}. {q.label} <span style={{ color: '#dc2626' }}>*</span>
                    </div>
                    <div style={{ fontSize: 13, color: 'var(--color-text-secondary)', marginBottom: 12 }}>
                      {q.prompt}
                    </div>
                    <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
                      {[1, 2, 3, 4, 5].map((score) => {
                        const active = score <= currentVal
                        const exact = score === currentVal
                        return (
                          <button
                            key={score}
                            type="button"
                            onClick={() => {
                              setRatings((prev) => ({ ...prev, [q.key]: score }))
                              setFieldErrors((prev) => ({ ...prev, [q.key]: undefined }))
                            }}
                            style={{
                              display: 'inline-flex',
                              alignItems: 'center',
                              gap: 5,
                              padding: '7px 12px',
                              borderRadius: 4,
                              border: `1px solid ${exact ? 'var(--color-navy)' : 'var(--color-border-strong)'}`,
                              background: exact ? 'var(--color-navy)' : active ? '#eef2ff' : '#fff',
                              color: exact ? '#fff' : 'var(--color-text)',
                              cursor: 'pointer',
                              fontSize: 12.5,
                              fontWeight: 600,
                            }}
                          >
                            <Star
                              size={14}
                              fill={active ? (exact ? '#facc15' : '#eab308') : 'none'}
                              color={active ? (exact ? '#facc15' : '#eab308') : '#94a3b8'}
                            />
                            {score} - {RATING_LABELS[score]}
                          </button>
                        )
                      })}
                    </div>
                    {fieldErrors[q.key] && (
                      <div className="form-error" style={{ marginTop: 6 }}>{fieldErrors[q.key]}</div>
                    )}
                  </div>
                )
              })}

              <div className="form-group">
                <label className="form-label" style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                  <MessageSquareHeart size={15} />
                  Your Genuine Note / Suggestions (Optional)
                </label>
                <textarea
                  className="form-textarea"
                  rows={4}
                  maxLength={2000}
                  value={note}
                  onChange={(e) => setNote(e.target.value)}
                  placeholder="Share honestly what you loved, what could be improved, or any message for the organizing team..."
                />
                <span className="form-hint">{note.length}/2000 characters</span>
              </div>

              <button
                type="submit"
                className="btn btn-primary"
                disabled={submitting}
                style={{ width: '100%', padding: '11px 16px', fontSize: 14.5 }}
              >
                {submitting ? 'Submitting Feedback...' : 'Submit Feedback'}
              </button>
            </form>
          </div>
        )}
      </div>
    </div>
  )
}
