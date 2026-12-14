import { errorText, notifyAuthExpired } from "./auth.js"

/**
 * Saved "Reviewed" marks for the Consistency Check. Small JSON calls only: no document is uploaded
 * or read, so marking a field reviewed does not touch extraction.
 */

async function call(url, options = {}) {
  const response = await fetch(url, { credentials: "same-origin", ...options })
  if (response.status === 401) notifyAuthExpired()
  if (!response.ok) throw new Error(await errorText(response, "The review could not be saved."))
  return response.json()
}

export async function fetchReviews(caseId) {
  const payload = await call(`/api/consistency-reviews?case_id=${encodeURIComponent(caseId)}`)
  return payload.reviews || []
}

export async function saveReview(review) {
  const payload = await call("/api/consistency-reviews", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(review),
  })
  return payload.review
}

export async function clearReview({ caseId, tab, subject, field }) {
  const query = new URLSearchParams({ case_id: caseId, tab, subject, field })
  await call(`/api/consistency-reviews?${query.toString()}`, { method: "DELETE" })
}
