import { useCallback, useEffect, useMemo, useState } from "react"

import ConsistencyScreen from "../company/ConsistencyScreen.jsx"
import { derive } from "../dashboard/model.js"
import { getSavedRecord, savedRecordFileUrl, updateSavedRecord } from "../services/savedRecords.js"
import { editGridCell, recordToApp } from "./gridEdit.js"

export default function AdminRecordPage({ recordId, onBack, notify }) {
  const [record, setRecord] = useState(null)
  const [working, setWorking] = useState(null)
  const [dirty, setDirty] = useState(false)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")

  const load = useCallback(() => {
    setLoading(true)
    getSavedRecord(recordId)
      .then((item) => {
        setRecord(item)
        setWorking(item.extracted_json)
        setDirty(false)
        setError("")
      })
      .catch((caught) => setError(caught?.message || "Could not load the record."))
      .finally(() => setLoading(false))
  }, [recordId])

  useEffect(() => {
    load()
  }, [load])

  const app = useMemo(() => (record && working ? recordToApp(record, working) : null), [record, working])
  const derived = useMemo(() => (app ? derive(app) : null), [app])

  function patchNotFound(patch) {
    const outcome = editGridCell(working, record, patch)
    if (!outcome.ok) {
      notify?.(outcome.message, "error")
      return
    }
    setWorking(outcome.json)
    setDirty(true)
    notify?.("Value updated. Click Save draft or Save & publish to store it.", "info")
  }

  async function save(publish) {
    if (!record || !working) return
    setBusy(true)
    try {
      const updated = await updateSavedRecord(record.id, {
        extractedJson: working,
        companyName: record.company_name,
        publish,
      })
      setRecord({ ...record, ...updated, extracted_json: working })
      setDirty(false)
      notify?.(
        publish
          ? `Saved and published. "${record.document_name}" is now available for operator uploads.`
          : `Draft saved. "${record.document_name}" is not yet visible to operators.`,
        "success",
      )
    } catch (caught) {
      notify?.(caught?.message || "Could not save. Your changes are still on this page.", "error")
    } finally {
      setBusy(false)
    }
  }

  if (loading) return <p className="mu">Loading record…</p>
  if (error) return <p role="alert" style={{ color: "var(--er)" }}>{error}</p>
  if (!record || !app) return null

  return (
    <div>
      <div className="row" style={{ justifyContent: "space-between", marginBottom: 16 }}>
        <button
          type="button"
          onClick={() => {
            if (dirty && !window.confirm("Leave without saving your changes?")) return
            onBack()
          }}
        >
          ← Back to list
        </button>
        <div className="row" style={{ gap: 8 }}>
          {dirty ? <span className="sm">Unsaved changes</span> : null}
          <button type="button" disabled={busy || !dirty} onClick={() => save(false)}>
            {busy ? "Saving…" : "Save draft"}
          </button>
          <button type="button" className="p" disabled={busy || (!dirty && record.status === "published")} onClick={() => save(true)}>
            {busy ? "Saving…" : "Save & publish"}
          </button>
        </div>
      </div>
      <h2 style={{ marginTop: 0 }}>{record.company_name || record.document_name}</h2>
      <p className="sm mu">
        Packet: <b>{record.document_name}</b> · CIN: {record.cin && record.cin !== "-" ? record.cin : "—"} · Status:{" "}
        <b>{record.status}</b>
      </p>
      <div className="admin-record-layout">
        <div className="admin-record-preview">
          <iframe title="Packet preview" src={savedRecordFileUrl(record.id)} />
        </div>
        <div>
          <h3>Consistency Check</h3>
          <p className="sm mu">You can edit any cell except Not Applicable. Your changes are kept exactly as typed; click Save draft or Save & publish to store them.</p>
          <ConsistencyScreen app={app} derived={derived} shellless adminEditNotFound onPatchNotFound={patchNotFound} />
        </div>
      </div>
    </div>
  )
}
