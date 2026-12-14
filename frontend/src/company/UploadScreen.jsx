import { useRef, useState } from "react"
import { toUploadRows, uploadStats } from "./adapters.js"
import { fetchedCompanyName } from "./sidebarFacts.js"
import "./upload-summary.css"

function pad2(value) {
  return String(value).padStart(2, "0")
}

const KPIS = [
  { label: "Total Applications", key: "total", filter: null, icon: "doc.svg", tone: "total" },
  { label: "Completed", key: "completed", filter: "completed", icon: "purple tick.svg", tone: "ok" },
  { label: "Pending with me", key: "pending", filter: "pending", icon: "yellow clock.svg", tone: "warn" },
  { label: "Needs attention", key: "attention", filter: "attention", icon: "red .svg", tone: "alert" },
]

const STATUS_ICON = {
  ok: "purple tick.svg",
  warn: "yellow clock.svg",
  alert: "red .svg",
}

const TABLE_ROWS = 4

function PublicIcon({ file }) {
  return <img src={encodeURI(`/${file}`)} alt="" draggable={false} />
}

export default function UploadScreen({ apps, onOpen, uploadFilter = null, onFilter, onNewUploadFiles, running, chrome }) {
  const stats = uploadStats(apps)
  const [dialog, setDialog] = useState(false)
  const fileRef = useRef(null)
  const needle = (chrome?.query || "").trim().toLowerCase()
  const rows = toUploadRows(apps).filter((row) => {
    if (uploadFilter === "completed" && row.meta.tone !== "ok") return false
    if (uploadFilter === "pending" && row.meta.tone !== "warn") return false
    if (uploadFilter === "attention" && row.meta.tone !== "alert") return false
    if (!needle) return true
    const name = fetchedCompanyName(row.app) || row.company
    return `${name} ${row.id}`.toLowerCase().includes(needle)
  })
  const padCount = Math.max(0, TABLE_ROWS - (rows.length || 1))

  return (
    <>
          <div className="us-pagehead">
            <div className="us-pagehead-copy">
              <h1>Upload Summary</h1>
              <p>Upload, review and manage the applications</p>
            </div>
            <button type="button" className="us-new" disabled={Boolean(running)} onClick={() => setDialog(true)}>
              NEW UPLOAD
            </button>
          </div>
          <div className="us-kpis">
            {KPIS.map((stat) => {
              const selected = uploadFilter === stat.filter
              return (
                <button
                  key={stat.key}
                  type="button"
                  className={`us-kpi ${stat.tone}${selected ? " selected" : ""}`}
                  aria-pressed={selected}
                  onClick={() => onFilter?.(selected ? null : stat.filter)}
                >
                  <span className={`us-kpi-icon ${stat.tone}`}>
                    <PublicIcon file={stat.icon} />
                  </span>
                  <span className="us-kpi-copy">
                    <span className="us-kpi-label">{stat.label}</span>
                    <strong>{pad2(stats[stat.key])}</strong>
                  </span>
                </button>
              )
            })}
          </div>
          <div className="us-table-wrap">
            <table className="us-table">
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
                {rows.map((row) => {
                  const name = fetchedCompanyName(row.app) || row.company
                  return (
                    <tr key={row.id}>
                      <td>{row.id}</td>
                      <td>{name}</td>
                      <td>{row.date}</td>
                      <td>
                        <span className={`us-status ${row.meta.tone}`}>
                          <PublicIcon file={STATUS_ICON[row.meta.tone]} />
                          {row.meta.label}
                        </span>
                      </td>
                      <td>
                        <button type="button" className="us-next" onClick={() => onOpen?.(row.app.id)}>
                          Next
                        </button>
                      </td>
                    </tr>
                  )
                })}
                {rows.length ? null : (
                  <tr className="us-empty">
                    <td colSpan={5}>{needle || uploadFilter ? "No applications match." : "No applications yet."}</td>
                  </tr>
                )}
                {Array.from({ length: padCount }, (_, index) => (
                  <tr key={`pad-${index}`} className="us-pad">
                    <td colSpan={5}>&nbsp;</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
      {dialog && !running ? (
        <div className="co-dlgbg co-dlgbg-portal">
          <div className="co-dlg" role="dialog" aria-label="New Upload">
            <h3>New Upload</h3>
            <p style={{ color: "#555" }}>Upload the account-opening document pack (PDF) or KYC images.</p>
            <div className="us-drop">
              <div>Choose files to upload</div>
              <input
                ref={fileRef}
                type="file"
                accept=".pdf,.jpg,.jpeg,.png,.webp,application/pdf,image/*"
                multiple
                onChange={(event) => {
                  const files = Array.from(event.target.files || [])
                  if (!files.length) return
                  setDialog(false)
                  onNewUploadFiles?.(files)
                  event.target.value = ""
                }}
              />
            </div>
            <div style={{ textAlign: "right", marginTop: 16 }}>
              <button type="button" className="co-pbtn" onClick={() => setDialog(false)}>
                Cancel
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </>
  )
}
