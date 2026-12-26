import { getStoredToken } from './api'

const RAW_CA_BASE = import.meta.env.VITE_CERT_API_BASE_URL || '/api/ca'
export const CERT_API_BASE = RAW_CA_BASE.replace(/\/+$/, '')

function buildHeaders(extra = {}, isFormData = false, hasBody = false) {
  const token = getStoredToken()
  const headers = { ...extra }
  if (token) headers.Authorization = `Bearer ${token}`
  if (!isFormData && hasBody && !headers['Content-Type']) {
    headers['Content-Type'] = 'application/json'
  }
  return headers
}

export async function certRequest(path, options = {}) {
  const { method = 'GET', body, isFormData = false, headers = {} } = options
  let response
  try {
    response = await fetch(`${CERT_API_BASE}${path}`, {
      method,
      credentials: 'include',
      headers: buildHeaders(headers, isFormData, body !== undefined),
      body: isFormData ? body : body !== undefined ? JSON.stringify(body) : undefined,
    })
  } catch {
    const err = new Error('Unable to reach Certificate Automation service. Verify both servers are running.')
    err.status = 0
    throw err
  }

  const contentType = response.headers.get('content-type') || ''
  const payload = contentType.includes('application/json') ? await response.json() : null

  if (!response.ok) {
    if (response.status === 401) {
      const err = new Error(payload?.error || 'Session expired. Please sign in again.')
      err.status = 401
      throw err
    }
    if (response.status === 404 && !payload?.error) {
      const err = new Error('Certificate service endpoint not found (404). Verify the unified gateway or Vite proxy is active.')
      err.status = 404
      throw err
    }
    const err = new Error(payload?.error || `Certificate request failed (${response.status}).`)
    err.status = response.status
    throw err
  }
  return payload
}

export async function certDownload(path, options = {}, fallbackFilename = 'certificate.pdf') {
  const { method = 'GET', body, headers = {} } = options
  const response = await fetch(`${CERT_API_BASE}${path}`, {
    method,
    credentials: 'include',
    headers: buildHeaders(headers, false, body !== undefined),
    body: body !== undefined ? JSON.stringify(body) : undefined,
  })

  if (!response.ok) {
    let msg = `Download failed (${response.status}).`
    try {
      const ct = response.headers.get('content-type') || ''
      if (ct.includes('application/json')) {
        const data = await response.json()
        if (data?.error) msg = data.error
      }
    } catch {
      // ignore
    }
    throw new Error(msg)
  }

  const disposition = response.headers.get('content-disposition') || ''
  const match = disposition.match(/filename="?([^";]+)"?/i)
  const filename = match ? match[1] : fallbackFilename

  const blob = await response.blob()
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.appendChild(link)
  link.click()
  link.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)

  return {
    filename,
    generated: response.headers.get('X-Certificates-Generated'),
    skipped: response.headers.get('X-Certificates-Skipped'),
  }
}
