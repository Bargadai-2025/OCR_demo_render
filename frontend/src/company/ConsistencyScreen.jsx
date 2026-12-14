import { Fragment, useEffect, useMemo, useState } from "react"

import Stage, { Hotspot } from "./Stage.jsx"
import CaseSidebar from "./CaseSidebar.jsx"
import ChromeOverlays from "./ChromeOverlays.jsx"
import Mask from "./Mask.jsx"
import StageArrows from "./StageArrows.jsx"
import { applyReviews, toConsistencyMatrix } from "./adapters.js"
import { TAB_NAMES } from "./consistencySchema.js"
import { useConsistencyReviews } from "./useConsistencyReviews.js"

const BG = "/company/3.svg"

/** 3.svg is viewBox 3118×2003 shown at 1920 wide → header chrome in stage coords. */
const CONSISTENCY_SEARCH = { left: 1619, top: 12, width: 174, height: 33 }
const CONSISTENCY_ICONS = {
  menu: { left: 1800, top: 10, width: 36, height: 40 },
  bell: { left: 1840, top: 10, width: 36, height: 40 },
  logout: { left: 1880, top: 10, width: 32, height: 40 },
}

const STATUS_CLASS = {
  Match: "co-k-m",
  "Formatting Difference": "co-k-f",
  "Requires Review": "co-k-r",
  Mismatch: "co-k-x",
  "Missing in Document": "co-k-x",
}

const MATCHING = new Set(["Match", "Formatting Difference"])

/** Colour of an Admin edit box: the same colour as the read-only cell it replaces ("" = neutral, as Not Found). */
function editTone(status) {
  if (MATCHING.has(status)) return "ok"
  if (status === "Requires Review") return "review"
  if (status === "Mismatch") return "mismatch"
  return ""
}

const STATUS_ICON = {
  Match: "✔ Match",
  "Formatting Difference": "◐ Formatting Difference",
  "Requires Review": "● Requires Review",
  Mismatch: "● Mismatch",
  "Missing in Document": "● Missing in Document",
}

// Cells a reviewer can open the document for (and mark as reviewed).
const OPEN = new Set(["Requires Review", "Mismatch", "Missing in Document"])

