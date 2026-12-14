import { Fragment, useEffect, useMemo, useRef, useState } from "react"

import editIcon from "../assets/edit_icon.svg"
import FieldRegionOverlay from "../components/FieldRegionOverlay.jsx"
import { displayValue } from "../utils/display.js"
import { loadFiles } from "../dashboard/store.js"
import { oneTabPerType, resolveViewerSection } from "../dashboard/documentTabs.js"
import { isImageName, lookupCorrection, plain } from "../dashboard/model.js"
import { buildFormFieldList, formTemplateId, isHiddenFormField, loadFormTemplate, locateInOverlays, toCorners } from "./fieldLocator.js"
import { resolveIdentities } from "./identity.js"
import { hasDevanagari, pickHolderName } from "./personName.js"

const IDENTITY_DOC_TYPES = new Set(["aadhaar", "aadhar", "pan", "passport", "driving_licence", "individual"])

function isHindiNameField(label) {
  const key = String(label || "")
    .toLowerCase()
    .replace(/[^a-z0-9]/g, "")
  return /hindi|namdev|devanagari|hindioncard/.test(key)
}

function identityPreferredName(section, fields) {
  if (!IDENTITY_DOC_TYPES.has(section?.type)) return null
  const merged = {}
  for (const [label, raw] of Object.entries(fields || {})) {
    if (raw != null && typeof raw === "object" && !Array.isArray(raw)) {
      Object.assign(merged, raw)
    } else {
      merged[label] = raw
    }
  }
  return pickHolderName(merged).displayName || null
}

const ACCURACY_NOTE = {
  exact: "Exact area where this value is printed on the page.",
  region: "Stored extraction region for this value. The exact position within it was not recorded.",
  page: "No coordinates were stored for this value. The page it was read from is shown.",
}

/**
 * Company HTML-style viewer: left page preview + right extracted fields list.
 * Avoids nesting the old dashboard ViewerTab chrome on top of 2.svg.
 */
