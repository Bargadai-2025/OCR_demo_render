import { useEffect, useMemo, useState } from "react"

import ChromeOverlays from "./ChromeOverlays.jsx"
import Stage from "./Stage.jsx"

async function copyText(text) {
  if (navigator.clipboard?.writeText) {
    await navigator.clipboard.writeText(text)
    return
  }
  const area = document.createElement("textarea")
  area.value = text
  area.style.position = "fixed"
  area.style.left = "-9999px"
  document.body.appendChild(area)
  area.select()
  document.execCommand("copy")
  document.body.removeChild(area)
}

function cloneJson(value) {
  if (value == null) return null
  try {
    return JSON.parse(JSON.stringify(value))
  } catch {
    return value
  }
}

function payloadForApp(app) {
  if (!app) return { kind: null, data: null }
  if (app.result) return { kind: "verification", data: cloneJson(app.result) }
  if (app.extract) return { kind: "extraction", data: cloneJson(app.extract) }
  return { kind: null, data: null }
}

export default function RawOcrScreen({ apps, currentAppId, onSelectApp, onBack, chrome }) {
  const [appId, setAppId] = useState(currentAppId || apps[0]?.id || "")
  const [copied, setCopied] = useState(false)

  useEffect(() => {
    if (appId) return
    const withPayload = apps.find((row) => row.result || row.extract)
    const next = currentAppId || withPayload?.id || apps[0]?.id
    if (next) setAppId(next)
  }, [appId, apps, currentAppId])

  const app = useMemo(() => apps.find((item) => item.id === appId), [apps, appId])
  const { kind, data } = useMemo(() => payloadForApp(app), [app])
  const text = useMemo(() => (data ? JSON.stringify(data, null, 2) : ""), [data])

  function select(id) {
    setAppId(id)
    onSelectApp?.(id)
  }

  async function handleCopy() {
    if (!text) return
    await copyText(text)
    setCopied(true)
    window.setTimeout(() => setCopied(false), 2000)
  }

  function handleDownload() {
    if (!text || !app) return
    const blob = new Blob([text], { type: "application/json" })
    const url = URL.createObjectURL(blob)
    const link = document.createElement("a")
    link.href = url
    link.download = `${app.id}-${kind || "ocr"}-raw.json`
    link.click()
    URL.revokeObjectURL(url)
  }

  return (
    <div className="co-raw-page">
      <div className="co-raw-header-clip">
        <Stage bg="/company/1.svg">
          <ChromeOverlays {...chrome} />
        </Stage>
      </div>
      <div className="co-raw-toolbar">
        <button type="button" className="co-raw-back" onClick={onBack}>
          ← Back to upload
        </button>
        <label className="co-raw-case">
          Case
          <select value={appId} onChange={(event) => select(event.target.value)} aria-label="Select application">
            {!apps.length ? <option value="">No applications</option> : null}
            {apps.map((row) => (
              <option key={row.id} value={row.id}>
                {row.id} — {row.company || "Untitled"}
              </option>
            ))}
          </select>
        </label>
        <span className="co-raw-meta">
          {kind ? (
            <>
              <b>{kind}</b> payload · {app?.run?.state || "idle"}
            </>
          ) : (
            "No OCR result on this case yet — run verification first."
          )}
        </span>
        <h1 className="co-raw-title">Raw structured OCR output</h1>
        <p className="co-raw-note">
          Backend <code>result</code> or <code>extract</code> JSON as returned after the last successful run (unmodified).
        </p>
        <div className="co-raw-actions">
          <button type="button" className="co-raw-btn" disabled={!text} onClick={handleCopy}>
            {copied ? "Copied" : "Copy JSON"}
          </button>
          <button type="button" className="co-raw-btn" disabled={!text} onClick={handleDownload}>
            Download .json
          </button>
        </div>
      </div>
      <pre className="co-raw-pre" aria-label="Raw OCR JSON">
        {text || "{\n  \n}"}
      </pre>
    </div>
  )
}