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

export async function listSavedRecords() {
  const response = await request("/api/saved-records")
  if (!response.ok) throw new Error(await errorText(response, "Could not load saved records."))
  return (await response.json()).records || []
}

export async function getSavedRecord(id) {
  const response = await request(`/api/saved-records/${id}`)
  if (!response.ok) throw new Error(await errorText(response, "Could not load the saved record."))
  return (await response.json()).record
}

export function savedRecordFileUrl(id) {
  return `/api/saved-records/${id}/file`
}

export async function createDraftSavedRecord({ file, result, cin, companyName }) {
  const body = new FormData()
  body.append("file", file, file.name)
  body.append("extracted_json", new Blob([JSON.stringify(result)], { type: "application/json" }), "extracted.json")
  body.append("cin", cin || "")
  body.append("company_name", companyName || "")
  const response = await request("/api/saved-records/draft", { method: "POST", body })
  if (!response.ok) throw new Error(await errorText(response, "Could not save the draft record."))
  return (await response.json()).record
}

export async function updateSavedRecord(id, { extractedJson, companyName, publish }) {
  const response = await request(`/api/saved-records/${id}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      extracted_json: extractedJson,
      company_name: companyName,
      publish: Boolean(publish),
    }),
  })
  if (!response.ok) throw new Error(await errorText(response, "Could not save the record."))
  return (await response.json()).record
}