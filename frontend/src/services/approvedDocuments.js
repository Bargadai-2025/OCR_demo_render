import { errorText, notifyAuthExpired } from "./auth.js"

async function request(url, options = {}) {
  let response
  try {
    response = await fetch(url, { credentials: "same-origin", ...options })
  } catch (caught) {
    if (caught?.name === "AbortError") throw caught
    throw new Error("The document service is not reachable.")
  }
  if (response.status === 401) notifyAuthExpired()
  return response
}

export async function listApprovedDocuments() {
  const response = await request("/api/approved-documents")
  if (!response.ok) throw new Error(await errorText(response, "Could not load saved documents."))
  return (await response.json()).documents || []
}

export async function getApprovedDocument(id) {
  const response = await request(`/api/approved-documents/${id}`)
  if (!response.ok) throw new Error(await errorText(response, "Could not load the saved document."))
  return (await response.json()).document
}

export async function deleteApprovedDocument(id) {
  const response = await request(`/api/approved-documents/${id}`, { method: "DELETE" })
  if (!response.ok) throw new Error(await errorText(response, "Could not delete the saved document."))
  return (await response.json()).deleted
}

export function approvedDocumentFileUrl(id) {
  return `/api/approved-documents/${id}/file`
}

/** Looks up an Admin-approved result for this upload. The backend never runs extraction here. */
export async function matchApprovedDocument(file, cin, signal) {
  const body = new FormData()
  body.append("file", file, file.name)
  body.append("cin", cin || "")
  const response = await request("/api/approved-documents/match", { method: "POST", body, signal })
  if (!response.ok) throw new Error(await errorText(response, "Could not check approved documents."))
  return response.json()
}
