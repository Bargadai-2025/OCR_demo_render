import { useState } from "react"

import { clickable } from "./a11y.js"
import { OPEN_STATES, SEVERITIES, formatDateTime } from "./model.js"
import { Badge } from "./ui.jsx"

const ACTIONS = [
  ["Resolved", "Mark resolved"],
  ["Accepted variation", "Accept variation"],
  ["Re-upload requested", "Request re-upload"],
  ["Escalated", "Escalate"],
]

/** items: [{ discrepancy, app }] so the same list serves one application or all of them. */
export default function DiscrepancyList({ items, onAction, onRemark, onOpenApp, emptyText }) {
  const [severity, setSeverity] = useState("")
  const [state, setState] = useState("open")
  const shown = items.filter(({ discrepancy }) => {
    if (severity && discrepancy.severity !== severity) return false
    if (state === "open") return OPEN_STATES.has(discrepancy.status)
    if (state === "closed") return !OPEN_STATES.has(discrepancy.status)
    return true
  })

  return (
    <>
      <div className="row" style={{ marginBottom: 10 }}>
        <select value={severity} onChange={(event) => setSeverity(event.target.value)} aria-label="Severity">
          <option value="">All severities</option>
          {SEVERITIES.map((option) => (
            <option key={option}>{option}</option>
          ))}
        </select>
        <select value={state} onChange={(event) => setState(event.target.value)} aria-label="Status">
          <option value="open">Unresolved</option>
          <option value="closed">Resolved / accepted</option>
          <option value="all">All</option>
        </select>
        <span className="mu sm">{shown.length} shown</span>
      </div>
      {!shown.length ? <div className="box mu">{emptyText || "No discrepancies match these filters."}</div> : null}
      {shown.map(({ discrepancy: item, app }) => (
        <div key={`${app.id}-${item.id}`} className="box">
          <div className="row">
            <b>
              {item.ref} · {item.field}
            </b>
            <Badge status={item.severity} />
            <Badge status={item.status} />
            <span className="mu sm">
              {item.type} · {item.origin}
              {item.score != null ? ` · match ${item.score}%` : ""}
            </span>
            {onOpenApp ? (
              <a className="link sm" {...clickable(() => onOpenApp(app.id))}>
                {app.id}
              </a>
            ) : null}
          </div>
          <div className="split" style={{ margin: "8px 0" }}>
            <div>
              <span className="mu sm">{item.d1}</span>
              <br />
              <span style={{ whiteSpace: "pre-wrap", wordBreak: "break-word" }}>{item.v1}</span>
            </div>
            <div>
              <span className="mu sm">{item.d2}</span>
              <br />
              <span style={{ whiteSpace: "pre-wrap", wordBreak: "break-word" }}>{item.v2}</span>
            </div>
          </div>
          <div className="sm">
            <b>Recommended:</b> {item.action}
          </div>
          {item.remarks.map((remark, index) => (
            <div key={index} className="sm mu">
              {remark.kind === "reason" ? "Reason" : "Remark"} ({remark.user}, {formatDateTime(remark.at)}): {remark.text}
            </div>
          ))}
          <div className="row" style={{ marginTop: 8 }}>
            {ACTIONS.filter(([status]) => status !== item.status).map(([status, label]) => (
              <button
                key={status}
                onClick={() => {
                  if (status === "Accepted variation") {
                    const reason = window.prompt("Reason and supporting evidence (required)")
                    if (!reason?.trim()) return
                    onAction(app, item, status, reason.trim())
                    return
                  }
                  onAction(app, item, status)
                }}
              >
                {label}
              </button>
            ))}
            {item.status !== "Open" ? <button onClick={() => onAction(app, item, "Open")}>Reopen</button> : null}
            <button
              onClick={() => {
                const remark = window.prompt("Remark")
                if (remark?.trim()) onRemark(app, item, remark.trim())
              }}
            >
              Add remark
            </button>
          </div>
        </div>
      ))}
    </>
  )
}