export default function CompanyViewer({
  app,
  derived,
  docIndex,
  onDocIndex,
  onCorrect,
  corrections,
  focusDocType = null,
  focusFieldLabel = null,
  embed = false,
  previewMagnify = false,
}) {
  const viewDocuments = derived?.view?.documents || []
  const documents = useMemo(() => oneTabPerType(viewDocuments), [viewDocuments])
  const section = useMemo(
    () => resolveViewerSection(documents, docIndex, viewDocuments) || documents[0] || null,
    [documents, docIndex, viewDocuments],
  )
  const [localFiles, setLocalFiles] = useState([])
  const [pageIndex, setPageIndex] = useState(0)
  const [fieldKey, setFieldKey] = useState(null)
  const [editingKey, setEditingKey] = useState(null)
  const [target, setTarget] = useState(null)
  const [broken, setBroken] = useState({})
  const [template, setTemplate] = useState(null)
  const highlightRef = useRef(null)

  useEffect(() => {
    let alive = true
    let urls = []
    loadFiles(app.id)
      .then((stored) => {
        if (!alive) return
        urls = (stored || []).map((item) => ({
          name: item.name,
          role: item.role,
          url: item.url || (item.file ? URL.createObjectURL(item.file) : null),
        }))
        setLocalFiles(urls.filter((item) => item.url))
      })
      .catch(() => {
        if (alive) setLocalFiles([])
      })
    return () => {
      alive = false
      urls.forEach((item) => {
        if (item.url?.startsWith("blob:")) URL.revokeObjectURL(item.url)
      })
    }
  }, [app.id, app.run?.finishedAt])

  // The onboarding form is matched to a template whose printed value areas give exact boxes.
  const templateId = formTemplateId(app)
  useEffect(() => {
    let alive = true
    setTemplate(null)
    if (templateId) {
      loadFormTemplate(templateId).then((loaded) => {
        if (alive) setTemplate(loaded)
      })
    }
    return () => {
      alive = false
    }
  }, [templateId])

  useEffect(() => {
    setPageIndex(0)
    setFieldKey(null)
    setEditingKey(null)
    setTarget(null)
    setBroken({})
  }, [section?.index, section?.type])

  useEffect(() => {
    if (!focusDocType || !documents.length) return
    const wanted = String(focusDocType).replace(/_\d+$/, "")
    const hit = documents.find(
      (doc) => doc.type === wanted || String(doc.key || "").replace(/_\d+$/, "") === wanted,
    )
    if (hit) onDocIndex?.(hit.tabId ?? hit.index)
  }, [focusDocType, documents, onDocIndex])

  const identities = useMemo(() => resolveIdentities(derived?.view), [derived?.view])
  const pages = useMemo(() => buildPages(app, section, localFiles), [app, section, localFiles])
  const fields = useMemo(() => {
    if (section?.type === "onboarding_form") {
      const grouped = buildFormFieldList(section, identities, template)
      if (grouped.length) return grouped.filter((item) => !isHiddenFormField(item.label))
      return flattenFields(section, pages).filter((item) => !isHiddenFormField(item.label))
    }
    return flattenFields(section, pages)
  }, [section, pages, identities, template])

  useEffect(() => {
    if (!focusFieldLabel || !fields.length) return
    const wanted = String(focusFieldLabel).toLowerCase().replace(/[^a-z0-9]+/g, "")
    const field = fields.find((item) => {
      const label = String(item.label || "").toLowerCase().replace(/[^a-z0-9]+/g, "")
      return label === wanted || label.includes(wanted) || wanted.includes(label)
    })
    if (field) {
      setFieldKey(field.key)
      const next = resolveTarget(section, field, pages)
      setTarget(next)
      const pageNumber = next.page ?? field.page
      if (pageNumber != null) {
        const idx = pages.findIndex((item) => item.page === pageNumber)
        if (idx >= 0) setPageIndex(idx)
      }
    }
  }, [focusFieldLabel, fields, section, pages])
  const page = pages[Math.min(pageIndex, Math.max(pages.length - 1, 0))]
  const display =
    page && ((!page.url && page.fallback) || (page.url && broken[page.url] && page.fallback))
      ? page.fallback
      : page

  // Keep a shown field's box current when the template arrives after the click.
  const activeField = fieldKey != null ? fields.find((field) => field.key === fieldKey) || null : null
  useEffect(() => {
    if (!activeField) return
    setTarget(resolveTarget(section, activeField, pages))
  }, [activeField, section, pages])

  const highlightOverlays = useMemo(() => {
    if (!target?.overlay) return []
    if (target.page != null && display?.page != null && target.page !== display.page) return []
    return [target.overlay]
  }, [target, display])

  useEffect(() => {
    if (!highlightOverlays.length) return
    const id = requestAnimationFrame(() => {
      highlightRef.current?.querySelector(".co-field-hit")?.scrollIntoView({ block: "center", behavior: "smooth" })
    })
    return () => cancelAnimationFrame(id)
  }, [highlightOverlays, pageIndex, fieldKey])

  const showField = (field) => {
    setFieldKey(field.key)
    const next = resolveTarget(section, field, pages)
    setTarget(next)
    const pageNumber = next.page ?? field.page
    if (pageNumber != null) {
      const idx = pages.findIndex((item) => item.page === pageNumber)
      if (idx >= 0) setPageIndex(idx)
    }
  }

  if (!documents.length) {
    return <p style={{ padding: 24, color: "#666" }}>Run verification to open extracted document pages and fields.</p>
  }

  const onTargetPage = target && (target.page == null || display?.page == null || target.page === display.page)

  return (
    <div
      className={`co-viewer${embed ? " co-viewer-embed" : ""}${embed && previewMagnify ? " co-viewer-embed-zoom" : ""}`}
    >
      {!embed ? (
        <div className="co-viewer-docs">
          {documents.map((doc) => {
            const tabId = doc.tabId ?? doc.index
            return (
              <button
                key={tabId}
                type="button"
                className={(section?.tabId ?? section?.index) === tabId ? "on" : ""}
                onClick={() => {
                  onDocIndex?.(tabId)
                  setPageIndex(0)
                }}
              >
                {doc.tabLabel || doc.document || doc.type || `Document ${doc.index + 1}`}
              </button>
            )
          })}
        </div>
      ) : null}

      <div className="co-viewer-split">
        <div className="co-viewer-preview">
          {!embed ? <h2 className="pv-col-title">Document Preview</h2> : null}
          <div className="co-pager">
            <button type="button" disabled={pageIndex <= 0} onClick={() => setPageIndex((value) => Math.max(0, value - 1))}>
              ‹
            </button>
            <span>
              {embed
                ? pages.length
                  ? `Page ${pageIndex + 1} / ${pages.length}`
                  : "No pages"
                : pages.length
                  ? `Page ${pageIndex + 1} (${pageIndex + 1}/${pages.length})`
                  : "No pages"}
              {embed && page?.page != null ? ` (packet p.${page.page})` : ""}
            </span>
            <button
              type="button"
              disabled={pageIndex >= pages.length - 1}
              onClick={() => setPageIndex((value) => Math.min(pages.length - 1, value + 1))}
            >
              ›
            </button>
          </div>
          {activeField && target ? (
            <div className={`co-pv-note co-pv-note-${target.accuracy}`}>
              <b>{activeField.label}</b>
              {activeField.value ? `: ${activeField.value}` : ""}
              <span>
                {onTargetPage
                  ? ACCURACY_NOTE[target.accuracy]
                  : `Highlighted on packet page ${target.page}. Use the page arrows to open it.`}
              </span>
            </div>
          ) : null}
          <div className="co-pv" ref={highlightRef}>
            {!display?.url ? (
              <p style={{ padding: 16, color: "#666" }}>No page preview available.</p>
            ) : display.isPdf ? (
              <>
                <iframe
                  key={`${pdfViewerSrc(display.url, display.page, previewMagnify)}-${section?.tabId ?? section?.index}-${pageIndex}`}
                  title={section.document}
                  src={pdfViewerSrc(display.url, display.page, previewMagnify)}
                  className="co-pv-frame"
                />
                {activeField ? (
                  <p className="co-pv-hint">
                    This page is only available as a PDF, so the highlight cannot be drawn on it. The field is on packet page{" "}
                    {target?.page ?? activeField.page ?? display.page}.
                  </p>
                ) : null}
              </>
            ) : (
              <div className="co-pv-page">
                <img
                  src={display.url}
                  alt={`${section.document} page`}
                  onError={() => {
                    if (display.url) setBroken((current) => ({ ...current, [display.url]: true }))
                  }}
                />
                <FieldRegionOverlay overlays={highlightOverlays} emphasis accuracy={target?.accuracy || "exact"} />
                {!activeField && (display.overlays || []).length ? (
                  <FieldRegionOverlay overlays={display.overlays} />
                ) : null}
              </div>
            )}
          </div>
        </div>

        {!embed ? (
        <div className="co-viewer-fields">
          <h2 className="pv-col-title">Extracted Information</h2>
          {fields.length ? (
            fields.map((field, index) => {
              const fieldLocate = field.locate || field.label
              const corrected = section ? lookupCorrection(corrections, section.index, fieldLocate) : null
              const displayValue = corrected?.value ?? field.value
              const missing = !displayValue || displayValue === "—"
              const heading = field.group && field.group !== fields[index - 1]?.group
              const editing = editingKey === field.key
              return (
                <Fragment key={field.key}>
                  {heading ? <div className="co-ex-group">{field.group}</div> : null}
                  <div className={`co-ex ${fieldKey === field.key ? "act" : ""}`}>
                    <div className="lb">
                      {field.label}
                      {field.pages?.length > 1
                        ? ` · pages ${field.pages.join(", ")}`
                        : field.page != null
                          ? ` · page ${field.page}`
                          : ""}
                    </div>
                    <div className="in co-ex-in">
                      {editing ? (
                        <input
                          className="co-ex-edit-input"
                          defaultValue={missing ? "" : String(displayValue)}
                          autoFocus
                          aria-label={`Edit ${field.label}`}
                          onBlur={(event) => {
                            const next = event.target.value.trim()
                            const original = corrected?.original ?? (field.value && field.value !== "—" ? field.value : "")
                            if (onCorrect && section) {
                              onCorrect(section.index, field.locate || field.label, original, next)
                            }
                            setEditingKey(null)
                          }}
                          onKeyDown={(event) => {
                            if (event.key === "Enter") event.currentTarget.blur()
                            if (event.key === "Escape") setEditingKey(null)
                          }}
                        />
                      ) : (
                        <>
                          <span className="co-ex-val">{missing ? "" : displayValue}</span>
                          {onCorrect ? (
                            <button
                              type="button"
                              className="co-ex-edit-btn"
                              title="Edit field value"
                              onClick={() => setEditingKey(field.key)}
                            >
                              <img src={editIcon} alt="" width={34} height={34} />
                            </button>
                          ) : null}
                        </>
                      )}
                    </div>
                    <div className="rw">
                      <span className={`ch ${missing ? "r" : "g"}`}>
                        {missing ? "Missing" : "Extracted"}
                      </span>
                      <button type="button" className="co-show-btn" onClick={() => showField(field)}>
                        Show in document
                      </button>
                    </div>
                  </div>
                </Fragment>
              )
            })
          ) : (
            <p style={{ padding: 16, color: "#666" }}>No fields extracted for this document.</p>
          )}
        </div>
        ) : null}
      </div>
    </div>
  )
}

