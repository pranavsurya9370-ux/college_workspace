import { useRef, useState } from 'react'
import { Upload, ArrowLeft, ArrowRight, CheckCircle2, Plus, Trash2, AlertTriangle } from 'lucide-react'
import { certRequest } from '../services/certApi'
import { useToast } from '../context/ToastContext'

const STEPS = [
  { id: 1, label: 'Upload Files' },
  { id: 2, label: 'Worksheet & Headers' },
  { id: 3, label: 'Column Mapping' },
  { id: 4, label: 'Validate & Fix' },
  { id: 5, label: 'Save Batch' },
]

export default function UniversalImportWizard({ onImported }) {
  const { showToast } = useToast()
  const fileRef = useRef(null)

  const [step, setStep] = useState(1)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [dragOver, setDragOver] = useState(false)

  // Staged multi-file support
  const [stagedFiles, setStagedFiles] = useState([])
  const [fileErrors, setFileErrors] = useState([])
  const [activeFileIdx, setActiveFileIdx] = useState(0)

  // Worksheet inspection state
  const [inspectData, setInspectData] = useState(null)
  const [activeSheet, setActiveSheet] = useState('')
  const [headerRowNumber, setHeaderRowNumber] = useState(1)

  // Mapping + custom placeholders
  const [mapping, setMapping] = useState({})
  const [customPlaceholders, setCustomPlaceholders] = useState([])

  // Validated rows + inline editing
  const [validated, setValidated] = useState(null)
  const [editableRecords, setEditableRecords] = useState([])
  const [batchName, setBatchName] = useState('')

  const activeFile = stagedFiles[activeFileIdx] || null

  const runInspect = async (token, sheetName = null, hdrRow = null) => {
    setBusy(true)
    setError('')
    try {
      const res = await certRequest('/import/inspect', {
        method: 'POST',
        body: { token, sheet_name: sheetName, header_row_number: hdrRow },
      })
      setInspectData(res)
      setActiveSheet(res.active_sheet)
      setHeaderRowNumber(res.header_row_number)
      setMapping(res.suggested_mapping || {})
      setBatchName((res.filename || 'Imported Batch').replace(/\.(xlsx|csv)$/i, ''))
      setStep(2)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleStageFiles = async (fileList) => {
    const files = Array.from(fileList || [])
    if (files.length === 0) return

    setBusy(true)
    setError('')
    setFileErrors([])
    const fd = new FormData()
    files.forEach((f) => fd.append('files', f))

    try {
      const res = await certRequest('/import/stage', {
        method: 'POST',
        body: fd,
        isFormData: true,
      })
      const list = res.files || []
      setStagedFiles(list)
      setFileErrors(res.file_errors || [])
      setActiveFileIdx(0)
      if (list.length > 0) {
        await runInspect(list[0].token)
      }
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
      if (fileRef.current) fileRef.current.value = ''
    }
  }

  const handleValidate = async () => {
    if (!activeFile) return
    if (mapping.name === null || mapping.name === undefined || mapping.name === '') {
      setError('Please map a column to Participant / Student Name.')
      return
    }
    setBusy(true)
    setError('')
    try {
      const res = await certRequest('/import/validate', {
        method: 'POST',
        body: {
          token: activeFile.token,
          sheet_name: activeSheet,
          header_row_number: Number(headerRowNumber) || 1,
          mapping,
          custom_placeholders: customPlaceholders.filter((c) => c.placeholder.trim() && c.column_index !== ''),
        },
      })
      setValidated(res)
      setEditableRecords(res.records || [])
      setStep(4)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleCommit = async () => {
    if (!batchName.trim()) {
      setError('Please enter a name for this batch.')
      return
    }
    setBusy(true)
    setError('')
    try {
      const res = await certRequest('/import/commit', {
        method: 'POST',
        body: {
          token: activeFile?.token || '',
          batch_name: batchName.trim(),
          records: editableRecords,
        },
      })
      showToast(res.message || 'Batch saved successfully.', 'success')

      // If more files were staged, advance cleanly to the next one
      const remaining = stagedFiles.filter((_, idx) => idx !== activeFileIdx)
      if (remaining.length > 0) {
        setStagedFiles(remaining)
        setActiveFileIdx(0)
        setValidated(null)
        setEditableRecords([])
        await runInspect(remaining[0].token)
      } else {
        setStep(1)
        setStagedFiles([])
        setInspectData(null)
        setValidated(null)
        setEditableRecords([])
        if (onImported) onImported(res.list)
      }
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const updateRecord = (idx, field, value) => {
    setEditableRecords((prev) =>
      prev.map((row, i) => {
        if (i !== idx) return row
        const updated = { ...row, [field]: value }
        const issues = []
        if (!String(updated.name || '').trim()) issues.push('Participant name is required.')
        const em = String(updated.email || '').trim()
        if (em && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(em)) issues.push('Invalid email format.')
        updated.issues = issues
        return updated
      })
    )
  }

  const removeRecord = (idx) => {
    setEditableRecords((prev) => prev.filter((_, i) => i !== idx))
  }

  const issueCount = editableRecords.filter((r) => (r.issues || []).length > 0).length

  return (
    <div className="card">
      <div className="card-header" style={{ flexWrap: 'wrap', gap: 10 }}>
        <div>
          <h3 className="card-title">Universal Excel / CSV Import Wizard</h3>
          <p style={{ fontSize: 12.5, color: 'var(--color-text-muted)', marginTop: 2 }}>
            Supports any column order, custom headers, multiple worksheets, and inline corrections before saving.
          </p>
        </div>
        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
          {STEPS.map((s) => (
            <span
              key={s.id}
              className={`badge ${step === s.id ? 'badge-info' : step > s.id ? 'badge-success' : 'badge-neutral'}`}
            >
              {s.id}. {s.label}
            </span>
          ))}
        </div>
      </div>

      <div className="card-body stack-16">
        {error && (
          <div className="alert alert-error" role="alert">
            {error}
          </div>
        )}

        {fileErrors.length > 0 && (
          <div className="alert alert-warning" style={{ fontSize: 12.5 }}>
            <strong>Some files could not be staged:</strong>
            <ul style={{ margin: '4px 0 0 18px', padding: 0 }}>
              {fileErrors.map((fe, idx) => (
                <li key={idx}>{fe.filename}: {fe.error}</li>
              ))}
            </ul>
          </div>
        )}

        {stagedFiles.length > 1 && (
          <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
            <span style={{ fontSize: 12.5, fontWeight: 600 }}>Uploaded Files ({stagedFiles.length}):</span>
            {stagedFiles.map((f, idx) => (
              <button
                key={f.token}
                type="button"
                className={`btn btn-sm ${idx === activeFileIdx ? 'btn-primary' : 'btn-secondary'}`}
                onClick={() => {
                  setActiveFileIdx(idx)
                  runInspect(f.token)
                }}
              >
                {f.filename}
              </button>
            ))}
          </div>
        )}

        {/* STEP 1: Upload */}
        {step === 1 && (
          <label
            className={`upload-dropzone ${dragOver ? 'active' : ''}`}
            style={{
              display: 'flex',
              flexDirection: 'column',
              alignItems: 'center',
              justifyContent: 'center',
              padding: '38px 20px',
              border: `2px dashed ${dragOver ? 'var(--color-navy)' : 'var(--color-border-strong)'}`,
              borderRadius: 6,
              background: dragOver ? 'var(--color-navy-light)' : 'var(--color-surface-alt)',
              cursor: busy ? 'wait' : 'pointer',
              textAlign: 'center',
              gap: 8,
            }}
            onDragOver={(e) => { e.preventDefault(); setDragOver(true) }}
            onDragLeave={() => setDragOver(false)}
            onDrop={(e) => {
              e.preventDefault()
              setDragOver(false)
              handleStageFiles(e.dataTransfer?.files)
            }}
          >
            <Upload size={26} color="#1b365d" />
            <div style={{ fontWeight: 600, fontSize: 14 }}>
              {busy ? 'Inspecting spreadsheet...' : 'Click or drag & drop one or more .xlsx or .csv files'}
            </div>
            <div style={{ fontSize: 12, color: 'var(--color-text-muted)', maxWidth: 520 }}>
              Any column layout is supported — you can select worksheets, verify headers, and map columns manually in the next steps. Macros and formulas are never executed.
            </div>
            <input
              ref={fileRef}
              type="file"
              accept=".xlsx,.csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,text/csv"
              multiple
              disabled={busy}
              onChange={(e) => handleStageFiles(e.target.files)}
              style={{ display: 'none' }}
            />
          </label>
        )}

        {/* STEP 2: Worksheet & Header Row Preview */}
        {step === 2 && inspectData && (
          <div className="stack-16">
            <div className="form-grid" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))' }}>
              <div className="form-group">
                <label className="form-label">Worksheet</label>
                <select
                  className="form-select"
                  value={activeSheet}
                  disabled={busy}
                  onChange={(e) => runInspect(activeFile.token, e.target.value, null)}
                >
                  {inspectData.sheets.map((s) => (
                    <option key={s} value={s}>{s}</option>
                  ))}
                </select>
              </div>
              <div className="form-group">
                <label className="form-label">Header Row Number</label>
                <div style={{ display: 'flex', gap: 6 }}>
                  <input
                    type="number"
                    min={1}
                    max={25}
                    className="form-input"
                    value={headerRowNumber}
                    onChange={(e) => setHeaderRowNumber(e.target.value)}
                  />
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    disabled={busy}
                    onClick={() => runInspect(activeFile.token, activeSheet, Number(headerRowNumber) || 1)}
                  >
                    Reload
                  </button>
                </div>
              </div>
              <div className="form-group">
                <label className="form-label">Detected Data Rows</label>
                <div style={{ padding: '8px 0', fontWeight: 600 }}>
                  {inspectData.total_data_rows} row(s) in "{inspectData.filename}"
                </div>
              </div>
            </div>

            <div className="table-wrap" style={{ border: '1px solid var(--color-border)', borderRadius: 4 }}>
              <table className="data-table">
                <thead>
                  <tr>
                    {inspectData.headers.map((h, i) => (
                      <th key={i}>{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {inspectData.preview_rows.slice(0, 8).map((row, rIdx) => (
                    <tr key={rIdx}>
                      {row.map((cell, cIdx) => (
                        <td key={cIdx}>{cell || <span style={{ color: '#9ca3af' }}>—</span>}</td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div style={{ display: 'flex', justifyContent: 'space-between' }}>
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => setStep(1)}>
                <ArrowLeft size={14} /> Upload Different File
              </button>
              <button type="button" className="btn btn-primary btn-sm" onClick={() => setStep(3)}>
                Map Columns <ArrowRight size={14} />
              </button>
            </div>
          </div>
        )}

        {/* STEP 3: Column Mapping & Custom Placeholders */}
        {step === 3 && inspectData && (
          <div className="stack-16">
            <p style={{ fontSize: 13, color: 'var(--color-text-secondary)' }}>
              Automatic suggestions have been pre-filled. Adjust any field manually. Only <strong>Participant / Student Name</strong> is mandatory; Email is required only when sending certificates via email.
            </p>
            <div className="form-grid" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))' }}>
              {inspectData.target_fields.map((field) => (
                <div className="form-group" key={field.key}>
                  <label className="form-label">
                    {field.label} {field.required && <span style={{ color: 'var(--color-danger)' }}>*</span>}
                  </label>
                  <select
                    className="form-select"
                    value={mapping[field.key] ?? ''}
                    onChange={(e) =>
                      setMapping((prev) => ({
                        ...prev,
                        [field.key]: e.target.value === '' ? null : Number(e.target.value),
                      }))
                    }
                  >
                    <option value="">— Not Mapped —</option>
                    {inspectData.headers.map((h, idx) => (
                      <option key={idx} value={idx}>{h}</option>
                    ))}
                  </select>
                </div>
              ))}
            </div>

            <div style={{ borderTop: '1px solid var(--color-border)', paddingTop: 14 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
                <strong style={{ fontSize: 13 }}>Custom Template Placeholders (Optional)</strong>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={() => setCustomPlaceholders((p) => [...p, { placeholder: '', column_index: '' }])}
                >
                  <Plus size={13} /> Add Placeholder
                </button>
              </div>
              {customPlaceholders.map((cp, idx) => (
                <div key={idx} style={{ display: 'flex', gap: 8, marginBottom: 8, flexWrap: 'wrap' }}>
                  <input
                    type="text"
                    className="form-input"
                    style={{ maxWidth: 220 }}
                    placeholder="e.g. AWARD_TITLE"
                    value={cp.placeholder}
                    onChange={(e) =>
                      setCustomPlaceholders((prev) =>
                        prev.map((item, i) => (i === idx ? { ...item, placeholder: e.target.value } : item))
                      )
                    }
                  />
                  <select
                    className="form-select"
                    style={{ maxWidth: 260 }}
                    value={cp.column_index}
                    onChange={(e) =>
                      setCustomPlaceholders((prev) =>
                        prev.map((item, i) => (i === idx ? { ...item, column_index: e.target.value } : item))
                      )
                    }
                  >
                    <option value="">Select Excel Column...</option>
                    {inspectData.headers.map((h, ci) => (
                      <option key={ci} value={ci}>{h}</option>
                    ))}
                  </select>
                  <button
                    type="button"
                    className="btn btn-danger-outline btn-sm"
                    onClick={() => setCustomPlaceholders((prev) => prev.filter((_, i) => i !== idx))}
                  >
                    <Trash2 size={13} />
                  </button>
                </div>
              ))}
            </div>

            <div style={{ display: 'flex', justifyContent: 'space-between' }}>
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => setStep(2)}>
                <ArrowLeft size={14} /> Back
              </button>
              <button type="button" className="btn btn-primary btn-sm" disabled={busy} onClick={handleValidate}>
                {busy ? 'Validating...' : 'Validate Records'} <ArrowRight size={14} />
              </button>
            </div>
          </div>
        )}

        {/* STEP 4: Validation & Inline Editing */}
        {step === 4 && validated && (
          <div className="stack-16">
            <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', fontSize: 13 }}>
              <span className="badge badge-info">Rows: {editableRecords.length}</span>
              <span className="badge badge-neutral">Empty skipped: {validated.summary.empty_rows}</span>
              <span className={`badge ${issueCount > 0 ? 'badge-warning' : 'badge-success'}`}>
                Issues remaining: {issueCount}
              </span>
              {validated.summary.duplicate_emails > 0 && (
                <span className="badge badge-warning">
                  Duplicate emails detected: {validated.summary.duplicate_emails}
                </span>
              )}
            </div>

            <div className="table-wrap" style={{ maxHeight: 420, overflowY: 'auto', border: '1px solid var(--color-border)', borderRadius: 4 }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Row</th>
                    <th>Participant Name</th>
                    <th>Email</th>
                    <th>Course / Event</th>
                    <th>Validation</th>
                    <th>Remove</th>
                  </tr>
                </thead>
                <tbody>
                  {editableRecords.map((rec, idx) => (
                    <tr key={idx}>
                      <td style={{ whiteSpace: 'nowrap' }}>{rec.source_row}</td>
                      <td>
                        <input
                          type="text"
                          className="form-input"
                          style={{ padding: '4px 7px', fontSize: 12.5, minWidth: 160 }}
                          value={rec.name}
                          onChange={(e) => updateRecord(idx, 'name', e.target.value)}
                        />
                      </td>
                      <td>
                        <input
                          type="text"
                          className="form-input"
                          style={{ padding: '4px 7px', fontSize: 12.5, minWidth: 190 }}
                          value={rec.email}
                          onChange={(e) => updateRecord(idx, 'email', e.target.value)}
                        />
                      </td>
                      <td>
                        <input
                          type="text"
                          className="form-input"
                          style={{ padding: '4px 7px', fontSize: 12.5, minWidth: 150 }}
                          value={rec.course}
                          onChange={(e) => updateRecord(idx, 'course', e.target.value)}
                        />
                      </td>
                      <td>
                        {rec.issues?.length > 0 ? (
                          <span style={{ color: 'var(--color-warning-text)', fontSize: 12, display: 'inline-flex', alignItems: 'center', gap: 4 }}>
                            <AlertTriangle size={13} /> {rec.issues.join(' ')}
                          </span>
                        ) : (
                          <span style={{ color: 'var(--color-success-text)', fontSize: 12, display: 'inline-flex', alignItems: 'center', gap: 4 }}>
                            <CheckCircle2 size={13} /> Valid
                          </span>
                        )}
                      </td>
                      <td>
                        <button type="button" className="btn btn-ghost btn-sm" onClick={() => removeRecord(idx)}>
                          <Trash2 size={13} />
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div style={{ display: 'flex', justifyContent: 'space-between' }}>
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => setStep(3)}>
                <ArrowLeft size={14} /> Adjust Mapping
              </button>
              <button
                type="button"
                className="btn btn-primary btn-sm"
                disabled={editableRecords.length === 0}
                onClick={() => setStep(5)}
              >
                Continue to Save <ArrowRight size={14} />
              </button>
            </div>
          </div>
        )}

        {/* STEP 5: Confirm & Save Batch */}
        {step === 5 && (
          <div className="stack-16">
            <div className="form-group" style={{ maxWidth: 460 }}>
              <label className="form-label">Batch Name</label>
              <input
                type="text"
                className="form-input"
                value={batchName}
                onChange={(e) => setBatchName(e.target.value)}
                placeholder="e.g. Python Workshop Dec 2026"
              />
              <span className="form-hint">
                Records will be saved under a new unique batch ID. Existing batches and records are never overwritten.
              </span>
            </div>

            <div style={{ padding: 14, background: 'var(--color-surface-alt)', border: '1px solid var(--color-border)', borderRadius: 6, fontSize: 13 }}>
              <div><strong>Source File:</strong> {inspectData?.filename} ({activeSheet})</div>
              <div><strong>Participants to Import:</strong> {editableRecords.length}</div>
              <div><strong>Rows with warnings:</strong> {issueCount}</div>
            </div>

            <div style={{ display: 'flex', justifyContent: 'space-between' }}>
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => setStep(4)}>
                <ArrowLeft size={14} /> Back to Review
              </button>
              <button type="button" className="btn btn-primary" disabled={busy} onClick={handleCommit}>
                {busy ? 'Saving Batch...' : `Confirm & Save ${editableRecords.length} Participant(s)`}
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
