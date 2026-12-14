import { useEffect, useState } from "react"

import { fetchDocumentReferences, fetchFormTemplates } from "../services/api.js"
import { formatDuration } from "../utils/display.js"
import DiscrepancyList from "./DiscrepancyList.jsx"
import { clickable } from "./a11y.js"
import { CHECKLIST_GROUPS, companyName, derive } from "./model.js"
import { ApplicationsTable, Badge, Filters, Metrics, Progress } from "./ui.jsx"

export function Overview({ apps, query, onQuery, onOpen, onDelete }) {
  const [status, setStatus] = useState("")
  const all = apps.map((app) => [app, derive(app)])
  const count = (test) => all.filter(([app, derived]) => test(app, derived)).length
  return (
    <>
      <h2>Overview</h2>
      <Metrics
        items={[
          ["Total received", apps.length],
          ["Under processing", count((app) => app.run?.state === "processing")],
          ["Documents pending", count((_app, derived) => derived.status === "Awaiting documents" || derived.missingMandatory.length > 0)],
          ["With discrepancies", count((_app, derived) => derived.open.length > 0)],
          ["Ready for review", count((_app, derived) => derived.status === "Pending Review")],
          ["Submitted for approval", count((app) => Boolean(app.submitted))],
        ]}
      />
      <Filters query={query} onQuery={onQuery} status={status} onStatus={setStatus} />
      <ApplicationsTable
        apps={apps}
        query={query}
        status={status}
        onOpen={onOpen}
        onDelete={onDelete}
        empty={apps.length ? "No applications match." : "No applications yet. Create one from New Application."}
      />
    </>
  )
}

export function ApplicationsPage({ title, apps, query, onQuery, onOpen, filters = true, empty }) {
  const [status, setStatus] = useState("")
  return (
    <>
      <h2>{title}</h2>
      {filters ? <Filters query={query} onQuery={onQuery} status={status} onStatus={setStatus} /> : null}
      <ApplicationsTable apps={apps} query={filters ? query : ""} status={status} onOpen={onOpen} empty={empty} />
    </>
  )
}

export function NewApplication({ profile, onCreate }) {
  const [company, setCompany] = useState("")
  const [cin, setCin] = useState("")
  const [assignedTo, setAssignedTo] = useState(profile.name)
  const [error, setError] = useState("")

  function submit(event) {
    event.preventDefault()
    if (!company.trim()) {
      setError("Enter a company name.")
      return
    }
    onCreate({ company: company.trim(), cin: cin.trim(), assignedTo: assignedTo.trim() || profile.name })
  }

  return (
    <>
      <h2>New application</h2>
      <form className="box" onSubmit={submit}>
        <div className="row">
          <input placeholder="Company name" value={company} onChange={(event) => setCompany(event.target.value)} aria-label="Company name" />
          <input placeholder="CIN (optional)" value={cin} onChange={(event) => setCin(event.target.value)} aria-label="CIN" />
          <input placeholder="Assigned to" value={assignedTo} onChange={(event) => setAssignedTo(event.target.value)} aria-label="Assigned to" />
          <button className="p" type="submit">
            Create application
          </button>
        </div>
        {error ? <p className="sm" style={{ color: "var(--er)", marginBottom: 0 }}>{error}</p> : null}
        <p className="mu sm" style={{ marginBottom: 0 }}>
          After creating the application, upload the PDF packet (or the form plus separate KYC documents) on the Checklist tab.
        </p>
      </form>
    </>
  )
}