/**
 * Page and box for a field. The field's own box wins; otherwise the stored extraction
 * region of the page it was read from; otherwise just the page.
 */
function resolveTarget(section, field, pages) {
  const type = section?.type
  if (field.overlay && toCorners(field.overlay.bbox_norm)) {
    return { page: field.page ?? null, overlay: field.overlay, accuracy: field.accuracy || "exact" }
  }
  const candidates = field.page != null ? pages.filter((item) => item.page === field.page) : pages
  for (const item of candidates) {
    const found = locateInOverlays(type, field.locate || field.label, item.overlays)
    if (found) return { page: item.page, overlay: found.overlay, accuracy: found.accuracy }
  }
  return { page: field.page ?? candidates[0]?.page ?? null, overlay: null, accuracy: "page" }
}

/** Value of a field as stored: strips {value: ...} wrappers. */
function unwrapField(raw) {
  let current = raw
  for (let i = 0; i < 6 && current && typeof current === "object" && !Array.isArray(current) && "value" in current; i += 1) {
    current = current.value
  }
  return current
}

/** A list of people (Director, Details of Managing Directors, UBO Disclosure), or null. */
function rowList(raw) {
  const value = unwrapField(raw)
  if (!Array.isArray(value) || !value.length) return null
  const rows = value.map((item) => unwrapField(item))
  return rows.every((row) => row && typeof row === "object" && !Array.isArray(row)) ? rows : null
}

