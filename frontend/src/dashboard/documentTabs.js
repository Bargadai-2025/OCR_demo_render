import { docLabel, resolveDocKey } from "./model.js"

const IDENTITY_DOC_TYPES = new Set(["pan", "aadhaar", "aadhar"])

const VIEWER_TAB_ORDER = [
  "onboarding_form",
  "ubo_ca",
  "br",
  "aoa",
  "moa",
  "gst",
  "coi",
  "pan",
  "aadhaar",
]

/** Short tab titles for merged document types. */
const SHORT_TAB_LABEL = {
  onboarding_form: "Account Opening Form",
  moa: "MOA",
  aoa: "AOA",
  gst: "GST",
  coi: "COI",
  ubo_ca: "CA Shareholding",
  br: "Board Resolution",
  pan: "PAN",
  aadhaar: "Aadhaar",
  debit_card_application: "Debit Card",
  cib: "CIB",
}

/**
 * Normalize a view section to one canonical document-type key.
 * Aliases like "Memorandum of Association", "moa_pages", "GST Registration"
 * collapse to moa / gst / etc.
 */
export function normalizeDocumentType(doc) {
  if (!doc) return "unknown"
  if (doc.type === "onboarding_form" || doc.index === 0) return "onboarding_form"

  const hints = [
    doc.key,
    doc.type,
    doc.document,
    doc.source?.rule_document_type,
    doc.source?.document_type,
    doc.source?.title,
    doc.source?.filename,
  ]
  const resolved = resolveDocKey(...hints)
  if (resolved) return resolved === "aadhar" ? "aadhaar" : resolved

  const blob = hints
    .map((hint) => String(hint || "").toLowerCase().replaceAll("_", " "))
    .join(" ")
  if (/\bpan\b|permanent\s*account/.test(blob)) return "pan"
  if (/aadhaa?r|uidai/.test(blob)) return "aadhaar"
  if (/\bgst\b|goods\s*and\s*services?\s*tax|gstin/.test(blob)) return "gst"
  if (/memorandum|\bmoa\b/.test(blob)) return "moa"
  if (/articles|\baoa\b/.test(blob)) return "aoa"
  if (/incorporation|\bcoi\b/.test(blob)) return "coi"
  if (/board\s*resolution|\bbr\b/.test(blob)) return "br"

  const fallback = String(doc.key || doc.type || "unknown")
    .toLowerCase()
    .replace(/_\d+$/, "")
  return fallback || "unknown"
}

export function tabLabelForType(type, doc) {
  if (SHORT_TAB_LABEL[type]) return SHORT_TAB_LABEL[type]
  if (doc?.document && !/unknown/i.test(doc.document)) return doc.document
  return docLabel(type) || type
}

/**
 * One viewer tab per unique document type.
 * Identity docs (PAN / Aadhaar) stay separate so company vs director records do not merge.
 * All pages / fields from alias variants are merged into that single tab.
 */
export function oneTabPerType(documents) {
  const groups = new Map()
  const identityByType = new Map()

  for (const doc of documents || []) {
    const type = normalizeDocumentType(doc)
    if (IDENTITY_DOC_TYPES.has(type)) {
      const normalized = type === "aadhar" ? "aadhaar" : type
      if (!identityByType.has(normalized)) identityByType.set(normalized, [])
      identityByType.get(normalized).push({ ...doc, key: normalized, type: normalized })
      continue
    }
    if (!groups.has(type)) groups.set(type, [])
    groups.get(type).push(doc)
  }

  const known = VIEWER_TAB_ORDER.filter((type) => groups.has(type) || identityByType.has(type))
  const rest = [...groups.keys(), ...identityByType.keys()].filter((type) => !VIEWER_TAB_ORDER.includes(type))
  const out = []

  for (const type of [...known, ...rest]) {
    if (identityByType.has(type)) {
      const tabs = identityByType.get(type).sort((left, right) => firstPage(left) - firstPage(right))
      const baseLabel = SHORT_TAB_LABEL[type] || type
      tabs.forEach((doc, offset) => {
        const company = doc.holder_kind === "company" || String(doc.document || "").toLowerCase().includes("company")
        const label =
          type === "pan" && company
            ? tabs.length > 1
              ? `PAN (Company) ${offset + 1}`
              : "PAN (Company)"
            : tabs.length > 1
              ? `${baseLabel} ${offset + 1}`
              : baseLabel
        out.push({
          ...doc,
          tabId: `${normalizedTabId(doc, type)}-${offset}`,
          tabLabel: label,
          document: label,
        })
      })
      continue
    }

    if (groups.has(type)) {
      const merged = mergeSameType(groups.get(type), type)
      const label = tabLabelForType(type, merged)
      out.push({
        ...merged,
        tabId: `type:${type}`,
        tabLabel: label,
        document: label,
      })
    }
  }
  return out
}

