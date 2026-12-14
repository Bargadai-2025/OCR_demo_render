import phoneIcon from "../assets/ocr_screens/phone_icon.svg"
import messageIcon from "../assets/ocr_screens/message_icon.svg"
import { clickable } from "./a11y.js"
import { companyName, derive, displayCin, formatDate } from "./model.js"

const STEPS = [
  { id: "upload", label: "Upload" },
  { id: "checklist", label: "Document Checklist" },
  { id: "consistency", label: "Consistency Checks" },
  { id: "review", label: "Final Review" },
]

const WORKFLOW = [
  "Application received",
  "Documents uploaded",
  "Extraction completed",
  "Consistency reviewed",
  "Closed",
]

function pad2(n) {
  return String(n).padStart(2, "0")
}

function formatReceived(iso) {
  if (!iso) return "—"
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return "—"
  return `${date.getDate()} ${date.toLocaleString("en-IN", { month: "long" })} ${date.getFullYear()}`
}

function statusMeta(app) {
  const derived = derive(app)
  if (derived.status === "Submitted for approval" || derived.verification === "Completed") {
    return { label: "Completed", tone: "ok" }
  }
  if (derived.open.length > 0 || derived.status === "Attention Required") {
    return { label: "Needs attention", tone: "alert" }
  }
  return { label: "Pending with me", tone: "warn" }
}

export function StageStepper({ active = "upload", onSelect }) {
  return (
    <div className="usk-stepper" role="navigation" aria-label="Application stages">
      {STEPS.map((step, index) => {
        const on = step.id === active
        return (
          <button
            key={step.id}
            type="button"
            className={`usk-step ${on ? "on" : ""}`}
            onClick={() => onSelect?.(step.id)}
            aria-current={on ? "step" : undefined}
          >
            <span className="usk-step-num">{index + 1}</span>
            <span className="usk-step-label">{step.label}</span>
          </button>
        )
      })}
    </div>
  )
}

export function CaseSidebar({ app, progress = 0 }) {
  const name = app ? companyName(app) : "XXXX"
  const caseNo = app?.id || "-"
  const entity = app ? "Private Limited" : "-"
  const cin = app ? displayCin(app) : "-"
  const pct = Math.max(0, Math.min(100, progress))
  const activeStep = !app ? 0 : pct >= 100 ? 4 : pct >= 75 ? 3 : pct >= 40 ? 2 : pct >= 10 ? 1 : 0

  return (
    <aside className="usk-case" aria-label="Case details">
      <div className="usk-case-block">
        <div className="usk-kv">
          <span>COMPANY NAME</span>
          <b title={name}>{name}</b>
        </div>
        <div className="usk-kv">
          <span>CASE NUMBER</span>
          <b>{caseNo}</b>
        </div>
        <div className="usk-kv">
          <span>ENTITY TYPE</span>
          <b>{entity}</b>
        </div>
        <div className="usk-kv">
          <span>CIN</span>
          <b title={cin}>{cin}</b>
        </div>
      </div>

      <div className="usk-case-mid">
        <ol className="usk-timeline">
          {WORKFLOW.map((label, index) => (
            <li key={label} className={index <= activeStep ? "done" : ""}>
              <i aria-hidden="true" />
              <span>{label}</span>
            </li>
          ))}
        </ol>
        <div className="usk-gauge-wrap">
          <div
            className="usk-gauge"
            style={{ background: `conic-gradient(#5b2d91 ${pct * 3.6}deg, #d9c6e8 0deg)` }}
            role="img"
            aria-label={`Progress ${pct} percent`}
          >
            <div className="usk-gauge-inner">
              <b>{pct}%</b>
            </div>
          </div>
          <div className="usk-timer" aria-label="Elapsed">
            00:00:00:00
          </div>
        </div>
      </div>

      <div className="usk-sourcer">
        <div className="usk-sourcer-row">
          <div>
            <span>LG Code/Name</span>
            <b>—</b>
          </div>
          <div className="usk-sourcer-icons">
            <img src={phoneIcon} alt="" />
            <img src={messageIcon} alt="" />
          </div>
        </div>
        <div className="usk-sourcer-row">
          <div>
            <span>LC Code/Name</span>
            <b>—</b>
          </div>
          <div className="usk-sourcer-icons">
            <img src={phoneIcon} alt="" />
            <img src={messageIcon} alt="" />
          </div>
        </div>
        <div className="usk-sourcer-row">
          <div>
            <span>Branch Code/Name</span>
            <b>—</b>
          </div>
        </div>
        <div className="usk-sourcer-row">
          <div>
            <span>Branch Manager Name</span>
            <b>—</b>
          </div>
          <div className="usk-sourcer-icons">
            <img src={phoneIcon} alt="" />
            <img src={messageIcon} alt="" />
          </div>
        </div>
      </div>
    </aside>
  )
}