/** What each list is called per person, and the fields every person on it is expected to have. */
const PERSON_LISTS = {
  director: { group: "Director", expected: ["Name", "Address", "DIN/ PAN/ Passport No."] },
  detailsofmanagingdirectors: { group: "Managing Director", expected: ["Name", "Designation/Status"] },
  ubodisclosure: { group: "UBO", expected: [] },
}

function personListInfo(label) {
  const known = PERSON_LISTS[normKey(label)]
  if (known) return known
  const group = String(label || "").replace(/^details of\s+/i, "").replace(/s$/i, "")
  return { group: group || "Person", expected: [] }
}

const ID_TOKEN = /\b(?:[A-Z]{5}\d{4}[A-Z]|[A-Z]\d{7}|\d{8})\b/g

/** DIN, PAN and passport numbers in one cell, each under its own label. Nothing is guessed: only the printed format decides. */
function splitIdentifiers(text) {
  const found = []
  for (const token of String(text || "").toUpperCase().match(ID_TOKEN) || []) {
    if (found.some((item) => item.value === token)) continue
    const label = /^\d{8}$/.test(token) ? "DIN" : /^[A-Z]{5}\d{4}[A-Z]$/.test(token) ? "PAN" : "Passport No."
    found.push({ label, value: token })
  }
  return found
}

const isIdColumn = (key) => /\b(din|pan|passport)\b/i.test(String(key || "").replace(/[/_]/g, " "))

/** Scalars that only restate a list's column (Name / Address / DIN joined with line breaks). */
function promotedLabels(all, lists) {
  const out = new Set()
  for (const rows of Object.values(lists)) {
    const keys = new Set(rows.flatMap((row) => Object.keys(row)))
    for (const key of keys) {
      const raw = all[key]
      if (raw == null || rowList(raw)) continue
      const parts = String(plain(raw) ?? "")
        .split(/\n|;/)
        .map((part) => part.trim())
        .filter(Boolean)
      const cells = rows.map((row) => String(plain(row[key]) ?? "").trim()).filter(Boolean)
      if (parts.length && parts.every((part) => cells.includes(part))) out.add(key)
    }
  }
  return out
}

