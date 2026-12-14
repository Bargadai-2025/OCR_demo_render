import { notifyAuthExpired } from "./auth.js"

export async function fetchHealth() {
  const response = await fetch("/api/health")
  const payload = await response.json()
  return { ok: response.ok, ...payload }
}

export async function fetchFormTemplates() {
  const response = await fetch("/api/form-templates")
  if (!response.ok) throw new Error(await readError(response))
  const payload = await response.json()
  return payload.templates || []
}

export async function fetchDocumentReferences() {
  const response = await fetch("/api/document-references")
  if (!response.ok) throw new Error(await readError(response))
  const payload = await response.json()
  return payload.references || []
}

export async function verifyPacket(file, onEvent, signal) {
  const body = new FormData()
  body.append("packet", file)
  return readVerificationStream(body, onEvent, signal)
}

export async function verifyDocuments(formFile, kycFiles, onEvent, signal) {
  const body = new FormData()
  body.append("form", formFile)
  kycFiles.forEach((file) => body.append("kyc_documents", file))
  return readVerificationStream(body, onEvent, signal)
}

export async function extractImage(file, signal) {
  const body = new FormData()
  body.append("file", file)
  let response
  try {
    response = await fetch("/api/extract", { method: "POST", body, signal })
  } catch (caught) {
    if (caught?.name === "AbortError") throw caught
    throw new Error(caught?.message || "Extraction failed.")
  }
  if (!response.ok) {
    throw new Error(await readError(response))
  }
  return response.json()
}

async function readVerificationStream(body, onEvent, signal) {
  let response
  try {
    response = await fetch("/api/verify", {
      method: "POST",
      headers: { Accept: "application/x-ndjson" },
      body,
      signal,
    })
  } catch (caught) {
    if (caught?.name === "AbortError") throw caught
    throw new Error(connectionFailureMessage(caught))
  }

  if (!response.ok) {
    throw new Error(await readError(response))
  }

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ""
  let result = null

  while (true) {
    const { value, done } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    const lines = buffer.split("\n")
    buffer = lines.pop() || ""
    for (const line of lines) {
      const event = parseEvent(line)
      if (!event) continue
      if (event.event === "heartbeat") continue
      onEvent(event)
      if (event.event === "completed") result = event.result
      if (event.event === "error") throw new Error(event.detail || "Verification failed.")
    }
  }

  const last = parseEvent(buffer)
  if (last) {
    if (last.event !== "heartbeat") {
      onEvent(last)
    }
    if (last.event === "completed") result = last.result
    if (last.event === "error") throw new Error(last.detail || "Verification failed.")
  }
  if (!result) throw new Error("Verification ended without a result.")
  return result
}

function parseEvent(line) {
  const trimmed = line.trim()
  if (!trimmed) return null
  return JSON.parse(trimmed)
}

function connectionFailureMessage(caught) {
  if (caught instanceof TypeError) {
    return (
      "The connection was lost before verification finished. This often happens when a proxy or " +
      "network closes a long-running request. Try again, or ask operations to raise proxy read timeouts " +
      "for /api/verify."
    )
  }
  return caught?.message || "Verification failed."
}

async function readError(response) {
  if (response.status === 401) notifyAuthExpired()
  try {
    const payload = await response.json()
    if (typeof payload.detail === "string") return payload.detail
  } catch {
    // The body was not JSON.
  }
  return "Verification failed."
}
