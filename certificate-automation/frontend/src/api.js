export const API_BASE = (import.meta.env.VITE_API_BASE ?? "").replace(/\/+$/, "");

export function apiUrl(path) {
  return `${API_BASE}${path}`;
}

export async function apiFetch(path, options = {}) {
  const response = await fetch(apiUrl(path), {
    credentials: "include",
    ...options,
  });
  const contentType = response.headers.get("content-type") || "";
  const data = contentType.includes("application/json")
    ? await response.json()
    : null;

  if (!response.ok) {
    if (response.status === 401) {
      throw new Error(data?.error || "Your session has expired. Please sign in again through the College Portal.");
    }
    if (response.status === 404 && !data?.error) {
      throw new Error("Certificate API endpoint not found (404). Open the portal via the unified gateway (http://127.0.0.1:8080 locally or your Render gateway URL).");
    }
    if (response.status === 413) {
      throw new Error(data?.error || "The uploaded Excel file is too large.");
    }
    throw new Error(data?.error || `Request failed (${response.status})`);
  }
  return data;
}

export async function downloadBlob(path, options = {}, fallbackFilename = "download") {
  const response = await fetch(apiUrl(path), {
    credentials: "include",
    ...options,
  });
  if (!response.ok) {
    const contentType = response.headers.get("content-type") || "";
    const data = contentType.includes("application/json")
      ? await response.json()
      : null;
    throw new Error(data?.error || `Download failed (${response.status})`);
  }

  const blob = await response.blob();
  const disposition = response.headers.get("Content-Disposition") || "";
  const matched = disposition.match(/filename="?([^";]+)"?/i);
  const filename = matched?.[1] || fallbackFilename;

  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);

  return {
    filename,
    headers: response.headers,
  };
}