/** Pages a person was printed on, from the page records that hold that person's row. */
function pagesOfRow(section, label, row) {
  const name = normKey(plain(row?.Name ?? row?.name))
  const found = []
  for (const page of section.pages || []) {
    const rows = rowList(page.fields?.[label])
    const hit = name ? rows?.some((item) => normKey(plain(item?.Name ?? item?.name)) === name) : false
    const refs = page.field_pages?.[label]
    if (hit && page.page != null && !found.includes(page.page)) found.push(page.page)
    if (hit && Array.isArray(refs)) for (const ref of refs) if (ref != null && !found.includes(ref)) found.push(ref)
  }
  return found.sort((a, b) => a - b)
}

/** One person's fields, each value in its own field. */
function personFields(section, label, row, index, info) {
  const group = `${info.group} ${index + 1}`
  const pagesFor = pagesOfRow(section, label, row)
  const base = { group, page: pagesFor[0] ?? null, pages: pagesFor, overlay: null, accuracy: "page", locate: label }
  const fields = []
  const seen = new Set()
  for (const [key, raw] of Object.entries(row)) {
    const text = displayValue(plain(raw))
    if (text === "—") continue
    if (isIdColumn(key)) {
      const ids = splitIdentifiers(text)
      if (ids.length) {
        for (const id of ids) fields.push({ ...base, label: id.label, value: id.value })
      } else {
        fields.push({ ...base, label: key, value: text })
      }
      seen.add("id")
      continue
    }
    fields.push({ ...base, label: key, value: text })
    seen.add(normKey(key))
  }
  for (const expected of info.expected) {
    const covered = isIdColumn(expected) ? seen.has("id") : seen.has(normKey(expected))
    if (!covered) fields.push({ ...base, label: expected, value: null })
  }
  return fields
}

/** BR keeps its directors in one "A; B" string. They are shown as separate people. */
function brDirectorNames(section, raw) {
  if (section?.type !== "br") return null
  const names = String(plain(raw) ?? "")
    .split(/\n|;/)
    .map((part) => part.trim())
    .filter(Boolean)
  return names.length ? names : null
}

const GST_ADDRESS_PART = /^(buildingno|flatno|nameofpremises|premises|floorno|floor|roadstreet|street|road|locality|citytownvillage|city|district|state|pincode|pin)$/

