import { useCallback, useEffect, useState } from 'react'
import { Save, Trash2, Upload, Eye } from 'lucide-react'
import AdminLayout from '../../layouts/AdminLayout'
import { ErrorAlert, LoadingState } from '../../components/States'
import { useAuth } from '../../context/AuthContext'
import { useToast } from '../../context/ToastContext'
import { CERT_API_BASE, certRequest } from '../../services/certApi'

const FONT_OPTIONS = [
  { label: 'Classic Serif (Georgia)', value: 'Georgia, "Times New Roman", serif' },
  { label: 'Times New Roman', value: '"Times New Roman", Times, serif' },
  { label: 'Clean Sans (Segoe UI / Arial)', value: '"Segoe UI", Arial, sans-serif' },
  { label: 'Editorial (Palatino)', value: '"Palatino Linotype", "Book Antiqua", Palatino, serif' },
]

export default function CertificateTemplatesPage() {
  const { isAdmin } = useAuth()
  const { showToast } = useToast()

  const [settings, setSettings] = useState(null)
  const [signatories, setSignatories] = useState([])
  const [previewHtml, setPreviewHtml] = useState('')
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')

  const refreshPreview = useCallback(async (tpl, sigs) => {
    try {
      const res = await certRequest('/settings/template/preview', {
        method: 'POST',
        body: { settings: tpl, signatories: sigs },
      })
      setPreviewHtml(res.html || '')
    } catch {
      // ignore preview failure transiently
    }
  }, [])

  const loadAll = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const [tRes, sRes] = await Promise.all([
        certRequest('/settings/template'),
        certRequest('/settings/signatories'),
      ])
      const tpl = tRes.settings || {}
      const sigs = sRes.signatories || []
      setSettings(tpl)
      setSignatories(sigs)
      await refreshPreview(tpl, sigs)
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }, [refreshPreview])

  useEffect(() => {
    loadAll()
  }, [loadAll])

  const updateSetting = (key, val) => {
    setSettings((prev) => ({ ...prev, [key]: val }))
  }

  const saveTemplate = async (e) => {
    e.preventDefault()
    setSaving(true)
    try {
      const res = await certRequest('/settings/template', {
        method: 'PUT',
        body: { settings },
      })
      setSettings(res.settings)
      showToast('Certificate template saved.', 'success')
      await refreshPreview(res.settings, signatories)
    } catch (err) {
      showToast(err.message, 'error')
    } finally {
      setSaving(false)
    }
  }

  const saveSignatories = async () => {
    setSaving(true)
    try {
      const res = await certRequest('/settings/signatories', {
        method: 'PUT',
        body: { signatories },
      })
      setSignatories(res.signatories)
      showToast('Signatories saved.', 'success')
      await refreshPreview(settings, res.signatories)
    } catch (err) {
      showToast(err.message, 'error')
    } finally {
      setSaving(false)
    }
  }

  const uploadSignature = async (slot, file) => {
    if (!file) return
    const fd = new FormData()
    fd.append('signature', file)
    try {
      const res = await certRequest(`/settings/signatories/${slot}/signature`, {
        method: 'POST',
        body: fd,
        isFormData: true,
      })
      setSignatories(res.signatories)
      showToast(`Signature ${slot} uploaded.`, 'success')
      await refreshPreview(settings, res.signatories)
    } catch (err) {
      showToast(err.message, 'error')
    }
  }

  const deleteSignature = async (slot) => {
    try {
      const res = await certRequest(`/settings/signatories/${slot}/signature`, { method: 'DELETE' })
      setSignatories(res.signatories)
      showToast(`Signature ${slot} removed.`, 'success')
      await refreshPreview(settings, res.signatories)
    } catch (err) {
      showToast(err.message, 'error')
    }
  }

  const uploadAsset = async (endpoint, fieldName, file) => {
    if (!file) return
    const fd = new FormData()
    fd.append(fieldName, file)
    try {
      const res = await certRequest(endpoint, { method: 'POST', body: fd, isFormData: true })
      setSettings(res.settings)
      showToast('Image updated.', 'success')
      await refreshPreview(res.settings, signatories)
    } catch (err) {
      showToast(err.message, 'error')
    }
  }

  const removeBackground = async () => {
    try {
      const res = await certRequest('/settings/background', { method: 'DELETE' })
      setSettings(res.settings)
      showToast('Background image removed.', 'success')
      await refreshPreview(res.settings, signatories)
    } catch (err) {
      showToast(err.message, 'error')
    }
  }

  return (
    <AdminLayout titleOverride="Certificate Templates">
      <div className="page-header">
        <div>
          <h2>Certificate Template &amp; Signatories</h2>
          <p className="page-subtitle">Customize college branding, typography, colors, borders, logo, background, and signatory signatures.</p>
        </div>
        {!isAdmin && <span className="badge badge-neutral">Read-only for Coordinators</span>}
      </div>

      {error && (
        <div style={{ marginBottom: 16 }}>
          <ErrorAlert message={error} onRetry={loadAll} />
        </div>
      )}

      {loading || !settings ? (
        <div className="card"><LoadingState message="Loading certificate template..." /></div>
      ) : (
        <div className="stack-20">
          {/* Live Preview */}
          <div className="card">
            <div className="card-header">
              <h3 className="card-title">Live Certificate Preview</h3>
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => refreshPreview(settings, signatories)}>
                <Eye size={14} /> Refresh Preview
              </button>
            </div>
            <div className="card-body" style={{ background: '#e5e9f0', padding: 14 }}>
              <div style={{ background: '#fff', border: '1px solid var(--color-border)', borderRadius: 4, overflow: 'hidden' }}>
                <iframe
                  title="Template Live Preview"
                  srcDoc={previewHtml}
                  sandbox="allow-same-origin"
                  style={{ width: '100%', height: 480, border: 'none', display: 'block' }}
                />
              </div>
              <div style={{ fontSize: 12, color: 'var(--color-text-secondary)', marginTop: 8 }}>
                Available placeholders: <code>{'{{STUDENT_NAME}}'}</code> <code>{'{{COURSE_NAME}}'}</code> <code>{'{{COLLEGE_NAME}}'}</code> <code>{'{{FROM_ORGANIZATION}}'}</code> <code>{'{{DATE}}'}</code> <code>{'{{CERTIFICATE_ID}}'}</code> <code>{'{{PRN}}'}</code> <code>{'{{DEPARTMENT}}'}</code> <code>{'{{VENUE}}'}</code> plus custom Excel columns.
              </div>
            </div>
          </div>

          <div className="grid-2" style={{ alignItems: 'start' }}>
            {/* Template Content & Styling */}
            <form className="card" onSubmit={saveTemplate}>
              <div className="card-header"><h3 className="card-title">Content &amp; Visual Styling</h3></div>
              <div className="card-body stack-16">
                <div className="form-group">
                  <label className="form-label">Foundation / Trust Name</label>
                  <input className="form-input" disabled={!isAdmin} value={settings.foundation_name || ''} onChange={(e) => updateSetting('foundation_name', e.target.value)} />
                </div>
                <div className="form-group">
                  <label className="form-label">College / Institution Name</label>
                  <input className="form-input" disabled={!isAdmin} required value={settings.college_name || ''} onChange={(e) => updateSetting('college_name', e.target.value)} />
                </div>
                <div className="form-grid">
                  <div className="form-group">
                    <label className="form-label">Established Year</label>
                    <input className="form-input" disabled={!isAdmin} value={settings.established_year || ''} onChange={(e) => updateSetting('established_year', e.target.value)} />
                  </div>
                  <div className="form-group">
                    <label className="form-label">Default Date</label>
                    <input type="date" className="form-input" disabled={!isAdmin} value={settings.certificate_date || ''} onChange={(e) => updateSetting('certificate_date', e.target.value)} />
                  </div>
                </div>
                <div className="form-group">
                  <label className="form-label">Certificate Heading</label>
                  <input className="form-input" disabled={!isAdmin} required value={settings.certificate_heading || ''} onChange={(e) => updateSetting('certificate_heading', e.target.value)} />
                </div>
                <div className="form-group">
                  <label className="form-label">Subheading</label>
                  <input className="form-input" disabled={!isAdmin} required value={settings.certificate_subheading || ''} onChange={(e) => updateSetting('certificate_subheading', e.target.value)} />
                </div>
                <div className="form-group">
                  <label className="form-label">Description</label>
                  <textarea rows={2} className="form-input" disabled={!isAdmin} required value={settings.certificate_description || ''} onChange={(e) => updateSetting('certificate_description', e.target.value)} />
                </div>
                <div className="form-grid">
                  <div className="form-group">
                    <label className="form-label">Organization Label</label>
                    <input className="form-input" disabled={!isAdmin} value={settings.organization_name || ''} onChange={(e) => updateSetting('organization_name', e.target.value)} />
                  </div>
                  <div className="form-group">
                    <label className="form-label">Default Course / Event</label>
                    <input className="form-input" disabled={!isAdmin} value={settings.default_course || ''} onChange={(e) => updateSetting('default_course', e.target.value)} />
                  </div>
                </div>

                <hr style={{ border: 'none', borderTop: '1px solid var(--color-border)' }} />

                <div className="form-group">
                  <label className="form-label">Font Family</label>
                  <select className="form-select" disabled={!isAdmin} value={settings.font_family || FONT_OPTIONS[0].value} onChange={(e) => updateSetting('font_family', e.target.value)}>
                    {FONT_OPTIONS.map((f) => <option key={f.value} value={f.value}>{f.label}</option>)}
                  </select>
                </div>
                <div className="form-grid">
                  <div className="form-group">
                    <label className="form-label">Heading Size (e.g. 11mm)</label>
                    <input className="form-input" disabled={!isAdmin} value={settings.heading_size || '11mm'} onChange={(e) => updateSetting('heading_size', e.target.value)} />
                  </div>
                  <div className="form-group">
                    <label className="form-label">Student Name Size (e.g. 8mm)</label>
                    <input className="form-input" disabled={!isAdmin} value={settings.name_size || '8mm'} onChange={(e) => updateSetting('name_size', e.target.value)} />
                  </div>
                </div>
                <div className="form-grid">
                  <div className="form-group">
                    <label className="form-label">Text Alignment</label>
                    <select className="form-select" disabled={!isAdmin} value={settings.text_align || 'center'} onChange={(e) => updateSetting('text_align', e.target.value)}>
                      <option value="center">Center</option>
                      <option value="left">Left</option>
                      <option value="right">Right</option>
                    </select>
                  </div>
                  <div className="form-group">
                    <label className="form-label">Border Style</label>
                    <select className="form-select" disabled={!isAdmin} value={settings.border_style || 'solid'} onChange={(e) => updateSetting('border_style', e.target.value)}>
                      <option value="solid">Solid</option>
                      <option value="double">Double</option>
                      <option value="dashed">Dashed</option>
                      <option value="dotted">Dotted</option>
                    </select>
                  </div>
                </div>
                <div className="form-grid" style={{ gridTemplateColumns: 'repeat(4, 1fr)' }}>
                  <div className="form-group">
                    <label className="form-label">Primary</label>
                    <input type="color" className="form-input" style={{ padding: 2, height: 34 }} disabled={!isAdmin} value={settings.primary_color || '#1b557f'} onChange={(e) => updateSetting('primary_color', e.target.value)} />
                  </div>
                  <div className="form-group">
                    <label className="form-label">Border</label>
                    <input type="color" className="form-input" style={{ padding: 2, height: 34 }} disabled={!isAdmin} value={settings.border_color || '#1f5d91'} onChange={(e) => updateSetting('border_color', e.target.value)} />
                  </div>
                  <div className="form-group">
                    <label className="form-label">Text</label>
                    <input type="color" className="form-input" style={{ padding: 2, height: 34 }} disabled={!isAdmin} value={settings.text_color || '#222222'} onChange={(e) => updateSetting('text_color', e.target.value)} />
                  </div>
                  <div className="form-group">
                    <label className="form-label">Canvas</label>
                    <input type="color" className="form-input" style={{ padding: 2, height: 34 }} disabled={!isAdmin} value={settings.bg_color || '#ffffff'} onChange={(e) => updateSetting('bg_color', e.target.value)} />
                  </div>
                </div>

                {isAdmin && (
                  <button type="submit" className="btn btn-primary" disabled={saving}>
                    <Save size={14} /> {saving ? 'Saving...' : 'Save Template Settings'}
                  </button>
                )}
              </div>
            </form>

            <div className="stack-20">
              {/* Logo & Background */}
              <div className="card">
                <div className="card-header"><h3 className="card-title">Logo &amp; Background Image</h3></div>
                <div className="card-body stack-16">
                  <div className="form-group">
                    <label className="form-label">College Logo (JPG/PNG)</label>
                    <div style={{ display: 'flex', gap: 10, alignItems: 'center' }}>
                      <img
                        src={`${CERT_API_BASE}/certificate-assets/${settings.logo_filename || 'college_logo.jpg'}`}
                        alt="College logo"
                        style={{ width: 52, height: 52, objectFit: 'contain', border: '1px solid var(--color-border)', borderRadius: 4, background: '#fff' }}
                      />
                      {isAdmin && (
                        <label className="btn btn-secondary btn-sm" style={{ cursor: 'pointer' }}>
                          <Upload size={13} /> Upload Logo
                          <input type="file" accept=".png,.jpg,.jpeg" style={{ display: 'none' }} onChange={(e) => uploadAsset('/settings/logo', 'logo', e.target.files?.[0])} />
                        </label>
                      )}
                    </div>
                  </div>

                  <div className="form-group">
                    <label className="form-label">Background Image (Optional JPG/PNG)</label>
                    <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                      <span style={{ fontSize: 12.5, color: 'var(--color-text-muted)' }}>
                        {settings.background_filename ? `Current: ${settings.background_filename}` : 'No custom background uploaded'}
                      </span>
                      {isAdmin && (
                        <>
                          <label className="btn btn-secondary btn-sm" style={{ cursor: 'pointer' }}>
                            <Upload size={13} /> Upload Background
                            <input type="file" accept=".png,.jpg,.jpeg" style={{ display: 'none' }} onChange={(e) => uploadAsset('/settings/background', 'background', e.target.files?.[0])} />
                          </label>
                          {settings.background_filename && (
                            <button type="button" className="btn btn-danger-outline btn-sm" onClick={removeBackground}>
                              <Trash2 size={13} /> Remove
                            </button>
                          )}
                        </>
                      )}
                    </div>
                  </div>
                </div>
              </div>

              {/* Signatories */}
              <div className="card">
                <div className="card-header"><h3 className="card-title">Authorized Signatories (3 Slots)</h3></div>
                <div className="card-body stack-16">
                  {signatories.map((sig, idx) => (
                    <div key={idx} style={{ padding: 12, border: '1px solid var(--color-border)', borderRadius: 4, display: 'grid', gap: 8 }}>
                      <strong style={{ fontSize: 12.5 }}>Signatory {idx + 1}</strong>
                      <div className="form-grid">
                        <input
                          className="form-input"
                          placeholder="Name"
                          disabled={!isAdmin}
                          value={sig.name || ''}
                          onChange={(e) =>
                            setSignatories((prev) => prev.map((s, i) => (i === idx ? { ...s, name: e.target.value } : s)))
                          }
                        />
                        <input
                          className="form-input"
                          placeholder="Designation / Role"
                          disabled={!isAdmin}
                          value={sig.role || ''}
                          onChange={(e) =>
                            setSignatories((prev) => prev.map((s, i) => (i === idx ? { ...s, role: e.target.value } : s)))
                          }
                        />
                      </div>
                      <div style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
                        {sig.signature ? (
                          <img
                            src={`${CERT_API_BASE}${sig.signature.replace(/^\/api/, '')}`}
                            alt={`${sig.name} signature`}
                            style={{ height: 34, maxWidth: 130, objectFit: 'contain', border: '1px solid var(--color-border)', borderRadius: 4, background: '#fff', padding: 2 }}
                          />
                        ) : (
                          <span style={{ fontSize: 12, color: 'var(--color-text-muted)' }}>No signature uploaded</span>
                        )}
                        {isAdmin && (
                          <>
                            <label className="btn btn-secondary btn-sm" style={{ cursor: 'pointer' }}>
                              <Upload size={13} /> Upload Image
                              <input type="file" accept=".png,.jpg,.jpeg" style={{ display: 'none' }} onChange={(e) => uploadSignature(idx + 1, e.target.files?.[0])} />
                            </label>
                            {sig.signature && (
                              <button type="button" className="btn btn-danger-outline btn-sm" onClick={() => deleteSignature(idx + 1)}>
                                <Trash2 size={13} /> Remove
                              </button>
                            )}
                          </>
                        )}
                      </div>
                    </div>
                  ))}
                  {isAdmin && (
                    <button type="button" className="btn btn-primary" disabled={saving} onClick={saveSignatories}>
                      <Save size={14} /> {saving ? 'Saving...' : 'Save Signatories'}
                    </button>
                  )}
                </div>
              </div>
            </div>
          </div>
        </div>
      )}
    </AdminLayout>
  )
}