export function DiscrepanciesPage({ apps, onAction, onRemark, onOpen }) {
  const withResults = apps.filter((app) => derive(app).hasView)
  const items = withResults.flatMap((app) => derive(app).discrepancies.map((discrepancy) => ({ discrepancy, app })))
  const openTotal = withResults.reduce((sum, app) => sum + derive(app).open.length, 0)
  return (
    <>
      <h2>Discrepancies</h2>
      <p className="mu">
        {withResults.length
          ? `${openTotal} unresolved across ${withResults.length} verified application${withResults.length === 1 ? "" : "s"}.`
          : "No verified applications yet."}
      </p>
      {withResults.length ? (
        <div className="box tw" style={{ padding: 0 }}>
          <table className="dt">
            <thead>
              <tr>
                <th>Application</th>
                <th>Company</th>
                <th>Unresolved</th>
                <th>Critical</th>
                <th>High</th>
              </tr>
            </thead>
            <tbody>
              {withResults.map((app) => {
                const open = derive(app).open
                return (
                  <tr key={app.id} className="cl" {...clickable(() => onOpen(app.id, "Discrepancies"))}>
                    <td>{app.id}</td>
                    <td>{companyName(app)}</td>
                    <td>{open.length}</td>
                    <td>{open.filter((item) => item.severity === "Critical").length}</td>
                    <td>{open.filter((item) => item.severity === "High").length}</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      ) : null}
      <DiscrepancyList items={items} onAction={onAction} onRemark={onRemark} onOpenApp={(id) => onOpen(id, "Discrepancies")} />
    </>
  )
}

export function Reports({ apps }) {
  const [from, setFrom] = useState("")
  const [to, setTo] = useState("")
  const [assignee, setAssignee] = useState("")
  const assignees = [...new Set(apps.map((app) => app.assignedTo).filter(Boolean))]
  const scoped = apps.filter((app) => {
    const day = String(app.createdAt || "").slice(0, 10)
    if (from && day < from) return false
    if (to && day > to) return false
    if (assignee && app.assignedTo !== assignee) return false
    return true
  })
  const derivedList = scoped.map((app) => [app, derive(app)])
  const processed = derivedList.filter(([, derived]) => derived.hasView)
  const failedRuns = scoped.filter((app) => app.run?.state === "failed" && !derive(app).hasView).length
  const durations = processed.map(([app]) => app.result?.duration_ms).filter((value) => typeof value === "number")
  const avg = durations.length ? durations.reduce((sum, value) => sum + value, 0) / durations.length : null
  const corrected = processed.filter(([app]) => Object.keys(app.review?.corrections || {}).length > 0).length
  const pct = (part, whole) => (whole ? `${Math.round((part / whole) * 100)}%` : "—")

  const missingCounts = new Map()
  for (const [, derived] of processed) {
    for (const item of derived.applicable) {
      if (!item.found) missingCounts.set(item.label, (missingCounts.get(item.label) || 0) + 1)
    }
  }
  const missing = [...missingCounts.entries()].sort((left, right) => right[1] - left[1]).slice(0, 6)

  const typeCounts = new Map()
  for (const [, derived] of processed) {
    for (const item of derived.discrepancies) typeCounts.set(item.type, (typeCounts.get(item.type) || 0) + 1)
  }
  const types = [...typeCounts.entries()].sort((left, right) => right[1] - left[1])
  const maxType = Math.max(1, ...types.map(([, value]) => value))

  return (
    <>
      <h2>Reports &amp; analytics</h2>
      <div className="row" style={{ marginBottom: 12 }}>
        <label className="sm row" style={{ gap: 6 }}>
          From <input type="date" value={from} onChange={(event) => setFrom(event.target.value)} />
        </label>
        <label className="sm row" style={{ gap: 6 }}>
          To <input type="date" value={to} onChange={(event) => setTo(event.target.value)} />
        </label>
        <select value={assignee} onChange={(event) => setAssignee(event.target.value)} aria-label="Assigned to">
          <option value="">All employees</option>
          {assignees.map((name) => (
            <option key={name}>{name}</option>
          ))}
        </select>
      </div>
      <Metrics
        items={[
          ["Applications processed", processed.length],
          ["Avg processing time", avg == null ? "—" : formatDuration(avg)],
          ["Extraction success rate", pct(processed.length, processed.length + failedRuns)],
          ["Applications with manual corrections", pct(corrected, processed.length)],
          ["Pending with operations", derivedList.filter(([app, derived]) => derived.hasView && !app.submitted).length],
          [
            "Pending re-submission",
            derivedList.filter(([, derived]) => derived.open.some((item) => item.status === "Re-upload requested")).length,
          ],
        ]}
      />
      <div className="split">
        <div className="box">
          <h3>Most frequently missing</h3>
          {missing.length ? (
            missing.map(([label, value]) => (
              <div key={label} className="sm" style={{ marginBottom: 6 }}>
                {label} <span className="mu">({value} of {processed.length})</span>
                <Progress pct={(value / processed.length) * 100} />
              </div>
            ))
          ) : (
            <p className="mu sm">No missing documents in the processed applications.</p>
          )}
        </div>
        <div className="box">
          <h3>Discrepancies by type</h3>
          {types.length ? (
            types.map(([label, value]) => (
              <div key={label} className="sm" style={{ marginBottom: 6 }}>
                {label} <span className="mu">({value})</span>
                <Progress pct={(value / maxType) * 100} />
              </div>
            ))
          ) : (
            <p className="mu sm">No discrepancies raised.</p>
          )}
        </div>
      </div>
      <p className="mu sm">Figures are computed from the verification results of applications stored in this browser.</p>
    </>
  )
}

export function Settings({ profile, onProfile, health, onRecheck, onClear, apps }) {
  const [name, setName] = useState(profile.name)
  const [role, setRole] = useState(profile.role)
  const [templates, setTemplates] = useState(null)
  const [references, setReferences] = useState(null)
  const [loadError, setLoadError] = useState("")

  useEffect(() => {
    fetchFormTemplates()
      .then(setTemplates)
      .catch((caught) => setLoadError(caught.message || "Could not load form templates."))
    fetchDocumentReferences()
      .then(setReferences)
      .catch((caught) => setLoadError(caught.message || "Could not load document references."))
  }, [])

  return (
    <>
      <h2>Settings</h2>
      <div className="box">
        <h3>Operator</h3>
        <div className="row">
          <input value={name} onChange={(event) => setName(event.target.value)} aria-label="Your name" placeholder="Your name" />
          <select value={role} onChange={(event) => setRole(event.target.value)} aria-label="Role">
            {["Operations Employee", "Supervisor", "Administrator"].map((option) => (
              <option key={option}>{option}</option>
            ))}
          </select>
          <button className="p" disabled={!name.trim()} onClick={() => onProfile({ name: name.trim(), role })}>
            Save
          </button>
        </div>
        <p className="mu sm" style={{ marginBottom: 0 }}>Used for assignments and the audit log in this browser.</p>
      </div>

      <div className="box">
        <div className="row" style={{ justifyContent: "space-between" }}>
          <h3 style={{ margin: 0 }}>Verification service</h3>
          <button onClick={onRecheck}>Check again</button>
        </div>
        {health ? (
          <div className="kv" style={{ marginTop: 10 }}>
            <div>
              <span>Status</span>
              <Badge status={health.ready ? "Ready" : "Not ready"} />
            </div>
            <div>
              <span>Inference provider</span>
              {health.inference_provider || "—"}
            </div>
            {health.ollama_model ? (
              <div>
                <span>Model</span>
                {health.ollama_model}
              </div>
            ) : null}
            {health.model_path ? (
              <div>
                <span>Model file</span>
                {health.model_path.split(/[\\/]/).pop()}
              </div>
            ) : null}
            {health.error ? (
              <div>
                <span>Problem</span>
                {health.error}
              </div>
            ) : null}
          </div>
        ) : (
          <p className="mu sm">Checking…</p>
        )}
      </div>

      <div className="box">
        <h3>Form templates and document references</h3>
        {loadError ? <p className="sm" style={{ color: "var(--er)" }}>{loadError}</p> : null}
        <div className="split">
          <div className="tw">
            <table className="dt">
              <thead>
                <tr>
                  <th>Form template</th>
                  <th>Pages</th>
                </tr>
              </thead>
              <tbody>
                {(templates || []).map((item) => (
                  <tr key={item.template_id}>
                    <td>
                      {item.title || item.template_id}
                      <div className="mu sm">{item.template_id}</div>
                    </td>
                    <td>{item.page_count ?? "—"}</td>
                  </tr>
                ))}
                {templates && !templates.length ? (
                  <tr>
                    <td colSpan={2} className="mu">
                      No templates configured.
                    </td>
                  </tr>
                ) : null}
              </tbody>
            </table>
          </div>
          <div className="tw">
            <table className="dt">
              <thead>
                <tr>
                  <th>Document reference</th>
                  <th>Rule</th>
                </tr>
              </thead>
              <tbody>
                {(references || []).map((item) => (
                  <tr key={item.reference_id}>
                    <td>
                      {item.title || item.reference_id}
                      <div className="mu sm">{item.reference_id}</div>
                    </td>
                    <td>{item.rule_key || "—"}</td>
                  </tr>
                ))}
                {references && !references.length ? (
                  <tr>
                    <td colSpan={2} className="mu">
                      No references configured.
                    </td>
                  </tr>
                ) : null}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      <div className="box">
        <h3>Checklist requirements</h3>
        <div className="tw">
          <table className="dt">
            <thead>
              <tr>
                <th>Category</th>
                <th>Document</th>
                <th>Requirement</th>
              </tr>
            </thead>
            <tbody>
              {CHECKLIST_GROUPS.flatMap((group) =>
                group.items.map((item, index) => (
                  <tr key={item.key}>
                    <td>{index === 0 ? group.title : ""}</td>
                    <td>{item.label}</td>
                    <td>{item.requirement}</td>
                  </tr>
                )),
              )}
            </tbody>
          </table>
        </div>
        <p className="sm" style={{ marginBottom: 0 }}>
          Mandatory / conditional levels: <Badge status="Escalated">Requires operations confirmation</Badge>
        </p>
      </div>

      <div className="box">
        <h3>Roles</h3>
        <p className="sm">
          Operations Employee: create, upload, correct, resolve, submit. Supervisor: review, approve or reject, escalate, reports.
          Administrator: users, checklists, validation rules, severity thresholds, audit logs.
        </p>
        <h3>Validation rules</h3>
        <p className="sm" style={{ marginBottom: 0 }}>
          Match thresholds, hard-mismatch fields and expected fields per document are applied by the verification service. PIN and
          house-number tolerance, expiry windows: <Badge status="Escalated">Requires operations confirmation</Badge>
        </p>
      </div>

      <div className="box">
        <h3>Local data</h3>
        <p className="sm">
          {apps.length} application{apps.length === 1 ? "" : "s"} with their uploads, review decisions and audit logs are stored in this
          browser.
        </p>
        <button
          className="danger"
          onClick={() => {
            if (window.confirm("Delete all applications, uploads and audit logs stored in this browser?")) onClear()
          }}
        >
          Clear local data
        </button>
      </div>
    </>
  )
}
