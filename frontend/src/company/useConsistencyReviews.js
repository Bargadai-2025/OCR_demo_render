import { useCallback, useEffect, useRef, useState } from "react"

import { clearReview, fetchReviews, saveReview } from "../services/consistencyReviews.js"

/**
 * Reviewed marks for one case, keyed by the matrix row key (`tab|subject|field`).
 * Loading is in the background and never blocks the matrix. Marking is optimistic and rolled back if
 * the server rejects it, so the screen never shows a review that was not saved.
 */
export function useConsistencyReviews(caseId) {
  const [reviews, setReviews] = useState({})
  const [busy, setBusy] = useState({})
  const [error, setError] = useState("")
  const caseRef = useRef(caseId)
  caseRef.current = caseId

  useEffect(() => {
    let cancelled = false
    setReviews({})
    setError("")
    if (!caseId) return undefined
    fetchReviews(caseId)
      .then((list) => {
        if (cancelled) return
        const next = {}
        for (const item of list) {
          next[`${item.tab}|${item.subject}|${item.field}`] = {
            signature: item.signature,
            reviewedBy: item.reviewed_by,
            reviewedAt: item.reviewed_at,
          }
        }
        setReviews(next)
      })
      .catch(() => {
        if (!cancelled) setError("Saved reviews could not be loaded.")
      })
    return () => {
      cancelled = true
    }
  }, [caseId])

  const setBusyKey = (key, on) =>
    setBusy((state) => {
      const next = { ...state }
      if (on) next[key] = true
      else delete next[key]
      return next
    })

  const mark = useCallback(async (row) => {
    const id = caseRef.current
    if (!id || !row?.key) return
    const previous = reviews[row.key]
    setBusyKey(row.key, true)
    setError("")
    setReviews((state) => ({ ...state, [row.key]: { signature: row.signature, reviewedBy: "", reviewedAt: new Date().toISOString() } }))
    try {
      const saved = await saveReview({
        case_id: id,
        tab: row.tab,
        subject: row.subject,
        field: row.field,
        signature: row.signature,
        subject_label: row.ent,
        values: Object.entries(row.cells || {})
          .filter(([, cell]) => cell.v)
          .map(([document, cell]) => ({ document, value: cell.v, status: cell.s })),
      })
      setReviews((state) => ({
        ...state,
        [row.key]: { signature: saved.signature, reviewedBy: saved.reviewed_by, reviewedAt: saved.reviewed_at },
      }))
    } catch (caught) {
      setReviews((state) => {
        const next = { ...state }
        if (previous) next[row.key] = previous
        else delete next[row.key]
        return next
      })
      setError(caught?.message || "The review could not be saved.")
    } finally {
      setBusyKey(row.key, false)
    }
  }, [reviews])

  const clear = useCallback(async (row) => {
    const id = caseRef.current
    if (!id || !row?.key) return
    const previous = reviews[row.key]
    setBusyKey(row.key, true)
    setError("")
    setReviews((state) => {
      const next = { ...state }
      delete next[row.key]
      return next
    })
    try {
      await clearReview({ caseId: id, tab: row.tab, subject: row.subject, field: row.field })
    } catch (caught) {
      if (previous) setReviews((state) => ({ ...state, [row.key]: previous }))
      setError(caught?.message || "The review could not be removed.")
    } finally {
      setBusyKey(row.key, false)
    }
  }, [reviews])

  return { reviews, busy, error, mark, clear }
}