function normalizedTabId(doc, type) {
  const pages = (doc.pdf_pages || []).join("-") || String(doc.index ?? "x")
  return `${type}-${pages}`
}

function mergeSameType(sections, type) {
  const ordered = [...sections].sort((left, right) => firstPage(left) - firstPage(right))
  const base = ordered[0]
  const withType = { ...base, key: type || base.key, type: type || base.type }
  if (ordered.length === 1) return withType

  const pdfPages = []
  const pages = []
  const allFields = {}
  const missing = []
  const individuals = []
  const entityFields = {}
  const missingEntity = []
  const sources = []

  for (const section of ordered) {
    for (const page of section.pdf_pages || []) {
      if (!pdfPages.includes(page)) pdfPages.push(page)
    }
    pages.push(...(section.pages || []))
    for (const [label, value] of Object.entries(section.all_fields || {})) {
      allFields[label] = preferField(allFields[label], value)
    }
    for (const [label, value] of Object.entries(section.entity_fields || {})) {
      if (!isBlank(value)) entityFields[label] = preferField(entityFields[label], value)
    }
    for (const label of section.missing_fields || []) {
      if (!missing.includes(label)) missing.push(label)
    }
    for (const label of section.missing_entity || []) {
      if (!missingEntity.includes(label)) missingEntity.push(label)
    }
    individuals.push(...(section.individuals || []))
    if (section.source) sources.push(section.source)
  }

  pdfPages.sort((left, right) => left - right)
  pages.sort((left, right) => (left.page || 0) - (right.page || 0))

  return {
    ...withType,
    pdf_pages: pdfPages,
    pages,
    all_fields: allFields,
    entity_fields: Object.keys(entityFields).length ? entityFields : withType.entity_fields,
    missing_fields: missing.filter((label) => isBlank(allFields[label])),
    missing_entity: missingEntity.length ? missingEntity : withType.missing_entity,
    individuals,
    // Keep primary source; list extras for page lookup helpers.
    source: withType.source || sources[0],
    merged_sources: sources,
  }
}

function firstPage(section) {
  const pages = section.pdf_pages || []
  return pages.length ? Math.min(...pages) : section.index || 0
}

function preferField(current, incoming) {
  if (isBlank(current)) return incoming
  if (isBlank(incoming)) return current
  if (Array.isArray(current) && Array.isArray(incoming)) return incoming.length > current.length ? incoming : current
  return current
}

function isBlank(value) {
  return value == null || value === "" || (Array.isArray(value) && !value.length)
}

/**
 * Map a checklist section index or viewer tab id to the active oneTabPerType entry.
 */
export function resolveViewerSection(documents, docIndex, viewDocuments = []) {
  if (!documents?.length) return null
  const direct = documents.find((doc) => doc.tabId === docIndex || doc.index === docIndex)
  if (direct) return direct

  const asNumber = Number(docIndex)
  if (Number.isFinite(asNumber)) {
    const byIndex = documents.find((doc) => doc.index === asNumber)
    if (byIndex) return byIndex

    const raw = (viewDocuments || []).find((doc) => doc.index === asNumber)
    if (raw) {
      const type = normalizeDocumentType(raw)
      const byType = documents.find((doc) => doc.type === type && String(doc.tabId || "").startsWith("type:"))
      if (byType) return byType
      const byTabPrefix = documents.find((doc) => String(doc.tabId || "").split("-")[0] === type)
      if (byTabPrefix) return byTabPrefix
    }
  }

  return documents[0]
}

/** Tab key for CompanyApp / Viewer when opening from the checklist. */
export function viewerTabIdForSectionIndex(documents, sectionIndex, viewDocuments = []) {
  const section = resolveViewerSection(documents, sectionIndex, viewDocuments)
  return section?.tabId ?? section?.index ?? sectionIndex
}
