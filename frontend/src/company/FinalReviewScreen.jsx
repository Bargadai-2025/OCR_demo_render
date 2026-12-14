import { useEffect, useMemo, useRef, useState } from "react"

import { derive, docLabel } from "../dashboard/model.js"
import { oneTabPerType } from "../dashboard/documentTabs.js"
import CompanyViewer from "./CompanyViewer.jsx"
import PageNav from "./PageNav.jsx"
import {
  docTypeForReviewLabel,
  finalReviewDetail,
  findReviewItemForFocus,
  matrixRowForItem,
  matrixReviewItems,
  mergeReviewItems,
  toConsistencyMatrix,
  toReviewItems,
} from "./adapters.js"
import { TAB_NAMES } from "./consistencySchema.js"
import "./checklist-pages.css"
import "./final-review-page.css"

/**
 * Final Review: tabs, document chips, document preview, and the field comparison.
 * Live issues fill this layout; the page is React, not an SVG artboard.
 */
export default function FinalReviewScreen({ app, derived: derivedProp, actions, onGoto, onComplete, reviewFocus, onClearFocus, onPrevious }) {
  const derived = derivedProp || derive(app)
  const matrix = useMemo(() => toConsistencyMatrix(app, derived), [app, derived])
  const items = useMemo(() => {
    const discrepancyItems = toReviewItems(app)
    return mergeReviewItems(discrepancyItems, matrix.ready ? matrixReviewItems(matrix) : [])
  }, [app, matrix])
  const [tab, setTab] = useState(TAB_NAMES[0][0])
  const [cur, setCur] = useState(null)
  const [docSel, setDocSel] = useState(null)
  const [remark, setRemark] = useState("")
  const [doneDlg, setDoneDlg] = useState(false)
  const [previewDocIndex, setPreviewDocIndex] = useState(0)

  const tabItems = useMemo(() => items.filter((item) => matchesTab(item, tab)), [items, tab])
  const openInTab = tabItems.filter((item) => item.open)
  const current =
    tabItems.find((item) => item.id === cur) ||
    openInTab[0] ||
    tabItems[0] ||
    null

  const docs = useMemo(() => docsForItem(current), [current])
  const activeDoc = docs.includes(docSel) ? docSel : docs[0] || null
  const packetDocs = useMemo(() => oneTabPerType(derived?.view?.documents || []), [derived?.view])

  useEffect(() => {
    setDocSel(null)
    setRemark("")
  }, [tab])

  useEffect(() => {
    if (!reviewFocus) return
    const focusTab = reviewFocus.tab
    if (TAB_NAMES.some(([name]) => name === focusTab)) setTab(focusTab)
    const item = findReviewItemForFocus(items, reviewFocus)
    if (item) {
      setCur(item.id)
      setDocSel(reviewFocus.docCol || docLabel(reviewFocus.docType) || null)
      const hit = findPacketDoc(packetDocs, reviewFocus.docType, reviewFocus.docCol)
      if (hit) setPreviewDocIndex(hit.tabId ?? hit.index ?? 0)
    }
    onClearFocus?.()
  }, [reviewFocus, items, onClearFocus, packetDocs])

  useEffect(() => {
    if (!current || !docSel) return
    if (docs.includes(docSel)) return
    const loose = docs.find((label) => label.toLowerCase() === String(docSel).toLowerCase())
    if (loose) {
      setDocSel(loose)
      return
    }
    if (current.focusDocCol && docs.includes(current.focusDocCol)) {
      setDocSel(current.focusDocCol)
      return
    }
    const fromType = docLabel(current.focusDocType)
    if (fromType && docs.includes(fromType)) {
      setDocSel(fromType)
    }
  }, [current, docs, docSel])

  useEffect(() => {
    if (!current) return
    const hit = findPacketDoc(packetDocs, current.focusDocType, current.focusDocCol)
    if (hit) setPreviewDocIndex(hit.tabId ?? hit.index ?? 0)
  }, [current?.id, current?.focusDocType, current?.focusDocCol, packetDocs])

  const previewDocType = useMemo(
    () => docTypeForReviewLabel(activeDoc, current),
    [activeDoc, current],
  )

  const activePacketDoc = useMemo(
    () => packetDocs.find((doc) => (doc.tabId ?? doc.index) === previewDocIndex) || packetDocs[0] || null,
    [packetDocs, previewDocIndex],
  )

  const viewerDocType = activePacketDoc?.type || current?.focusDocType || previewDocType

  const matrixRow = useMemo(() => matrixRowForItem(matrix, current), [matrix, current])

  const issueIndex = current ? tabItems.findIndex((item) => item.id === current.id) : -1
  const allOpen = items.filter((item) => item.open)

  const detail = useMemo(
    () => (current ? finalReviewDetail(matrix, current, derived, activeDoc) : null),
    [matrix, current, derived, activeDoc],
  )

  function selectPacketDoc(tabId) {
    const doc = packetDocs.find((entry) => (entry.tabId ?? entry.index) === tabId)
    if (!doc) return
    setPreviewDocIndex(tabId)
    const label = doc.tabLabel || doc.document || docLabel(doc.type) || ""
    if (label) setDocSel(label)
    const cell = packetDocCell(matrixRow?.row, doc)
    if (cell?.colName) setDocSel(cell.colName)
  }

  return (
    <section className="fr-page">
      <header className="ck-head">
        <h1>Final Review</h1>
        <PageNav onPrevious={onPrevious} />
      </header>

      <div className="co-tabs cc-tabs">
          {TAB_NAMES.map(([name, label]) => {
            const open = items.filter((item) => item.open && matchesTab(item, name))
            const red = open.filter((item) => /mismatch|missing|critical/i.test(`${item.status} ${item.severity} ${item.type}`)).length
            const amber = Math.max(0, open.length - red)
            return (
              <button
                key={name}
                type="button"
                className={tab === name ? "on" : ""}
                onClick={() => {
                  setTab(name)
                  setCur(null)
                }}
              >
                {label}
                <span className="co-dot" style={{ background: "#e11d1d" }}>
                  {red}
                </span>
                <span className="co-dot" style={{ background: "#f59e0b" }}>
                  {amber}
                </span>
              </button>
            )
          })}
      </div>

      <div className="fr-chips">
        {tabItems.length > 1 ? (
          <div className="fr-issues">
            <button type="button" disabled={issueIndex <= 0} onClick={() => selectIssue(tabItems[issueIndex - 1]?.id)}>
              ‹
            </button>
            <span>
              {`Issue ${Math.max(issueIndex + 1, 1)} of ${tabItems.length}`}
            </span>
            <button
              type="button"
              disabled={issueIndex < 0 || issueIndex >= tabItems.length - 1}
              onClick={() => selectIssue(tabItems[issueIndex + 1]?.id)}
            >
              ›
            </button>
            <IssuePicker items={tabItems} value={current?.id || ""} onChange={selectIssue} />
          </div>
        ) : null}
        <div className="co-fr-doctabs">
          {packetDocs.length ? (
            packetDocs.map((doc) => {
              const tabId = doc.tabId ?? doc.index
              const label = doc.tabLabel || doc.document || doc.type || `Document ${tabId}`
              const cellStatus = packetDocCell(matrixRow?.row, doc)?.cell?.s
              const tone =
                cellStatus === "Mismatch" || cellStatus === "Missing in Document"
                  ? "bad"
                  : cellStatus === "Requires Review" || cellStatus === "Not Found"
                    ? "warn"
                    : ""
              return (
                <button
                  key={String(tabId)}
                  type="button"
                  className={[previewDocIndex === tabId ? "on" : "", tone].filter(Boolean).join(" ")}
                  onClick={() => selectPacketDoc(tabId)}
                >
                  {label}
                </button>
              )
            })
          ) : (
            <span style={{ color: "#666", fontSize: 13 }}>Run verification to list documents.</span>
          )}
        </div>
      </div>

      <div className="fr-split">
      <div className="fr-preview">
        {current && derived.hasView ? (
          <CompanyViewer
            app={app}
            derived={derived}
            docIndex={previewDocIndex}
            onDocIndex={setPreviewDocIndex}
            focusDocType={viewerDocType}
            focusFieldLabel={current.field}
            embed
            previewMagnify
          />
        ) : (
          <p className="fr-empty">
            {derived.hasView ? "Select an issue to preview the source document." : "Run verification before final review."}
          </p>
        )}
      </div>

      <div className="fr-detail">
        {current && detail ? (
          <>
            <div className="co-fr-eyebrow">DATA FIELD · {tab === "Company Details" ? "COMPANY DETAILS" : tab.toUpperCase()}</div>
            <h2 className="co-fr-field-title">{current.field}</h2>
            {current.ref && current.ref !== "company" && !/^no people/i.test(current.ref) ? (
              <p className="co-fr-entity">{current.ref}</p>
            ) : null}

            <div className="co-fr-extract-hd">
              <span>EXTRACTED VALUE</span>
              <button
                type="button"
                className="co-fr-eye"
                title="Show on document preview"
                onClick={() => focusPreviewDoc(detail.focusDocType, detail.primaryDoc)}
              >
                👁
              </button>
            </div>
            <div className="co-fr-primary-val">{detail.primaryValue}</div>
            <div className="co-fr-kv">
              <span>Document</span>
              <b>{detail.primaryDoc || activeDoc || "—"}</b>
            </div>
            {detail.section ? (
              <div className="co-fr-kv">
                <span>Section</span>
                <b>{detail.section}</b>
              </div>
            ) : null}
            {detail.pageLine ? (
              <div className="co-fr-kv">
                <span>Page</span>
                <b>{detail.pageLine}</b>
              </div>
            ) : null}

            {detail.crossDocs.length ? (
              <>
                <h3 className="co-fr-sub">SAME FIELD IN OTHER DOCUMENTS</h3>
                <table className="co-fr-xdocs">
                  <tbody>
                    {detail.crossDocs.map((row) => (
                      <tr
                        key={row.colName}
                        className={row.icon === "mismatch" || row.icon === "review" || row.icon === "missing" ? "co-fr-xdoc-act" : ""}
                        onClick={() => {
                          if (row.icon === "match" || row.icon === "format") return
                          focusPreviewDoc(row.docType, row.colName || row.label)
                        }}
                      >
                        <td className="doc">
                          {row.label}
                          {row.pageHint ? ` · ${row.pageHint}` : ""}
                        </td>
                        <td className="val">{row.value}</td>
                        <td className={`ico ${row.icon}`} aria-hidden="true">
                          {row.icon === "match" ? "✓" : row.icon === "format" ? "◐" : "●"}
                        </td>
                        <td className="act">
                          <button
                            type="button"
                            className="co-fr-eye"
                            title="Open document"
                            onClick={(event) => {
                              event.stopPropagation()
                              focusPreviewDoc(row.docType, row.colName || row.label)
                            }}
                          >
                            👁
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </>
            ) : null}

            <h3 className="co-fr-sub">COMPARISON RESULT</h3>
            <div className={`co-fr-cmp ${detail.severity === "x" ? "x" : ""}`}>
              <b>{detail.resultTitle}</b>
              <div>{detail.resultBody}</div>
            </div>
            <div className="fr-remark">
              <input
                className="co-fr-remark"
                placeholder="Add remark"
                value={remark}
                onChange={(event) => setRemark(event.target.value)}
              />
              <button
                type="button"
                className="fr-save"
                onClick={() => {
                  if (remark.trim()) actions.remark(app, current.raw, remark.trim())
                }}
              >
                Save remark
              </button>
            </div>
            <div className="co-review-actions">
              <button
                type="button"
                className="g"
                onClick={() => {
                  if (remark.trim()) actions.remark(app, current.raw, remark.trim())
                  actions.discrepancy(app, current.raw, "Resolved")
                  advance()
                }}
              >
                Mark Reviewed
              </button>
              <button
                type="button"
                onClick={() => {
                  if (remark.trim()) actions.remark(app, current.raw, remark.trim())
                  actions.discrepancy(app, current.raw, "Escalated", remark.trim() || "Flagged for clarification")
                  advance()
                }}
              >
                Flag for clarification
              </button>
              <button
                type="button"
                onClick={() => {
                  const reason = remark.trim() || window.prompt("Reason for acceptance (required)")
                  if (!reason) return
                  actions.discrepancy(app, current.raw, "Accepted variation", reason)
                  advance()
                }}
              >
                Request Approval
              </button>
              {allOpen.length <= 1 ? (
                <button
                  type="button"
                  className="p"
                  onClick={() => {
                    const blockers = []
                    if (derived.missingMandatory?.length) blockers.push("missing mandatory")
                    if (derive(app).open.length > 1) blockers.push("open discrepancies")
                    actions.submit(blockers)
                    setDoneDlg(true)
                    onComplete?.()
                  }}
                >
                  Mark as Complete
                </button>
              ) : null}
            </div>
          </>
        ) : (
          <p className="fr-empty">
            {derived.hasView ? "No issues in this tab." : "Run verification before final review."}
          </p>
        )}
      </div>
      </div>

      {doneDlg ? (
        <div className="co-dlgbg">
          <div className="co-dlg" style={{ textAlign: "center" }}>
            <div style={{ fontSize: 64, color: "#1f9d4a" }}>✔</div>
            <h3>Case {app.id}</h3>
            <div style={{ fontSize: 28, fontWeight: 800, color: "#1f9d4a", margin: "8px 0 20px" }}>Completed</div>
            <button
              type="button"
              className="co-pbtn"
              onClick={() => {
                setDoneDlg(false)
                onGoto("upload")
              }}
            >
              OK
            </button>
          </div>
        </div>
      ) : null}
    </section>
  )

  function selectIssue(id) {
    if (!id) return
    const item = tabItems.find((entry) => entry.id === id)
    setCur(id)
    setRemark("")
    if (item) {
      setDocSel(item.focusDocCol || docLabel(item.focusDocType) || null)
      const hit = findPacketDoc(packetDocs, item.focusDocType, item.focusDocCol)
      if (hit) setPreviewDocIndex(hit.tabId ?? hit.index ?? 0)
    } else {
      setDocSel(null)
    }
  }

  function advance() {
    setRemark("")
    const fresh = items.filter((item) => matchesTab(item, tab))
    const next = fresh.find((item) => item.open && item.id !== current?.id) || fresh.find((item) => item.open)
    setCur(next?.id || current?.id || null)
    setDocSel(null)
  }

  function focusPreviewDoc(docType, docLabelName) {
    if (docLabelName) setDocSel(docLabelName)
    const hit = findPacketDoc(packetDocs, docType, docLabelName)
    if (hit) setPreviewDocIndex(hit.tabId ?? hit.index ?? 0)
  }
}

function findPacketDoc(packetDocs, docType, docCol) {
  if (!packetDocs?.length) return null
  const wanted = String(docType || "").replace(/_\d+$/, "")
  if (wanted) {
    const hit = packetDocs.find(
      (doc) => doc.type === wanted || String(doc.key || "").replace(/_\d+$/, "") === wanted,
    )
    if (hit) return hit
  }
  if (docCol) {
    const byLabel = packetDocs.find((doc) => {
      const label = doc.tabLabel || doc.document || docLabel(doc.type) || ""
      return label === docCol || docCol === label
    })
    if (byLabel) return byLabel
  }
  return null
}

function packetDocCell(row, packetDoc) {
  if (!row?.cells || !packetDoc) return null
  const wanted = String(packetDoc.type || "").replace(/_\d+$/, "")
  for (const [colName, cell] of Object.entries(row.cells)) {
    if (cell.docType === wanted) return { colName, cell }
    const label = docLabel(cell.docType) || colName
    const tabLabel = packetDoc.tabLabel || packetDoc.document || ""
    if (label === tabLabel || colName === tabLabel) return { colName, cell }
  }
  return null
}

function docsForItem(item) {
  if (!item) return []
  const labels = []
  for (const key of item.docKeys || []) {
    const label = docLabel(key) || key
    if (label && !labels.includes(label)) labels.push(label)
  }
  if (item.focusDocCol && !labels.includes(item.focusDocCol)) labels.push(item.focusDocCol)
  if (item.leftDoc && !labels.includes(item.leftDoc)) labels.push(item.leftDoc)
  if (item.rightDoc) {
    for (const part of String(item.rightDoc).split(",")) {
      const label = part.trim()
      if (label && !labels.includes(label)) labels.push(label)
    }
  }
  return labels.slice(0, 10)
}

const GREEN_TICK = "/green_tick.svg"
// Cropped copy of yellow clock.svg so the clock fills its box the way the green tick does.
const YELLOW_CLOCK = "/yellow-clock-icon.svg"

function issueStatusIcon(item) {
  if (!item) return null
  if (!item.open) return GREEN_TICK
  const status = String(item.status || item.raw?.status || "")
  if (status === "Escalated" || status === "Accepted variation") return YELLOW_CLOCK
  return null
}

function IssuePicker({ items, value, onChange }) {
  const [open, setOpen] = useState(false)
  const rootRef = useRef(null)
  const current = items.find((item) => item.id === value) || items[0] || null
  const currentIcon = issueStatusIcon(current)

  useEffect(() => {
    if (!open) return undefined
    const onDown = (event) => {
      if (rootRef.current && !rootRef.current.contains(event.target)) setOpen(false)
    }
    const onKey = (event) => {
      if (event.key === "Escape") setOpen(false)
    }
    document.addEventListener("mousedown", onDown)
    document.addEventListener("keydown", onKey)
    return () => {
      document.removeEventListener("mousedown", onDown)
      document.removeEventListener("keydown", onKey)
    }
  }, [open])

  return (
    <div ref={rootRef} className={`co-fr-issue-picker${open ? " open" : ""}`}>
      <button
        type="button"
        className="co-fr-issue-select"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-label="Select issue"
        onClick={() => setOpen((shown) => !shown)}
      >
        <span className="co-fr-issue-label">{current ? `${current.ref} · ${current.field}` : "Select issue"}</span>
        {currentIcon ? <img className="co-fr-issue-icon" src={currentIcon} alt="" /> : <span className="co-fr-issue-icon-spacer" />}
      </button>
      {open ? (
        <ul className="co-fr-issue-menu" role="listbox">
          {items.map((item) => {
            const icon = issueStatusIcon(item)
            return (
              <li key={item.id} role="option" aria-selected={item.id === value}>
                <button
                  type="button"
                  onClick={() => {
                    onChange(item.id)
                    setOpen(false)
                  }}
                >
                  <span>{item.ref} · {item.field}</span>
                  {icon ? <img src={icon} alt="" /> : <span className="co-fr-issue-icon-spacer" />}
                </button>
              </li>
            )
          })}
        </ul>
      ) : null}
    </div>
  )
}

function matchesTab(item, tabName) {
  return (item.page || inferFallback(item)) === tabName
}

function inferFallback(item) {
  const hay = `${item.field || ""} ${item.type || ""} ${item.origin || ""}`.toLowerCase()
  if (/director|applicant name|father|date of birth|aadhaar|residential/.test(hay)) return "Directors"
  if (/beneficial|ubo|ownership|shareholder/.test(hay)) return "Beneficial Owners"
  if (/signator|operating|net banking|mobile/.test(hay)) return "Authorised Signatories"
  return "Company Details"
}
