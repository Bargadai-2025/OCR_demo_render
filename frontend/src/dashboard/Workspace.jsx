import { useEffect, useState } from "react"

import CrossDataConsistencyGrid from "../components/CrossDataConsistencyGrid.jsx"
import { formatDuration } from "../utils/display.js"
import Checklist from "./Checklist.jsx"
import CrossTab from "./CrossTab.jsx"
import DiscrepancyList from "./DiscrepancyList.jsx"
import ViewerTab from "./ViewerTab.jsx"
import { clickable } from "./a11y.js"
import { MODE_LABELS, companyName, derive, formatDateTime, maskValue } from "./model.js"
import { loadFiles } from "./store.js"
import { Badge, Metrics } from "./ui.jsx"

const TABS = ["Checklist", "Document viewer", "Cross-document verification", "Discrepancies", "Master data", "Summary", "Audit log"]

export default function Workspace({ app, tab, onTab, onBack, upload, actions }) {
  const derived = derive(app)
  const [docIndex, setDocIndex] = useState(0)
  const localFiles = useLocalFiles(app.id, app.run?.finishedAt)

  return (
    <>
      <div className="row" style={{ justifyContent: "space-between" }}>
        <div>
          <a className="mu sm link" {...clickable(onBack)}>
            ← All applications
          </a>
          <h2 style={{ margin: "4px 0" }}>
            {companyName(app)} <Badge status={derived.status} />
          </h2>
          <div className="mu sm">
            {app.id}
            {derived.overview.customerType ? ` · ${capitalize(derived.overview.customerType)}` : ""}
            {app.mode ? ` · ${MODE_LABELS[app.mode]}` : ""} · Utkarsh Small Finance Bank
          </div>
        </div>
      </div>
      <div className="tabs" style={{ marginTop: 12 }}>
        {TABS.map((name) => (
          <a key={name} className={tab === name ? "on" : ""} {...clickable(() => onTab(name))}>
            {name}
            {name === "Discrepancies" && derived.open.length ? ` (${derived.open.length})` : ""}
          </a>
        ))}
      </div>

      {tab === "Checklist" ? (
        <Checklist
          app={app}
          derived={derived}
          upload={upload}
          onReviewDoc={actions.reviewDocument}
          onOpenSection={(index) => {
            setDocIndex(index ?? 0)
            onTab("Document viewer")
          }}
        />
      ) : null}
      {tab === "Document viewer" ? (
        <ViewerTab
          app={app}
          derived={derived}
          docIndex={docIndex}
          onDocIndex={setDocIndex}
          localFiles={localFiles}
          onCorrect={actions.correct}
        />
      ) : null}
      {tab === "Cross-document verification" ? <CrossTab app={app} derived={derived} /> : null}
      {tab === "Discrepancies" ? (
        derived.hasView ? (
          <DiscrepancyList
            items={derived.discrepancies.map((discrepancy) => ({ discrepancy, app }))}
            onAction={actions.discrepancy}
            onRemark={actions.remark}
            emptyText={derived.discrepancies.length ? undefined : "The backend raised no discrepancies for this application."}
          />
        ) : (
          <div className="box mu">Run verification to see discrepancies.</div>
        )
      ) : null}
      {tab === "Master data" ? <MasterData app={app} derived={derived} /> : null}
      {tab === "Summary" ? <Summary app={app} derived={derived} onSubmit={actions.submit} onWithdraw={actions.withdraw} /> : null}
      {tab === "Audit log" ? <AuditLog app={app} /> : null}
    </>
  )
}

function useLocalFiles(appId, version) {
  const [files, setFiles] = useState([])
  useEffect(() => {
    let active = true
    let urls = []
    loadFiles(appId)
      .then((stored) => {
        if (!active) return
        urls = stored.map((item) => ({ name: item.name, role: item.role, url: URL.createObjectURL(item.file) }))
        setFiles(urls)
      })
      .catch(() => setFiles([]))
    return () => {
      active = false
      urls.forEach((item) => URL.revokeObjectURL(item.url))
    }
  }, [appId, version])
  return files
}

