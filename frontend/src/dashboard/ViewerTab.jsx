import { useMemo, useState } from "react"

import DocumentPreviewModal from "../components/DocumentPreviewModal.jsx"
import FieldRegionOverlay from "../components/FieldRegionOverlay.jsx"
import { displayValue } from "../utils/display.js"
import { oneTabPerType, normalizeDocumentType } from "./documentTabs.js"
import { isImageName, plain } from "./model.js"
import { Badge } from "./ui.jsx"

export default function ViewerTab({ app, derived, docIndex, onDocIndex, localFiles, onCorrect }) {
  const documents = useMemo(() => oneTabPerType(derived.view?.documents || []), [derived.view])
  const section = documents.find((doc) => doc.tabId === docIndex || doc.index === docIndex) || documents[0]
  const [position, setPosition] = useState({ section: null, page: 0 })
  const [broken, setBroken] = useState({})
  const [fullscreen, setFullscreen] = useState(false)

  const pages = useMemo(() => buildPages(app, section, localFiles), [app, section, localFiles])
  const activeTabId = section?.tabId ?? section?.index
  const sameSection = position.section === activeTabId
  const pageIndex = sameSection ? Math.min(Math.max(position.page, 0), Math.max(pages.length - 1, 0)) : 0
  const page = pages[pageIndex]
  const setPageIndex = (change) =>
    setPosition({
      section: activeTabId,
      page: typeof change === "function" ? change(pageIndex) : change,
    })

  if (!section) {
    return <div className="box mu">No extracted documents yet. Upload documents and run verification from the Checklist tab.</div>
  }

  const serverBroken = page && broken[page.url]
  const display = page && (!page.url || serverBroken) && page.fallback ? page.fallback : page
  const pageFields = filterFieldsForDoc(
    section,
    (section.pages || []).find((item) => item.page === page?.page)?.fields,
  )
  const missingFields = filterLabelsForDoc(section, section.missing_fields || [])

  return (
    <>
      <div className="row" style={{ marginBottom: 10 }}>
        {documents.map((doc) => {
          const tabId = doc.tabId ?? doc.index
          return (
            <button
              key={tabId}
              className={tabId === activeTabId ? "p" : ""}
              onClick={() => {
                onDocIndex(tabId)
                // Always open a document tab on its first page (not the last page viewed).
                setPosition({ section: tabId, page: 0 })
              }}
            >
              {doc.tabLabel || doc.document || `Document ${doc.index + 1}`}
            </button>
          )
        })}
      </div>
      <div className="split">
        <div className="box">
          <div className="row" style={{ marginBottom: 8 }}>
            {display?.url && !display.isPdf ? <button onClick={() => setFullscreen(true)}>Full screen</button> : null}
            <button
              aria-label="Previous page"
              disabled={pageIndex <= 0}
              onClick={() => setPageIndex((value) => Math.max(0, value - 1))}
            >
              &lt;
            </button>
            <span>
              {pages.length
                ? `Page ${pageIndex + 1} of ${pages.length}${page?.page != null ? ` (packet p.${page.page})` : ""}`
                : "No pages"}
            </span>
            <button
              aria-label="Next page"
              disabled={pageIndex >= pages.length - 1}
              onClick={() => setPageIndex((value) => Math.min(pages.length - 1, value + 1))}
            >
              &gt;
            </button>
          </div>
          <div className="page-stage page-stage-fit">
            {!display?.url ? (
              <p className="mu sm" style={{ padding: 16 }}>
                {serverBroken
                  ? "The server no longer has this page preview (previews are kept for a few hours). Run verification again to regenerate it."
                  : "No page preview is available for this document."}
              </p>
            ) : display.isPdf ? (
              <iframe
                key={`${pdfViewerSrc(display.url, display.page)}-${section.index}-${pageIndex}`}
                title={section.document}
                src={pdfViewerSrc(display.url, display.page)}
                className="page-stage-frame"
              />
            ) : (
              <div className="zoom page-stage-page">
                <img
                  src={display.url}
                  alt={`${section.document} page ${display.page}`}
                  onError={() => setBroken((current) => ({ ...current, [display.url]: true }))}
                />
                <FieldRegionOverlay overlays={display.overlays} />
              </div>
            )}
          </div>
          {serverBroken && display?.url ? (
            <p className="mu sm" style={{ marginBottom: 0 }}></p>
          ) : null}
          {display?.overlays?.length ? (
            <p className="mu sm" style={{ marginBottom: 0 }}>Outlined regions show where fields were read on this page.</p>
          ) : null}
        </div>

        <div className="box">
          <h3>Extracted fields – {section.document}</h3>
          <FieldTable section={section} onCorrect={onCorrect} />
          {missingFields.length ? (
            <p className="sm" style={{ marginBottom: 0 }}>
              <Badge status="Missing">Missing</Badge> Expected but not captured: {missingFields.join(", ")}
            </p>
          ) : null}
          {pageFields && Object.keys(pageFields).length ? (
            <details style={{ marginTop: 12 }}>
              <summary className="sm">Values read on page {page.page}</summary>
              <div className="tw" style={{ marginTop: 6 }}>
                <table className="dt">
                  <tbody>
                    {Object.entries(pageFields).map(([label, value]) => (
                      <tr key={label}>
                        <td>{label}</td>
                        <td className="wrap">
                          <Value value={value} />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </details>
          ) : null}
        </div>
      </div>

      <DocumentPreviewModal
        open={fullscreen}
        title={section.document}
        filename={section.source?.filename}
        pages={pages
          .map((item) => (item.url && !broken[item.url] ? item : item.fallback))
          .filter(Boolean)
          .map((item) => ({ page: item.page, url: item.url, isPdf: item.isPdf, field_overlays: item.overlays }))}
        onClose={() => setFullscreen(false)}
      />
    </>
  )
}

function FieldTable({ section, onCorrect }) {
  const type = sectionDocType(section)
  const rules = fieldRulesForType(type)
  const fields = filterFieldsForDoc(section, section.all_fields || {})
  const labels = rules
    ? rules.map((rule) => rule.label)
    : (() => {
        const list = Object.keys(fields)
        for (const missing of filterLabelsForDoc(section, section.missing_fields || [])) {
          if (!list.includes(missing)) list.push(missing)
        }
        return list
      })()

  if (!labels.length && !personGroups(section).length) {
    return <p className="mu sm">No fields were extracted from this document.</p>
  }

  return (
    <div className="tw">
      <table className="dt">
        <thead>
          <tr>
            <th>Field</th>
            <th>Value (editable)</th>
            <th>Status</th>
          </tr>
        </thead>
        <tbody>
          {labels.map((label) => {
            const value = fields[label]
            const correction = section.corrected?.[label]
            const editable = value == null || typeof value !== "object"
            const text = editable ? plain(value) : ""
            const status = correction ? "Corrected" : text || !editable ? "Extracted" : "Missing"
            return (
              <tr key={label}>
                <td>{label}</td>
                <td style={{ minWidth: 200 }}>
                  {editable ? (
                    <input
                      key={`${section.index}-${label}-${text}`}
                      defaultValue={text}
                      style={{ width: "100%" }}
                      aria-label={label}
                      onKeyDown={(event) => {
                        if (event.key === "Enter") event.currentTarget.blur()
                      }}
                      onBlur={(event) => {
                        const next = event.target.value.trim()
                        if (next === text) return
                        onCorrect(section.index, label, correction ? correction.original : text, next)
                      }}
                    />
                  ) : (
                    <Value value={value} />
                  )}
                  {correction ? <div className="mu sm">Original OCR: {correction.original || "—"}</div> : null}
                </td>
                <td>
                  <Badge status={status} />
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
      {rules ? null : <PersonGroups people={personGroups(section)} groups={personGroupNames(section)} />}
    </div>
  )
}

function personGroups(section) {
  return Array.isArray(section?.individuals) ? section.individuals : []
}

function groupBlock(person, group) {
  const block = person?.[group]
  if (block && typeof block === "object" && !Array.isArray(block)) return block
  if (group !== "Form Details") return null
  const flat = {}
  for (const [key, value] of Object.entries(person || {})) {
    if (value == null || typeof value === "object") continue
    flat[key] = value
  }
  return Object.keys(flat).length ? flat : null
}

function PersonGroups({ people, groups = ["PAN", "Aadhaar", "Form Details"] }) {
  if (!people.length) return null
  return (
    <div style={{ marginTop: 16 }}>
      {people.map((person, index) => (
        <div key={index} style={{ marginTop: 12 }}>
          <div className="mu">Person {index + 1}</div>
          {groups.map((group) => {
            const block = groupBlock(person, group)
            if (!block || typeof block !== "object" || Array.isArray(block)) return null
            const entries = Object.entries(block).filter(([, value]) => value != null && String(value).trim() !== "")
            if (!entries.length) return null
            return (
              <table className="dt" key={group} style={{ marginTop: 8 }}>
                <thead>
                  <tr>
                    <th>{group}</th>
                    <th>Value</th>
                  </tr>
                </thead>
                <tbody>
                  {entries.map(([label, value]) => (
                    <tr key={label}>
                      <td>{label}</td>
                      <td>{displayValue(value)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )
          })}
        </div>
      ))}
    </div>
  )
}

function sectionDocType(section) {
  return normalizeDocumentType(section)
}

function pdfViewerSrc(url, page) {
  if (!url) return ""
  const base = String(url).split("#")[0]
  const pageNo = Number(page) > 0 ? Number(page) : 1
  // Single-page fit for the selected document page only. Navigation uses < / >, not PDF scroll.
  return `${base}#page=${pageNo}&navpanes=0&toolbar=0&statusbar=0&messages=0&scrollbar=0&view=Fit&zoom=page-fit`
}

function personGroupNames(section) {
  const type = sectionDocType(section)
  if (type === "pan") return ["PAN"]
  if (type === "aadhaar" || type === "aadhar") return ["Aadhaar"]
  return ["PAN", "Aadhaar", "Form Details"]
}

const NAME_BLOCKLIST = new Set([
  "fathername",
  "father",
  "mothername",
  "mother",
  "husbandname",
  "tradename",
  "legalname",
  "firmname",
  "companyname",
  "entityname",
  "bankname",
  "branchname",
])

const PAN_FIELD_RULES = [
  { label: "Name", kind: "name" },
  { label: "PAN Number", kind: "pan" },
  { label: "DOB", kind: "dob" },
]

const AADHAAR_FIELD_RULES = [
  { label: "Name", kind: "name" },
  { label: "Aadhaar Number", kind: "aadhaar" },
  { label: "DOB", kind: "dob" },
  { label: "Address", kind: "address" },
]

/** Identity cards must stay separate (company PAN vs each director). */
const IDENTITY_DOC_TYPES = new Set(["pan", "aadhaar", "aadhar", "passport", "driving_licence"])

function fieldRulesForType(type) {
  if (type === "pan") return PAN_FIELD_RULES
  if (type === "aadhaar" || type === "aadhar") return AADHAAR_FIELD_RULES
  return null
}

function compactFieldLabel(label) {
  return String(label || "")
    .toLowerCase()
    .replace(/[^a-z0-9]/g, "")
}

function unwrapFieldValue(value) {
  if (value && typeof value === "object" && !Array.isArray(value) && "value" in value) return value.value
  return value
}

function labelMatchesKind(kind, label) {
  const compact = compactFieldLabel(label)
  if (!compact) return false
  if (kind === "name") {
    if (NAME_BLOCKLIST.has(compact) || [...NAME_BLOCKLIST].some((token) => compact.includes(token))) return false
    return (
      compact === "name" ||
      compact === "fullname" ||
      compact === "customername" ||
      compact === "accountholdername" ||
      compact === "applicantname" ||
      compact === "applicantfullname" ||
      compact === "nameasperpan" ||
      compact === "nameasperaadhaar" ||
      compact === "nameasperaadhar" ||
      compact.endsWith("fullname") ||
      (compact.includes("name") && !compact.includes("father") && !compact.includes("mother"))
    )
  }
  if (kind === "pan") {
    return (
      compact === "pan" ||
      compact === "panno" ||
      compact === "pannumber" ||
      compact === "panid" ||
      compact === "pancard" ||
      compact === "permanentaccountnumber" ||
      compact.includes("pannumber") ||
      compact.includes("permanentaccount")
    )
  }
  if (kind === "aadhaar") {
    return (
      compact === "aadhaar" ||
      compact === "aadhar" ||
      compact === "aadhaarno" ||
      compact === "aadharno" ||
      compact === "aadhaarnumber" ||
      compact === "aadharnumber" ||
      compact === "uid" ||
      compact === "uidai" ||
      compact === "uidnumber" ||
      compact.includes("aadhaarnumber") ||
      compact.includes("aadharnumber")
    )
  }
  if (kind === "dob") {
    return (
      compact === "dob" ||
      compact === "dateofbirth" ||
      compact === "birthdate" ||
      compact === "birth" ||
      compact === "yob" ||
      compact === "yearofbirth" ||
      compact.includes("dateofbirth") ||
      compact.includes("birthdate")
    )
  }
  if (kind === "address") {
    return (
      compact === "address" ||
      compact === "permanentaddress" ||
      compact === "residentialaddress" ||
      compact === "currentaddress" ||
      compact === "mailingaddress" ||
      compact === "fulladdress" ||
      (compact.includes("address") && !compact.includes("email"))
    )
  }
  return false
}

function keepFieldLabel(type, label) {
  const rules = fieldRulesForType(type)
  if (!rules) return true
  return rules.some((rule) => labelMatchesKind(rule.kind, label))
}

function takeSourceValue(source, label, value) {
  const plain = unwrapFieldValue(value)
  if (isBlank(plain)) return
  if (source[label] == null || source[label] === "") source[label] = plain
}

function flattenFieldSource(section, fields) {
  const source = {}
  if (fields && typeof fields === "object" && !Array.isArray(fields)) {
    for (const [label, value] of Object.entries(fields)) takeSourceValue(source, label, value)
  }
  for (const page of section?.pages || []) {
    const pageFields = page?.fields
    if (!pageFields || typeof pageFields !== "object") continue
    for (const [label, value] of Object.entries(pageFields)) takeSourceValue(source, label, value)
  }
  for (const person of personGroups(section)) {
    if (!person || typeof person !== "object") continue
    for (const group of personGroupNames(section)) {
      const block = groupBlock(person, group)
      if (!block) continue
      for (const [label, value] of Object.entries(block)) takeSourceValue(source, label, value)
    }
    for (const [label, value] of Object.entries(person)) {
      if (value != null && typeof value === "object") continue
      takeSourceValue(source, label, value)
    }
  }
  return source
}

function filterFieldsForDoc(section, fields) {
  try {
    if (!fields || typeof fields !== "object" || Array.isArray(fields)) {
      if (!section) return {}
    }
    const type = sectionDocType(section)
    const rules = fieldRulesForType(type)
    if (!rules) return fields && typeof fields === "object" && !Array.isArray(fields) ? fields : {}

    const source = flattenFieldSource(section, fields)
    const out = {}
    for (const rule of rules) {
      const hit = Object.entries(source).find(([label, value]) => {
        try {
          return labelMatchesKind(rule.kind, label) && !isBlank(unwrapFieldValue(value))
        } catch {
          return false
        }
      })
      if (hit) out[rule.label] = unwrapFieldValue(hit[1])
    }
    return out
  } catch {
    return fields && typeof fields === "object" && !Array.isArray(fields) ? fields : {}
  }
}

function filterLabelsForDoc(section, labels) {
  try {
    const type = sectionDocType(section)
    const rules = fieldRulesForType(type)
    if (!rules) return Array.isArray(labels) ? labels : []
    const list = Array.isArray(labels) ? labels : []
    return rules
      .map((rule) => rule.label)
      .filter((label) => list.some((item) => labelMatchesKind(rule.kind, item) || item === label))
  } catch {
    return Array.isArray(labels) ? labels : []
  }
}

function Value({ value }) {
  if (Array.isArray(value)) {
    if (!value.length) return "—"
    if (value.every((row) => row && typeof row === "object" && !Array.isArray(row))) {
      const columns = [...new Set(value.flatMap((row) => Object.keys(row)))]
      return (
        <table className="dt">
          <thead>
            <tr>
              {columns.map((column) => (
                <th key={column}>{column}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {value.map((row, index) => (
              <tr key={index}>
                {columns.map((column) => (
                  <td key={column}>{displayValue(row[column])}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      )
    }
    return displayValue(value)
  }
  if (value && typeof value === "object" && !("value" in value)) {
    return (
      <span>
        {Object.entries(value).map(([key, item]) => (
          <span key={key} style={{ display: "block" }}>
            <span className="mu">{key}: </span>
            {displayValue(item)}
          </span>
        ))}
      </span>
    )
  }
  return displayValue(value)
}

function isBlank(value) {
  return value == null || value === "" || (Array.isArray(value) && !value.length)
}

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
    }
  }
  const numbers = [...(wanted || pageItems.keys())].sort((left, right) => left - right)
  const local = localFallback(app, section.source || docs[0] || {}, localFiles)
  return numbers.map((page) => {
    const item = pageItems.get(page) || { page }
    const overlays = item.field_overlays || overlayByPage.get(page) || []
    const fallback = local
      ? {
          page,
          url: local.isPdf ? `${local.url}#page=${page}` : local.url,
          isPdf: local.isPdf,
          overlays: local.isPdf ? [] : overlays,
        }
      : null
    return { page, url: item.preview_url || null, isPdf: false, overlays, fallback }
  })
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
  let match = null
  if (app.mode === "packet" || app.mode === "image") match = localFiles[0]
  else match = localFiles.find((item) => item.name === source.filename)
  if (!match) return null
  return { url: match.url, isPdf: !isImageName(match.name) }
}
