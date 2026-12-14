import { useRef, useState } from "react"

import { formatFileSize } from "../utils/display.js"
import { CONDITIONAL, formatDate, maskValue } from "./model.js"
import { Badge } from "./ui.jsx"

const ACCEPT = ".pdf,.jpg,.jpeg,.png,.webp,application/pdf,image/jpeg,image/png,image/webp"

export default function Checklist({ app, derived, upload, onReviewDoc, onOpenSection }) {
  const pickRef = useRef(null)
  const [open, setOpen] = useState({})
 
  return (
    <>
      <CompanyOverview app={app} derived={derived} />
      <UploadPanel app={app} derived={derived} upload={upload} />
      {upload.running || (app.scans?.length && !derived.hasView) ? <ScanProgress app={app} active={upload.running} /> : null}

      <input
        ref={pickRef}
        type="file"
        multiple
        accept={ACCEPT}
        className="hidden"
        onChange={(event) => {
          upload.onAdd(Array.from(event.target.files || []), "kyc")
          event.target.value = ""
        }}
      />

      {derived.checklist.map((group) => {
        const isOpen = open[group.id] !== false
        return (
          <div key={group.id} className="box" style={{ padding: 0 }}>
            <div
              style={{ padding: "10px 14px", cursor: "pointer", fontWeight: 500 }}
              onClick={() => setOpen((current) => ({ ...current, [group.id]: !isOpen }))}
            >
              {isOpen ? "▾" : "▸"} {group.title} <span className="mu sm">({group.items.length})</span>
            </div>
            {isOpen ? (
              <div className="tw">
                <table className="dt">
                  <thead>
                    <tr>
                      <th>Document</th>
                      <th>Type</th>
                      <th>Status</th>
                      <th>Pages</th>
                      <th>Extraction</th>
                      <th>Issues</th>
                      <th>Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {group.items.map((item) => (
                      <tr key={item.key}>
                        <td>{item.label}</td>
                        <td>{item.requirement}</td>
                        <td>
                          <Badge status={item.status} />
                        </td>
                        <td className="sm">{item.pages.length ? formatPages(item.pages) : "–"}</td>
                        <td>{item.extracted ? "Completed" : item.found ? (upload.running ? "Running" : "Not extracted") : "–"}</td>
                        <td>{item.issues || "–"}</td>
                        <td>
                          <ItemActions
                            item={item}
                            running={upload.running}
                            hasView={derived.hasView}
                            onUpload={() => pickRef.current?.click()}
                            onReview={() => onOpenSection(item.sections[0])}
                            onReviewDoc={onReviewDoc}
                          />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : null}
          </div>
        )
      })}
    </>
  )
}

function ItemActions({ item, running, hasView, onUpload, onReview, onReviewDoc }) {
  if (running) return null
  const actions = []
  if (item.status === "Not Applicable") {
    actions.push(
      <button key="na" onClick={() => onReviewDoc(item.key, { na: false }, `${item.label} marked applicable again`)}>
        Undo N/A
      </button>,
    )
  } else if (!item.found) {
    actions.push(
      <button key="up" onClick={onUpload}>
        Upload
      </button>,
    )
    if (item.requirement === CONDITIONAL && hasView) {
      actions.push(
        <button key="na" onClick={() => onReviewDoc(item.key, { na: true }, `${item.label} marked not applicable`)}>
          Not applicable
        </button>,
      )
    }
  } else {
    if (item.sections.length) {
      actions.push(
        <button key="rv" onClick={onReview}>
          Review
        </button>,
      )
    }
    if (item.extracted && !item.issues && !item.review?.verified) {
      actions.push(
        <button key="vf" onClick={() => onReviewDoc(item.key, { verified: true }, `${item.label} marked verified`)}>
          Mark verified
        </button>,
      )
    }
    if (item.review?.verified) {
      actions.push(
        <button key="uv" onClick={() => onReviewDoc(item.key, { verified: false }, `${item.label} verification withdrawn`)}>
          Undo verified
        </button>,
      )
    }
  }
  return <div className="row" style={{ gap: 6 }}>{actions}</div>
}

function CompanyOverview({ app, derived }) {
  const overview = derived.overview
  const show = (entry, label) => {
    if (!entry || entry.status === "Not captured") return <span className="mu">Not captured</span>
    if (entry.status === "Unresolved") return <span>{maskValue(label, entry.values[0]?.value)} <Badge status="Unresolved">under review</Badge></span>
    return maskValue(label, entry.finalValue)
  }
  const items = [
    ["CIN", derived.hasView ? show(overview.cin, "CIN") : app.cin || "—"],
    ["Company PAN", derived.hasView ? show(overview.pan, "PAN") : "—"],
    ["Date of incorporation", derived.hasView ? show(overview.doi, "doi") : "—"],
    ["Mailing address", derived.hasView ? show(overview.mailing, "mailing") : "—"],
    ["Nature of business", derived.hasView ? show(overview.nature, "nature") : "—"],
    ["GSTIN", derived.hasView ? show(overview.gstin, "GSTIN") : "—"],
    ["Directors identified (KYC holders)", overview.directors ?? "—"],
    ["Customer type", overview.customerType || "—"],
    ["Application date", formatDate(app.createdAt)],
    ["Assigned to", app.assignedTo || "—"],
  ]
  return (
    <div className="box">
      <h3>Company overview</h3>
      <div className="kv">
        {items.map(([label, value]) => (
          <div key={label}>
            <span>{label}</span>
            {value}
          </div>
        ))}
      </div>
      {!derived.hasView ? <p className="mu sm" style={{ margin: "10px 0 0" }}>Values are filled from the documents after verification.</p> : null}
    </div>
  )
}

function UploadPanel({ app, derived, upload }) {
  const inputRef = useRef(null)
  const [dragging, setDragging] = useState(false)
  const { staged, plan, running, busyElsewhere } = upload
  const lastRun = app.run || {}

  return (
    <div
      className={`box drop ${dragging ? "on" : ""}`}
      onDragOver={(event) => {
        event.preventDefault()
        setDragging(true)
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={(event) => {
        event.preventDefault()
        setDragging(false)
        upload.onAdd(Array.from(event.dataTransfer.files || []))
      }}
    >
      <b>Upload documents</b>
      <div className="row" style={{ justifyContent: "center", marginTop: 8 }}>
        <button disabled={running} onClick={() => inputRef.current?.click()}>
          Choose files
        </button>
        {!staged.length && app.files?.length && !running ? (
          <button onClick={upload.onReuse}>Re-use previous files ({app.files.length})</button>
        ) : null}
        <input
          ref={inputRef}
          type="file"
          multiple
          accept={ACCEPT}
          className="hidden"
          onChange={(event) => {
            upload.onAdd(Array.from(event.target.files || []))
            event.target.value = ""
          }}
        />
      </div>

      {staged.length ? (
        <div style={{ textAlign: "left", marginTop: 10 }}>
          <div className="tw">
            <table className="dt">
              <thead>
                <tr>
                  <th>File</th>
                  <th>Size</th>
                  {staged.length > 1 ? <th>Onboarding form</th> : null}
                  <th />
                </tr>
              </thead>
              <tbody>
                {staged.map((item) => (
                  <tr key={item.id}>
                    <td>{item.file.name}</td>
                    <td>{formatFileSize(item.file.size)}</td>
                    {staged.length > 1 ? (
                      <td>
                        <input
                          type="radio"
                          name={`form-${app.id}`}
                          checked={plan?.form === item}
                          onChange={() => upload.onRole(item.id)}
                          aria-label={`Use ${item.file.name} as the onboarding form`}
                        />
                      </td>
                    ) : null}
                    <td>
                      <button disabled={running} onClick={() => upload.onRemove(item.id)}>
                        Remove
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {plan ? <p className="sm mu" style={{ margin: "8px 0 0" }}>{plan.label}</p> : null}
        </div>
      ) : null}

      <div className="row" style={{ justifyContent: "center", marginTop: 10 }}>
        <button className="p" disabled={!plan || running || busyElsewhere} onClick={upload.onRun}>
          {running ? (plan?.mode === "image" ? "Extracting…" : "Verifying…") : derived.hasView ? "Run verification again" : "Run verification"}
        </button>
        {running ? (
          <button className="danger" onClick={upload.onStop}>
            Stop
          </button>
        ) : null}
      </div>
      {busyElsewhere && !running ? (
        <p className="sm mu" style={{ margin: "8px 0 0" }}>Another application is being verified. Start this one when it finishes.</p>
      ) : null}
      {derived.hasView && staged.length && !running ? (
        <p className="sm mu" style={{ margin: "8px 0 0" }}>
          Running again replaces the current results; review decisions and corrections for the old results are cleared (the audit log keeps them).
        </p>
      ) : null}
      {(lastRun.state === "failed" || lastRun.state === "stopped") && lastRun.error ? (
        <div className={`banner ${lastRun.state === "stopped" ? "warn" : ""}`} style={{ marginTop: 10, marginBottom: 0, textAlign: "left" }}>
          {lastRun.error}
        </div>
      ) : null}
    </div>
  )
}

function ScanProgress({ app, active }) {
  const items = app.scans || []
  return (
    <div className="box scan">
      {active ? <div className="scan-line" aria-hidden="true" /> : null}
      <h3>
        {active ? (app.phase === "extract" ? "Extracting fields" : "Classifying document headers") : "Documents found in the upload"}
      </h3>
      <p className="mu sm" style={{ marginTop: 0 }}>
        {active ? "Each page title is read first, then fields are extracted section by section." : "Extraction status from the last run."}
      </p>
      {!items.length ? (
        <p className="sm">Reading the upload…</p>
      ) : (
        <div className="tw">
          <table className="dt">
            <tbody>
              {items.map((item) => (
                <tr key={item.key ?? item.index}>
                  <td>{item.name}</td>
                  <td className="sm mu">{item.pages?.length ? `Pages ${formatPages(item.pages)}` : ""}</td>
                  <td>
                    <Badge status={item.done ? "Extraction Completed" : item.found ? "OCR Processing" : active ? "Scanning" : "Not Uploaded"}>
                      {item.done ? "Extracted" : item.found ? "Identified" : active ? "Waiting" : "Not in upload"}
                    </Badge>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

function formatPages(pages) {
  if (pages.length <= 6) return pages.join(", ")
  return `${pages.slice(0, 5).join(", ")}… (${pages.length})`
}