function StatIcon({ tone }) {
  if (tone === "ok") {
    return (
      <span className="usk-stat-ico ok" aria-hidden="true">
        ✓
      </span>
    )
  }
  if (tone === "warn") {
    return (
      <span className="usk-stat-ico warn" aria-hidden="true">
        ⏱
      </span>
    )
  }
  if (tone === "alert") {
    return (
      <span className="usk-stat-ico alert" aria-hidden="true">
        !
      </span>
    )
  }
  return (
    <span className="usk-stat-ico total" aria-hidden="true">
      ▦
    </span>
  )
}

export default function UploadSummary({ apps, query, onOpen, onNewUpload, onFilter }) {
  const all = apps.map((app) => ({ app, derived: derive(app), meta: statusMeta(app) }))
  const completed = all.filter((row) => row.meta.tone === "ok").length
  const pending = all.filter((row) => row.meta.tone === "warn").length
  const attention = all.filter((row) => row.meta.tone === "alert").length
  const needle = (query || "").trim().toLowerCase()
  const rows = all
    .filter(({ app }) => {
      if (!needle) return true
      return `${companyName(app)} ${app.id}`.toLowerCase().includes(needle)
    })
    .sort((left, right) => String(right.app.createdAt).localeCompare(String(left.app.createdAt)))

  // Pad empty rows so the table matches the mock density.
  const emptySlots = Math.max(0, 6 - rows.length)

  return (
    <div className="usk-upload">
      <StageStepper active="upload" />

      <div className="usk-upload-head">
        <div>
          <h2>Upload Summary</h2>
          <p className="usk-sub">Upload, review and manage the applications.</p>
        </div>
        <button type="button" className="usk-new" onClick={onNewUpload}>
          NEW UPLOAD
        </button>
      </div>

      <div className="usk-stats">
        {[
          ["Total Applications", pad2(apps.length), "total", null],
          ["Completed", pad2(completed), "ok", "completed"],
          ["Pending with me", pad2(pending), "warn", "pending"],
          ["Needs attention", pad2(attention), "alert", "attention"],
        ].map(([label, value, tone, filter]) => (
          <button
            key={label}
            type="button"
            className="usk-stat"
            onClick={() => onFilter?.(filter)}
          >
            <StatIcon tone={tone} />
            <div>
              <span>{label}</span>
              <b>{value}</b>
            </div>
          </button>
        ))}
      </div>

      <div className="usk-table-wrap">
        <table className="usk-table">
          <thead>
            <tr>
              <th>Application ID</th>
              <th>Company Name</th>
              <th>Date Received</th>
              <th>Status</th>
              <th>Action</th>
            </tr>
          </thead>
          <tbody>
            {rows.length ? (
              rows.map(({ app, meta }) => (
                <tr key={app.id}>
                  <td>{app.id}</td>
                  <td>{companyName(app)}</td>
                  <td>{formatReceived(app.createdAt) || formatDate(app.createdAt)}</td>
                  <td>
                    <span className={`usk-status ${meta.tone}`}>
                      {meta.tone === "warn" ? <i aria-hidden="true">⏱</i> : null}
                      {meta.tone === "alert" ? <i aria-hidden="true">!</i> : null}
                      {meta.tone === "ok" ? <i aria-hidden="true">✓</i> : null}
                      {meta.label}
                    </span>
                  </td>
                  <td>
                    <button type="button" className="usk-next" {...clickable(() => onOpen(app.id))}>
                      Next
                    </button>
                  </td>
                </tr>
              ))
            ) : (
              <tr>
                <td colSpan={5} className="usk-empty">
                  {apps.length ? "No applications match the search." : "No applications yet. Click NEW UPLOAD to start."}
                </td>
              </tr>
            )}
            {Array.from({ length: emptySlots }, (_, index) => (
              <tr key={`empty-${index}`} className="usk-pad">
                <td colSpan={5}>&nbsp;</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}