export default function ConsistencyScreen({
  app,
  derived,
  onGoto,
  onBack,
  onForward,
  onOpenReview,
  chrome,
  shellless = false,
  adminEditNotFound = false,
  onPatchNotFound,
}) {
  const matrix = useMemo(() => toConsistencyMatrix(app, derived), [app, derived])
  const { reviews, error: reviewError } = useConsistencyReviews(app?.id)
  // Saved reviews are applied on top of the built matrix, so loading or changing them never rebuilds it.
  const tabs = useMemo(() => applyReviews(matrix.tabs || [], reviews), [matrix.tabs, reviews])
  const tabNames = matrix.tabNames || TAB_NAMES
  const [tab, setTab] = useState(tabNames[0]?.[0] || "Company Details")
  const [closed, setClosed] = useState({})

  useEffect(() => {
    if (!tabs.some((item) => item.name === tab) && tabs[0]) {
      setTab(tabs[0].name)
    }
  }, [tabs, tab])

  const active = tabs.find((item) => item.name === tab) || tabs[0]
  const groups = useMemo(() => groupRows(active?.rows || []), [active])

  const tabsBar = (
    <div className={shellless ? "admin-consistency-tabs" : "co-ov co-card co-consistency-tabs"} style={shellless ? undefined : { left: 308, top: 176, width: 1560, height: 44, background: "#fff", zIndex: 5 }}>
      <div className="co-tabs" style={{ gap: 34 }}>
        {tabNames.map(([name, label]) => {
          const meta = tabs.find((item) => item.name === name)
          return (
            <button key={name} type="button" className={tab === name ? "on" : ""} onClick={() => setTab(name)}>
              {label}
              <span className="co-dot" style={{ background: "#e11d1d" }}>
                {meta?.openRed || 0}
              </span>
              <span className="co-dot" style={{ background: "#f59e0b" }}>
                {meta?.openAmber || 0}
              </span>
            </button>
          )
        })}
      </div>
    </div>
  )

  const matrixPanel = (
    <div
      className={shellless ? "admin-consistency-panel" : "co-ov co-card co-consistency-panel"}
      style={
        shellless
          ? undefined
          : {
              left: 308,
              top: 226,
              width: 1560,
              height: 896,
              border: "1px solid #ddd",
              borderRadius: 8,
              padding: 0,
              zIndex: 5,
              background: "#fff",
            }
      }
    >
      {!matrix.ready || !active ? (
        <p style={{ padding: 24, color: "#666" }}>
          {app?.extract
            ? "Cross-document checks need a PDF packet or a form with separate KYC documents."
            : "Run verification to populate consistency checks."}
        </p>
      ) : (
        <div className="co-consistency-scroll">
          {reviewError ? (
            <ul className="co-cc-banner">
              <li role="alert">⚑ {reviewError}</li>
            </ul>
          ) : null}
          {active.notes?.length ? (
            <ul className="co-cc-banner">
              {active.notes.map((note) => (
                <li key={note}>⚑ {note}</li>
              ))}
            </ul>
          ) : null}
          <table className="co-cc">
            <thead>
              <tr>
                <th className="f">DATA FIELD</th>
                {active.cols.map(([colName, hint]) => (
                  <th key={colName}>
                    {colName}
                    {hint ? <small>{hint}</small> : null}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {groups.map((group) => {
                const key = `${tab}:${group.ent}`
                const isClosed = closed[key]
                const resolve = countResolve(group.rows)
                return (
                  <Fragment key={key}>
                    <tr className="co-cc-group">
                      <td colSpan={active.cols.length + 1}>
                        <button
                          type="button"
                          className="co-cc-group-btn"
                          onClick={() => setClosed((state) => ({ ...state, [key]: !isClosed }))}
                        >
                          <span aria-hidden="true">{isClosed ? "▸" : "▾"}</span>
                          <span className="co-cc-entity-name">{group.ent}</span>
                          {group.meta ? (
                            <span className="co-cc-roles">
                              {group.meta.roles.join(" · ")}
                              {group.meta.also?.length ? ` (also ${group.meta.also.join(", ")})` : ""}
                            </span>
                          ) : null}
                          <span className="co-cc-group-meta">
                            {group.rows.length} fields · {resolve} to resolve
                          </span>
                        </button>
                        {group.meta?.notes?.length ? (
                          <ul className="co-cc-notes">
                            {group.meta.notes.map((note) => (
                              <li key={note}>⚑ {note}</li>
                            ))}
                          </ul>
                        ) : null}
                      </td>
                    </tr>
                    {!isClosed
                      ? group.rows.map((row) => (
                          <tr key={`${row.ent}-${row.field}`}>
                            <td className="f">
                              {row.field}
                              {row.exp ? <small>{row.exp}</small> : null}
                            </td>
                            {active.cols.map(([colName]) => {
                              const cell = row.cells[colName]
                              if (!cell || cell.s === "Not Applicable") {
                                return (
                                  <td key={colName}>
                                    <div className="co-cl co-k-n">Not Applicable</div>
                                  </td>
                                )
                              }
                              if (adminEditNotFound && onPatchNotFound) {
                                // Admin edit mode: every cell except Not Applicable is editable. The key remounts the
                                // box whenever the saved value changes, so it never shows a stale typed value.
                                const current = cell.s === "Not Found" || cell.s === "Not Applicable" ? "" : String(cell.vFull ?? cell.v ?? "").trim()
                                return (
                                  <td key={colName}>
                                    <input
                                      key={`${cell.s}:${current}`}
                                      className={["co-cc-edit-input", editTone(cell.s) && `co-cc-edit-${editTone(cell.s)}`].filter(Boolean).join(" ")}
                                      type="text"
                                      defaultValue={current}
                                      placeholder="Enter value"
                                      aria-label={`${row.field} ${colName}`}
                                      onBlur={(event) => {
                                        const value = event.target.value.trim()
                                        if (value === current) return
                                        onPatchNotFound({
                                          tab,
                                          field: row.field,
                                          ent: row.ent,
                                          docCol: colName,
                                          docType: cell.docType,
                                          value,
                                        })
                                      }}
                                    />
                                  </td>
                                )
                              }
                              if (cell.s === "Not Found") {
                                return (
                                  <td key={colName}>
                                    <div className="co-cl co-k-nf">Not Found</div>
                                  </td>
                                )
                              }
                              const actionable = OPEN.has(cell.s)
                              const reviewed = Boolean(row.reviewed && actionable)
                              return (
                                <td key={colName}>
                                  <div
                                    className={`co-cl ${reviewed ? "co-k-rv" : STATUS_CLASS[cell.s] || "co-k-r"}`}
                                    title={cell.note || undefined}
                                    role={!shellless && actionable ? "button" : undefined}
                                    tabIndex={!shellless && actionable ? 0 : undefined}
                                    onClick={() => {
                                      if (shellless || !actionable) return
                                      onOpenReview?.({
                                        tab,
                                        rowKey: row.key,
                                        docCol: colName,
                                        docType: cell.docType,
                                        field: row.field,
                                        ent: row.ent,
                                        status: cell.s,
                                        value: cell.v,
                                      })
                                    }}
                                    onKeyDown={(event) => {
                                      if (shellless || !(actionable && (event.key === "Enter" || event.key === " "))) return
                                      event.preventDefault()
                                      onOpenReview?.({
                                        tab,
                                        rowKey: row.key,
                                        docCol: colName,
                                        docType: cell.docType,
                                        field: row.field,
                                        ent: row.ent,
                                        status: cell.s,
                                        value: cell.v,
                                      })
                                    }}
                                  >
                                    <b>{cell.v || "—"}</b>
                                    <em>{reviewed ? "✔ Reviewed" : STATUS_ICON[cell.s] || cell.s}</em>
                                    {cell.note ? <small className="co-cl-note">{cell.note}</small> : null}
                                  </div>
                                </td>
                              )
                            })}
                          </tr>
                        ))
                      : null}
                  </Fragment>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )

  if (shellless) {
    return (
      <div className="admin-consistency-shell ops">
        {tabsBar}
        {matrixPanel}
      </div>
    )
  }

  return (
    <Stage bg={BG} height={1234.2}>
      <CaseSidebar app={app} compact />
      <ChromeOverlays {...chrome} searchRect={CONSISTENCY_SEARCH} iconRects={CONSISTENCY_ICONS} />
      <Hotspot left={319} top={82} width={208} height={40} title="Upload" onClick={() => onGoto("upload")} />
      <Hotspot left={527} top={82} width={215} height={40} title="Checklist" onClick={() => onGoto("checklist")} />
      <Hotspot left={742} top={82} width={209} height={40} title="Consistency" onClick={() => onGoto("consistency")} />
      <Hotspot left={951} top={82} width={211} height={40} title="Final Review" onClick={() => onGoto("review")} />
      <StageArrows layout="consistency" onBack={onBack} onForward={onForward} />

      {/* Wipe SVG mock sub-tabs + matrix — start past the clipped sidebar rail (~296px) */}
      <Mask left={300} top={168} width={1596} height={1020} color="#fff" zIndex={4} />
      {tabsBar}
      {matrixPanel}
    </Stage>
  )
}

function groupRows(rows) {
  const groups = []
  const map = new Map()
  for (const row of rows) {
    if (!map.has(row.ent)) {
      const group = { ent: row.ent, rows: [], meta: row.entMeta || null }
      map.set(row.ent, group)
      groups.push(group)
    }
    map.get(row.ent).rows.push(row)
  }
  return groups
}

function countResolve(rows) {
  let n = 0
  for (const row of rows) {
    if (row.reviewed) continue
    for (const cell of Object.values(row.cells || {})) {
      if (["Requires Review", "Mismatch", "Missing in Document"].includes(cell.s)) n += 1
    }
  }
  return n
}
