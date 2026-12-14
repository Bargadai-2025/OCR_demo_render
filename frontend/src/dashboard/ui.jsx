import { clickable } from "./a11y.js"
import { companyName, derive, displayCin, formatDate } from "./model.js"

const TONE = {
  Verified: "g",
  "Extraction Completed": "i",
  "Not Uploaded": "r",
  "Discrepancy Found": "y",
  "Re-upload Required": "r",
  "Verification Pending": "y",
  Uploaded: "i",
  "OCR Processing": "y",
  Scanning: "",
  "Not Applicable": "",
  Open: "r",
  Resolved: "g",
  "Accepted variation": "g",
  Escalated: "y",
  "Re-upload requested": "y",
  Pending: "",
  "In Progress": "i",
  Completed: "g",
  Processing: "y",
  Failed: "r",
  Stopped: "y",
  "Processing failed": "r",
  "Awaiting documents": "",
  "Incomplete – Documents missing": "r",
  "Attention Required": "y",
  "Pending Review": "i",
  "Submitted for approval": "g",
  MATCHED: "g",
  NOT_MATCHED: "r",
  UNABLE_TO_READ: "y",
  PARTIALLY_MATCHED: "y",
  NOT_AVAILABLE: "",
  REVIEW_REQUIRED: "y",
  Critical: "r",
  High: "y",
  Medium: "i",
  Low: "",
  Corrected: "i",
  Extracted: "g",
  Missing: "r",
  Unresolved: "r",
  Consistent: "g",
  "Single source": "i",
  "Not captured": "",
  Ready: "g",
  "Not ready": "r",
}

const LABELS = {
  MATCHED: "Matched",
  NOT_MATCHED: "Not matched",
  UNABLE_TO_READ: "Unable to read",
  PARTIALLY_MATCHED: "Partial match",
  NOT_AVAILABLE: "Not available",
  REVIEW_REQUIRED: "Review required",
  MISSING_FIELD: "Missing fields",
}

function DeleteIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d="M4 7h16" />
      <path d="M9 7V5h6v2" />
      <path d="M18 7l-1 13H7L6 7" />
      <path d="M10 11v6" />
      <path d="M14 11v6" />
    </svg>
  )
}

export function Badge({ status, children, tone }) {
  const label = children ?? LABELS[status] ?? status
  return <span className={`b ${tone ?? TONE[status] ?? "i"}`}>{label || "—"}</span>
}

export function Metrics({ items }) {
  return (
    <div className="mets">
      {items.map(([label, value]) => (
        <div key={label}>
          <b>{value}</b>
          {label}
        </div>
      ))}
    </div>
  )
}

export function Progress({ pct }) {
  return (
    <div className="bar">
      <i style={{ width: `${Math.max(0, Math.min(100, pct))}%` }} />
    </div>
  )
}

export function Filters({ query, onQuery, status, onStatus }) {
  return (
    <div className="row" style={{ marginBottom: 10 }}>
      <input
        placeholder="Search applications by Company or CIN"
        value={query}
        onChange={(event) => onQuery(event.target.value)}
        aria-label="Filter applications"
      />
      <select value={status} onChange={(event) => onStatus(event.target.value)} aria-label="Verification status">
        <option value="">All verification statuses</option>
        {["Pending", "In Progress", "Completed"].map((option) => (
          <option key={option}>{option}</option>
        ))}
      </select>
    </div>
  )
}

export function ApplicationsTable({ apps, query = "", status = "", onOpen, onDelete, empty = "No applications match." }) {
  const needle = query.trim().toLowerCase()
  const rows = apps
    .filter((app) => {
      const derived = derive(app)
      if (status && derived.verification !== status) return false
      if (!needle) return true
      return `${companyName(app)} ${app.id}`.toLowerCase().includes(needle)
    })
    .sort((left, right) => String(right.createdAt).localeCompare(String(left.createdAt)))

  return (
    <div className="tw">
      <table className="dt">
        <thead>
          <tr>
            <th>Application ID</th>
            <th>Company</th>
            <th>CIN</th>
            <th>Received</th>
            <th>Documents</th>
            <th>Extraction</th>
            <th>Verification</th>
            <th>Discrepancies</th>
            <th>Assigned to</th>
            <th>Status</th>
            {onDelete ? <th aria-label="Delete" /> : null}
          </tr>
        </thead>
        <tbody>
          {rows.length ? (
            rows.map((app) => {
              const derived = derive(app)
              return (
                <tr key={app.id} className="cl" {...clickable(() => onOpen(app.id))}>
                  <td>{app.id}</td>
                  <td>{companyName(app)}</td>
                  <td>{displayCin(app)}</td>
                  <td>{formatDate(app.createdAt)}</td>
                  <td>{derived.hasView ? `${derived.submitted.length}/${derived.applicable.length}` : "—"}</td>
                  <td>
                    <Badge status={derived.extraction} />
                  </td>
                  <td>
                    <Badge status={derived.verification} />
                  </td>
                  <td>{derived.hasView ? derived.open.length : "—"}</td>
                  <td>{app.assignedTo || "—"}</td>
                  <td>
                    <Badge status={derived.status} />
                  </td>
                  {onDelete ? (
                    <td>
                      <button
                        className="icon danger"
                        aria-label={`Delete ${app.id}`}
                        title="Delete"
                        onClick={(event) => {
                          event.stopPropagation()
                          onDelete(app)
                        }}
                        onKeyDown={(event) => event.stopPropagation()}
                      >
                        <DeleteIcon />
                      </button>
                    </td>
                  ) : null}
                </tr>
              )
            })
          ) : (
            <tr>
              <td colSpan={onDelete ? 11 : 10} className="mu">
                {empty}
              </td>
            </tr>
          )}
        </tbody>
      </table>
    </div>
  )
}