function MasterData({ app, derived }) {
  const [reveal, setReveal] = useState(false)
  if (!derived.hasView) return <div className="box mu">Run verification to build the master data record.</div>
  const rows = derived.master.rows
  return (
    <>
      <div className="box">
        <div className="row" style={{ justifyContent: "space-between", marginBottom: 8 }}>
          <h3 style={{ margin: 0 }}>Consolidated customer record</h3>
          <label className="sm row" style={{ gap: 6 }}>
            <input type="checkbox" checked={reveal} onChange={(event) => setReveal(event.target.checked)} /> Show unmasked PAN / Aadhaar
          </label>
        </div>
        <div className="tw">
          <table className="dt">
            <thead>
              <tr>
                <th>Section</th>
                <th>Field</th>
                <th>Final value</th>
                <th>Source</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => {
                const mask = (value) => (reveal ? value : maskValue(row.field, value))
                return (
                  <tr key={`${row.section}-${row.field}`} className={row.status === "Unresolved" ? "bad" : ""}>
                    <td>{row.section}</td>
                    <td>{row.field}</td>
                    <td className="wrap">
                      {row.status === "Unresolved" ? (
                        row.values.map((item, index) => (
                          <div key={index}>
                            {mask(item.value)} <span className="mu sm">({item.source})</span>
                          </div>
                        ))
                      ) : row.status === "Not captured" ? (
                        <span className="mu">—</span>
                      ) : (
                        mask(row.finalValue)
                      )}
                    </td>
                    <td className="sm">{row.values.map((item) => item.source).join(", ") || "—"}</td>
                    <td>
                      <Badge status={row.status} />
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
        <p className="mu sm" style={{ marginBottom: 0 }}>
          Conflicting values are shown side by side and never auto-selected. Corrections made in Document viewer are included.
          {Object.keys(app.review?.corrections || {}).length
            ? ` ${Object.keys(app.review.corrections).length} manual correction(s) applied.`
            : ""}
        </p>
      </div>
      <div className="box">
        <h3>Cross Data Consistency matrix</h3>
        <CrossDataConsistencyGrid validationView={derived.view} structured={app.result?.structured_onboarding} showPageCards={false} showChecks={false} />
      </div>
    </>
  )
}

function Summary({ app, derived, onSubmit, onWithdraw }) {
  const [showJson, setShowJson] = useState(false)
  const [copied, setCopied] = useState(false)
  if (!derived.hasView) return <div className="box mu">Run verification to see the summary.</div>
  const extracted = derived.applicable.filter((item) => item.extracted)
  const awaiting = extracted.filter((item) => item.status !== "Verified")
  const payload = app.result || app.extract
  const json = showJson ? JSON.stringify(payload, null, 2) : ""
  const blockers = []
  if (derived.missingMandatory.length) blockers.push(`Missing mandatory documents: ${derived.missingMandatory.map((item) => item.label).join(", ")}`)
  if (derived.open.length) blockers.push(`${derived.open.length} unresolved discrepanc${derived.open.length === 1 ? "y" : "ies"}`)

  return (
    <>
      <Metrics
        items={[
          ["Applicable documents", derived.applicable.length],
          ["Submitted", derived.submitted.length],
          ["Missing", derived.applicable.length - derived.submitted.length],
          ["Extracted", extracted.length],
          ["Awaiting manual verification", awaiting.length],
          ["Checks performed", derived.checks.performed],
          ["Passed", derived.checks.passed],
          ["Failed", derived.checks.failed],
          ["Not comparable", derived.checks.notComparable],
          ["Unresolved discrepancies", derived.open.length],
        ]}
      />
      <div className="box">
        <div className="row">
          <span>
            <b>Status:</b> <Badge status={derived.status} />
          </span>
          {app.result ? (
            <span>
              <b>Backend result:</b> <Badge status={app.result.overall_status} />
            </span>
          ) : null}
          {app.result?.duration_ms != null ? <span className="mu sm">Processing time {formatDuration(app.result.duration_ms)}</span> : null}
          {derived.unclassified.length ? <span className="mu sm">{derived.unclassified.length} unclassified section(s)</span> : null}
        </div>
        <p className="mu sm">
          Passing automated checks never approves an application. Final approval stays with the authorised bank employee.
        </p>
        {app.submitted ? (
          <div className="row">
            <span className="sm">
              Submitted for supervisor approval by {app.submitted.by} on {formatDateTime(app.submitted.at)}.
            </span>
            <button onClick={onWithdraw}>Withdraw submission</button>
          </div>
        ) : (
          <>
            {blockers.length ? (
              <ul className="sm" style={{ margin: "0 0 10px", paddingLeft: 18 }}>
                {blockers.map((text) => (
                  <li key={text}>{text}</li>
                ))}
              </ul>
            ) : null}
            <button className="p" onClick={() => onSubmit(blockers)}>
              Submit for supervisor approval
            </button>
          </>
        )}
      </div>
      <div className="box">
        <div className="row">
          <h3 style={{ margin: 0 }}>Technical result</h3>
          <button onClick={() => setShowJson((value) => !value)}>{showJson ? "Hide JSON" : "Show JSON"}</button>
          {showJson ? (
            <button
              onClick={() => {
                navigator.clipboard?.writeText(json).then(() => {
                  setCopied(true)
                  window.setTimeout(() => setCopied(false), 2000)
                })
              }}
            >
              {copied ? "Copied" : "Copy JSON"}
            </button>
          ) : null}
        </div>
        {showJson ? <pre className="json">{json}</pre> : <p className="mu sm" style={{ marginBottom: 0 }}>Full backend response for this run.</p>}
      </div>
    </>
  )
}

function AuditLog({ app }) {
  const entries = (app.audit || []).slice().reverse()
  return (
    <div className="box tw">
      <table className="dt">
        <thead>
          <tr>
            <th>Time</th>
            <th>User</th>
            <th>Event</th>
          </tr>
        </thead>
        <tbody>
          {entries.map((entry, index) => (
            <tr key={index}>
              <td style={{ whiteSpace: "nowrap" }}>{formatDateTime(entry.at)}</td>
              <td>{entry.user}</td>
              <td className="wrap">{entry.event}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="mu sm" style={{ marginBottom: 0 }}>
        Review actions are recorded in this browser. The server separately logs each verification run without field values.
      </p>
    </div>
  )
}

function capitalize(text) {
  return String(text).replace(/^\w/, (letter) => letter.toUpperCase())
}