function flattenFields(section, pages = []) {
  if (!section) return []
  const overlayIndex = indexOverlays(pages)
  const out = []
  const push = (item) => out.push({ ...item, key: `${out.length}:${item.label}` })
  const gst = section.type === "gst"
  const displayLabel = (label) => (gst && label === "Address" ? "Address of Principal Place of Business" : label)
  const pageList = (item) => item.pages || (item.page != null ? [item.page] : [])
  const addPage = (item, ...numbers) => {
    const next = [...pageList(item)]
    for (const number of numbers) if (number != null && !next.includes(number)) next.push(number)
    item.pages = next.sort((a, b) => a - b)
    if (item.page == null && item.pages.length) item.page = item.pages[0]
  }

  const all = section.all_fields || {}
  const preferredName = identityPreferredName(section, all)
  const identityDoc = IDENTITY_DOC_TYPES.has(section?.type)
  const lists = {}
  for (const [label, raw] of Object.entries(all)) {
    const rows = rowList(raw)
    if (rows) lists[label] = rows
  }
  const promoted = promotedLabels(all, lists)
  const directors = []

  for (const [label, raw] of Object.entries(all)) {
    if (lists[label] || promoted.has(label)) continue
    if (identityDoc && isHindiNameField(label)) continue
    if (gst && GST_ADDRESS_PART.test(normKey(label))) continue
    if (raw && typeof raw === "object" && !Array.isArray(raw) && (raw.Name || raw.name)) continue
    if (label === "Directors Name") {
      const names = brDirectorNames(section, raw)
      if (names) {
        names.forEach((name, index) => directors.push({ index, name }))
        continue
      }
    }
    let value = displayValue(plain(raw))
    if (identityDoc && label === "Name" && preferredName) value = preferredName
    else if (identityDoc && label === "Name" && hasDevanagari(value)) value = pickHolderName(all).displayName || value
    // Only a box the value itself carries is exact; page regions are resolved on "Show in document".
    const own = overlayFromValue(label, raw)
    const page = own?.page ?? overlayIndex.get(normKey(label))?.page ?? null
    const missing = value === "—" && (raw == null || raw === "")
    push({
      label: displayLabel(label),
      locate: label,
      value: missing ? null : value,
      page,
      pages: page != null ? [page] : [],
      overlay: own,
      accuracy: own ? "exact" : "page",
    })
  }

  for (const page of section.pages || []) {
    for (const [label, raw] of Object.entries(page.fields || {})) {
      if (rowList(raw) || promoted.has(label)) continue
      if (identityDoc && isHindiNameField(label)) continue
      if (gst && GST_ADDRESS_PART.test(normKey(label))) continue
      if (label === "Directors Name" && directors.length) {
        const text = normKey(plain(raw))
        for (const director of directors) {
          if (text.includes(normKey(director.name))) director.pages = [...(director.pages || []), page.page]
        }
        continue
      }
      const own = overlayFromValue(label, raw)
      let value = displayValue(plain(raw))
      if (identityDoc && label === "Name" && preferredName) value = preferredName
      else if (identityDoc && label === "Name" && hasDevanagari(value)) {
        value = pickHolderName({ ...all, ...(page.fields || {}) }).displayName || value
      }
      const refs = page.field_pages?.[label] || [page.page]
      // The same value read again on another page is one field with several page references.
      const existing = out.find(
        (item) => item.locate === label && (item.page == null || (item.value ?? "—") === value),
      )
      if (existing) {
        addPage(existing, ...refs)
        if (!existing.overlay && own) {
          existing.overlay = own
          existing.accuracy = "exact"
        }
        continue
      }
      push({
        label: displayLabel(label),
        locate: label,
        value,
        page: page.page,
        pages: refs.filter((ref) => ref != null),
        overlay: own,
        accuracy: own ? "exact" : "page",
      })
    }
  }

  for (const director of directors) {
    const pagesFor = [...new Set(director.pages || [])].sort((a, b) => a - b)
    push({
      group: `Director ${director.index + 1}`,
      label: "Name",
      locate: "Directors Name",
      value: director.name,
      page: pagesFor[0] ?? null,
      pages: pagesFor,
      overlay: null,
      accuracy: "page",
    })
  }

  // One group per person. Each person's name, address and DIN / PAN / passport stay in their own fields.
  const perPerson = new Set()
  for (const [label, rows] of Object.entries(lists)) {
    const info = personListInfo(label)
    for (const expected of info.expected) perPerson.add(expected)
    rows.forEach((row, index) => {
      for (const field of personFields(section, label, row, index, info)) push(field)
    })
  }

  for (const missing of section.missing_fields || []) {
    if (out.some((item) => item.label === missing || item.locate === missing)) continue
    // A person's own missing fields are listed under that person, not once for the whole document.
    if (lists[missing] || perPerson.has(missing)) continue
    if (missing === "Directors Name" && directors.length) continue
    push({ label: displayLabel(missing), locate: missing, value: null, page: null, pages: [], overlay: null, accuracy: "page" })
  }
  return out.slice(0, 120)
}

function indexOverlays(pages) {
  const map = new Map()
  for (const page of pages || []) {
    for (const item of page.overlays || []) {
      const overlay = normalizeOverlay(item)
      if (!overlay) continue
      for (const key of [item.label, item.field_key]) {
        if (!key) continue
        const nk = normKey(key)
        if (!map.has(nk)) map.set(nk, { overlay, page: page.page })
      }
    }
  }
  return map
}

function overlayFromValue(label, raw) {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return null
  const bbox = raw.bbox_norm || raw.box || raw.bbox
  const overlay = normalizeOverlay({
    label,
    field_key: raw.field_key || label,
    bbox_norm: Array.isArray(bbox) ? bbox : null,
    page: raw.page,
  })
  if (!overlay) return null
  return { ...overlay, page: raw.page ?? null }
}

/** Accept [x0,y0,x1,y1] corners, or [x,y,w,h] when the far edge would be below/left of origin. */
function normalizeOverlay(item) {
  if (!item) return null
  const raw = item.bbox_norm || item.box || item.bbox
  if (!Array.isArray(raw) || raw.length < 4) return null
  const [a, b, c, d] = raw.map(Number)
  if ([a, b, c, d].some((n) => !Number.isFinite(n))) return null
  const bbox = c < a || d < b ? [a, b, a + c, b + d] : [a, b, c, d]
  return {
    label: item.label || item.field_key || "",
    field_key: item.field_key || item.label || "",
    bbox_norm: bbox,
  }
}

