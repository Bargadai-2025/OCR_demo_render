import { Fragment, useEffect, useMemo, useRef, useState } from "react"

import { applyReviews, toConsistencyMatrix } from "./adapters.js"
import { TAB_NAMES } from "./consistencySchema.js"
import PageNav from "./PageNav.jsx"
import { useConsistencyReviews } from "./useConsistencyReviews.js"
import "./checklist-pages.css"
import "./consistency-page.css"

const STATUS_CLASS = {
  Match: "co-k-m",
  "Formatting Difference": "co-k-f",
  "Requires Review": "co-k-r",
  Mismatch: "co-k-x",
  "Missing in Document": "co-k-x",
}

const STATUS_TONE = {
  Match: "m",
  "Formatting Difference": "f",
  "Requires Review": "r",
  Mismatch: "x",
  "Missing in Document": "x",
}

// Cells a reviewer can open the document for.
const OPEN = new Set(["Requires Review", "Mismatch", "Missing in Document"])

/**
 * Consistency Checks page. Same data and click-through as before; only the layout is new.
 * Reviews already saved for the case still apply to the counts; this page does not create new ones.
 * Every cell comes from the live verification result. Nothing is filled in with sample values.
 */
export default function ConsistencyPage({ app, derived, onOpenReview, onPrevious, onNext }) {
  const matrix = useMemo(() => toConsistencyMatrix(app, derived), [app, derived])
  const { reviews, error: reviewError } = useConsistencyReviews(app?.id)
  // Saved reviews are applied on top of the built matrix, so loading or changing them never rebuilds it.
  const tabs = useMemo(() => applyReviews(matrix.tabs || [], reviews), [matrix.tabs, reviews])
  const tabNames = matrix.tabNames || TAB_NAMES
  const [tab, setTab] = useState(tabNames[0]?.[0] || "Company Details")
  const [closed, setClosed] = useState({})
  const [scale, setScale] = useState(70)

  useEffect(() => {
    if (!tabs.some((item) => item.name === tab) && tabs[0]) {
      setTab(tabs[0].name)
    }
  }, [tabs, tab])

  const active = tabs.find((item) => item.name === tab) || tabs[0]
  const columns = useMemo(() => columnsOf(active), [active])
  const groups = useMemo(() => groupRows(active?.rows || []), [active])

  // Horizontal scrollbar shown directly under the tabs. It mirrors the table's own scroll position.
  const bodyRef = useRef(null)
  const topBarRef = useRef(null)
  const syncingRef = useRef(false)
  const [overflow, setOverflow] = useState({ width: 0, viewport: 0 })

  useEffect(() => {
    const body = bodyRef.current
    if (!body) return undefined
    const measure = () => {
      const next = { width: body.scrollWidth, viewport: body.clientWidth }
      setOverflow((current) =>
        current.width === next.width && current.viewport === next.viewport ? current : next,
      )
    }
    measure()
    const observer = typeof ResizeObserver !== "undefined" ? new ResizeObserver(measure) : null
    observer?.observe(body)
    const table = body.querySelector("table")
    if (observer && table) observer.observe(table)
    window.addEventListener("resize", measure)
    return () => {
      observer?.disconnect()
      window.removeEventListener("resize", measure)
    }
  })

  function syncFrom(source, target) {
    if (!source || !target) return
    if (syncingRef.current) {
      syncingRef.current = false
      return
    }
    if (target.scrollLeft !== source.scrollLeft) {
      syncingRef.current = true
      target.scrollLeft = source.scrollLeft
    }
  }

  const showTopBar = overflow.width > overflow.viewport + 1

  return (
    <section className="cc-page">
      <header className="ck-head cc-head">
        <div className="cc-title">
          <h1>Consistency Checks</h1>
          <div className="cc-zoombar">
            <button type="button" aria-label="Shrink table" disabled={scale <= 40} onClick={() => setScale((value) => Math.max(40, value - 10))}>
              −
            </button>
            <span>[{scale}]</span>
            <button type="button" aria-label="Enlarge table" disabled={scale >= 160} onClick={() => setScale((value) => Math.min(160, value + 10))}>
              +
            </button>
          </div>
        </div>
        <PageNav onPrevious={onPrevious} onNext={onNext} />
      </header>
      <div className="co-tabs cc-tabs">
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
      {showTopBar ? (
        <div
          ref={topBarRef}
          className="cc-top-scroll"
          aria-label="Scroll table horizontally"
          onScroll={() => syncFrom(topBarRef.current, bodyRef.current)}
        >
          <div style={{ width: overflow.width, height: 1 }} />
        </div>
      ) : null}
      <div
        ref={bodyRef}
        className="cc-table-scroll"
        onScroll={() => syncFrom(bodyRef.current, topBarRef.current)}
        onWheel={(event) => {
          // Table has no bottom scrollbar; Shift+wheel / horizontal wheel scrolls the table sideways.
          const dx = event.deltaX || (event.shiftKey ? event.deltaY : 0)
          if (dx && bodyRef.current) bodyRef.current.scrollLeft += dx
        }}
      >
        <div className="cc-panel">
          <div className="cc-zoom-view">
          {!matrix.ready || !active ? (
            <p style={{ padding: 24, color: "#666" }}>
              {app?.extract
                ? "Cross-document checks need a PDF packet or a form with separate KYC documents."
                : "Run verification to populate consistency checks."}
            </p>
          ) : (
            <>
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
              <div className="cc-zoom-sheet" style={{ zoom: scale / 100 }}>
                <table className="cc-board">
                  <colgroup>
                    <col className="cc-col-f" />
                    {columns.map((column) => (
                      <col key={column.title} className="cc-col" />
                    ))}
                  </colgroup>
                  <thead>
                    <tr>
                      <th className="f">
                        <div className="cc-inner">DATA FIELD</div>
                      </th>
                      {columns.map((column) => (
                        <th key={column.title}>
                          <div className="cc-inner">
                            {column.title}
                            {column.hint ? <small>{column.hint}</small> : null}
                          </div>
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {groups.map((group) => {
                      const key = `${tab}:${group.ent}`
                      const isClosed = closed[key]
                      const resolve = countResolve(group.rows)
                      const fieldLabel = `${group.rows.length} field${group.rows.length === 1 ? "" : "s"}`
                      return (
                        <Fragment key={key}>
                          <tr className="cc-band">
                            <td className="f">
                              <div className="cc-inner">
                                <button
                                  type="button"
                                  className="cc-band-btn"
                                  onClick={() => setClosed((state) => ({ ...state, [key]: !isClosed }))}
                                >
                                  <span className={isClosed ? "ck-chev closed" : "ck-chev"} aria-hidden="true" />
                                  <span className="cc-entity-name">{group.ent}</span>
                                  {group.meta ? (
                                    <span className="cc-band-roles">
                                      {group.meta.roles.join(" · ")}
                                      {group.meta.also?.length ? ` (also ${group.meta.also.join(", ")})` : ""}
                                    </span>
                                  ) : null}
                                  <span>{resolve ? `${fieldLabel} · ${resolve} to resolve` : fieldLabel}</span>
                                </button>
                                {group.meta?.notes?.length ? (
                                  <ul className="cc-band-notes">
                                    {group.meta.notes.map((note) => (
                                      <li key={note}>⚑ {note}</li>
                                    ))}
                                  </ul>
                                ) : null}
                              </div>
                            </td>
                            {columns.map((column) => (
                              <td key={column.title}>
                                <div className="cc-inner" />
                              </td>
                            ))}
                          </tr>
                          {isClosed
                            ? null
                            : group.rows.map((row) => (
                                <tr key={`${row.ent}-${row.field}`}>
                                  <td className="f">
                                    <div className="cc-inner">
                                      <strong>{row.field}</strong>
                                      {row.exp ? <em>{row.exp}</em> : null}

                                    </div>
                                  </td>
                                  {columns.map((column) => {
                                    const cell = row.cells[column.title]
                                    if (!cell || cell.s === "Not Applicable" || cell.s === "Not Found") {
                                      return (
                                        <td key={column.title} className="cc-na">
                                          <div className="cc-inner">{cell?.s || "Not Applicable"}</div>
                                        </td>
                                      )
                                    }
                                    const actionable = OPEN.has(cell.s)
                                    const reviewed = Boolean(row.reviewed && actionable)
                                    const open = () =>
                                      onOpenReview?.({
                                        tab,
                                        rowKey: row.key,
                                        docCol: column.title,
                                        docType: cell.docType,
                                        field: row.field,
                                        ent: row.ent,
                                        status: cell.s,
                                        value: cell.v,
                                      })
                                    return (
                                      <td key={column.title} className={reviewed ? "co-k-m" : STATUS_CLASS[cell.s] || "co-k-r"}>
                                        <div
                                          className="cc-cell cc-inner"
                                          title={cell.note || undefined}
                                          role={actionable ? "button" : undefined}
                                          tabIndex={actionable ? 0 : undefined}
                                          onClick={() => {
                                            if (actionable) open()
                                          }}
                                          onKeyDown={(event) => {
                                            if (!(actionable && (event.key === "Enter" || event.key === " "))) return
                                            event.preventDefault()
                                            open()
                                          }}
                                        >
                                          <b>{cell.v || "—"}</b>
                                          <StatusBadge status={reviewed ? "Match" : cell.s} label={reviewed ? "Reviewed" : null} />
                                          {cell.note ? <small className="cc-note">{cell.note}</small> : null}
                                        </div>
                                      </td>
                                    )
                                  })}
                                </tr>
                              ))}
                        </Fragment>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            </>
          )}
          </div>
        </div>
      </div>
    </section>
  )
}

function StatusBadge({ status, label }) {
  const text = label || status
  const tone = STATUS_TONE[status]
  if (!tone) return <em>{text}</em>
  return (
    <em className={`cc-status cc-status-${tone}`}>
      <svg viewBox="0 0 24 24" aria-hidden="true">
        <circle cx="12" cy="12" r="8.2" />
        {tone === "x" ? (
          <path d="M8.4 8.4l7.2 7.2M15.6 8.4l-7.2 7.2" />
        ) : tone === "r" ? (
          <path d="M12 7.4v5.4M12 16.2h.01" />
        ) : tone === "f" ? (
          <path d="M8.2 12h7.6" />
        ) : (
          <path d="M7.6 12.2l2.7 2.7 5.4-5.8" />
        )}
      </svg>
      {text}
    </em>
  )
}

/** Document columns of a tab, with the document type read from its cells. */
function columnsOf(tab) {
  return (tab?.cols || []).map(([title, hint]) => {
    let type = ""
    for (const row of tab.rows || []) {
      const cell = row.cells?.[title]
      if (cell?.docType) {
        type = cell.docType
        break
      }
    }
    const shown = hint ? (/^PDF\b/i.test(hint) ? hint : `PDF ${hint}`) : ""
    return { title, type, hint: shown }
  })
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
      if (OPEN.has(cell.s)) n += 1
    }
  }
  return n
}
