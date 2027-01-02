import { useEffect, useState } from 'react'
import QRCode from 'qrcode'
import { Copy, Check, Smartphone, Download } from 'lucide-react'

export function buildUpiUri({ upiId, payeeName, amount, note }) {
  const cleanId = String(upiId || '').trim()
  if (!cleanId) return ''
  const parts = [`pa=${encodeURIComponent(cleanId).replace(/%40/g, '@')}`]
  if (payeeName && String(payeeName).trim()) {
    parts.push(`pn=${encodeURIComponent(String(payeeName).trim().slice(0, 60))}`)
  }
  const numAmount = Number(amount || 0)
  if (numAmount > 0) {
    parts.push(`am=${numAmount.toFixed(2)}`)
  }
  parts.push('cu=INR')
  if (note && String(note).trim()) {
    parts.push(`tn=${encodeURIComponent(String(note).trim().slice(0, 60))}`)
  }
  return `upi://pay?${parts.join('&')}`
}

export default function UpiQrCard({
  upiId,
  payeeName,
  amount,
  note,
  instructions,
  onCopy,
  copied = false,
  compact = false,
  showActions = true,
  label = 'Scan & Pay with Any UPI App',
}) {
  const [qrDataUrl, setQrDataUrl] = useState('')
  const [qrError, setQrError] = useState(false)

  const upiUri = buildUpiUri({ upiId, payeeName, amount, note })
  const size = compact ? 156 : 204

  useEffect(() => {
    let cancelled = false
    if (!upiUri) {
      setQrDataUrl('')
      return undefined
    }
    setQrError(false)
    QRCode.toDataURL(upiUri, {
      width: size,
      margin: 2,
      errorCorrectionLevel: 'M',
      color: {
        dark: '#1b365d',
        light: '#ffffff',
      },
    })
      .then((url) => {
        if (!cancelled) setQrDataUrl(url)
      })
      .catch(() => {
        if (!cancelled) setQrError(true)
      })
    return () => {
      cancelled = true
    }
  }, [upiUri, size])

  if (!upiId) return null

  const handleDownload = () => {
    if (!qrDataUrl) return
    const link = document.createElement('a')
    link.href = qrDataUrl
    link.download = `upi_qr_${Number(amount || 0).toFixed(0)}rs.png`
    document.body.appendChild(link)
    link.click()
    document.body.removeChild(link)
  }

  return (
    <div
      style={{
        background: '#fff',
        border: '1px solid var(--color-border)',
        borderRadius: 6,
        padding: compact ? 12 : 16,
        textAlign: 'center',
      }}
    >
      <div style={{ fontSize: 12.5, fontWeight: 700, color: 'var(--color-navy)', marginBottom: 8 }}>
        {label}
      </div>

      {qrDataUrl && !qrError ? (
        <div
          style={{
            display: 'inline-block',
            padding: 8,
            background: '#fff',
            border: '1px solid var(--color-border)',
            borderRadius: 6,
          }}
        >
          <img
            src={qrDataUrl}
            alt={`UPI QR code for ${Number(amount || 0).toFixed(2)} INR`}
            width={size}
            height={size}
            style={{ display: 'block' }}
          />
        </div>
      ) : qrError ? (
        <div style={{ fontSize: 12, color: '#b91c1c', padding: 12 }}>
          Unable to generate QR preview. Please use the UPI ID below.
        </div>
      ) : (
        <div style={{ fontSize: 12, color: 'var(--color-text-muted)', padding: 24 }}>
          Generating QR code...
        </div>
      )}

      <div style={{ marginTop: 8, fontSize: 12, color: 'var(--color-text-muted)' }}>
        GPay &middot; PhonePe &middot; Paytm &middot; BHIM
      </div>

      {Number(amount || 0) > 0 && (
        <div style={{ fontSize: 16, fontWeight: 700, color: 'var(--color-navy)', marginTop: 4 }}>
          ₹{Number(amount).toFixed(2)}
        </div>
      )}

      {payeeName && (
        <div style={{ fontSize: 12.5, color: 'var(--color-text-secondary)', marginTop: 2 }}>
          {payeeName}
        </div>
      )}

      <div
        style={{
          display: 'inline-flex',
          alignItems: 'center',
          gap: 8,
          marginTop: 8,
          padding: '5px 10px',
          background: 'var(--color-surface-alt)',
          border: '1px solid var(--color-border)',
          borderRadius: 4,
          fontSize: 12.5,
          maxWidth: '100%',
        }}
      >
        <code style={{ wordBreak: 'break-all' }}>{upiId}</code>
        {onCopy && (
          <button type="button" className="btn btn-secondary btn-sm" onClick={onCopy}>
            {copied ? <Check size={12} /> : <Copy size={12} />}
            {copied ? 'Copied' : 'Copy'}
          </button>
        )}
      </div>

      {instructions && (
        <div style={{ fontSize: 12, color: 'var(--color-text-secondary)', marginTop: 8, textAlign: 'left' }}>
          {instructions}
        </div>
      )}

      {showActions && (
        <div style={{ display: 'flex', gap: 8, justifyContent: 'center', flexWrap: 'wrap', marginTop: 12 }}>
          <a href={upiUri} className="btn btn-primary btn-sm">
            <Smartphone size={14} /> Open UPI App
          </a>
          {qrDataUrl && (
            <button type="button" className="btn btn-secondary btn-sm" onClick={handleDownload}>
              <Download size={14} /> Save QR
            </button>
          )}
        </div>
      )}
    </div>
  )
}