function normKey(value) {
  return String(value || "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "")
}

/** Same page resolution as dashboard ViewerTab (preview_url + local fallback). */
function buildPages(app, section, localFiles) {
  if (!section) return []
  const wanted = section.pdf_pages?.length ? section.pdf_pages : null
  const docs = documentsForSection(app, section)
  const pageItems = new Map()
  const overlayByPage = new Map()
  for (const doc of docs) {
    for (const item of doc?.business_pages || []) {
      if (item?.page == null || (wanted && !wanted.includes(item.page))) continue
      if (!overlayByPage.has(item.page)) overlayByPage.set(item.page, item.field_overlays || [])
    }
    for (const item of doc?.pages || []) {
      if (item?.page == null || (wanted && !wanted.includes(item.page))) continue
      if (!pageItems.has(item.page)) pageItems.set(item.page, item)
      if (item.field_overlays?.length && !overlayByPage.has(item.page)) {
        overlayByPage.set(item.page, item.field_overlays)
      }
    }
  }
  const numbers = [...(wanted || pageItems.keys())].sort((left, right) => left - right)
  const local = localFallback(app, section.source || docs[0] || {}, localFiles)

  if (numbers.length) {
    return numbers.map((page) => {
      const item = pageItems.get(page) || { page }
      const overlays = (item.field_overlays || overlayByPage.get(page) || []).map(normalizeOverlay).filter(Boolean)
      const fallback = local
        ? {
            page,
            url: local.isPdf ? `${local.url}#page=${page}` : local.url,
            isPdf: local.isPdf,
            overlays: local.isPdf ? [] : overlays,
          }
        : null
      return {
        page,
        url: item.preview_url || item.image_url || item.url || null,
        isPdf: false,
        overlays,
        fallback,
      }
    })
  }

  const sectionPages = []
  for (const page of section.pages || []) {
    const url = page.preview_url || page.image_url || page.url || null
    const overlays = (page.field_overlays || page.overlays || []).map(normalizeOverlay).filter(Boolean)
    sectionPages.push({
      page: page.page,
      url,
      isPdf: /\.pdf($|\?)/i.test(url || "") || Boolean(page.is_pdf),
      overlays,
      fallback: local
        ? {
            page: page.page,
            url: local.isPdf ? `${local.url}#page=${page.page || 1}` : local.url,
            isPdf: local.isPdf,
            overlays: [],
          }
        : null,
    })
  }
  if (sectionPages.length) return sectionPages

  if (local) {
    return [{ page: 1, url: local.url, isPdf: local.isPdf, overlays: [], fallback: null }]
  }
  return []
}

function documentsForSection(app, section) {
  if (section.index === 0 || section.key === "onboarding_form" || section.type === "onboarding_form") {
    return [app.result?.form || section.source].filter(Boolean)
  }
  const wanted = new Set(section.pdf_pages || [])
  const docs = app.result?.kyc_documents || []
  const byPages =
    wanted.size && docs.length
      ? docs.filter((doc) => {
          const pages = doc?.packet_pages || (doc?.pages || []).map((item) => item.page)
          return (pages || []).some((page) => wanted.has(page))
        })
      : []
  const sources = [...(section.merged_sources || []), section.source, ...byPages].filter(Boolean)
  const unique = []
  for (const doc of sources) {
    if (!unique.includes(doc)) unique.push(doc)
  }
  if (unique.length) return unique
  if (docs.length) return docs
  return []
}

function localFallback(app, source, localFiles) {
  if (!localFiles?.length) return null
  if (source?.filename) {
    const byName = localFiles.find((item) => item.name === source.filename)
    if (byName?.url) return { url: byName.url, isPdf: !isImageName(byName.name) }
  }
  if (app.mode === "packet" || app.mode === "image") {
    const match = localFiles.find((item) => item.role === "form") || localFiles[0]
    if (!match?.url) return null
    return { url: match.url, isPdf: !isImageName(match.name) }
  }
  const match = localFiles.find((item) => item.name === source?.filename)
  if (!match?.url) return null
  return { url: match.url, isPdf: !isImageName(match.name) }
}

function pdfViewerSrc(url, page, magnify = false) {
  if (!url) return ""
  const base = String(url).split("#")[0]
  const pageNo = Number(page) > 0 ? Number(page) : 1
  const zoom = magnify ? 165 : "page-fit"
  return `${base}#page=${pageNo}&navpanes=0&toolbar=0&statusbar=0&messages=0&scrollbar=1&view=FitH&zoom=${zoom}`
}
