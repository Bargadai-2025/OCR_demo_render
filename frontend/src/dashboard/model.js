import { buildFieldsByDocumentType, lookupEntityValue, lookupFieldValue } from "../utils/crossDataConsistency.js"
import {
  directorDisplayName,
  isRanjitVermaDirectorName,
} from "../company/directorDisplay.js"
import {
  entityScopedFields,
  isEntityPan,
  isIndividualPan,
  isKnownPersonName,
  looksLikeCompanyName,
  resolveIdentities,
} from "../company/identity.js"
import { deepPlainValue, displayValue, fieldLabel, sourceTabLabel } from "../utils/display.js"
import { buildValidationViewFromResult, refreshValidationViewFromSources } from "../utils/validationViewFallback.js"

export const MANDATORY = "Mandatory"
export const CONDITIONAL = "Conditional"

/** Requirement levels are an operations policy, not backend output. Settings lists them for confirmation. */
export const CHECKLIST_GROUPS = [
  {
    id: "form",
    title: "Account Opening Form",
    items: [{ key: "onboarding_form", label: "Onboarding form", requirement: MANDATORY }],
  },
  {
    id: "establishment",
    title: "Company Establishment",
    items: [
      { key: "coi", label: "Certificate of Incorporation (COI)", requirement: MANDATORY },
      { key: "moa", label: "Memorandum of Association (MOA)", requirement: MANDATORY },
      { key: "aoa", label: "Articles of Association (AOA)", requirement: MANDATORY },
    ],
  },
  {
    id: "ownership",
    title: "Beneficial Ownership",
    items: [{ key: "ubo_ca", label: "UBO declaration / CA certificate", requirement: MANDATORY }],
  },
  {
    id: "board",
    title: "Board & Authorisation",
    items: [{ key: "br", label: "Board Resolution for opening account", requirement: MANDATORY }],
  },
  {
    id: "business",
    title: "Business & Supporting",
    items: [
      { key: "gst", label: "GST registration", requirement: CONDITIONAL },
      { key: "debit_card_application", label: "Debit card application", requirement: CONDITIONAL },
      { key: "cib", label: "Corporate Internet Banking (CIB) form", requirement: CONDITIONAL },
    ],
  },
  {
    id: "kyc",
    title: "KYC – Directors & Signatories",
    items: [
      { key: "pan", label: "PAN card", requirement: MANDATORY },
      { key: "aadhaar", label: "Aadhaar", requirement: CONDITIONAL },
      { key: "passport", label: "Passport", requirement: CONDITIONAL },
      { key: "driving_licence", label: "Driving licence", requirement: CONDITIONAL },
    ],
  },
]

const DOC_DEFS = new Map(CHECKLIST_GROUPS.flatMap((group) => group.items.map((item) => [item.key, item])))

const DOC_KEY_PATTERNS = [
  ["onboarding_form", /onboarding|account\s*opening|application\s*form|non[-\s]?individual/],
  ["gst", /\bgst(?:in)?\b|goods\s*and\s*services?\s*tax|gst\s*reg/],
  ["coi", /incorporation|\bcoi\b|certificate\s*of\s*incorporation/],
  ["moa", /memorandum(?:\s*of\s*association)?|\bmoa\b/],
  ["aoa", /articles(?:\s*of\s*association)?|\baoa\b/],
  ["ubo_ca", /beneficial|\bubo|chartered\s*accountant|shareholding\s*certificate/],
  ["br", /board\s*resolution|\bbr\b/],
  ["debit_card_application", /debit\s*card/],
  ["cib", /internet\s*banking|\bcib\b/],
  ["aadhaar", /aadhaa?r|uidai/],
  ["pan", /\bpan\b|permanent\s*account/],
  ["passport", /passport/],
  ["driving_licence", /driving|licen[cs]e/],
]

/** Map a backend document type / source label / filename to a checklist key. */
export function resolveDocKey(...hints) {
  for (const hint of hints) {
    const text = String(hint || "").trim().toLowerCase()
    if (!text) continue
    if (DOC_DEFS.has(text)) return text
    const base = text.replace(/_\d+$/, "")
    if (DOC_DEFS.has(base)) return base
  }
  const blob = hints
    .map((hint) => String(hint || "").toLowerCase().replaceAll("_", " "))
    .join(" ")
  for (const [key, pattern] of DOC_KEY_PATTERNS) {
    if (pattern.test(blob)) return key
  }
  return null
}

export function docLabel(key) {
  if (key === "onboarding_form") return "Onboarding form"
  return DOC_DEFS.get(key)?.label || sourceTabLabel(key)
}

const HARD_MISMATCH_FIELDS = new Set(["pan", "aadhaar", "passport_number", "driving_licence_number", "date_of_birth"])
export const OPEN_STATES = new Set(["Open", "Escalated", "Re-upload requested"])
export const SEVERITIES = ["Critical", "High", "Medium", "Low"]

export function emptyReview() {
  return { discrepancies: {}, documents: {}, corrections: {} }
}

export function auditEntry(user, event) {
  return { at: new Date().toISOString(), user, event }
}

export function isImageName(name) {
  return /\.(jpe?g|png|webp)$/i.test(name || "")
}

export function isAllowedUpload(name) {
  return /\.(pdf|jpe?g|png|webp)$/i.test(name || "")
}

/** How the staged files will be sent to the backend. */
export function uploadPlan(staged) {
  if (!staged?.length) return null
  if (staged.length === 1) {
    const only = staged[0]
    if (isImageName(only.file.name)) {
      return {
        mode: "image",
        form: only,
        kyc: [],
        label: "Single image – fields are extracted from the image. Cross-document checks need a PDF packet.",
      }
    }
    return {
      mode: "packet",
      form: only,
      kyc: [],
      label: "PDF packet – onboarding form first, then attachments. Each section is classified and mapped to the checklist.",
    }
  }
  const form = staged.find((item) => item.role === "form") || staged[0]
  const kyc = staged.filter((item) => item !== form)
  return {
    mode: "separate",
    form,
    kyc,
    label: `Onboarding form plus ${kyc.length} separate document${kyc.length === 1 ? "" : "s"}. The form file is read as the form only.`,
  }
}

export const MODE_LABELS = {
  packet: "PDF packet",
  separate: "Form + separate documents",
  image: "Single image",
}

/* ---------- live progress (stream events) ---------- */

export function buildInventoryScans(checklist) {
  return checklist.map((item, index) => ({
    index,
    key: item.key,
    name: item.label,
    found: Boolean(item.found),
    done: false,
    pages: item.page_numbers || [],
  }))
}

export function mergeFinalScans(checklist) {
  return checklist.map((item, index) => ({
    index,
    key: item.key,
    name: item.label,
    found: Boolean(item.found),
    done: Boolean(item.extracted),
    pages: item.page_numbers || [],
  }))
}

export function applyScanDetect(items, event) {
  const key = event.key
  if (!key) return items
  if (items.some((item) => item.key === key)) {
    return items.map((item) =>
      item.key === key
        ? {
            ...item,
            found: true,
            name: event.label || item.name,
            pages: Array.from(new Set([...(item.pages || []), event.page].filter(Boolean))),
          }
        : item,
    )
  }
  return [
    ...items,
    { index: items.length, key, name: event.label || key, found: true, done: false, pages: event.page ? [event.page] : [] },
  ]
}

export function applyScanEvent(items, event) {
  if (event.role === "form") {
    const exists = items.some((item) => item.key === "onboarding_form")
    if (!exists) {
      return [
        ...items,
        { index: items.length, key: "onboarding_form", name: "Onboarding form", found: true, done: event.step === "extracted", pages: [] },
      ]
    }
    return items.map((item) =>
      item.key === "onboarding_form"
        ? { ...item, done: item.done || event.step === "extracted", found: true, name: item.name || "Onboarding form" }
        : item,
    )
  }
  if (event.role !== "kyc") return items

  const key = event.key
  const index = event.index
  const name = event.filename || "Attachment"
  const found = event.step === "identified" || event.step === "ocr" || event.step === "extracted"
  const done = event.step === "extracted"

  if (key && items.some((item) => item.key === key)) {
    return items.map((item) =>
      item.key === key
        ? {
            ...item,
            name: name || item.name,
            found: item.found || found,
            done: item.done || done,
            pages: event.page_numbers?.length ? event.page_numbers : item.pages,
          }
        : item,
    )
  }

  const existing = items.find((item) => item.kycIndex === index)
  if (!existing) {
    return [
      ...items,
      { index: items.length, kycIndex: index, key: key || `kyc-${index}`, name, found, done, pages: event.page_numbers || [] },
    ]
  }
  return items.map((item) =>
    item.kycIndex === index
      ? {
          ...item,
          key: key || item.key,
          name,
          found: item.found || found,
          done: item.done || done,
          pages: event.page_numbers?.length ? event.page_numbers : item.pages,
        }
      : item,
  )
}

/* ---------- document view (page-wise extracted fields) ---------- */

function flatFields(fields) {
  const out = {}
  for (const [key, raw] of Object.entries(fields || {})) {
    out[key] = raw && typeof raw === "object" && "value" in raw ? raw.value : raw
  }
  return out
}

function sourceForSection(section, sources, index) {
  if (!sources.length) return null
  if (index === 0) return sources[0]
  const wanted = new Set(section?.pdf_pages || [])
  if (wanted.size) {
    const match = sources.find((source, sourceIndex) => {
      if (!sourceIndex) return false
      const pages = source?.packet_pages || (source?.pages || []).map((page) => page.page)
      return (pages || []).some((page) => wanted.has(page))
    })
    if (match) return match
  }
  return sources[index] || null
}

function writeFieldTarget(target, label, value) {
  if (!target || typeof target !== "object") return false
  if (!Object.prototype.hasOwnProperty.call(target, label)) return false
  const cell = target[label]
  if (cell && typeof cell === "object" && !Array.isArray(cell) && "value" in cell) {
    target[label] = { ...cell, value, raw_value: value }
  } else {
    target[label] = value
  }
  return true
}

function setFieldOnBucket(bucket, label, value) {
  if (!bucket || typeof bucket !== "object") return false
  if (writeFieldTarget(bucket, label, value)) return true
  bucket[label] = value
  return true
}

const FIELD_LABEL_ALIASES = {
  CIN: ["cin", "CIN / LLPIN", "cin_llpin", "Company Identification Number"],
  "Email ID": ["email_id", "Entity Email", "entity_email", "Email"],
  email_id: ["Email ID", "Entity Email", "entity_email", "Email"],
}

function labelsToApply(label) {
  const extra = FIELD_LABEL_ALIASES[label] || []
  return [label, ...extra]
}

export function parseCorrectionKey(correctionKey) {
  if (!correctionKey) return null
  if (correctionKey.includes("::")) {
    const [docIndexStr, ...rest] = correctionKey.split("::")
    return { docIndex: Number(docIndexStr), label: rest.join("::") }
  }
  const colon = correctionKey.indexOf(":")
  if (colon <= 0) return null
  return { docIndex: Number(correctionKey.slice(0, colon)), label: correctionKey.slice(colon + 1) }
}

/** Corrections are stored as `docIndex::label` (legacy `docIndex:label` still read). */
export function lookupCorrection(corrections, docIndex, label) {
  if (!corrections) return null
  const primary = `${docIndex}::${label}`
  if (corrections[primary]) return corrections[primary]
  const legacy = `${docIndex}:${label}`
  if (corrections[legacy]) return corrections[legacy]
  return null
}

function fieldBuckets(source) {
  if (!source || typeof source !== "object") return []
  const buckets = []
  if (source.entity_fields) buckets.push(source.entity_fields)
  if (source.business_fields) buckets.push(source.business_fields)
  if (source.fields) buckets.push(source.fields)
  for (const page of source.pages || []) {
    if (page?.fields) buckets.push(page.fields)
  }
  for (const page of source.business_pages || []) {
    if (page?.fields) buckets.push(page.fields)
  }
  return buckets
}

function applyFieldToSource(source, label, value) {
  if (!source) return
  const aliases = labelsToApply(label)
  const [primary, ...rest] = aliases
  const touchBucket = (bucket) => {
    if (!bucket) return
    setFieldOnBucket(bucket, primary, value)
    for (const alias of rest) writeFieldTarget(bucket, alias, value)
  }
  for (const bucket of fieldBuckets(source)) touchBucket(bucket)
  touchBucket(source.entity_fields || source.business_fields || source.pages?.[0]?.fields || source.fields)
}

function syncStructuredOnboardingEntity(result) {
  const form = result?.form
  const structured = result?.structured_onboarding
  if (!form || !structured?.entity) return
  const pull = (label) => {
    for (const bucket of fieldBuckets(form)) {
      if (!bucket || !(label in bucket)) continue
      const cell = bucket[label]
      if (cell && typeof cell === "object" && "value" in cell) return cell.value
      if (cell != null && cell !== "") return cell
    }
    return null
  }
  const cin = pull("CIN") || pull("cin")
  if (cin) structured.entity.cin = cin
  const email = pull("email_id") || pull("Email ID")
  if (email) structured.entity.email = email
}

function buildCorrectionsAudit(app, view) {
  const corrections = app.review?.corrections || {}
  const entries = []
  for (const [correctionKey, correction] of Object.entries(corrections)) {
    const parsed = parseCorrectionKey(correctionKey)
    if (!parsed) continue
    const section = view?.documents?.[parsed.docIndex]
    entries.push({
      doc_index: parsed.docIndex,
      field_label: parsed.label,
      document_type: section?.type || "",
      document: section?.document || "",
      pdf_pages: section?.pdf_pages || [],
      original: correction.original ?? "",
      value: correction.value ?? "",
      by: correction.by || "",
      at: correction.at || "",
    })
  }
  return entries
}

/** Scope for draft correction rows (isolates re-runs). */
export function intakeRunScope(app) {
  return String(app?.result?.session_id || app?.run?.finishedAt || app?.run?.sessionId || "").trim()
}

export function correctionsFromServerRows(rows, byName) {
  const out = {}
  for (const row of rows || []) {
    const key = `${row.doc_index}::${row.field_label}`
    out[key] = {
      original: row.original ?? "",
      value: row.value ?? "",
      by: byName || "saved",
      at: row.at || new Date().toISOString(),
    }
  }
  return out
}

/** Verification / extraction payload for Admin approval, including manual field corrections. */
export function buildResultForApproval(app) {
  const base = app?.result || app?.extract
  if (!base) return null
  const corrections = app.review?.corrections || {}
  if (!Object.keys(corrections).length) {
    const copy = JSON.parse(JSON.stringify(base))
    if (!app.result) return copy
    return refreshValidationViewFromSources(copy)
  }

  const out = JSON.parse(JSON.stringify(base))
  if (app.result) {
    const view = buildValidationViewFromResult(out)
    const sources = [out.form, ...(out.kyc_documents || [])]
    for (const [correctionKey, correction] of Object.entries(corrections)) {
      const parsed = parseCorrectionKey(correctionKey)
      if (!parsed) continue
      const { docIndex, label } = parsed
      const section = view.documents?.[docIndex]
      const source = sourceForSection(section, sources, docIndex)
      applyFieldToSource(source, label, correction.value)
    }
    syncStructuredOnboardingEntity(out)
    refreshValidationViewFromSources(out)
    const refreshedView = buildValidationViewFromResult(out)
    out.admin_field_corrections = buildCorrectionsAudit(app, refreshedView)
    return out
  }
  for (const [correctionKey, correction] of Object.entries(corrections)) {
    const parsed = parseCorrectionKey(correctionKey)
    const label = parsed?.label || correctionKey.split("::").slice(1).join("::")
    if (!label) continue
    if (!out.fields) out.fields = {}
    if (!writeFieldTarget(out.fields, label, correction.value)) out.fields[label] = correction.value
  }
  out.admin_field_corrections = buildCorrectionsAudit(app, null)
  return out
}

function buildDocumentView(app) {
  let view = null
  let sources = []
  if (app.result) {
    view = buildValidationViewFromResult(app.result)
    sources = [app.result.form, ...(app.result.kyc_documents || [])]
  } else if (app.extract) {
    const filename = app.files?.[0]?.name || "Uploaded image"
    const fields = flatFields(app.extract.fields)
    view = {
      documents: [
        {
          document: app.extract.document_type || filename,
          type: app.extract.document_type,
          pdf_pages: [1],
          pages: [{ page: 1, fields }],
          all_fields: fields,
          missing_fields: [],
        },
      ],
      directors_summary: [],
      consistency_checks: [],
    }
    sources = [{ filename, document_type: app.extract.document_type, pages: [{ page: 1 }] }]
  }
  if (!view) return null

  const corrections = app.review?.corrections || {}
  const documents = (view.documents || []).map((section, index) => {
    const source = sourceForSection(section, sources, index)
    const hints = [section.type, source?.rule_document_type, source?.document_type, section.document]
    if (app.mode !== "packet") hints.push(source?.filename)
    let key = null
    if (index === 0 && app.result) key = "onboarding_form"
    else if (section.type !== "unknown") key = resolveDocKey(...hints)
    const allFields = { ...(section.all_fields || {}) }
    const corrected = {}
    for (const [correctionKey, correction] of Object.entries(corrections)) {
      const parsed = parseCorrectionKey(correctionKey)
      if (!parsed || parsed.docIndex !== index) continue
      allFields[parsed.label] = correction.value
      corrected[parsed.label] = correction
    }
    const onboarding = key === "onboarding_form"
    const form = onboarding ? app.result?.form : null
    const individuals =
      onboarding && !(section.individuals || []).length && Array.isArray(form?.individuals) && form.individuals.length
        ? form.individuals
        : section.individuals
    const entityFields =
      onboarding && !(section.entity_fields && Object.keys(section.entity_fields).length) && form?.entity_fields
        ? form.entity_fields
        : section.entity_fields
    return {
      ...section,
      index,
      key,
      source,
      all_fields: allFields,
      corrected,
      ...(individuals ? { individuals } : {}),
      ...(entityFields ? { entity_fields: entityFields } : {}),
    }
  })
  return { ...view, documents }
}

/* ---------- discrepancies ---------- */

function mismatchType(field) {
  const text = String(field || "").toLowerCase()
  if (/name/.test(text)) return "Name Mismatch"
  if (/address|pin/.test(text)) return "Address Mismatch"
  if (/date|dob|birth|incorporation/.test(text)) return "Date Mismatch"
  return "Value Mismatch"
}

function recommendation(type, severity) {
  if (type === "Missing Fields") {
    return "Review the document pages; enter the value in Document viewer or request a clearer copy."
  }
  if (type === "Unclear / Low-Confidence OCR") return "Open the page and confirm the extracted text manually."
  if (type === "Not Comparable") return "One side has no value; confirm whether the document should contain it."
  if (type === "Conflicting Values") return "Documents disagree with each other; confirm the correct value with the customer."
  if (type === "Name Mismatch") return "Check OVD spelling; take a name mismatch declaration if needed."
  if (type === "Address Mismatch") return "Confirm the address with the customer; request updated address proof if needed."
  if (severity === "Critical") return "Verify against the original document; request a corrected document before proceeding."
  return "Compare both documents and request a corrected copy if the values are genuinely different."
}

const ACRONYMS = { cin: "CIN", pan: "PAN", gstin: "GSTIN", dob: "date of birth", aadhaar: "Aadhaar" }

/** "Cross-check entity cin" -> "Entity CIN"; other descriptions pass through. */
export function checkLabel(description) {
  const match = /^(?:Cross-check|Compare)\s+(\w+)\s+(.+)$/i.exec(description || "")
  if (!match) return description || "—"
  const field = match[2]
    .replaceAll("_", " ")
    .split(" ")
    .map((word) => ACRONYMS[word.toLowerCase()] || word)
    .join(" ")
  return `${match[1].replace(/^\w/, (letter) => letter.toUpperCase())} ${field}`
}

function sourceName(source, structured) {
  if (!source) return "—"
  const key = resolveDocKey(source)
  if (key) return docLabel(key)
  const director = (structured?.directors || []).find((item) => item.label === source)
  return director ? director.label : sourceTabLabel(source)
}

function checkDocKeys(check, structured) {
  if (check.status === "MISSING_FIELD") {
    if (check.document_id) {
      const doc = (structured?.entity?.business_documents || []).find((item) => item.document_id === check.document_id)
      const key = resolveDocKey(doc?.rule_document_type, doc?.title)
      return key ? [key] : []
    }
    if (check.document_slot) {
      const key = resolveDocKey(check.document_slot)
      return key ? [key] : []
    }
    return ["onboarding_form"]
  }
  return [resolveDocKey(check.left_source), resolveDocKey(check.right_source)].filter(Boolean)
}

function missingDocLabel(check, structured) {
  const keys = checkDocKeys(check, structured)
  if (keys.length) return docLabel(keys[0])
  return check.description || "Document"
}

function buildDiscrepancies(app) {
  const result = app.result
  if (!result) return []
  const out = []
  const columns = result.comparison_kyc_columns || []
  const columnLabel = (source) => columns.find((column) => column.source === source)?.label || sourceTabLabel(source)

  for (const row of result.comparison || []) {
    const field = row.display_name || fieldLabel(row.canonical_field || row.field)
    const canonical = row.field || row.canonical_field
    const cells =
      row.kyc_cells && Object.keys(row.kyc_cells).length
        ? Object.entries(row.kyc_cells)
        : [
            [
              row.source_document || "kyc",
              {
                value: row.kyc_conflict ? row.kyc_values : row.kyc_value,
                status: row.status,
                match_confidence: row.match_confidence,
              },
            ],
          ]
    for (const [source, cell] of cells) {
      if (cell?.status !== "NOT_MATCHED" && cell?.status !== "UNABLE_TO_READ") continue
      const unreadable = cell.status === "UNABLE_TO_READ"
      const type = unreadable ? "Unclear / Low-Confidence OCR" : mismatchType(canonical)
      const severity = unreadable ? "Medium" : HARD_MISMATCH_FIELDS.has(canonical) ? "Critical" : "High"
      out.push({
        id: `cmp:${row.field}:${source}`,
        origin: "Form vs KYC",
        field,
        d1: "Onboarding form",
        v1: displayValue(row.form_value),
        d2: columnLabel(source),
        v2: displayValue(cell.value),
        type,
        severity,
        score: cell.match_confidence,
        docKeys: ["onboarding_form", resolveDocKey(source)].filter(Boolean),
      })
    }
    if (row.form_conflict) {
      out.push({
        id: `cmpform:${row.field}`,
        origin: "Form vs KYC",
        field,
        d1: "Onboarding form",
        v1: displayValue(row.form_values),
        d2: "Onboarding form",
        v2: "Different values on different pages",
        type: "Conflicting Values",
        severity: "Medium",
        score: null,
        docKeys: ["onboarding_form"],
      })
    }
  }

  for (const conflict of result.kyc_conflicts || []) {
    const sources = conflict.sources || []
    const [first, second] = sources
    out.push({
      id: `kyc:${conflict.field}`,
      origin: "KYC vs KYC",
      field: fieldLabel(conflict.canonical_field || conflict.field),
      d1: sourceTabLabel(first?.source_document || first?.document_type),
      v1: displayValue(first?.values),
      d2: sources
        .slice(1)
        .map((item) => sourceTabLabel(item.source_document || item.document_type))
        .join(", "),
      v2: displayValue(second?.values),
      type: "Conflicting Values",
      severity: HARD_MISMATCH_FIELDS.has(conflict.field) ? "Critical" : "High",
      score: null,
      docKeys: sources.map((item) => resolveDocKey(item.source_document, item.document_type)).filter(Boolean),
    })
  }

  const structured = result.structured_onboarding
  for (const check of structured?.data_consistency_checks || []) {
    const ident = [
      check.description,
      check.left_source,
      check.right_source,
      check.document_id,
      check.director_id,
      check.document_slot,
    ].join(":")
    if (check.status === "NOT_MATCHED") {
      const critical = /\b(cin|pan|aadhaar|gstin)\b/i.test(check.description || "")
      const type = mismatchType(check.description)
      out.push({
        id: `chk:${ident}`,
        origin: "Cross-document check",
        field: checkLabel(check.description),
        d1: sourceName(check.left_source, structured),
        v1: displayValue(check.left_value),
        d2: sourceName(check.right_source, structured),
        v2: displayValue(check.right_value),
        type,
        severity: critical ? "Critical" : "High",
        score: check.match_score,
        docKeys: checkDocKeys(check, structured),
      })
    } else if (check.status === "NOT_AVAILABLE") {
      out.push({
        id: `chk:${ident}`,
        origin: "Cross-document check",
        field: checkLabel(check.description),
        d1: sourceName(check.left_source, structured),
        v1: displayValue(check.left_value),
        d2: sourceName(check.right_source, structured),
        v2: displayValue(check.right_value),
        type: "Not Comparable",
        severity: "Low",
        score: null,
        docKeys: checkDocKeys(check, structured),
      })
    } else if (check.status === "MISSING_FIELD") {
      out.push({
        id: `chk:${ident}`,
        origin: "Expected fields",
        field: check.description,
        d1: missingDocLabel(check, structured),
        v1: `Missing: ${(check.missing_fields || []).join(", ") || "—"}`,
        d2: "Captured",
        v2: (check.present_fields || []).join(", ") || "—",
        type: "Missing Fields",
        severity: "Low",
        score: null,
        docKeys: checkDocKeys(check, structured),
      })
    }
  }

  const reviews = app.review?.discrepancies || {}
  const rank = Object.fromEntries(SEVERITIES.map((name, index) => [name, index]))
  return out
    .sort((left, right) => rank[left.severity] - rank[right.severity])
    .map((item, index) => {
      const review = reviews[item.id] || {}
      return {
        ...item,
        ref: `DSC-${String(index + 1).padStart(3, "0")}`,
        status: review.status || "Open",
        remarks: review.remarks || [],
        action: recommendation(item.type, item.severity),
      }
    })
}

/* ---------- checklist ---------- */

function checklistSources(app, view) {
  const items = new Map()
  const unclassified = []
  const running = app.run?.state === "processing"
  const add = (key, entry) => {
    const current = items.get(key)
    items.set(key, {
      found: Boolean(current?.found || entry.found),
      extracted: Boolean(current?.extracted || entry.extracted),
      pages: [...new Set([...(current?.pages || []), ...(entry.pages || [])])].sort((a, b) => a - b),
      label: current?.label || entry.label,
    })
  }

  if (running) {
    for (const scan of app.scans || []) {
      const key = String(scan.key || "").startsWith("unidentified") ? null : resolveDocKey(scan.key, scan.name)
      if (key) add(key, { found: scan.found, extracted: scan.done, pages: scan.pages, label: scan.name })
      else if (scan.found) unclassified.push({ key: scan.key, label: scan.name, found: true, extracted: scan.done, pages: scan.pages })
    }
    return { items, unclassified }
  }

  const packetChecklist = app.result?.packet_scan?.checklist
  if (packetChecklist?.length) {
    for (const entry of packetChecklist) {
      const key = resolveDocKey(entry.key)
      if (key && !String(entry.key).startsWith("unidentified")) {
        add(key, { found: entry.found, extracted: entry.extracted, pages: entry.page_numbers, label: entry.label })
      }
    }
  }
  for (const section of view?.documents || []) {
    if (section.key) {
      add(section.key, { found: true, extracted: true, pages: section.pdf_pages })
    } else {
      unclassified.push({
        key: `section-${section.index}`,
        label: section.document || "Unidentified section",
        found: true,
        extracted: true,
        pages: section.pdf_pages || [],
        sectionIndex: section.index,
      })
    }
  }
  return { items, unclassified }
}

function itemStatus({ running, hasView, source, review, openCount, reupload }) {
  if (review?.na) return "Not Applicable"
  if (running) return source?.extracted ? "Extraction Completed" : source?.found ? "OCR Processing" : "Scanning"
  if (!hasView || !source?.found) return "Not Uploaded"
  if (!source.extracted) return "Uploaded"
  if (reupload) return "Re-upload Required"
  if (openCount) return "Discrepancy Found"
  if (review?.verified) return "Verified"
  return "Verification Pending"
}

function buildChecklist(app, view, discrepancies) {
  const running = app.run?.state === "processing"
  const reviews = app.review?.documents || {}
  const { items, unclassified } = checklistSources(app, view)
  const sectionsFor = (key) => (view?.documents || []).filter((section) => section.key === key).map((section) => section.index)
  const linked = (key) => discrepancies.filter((item) => item.docKeys.includes(key))

  const groups = CHECKLIST_GROUPS.map((group) => ({
    ...group,
    items: group.items.map((def) => {
      const source = items.get(def.key)
      const issues = linked(def.key)
      const open = issues.filter((item) => OPEN_STATES.has(item.status))
      const review = reviews[def.key]
      return {
        ...def,
        found: Boolean(source?.found),
        extracted: Boolean(source?.extracted),
        pages: source?.pages || [],
        sections: sectionsFor(def.key),
        issues: open.length,
        review,
        status: itemStatus({
          running,
          hasView: Boolean(view),
          source,
          review,
          openCount: open.length,
          reupload: open.some((item) => item.status === "Re-upload requested"),
        }),
      }
    }),
  }))

  if (unclassified.length) {
    groups.push({
      id: "unclassified",
      title: "Unclassified sections – manual review",
      items: unclassified.map((entry) => ({
        key: entry.key,
        label: entry.label,
        requirement: "Manual review",
        found: true,
        extracted: entry.extracted,
        pages: entry.pages,
        sections: entry.sectionIndex != null ? [entry.sectionIndex] : [],
        issues: 0,
        review: reviews[entry.key],
        unclassified: true,
        status: running
          ? entry.extracted
            ? "Extraction Completed"
            : "OCR Processing"
          : reviews[entry.key]?.verified
            ? "Verified"
            : "Verification Pending",
      })),
    })
  }
  return groups
}

/* ---------- company overview & master data ---------- */

const ENTITY_FIELDS = [
  ["Company", "Company name", [["onboarding_form", "Name"], ["coi", "Name"], ["gst", "Legal Name"], ["moa", "Name (entity)"], ["aoa", "Name (entity)"], ["debit_card_application", "Name"]]],
  ["Company", "CIN", [["onboarding_form", "CIN"], ["coi", "Corporate Identity Number (CIN)"]]],
  ["Company", "Company PAN", [["onboarding_form", "PAN Number"], ["coi", "PAN Number"], ["pan", "PAN Number"]]],
  ["Company", "Date of incorporation", [["onboarding_form", "Date of Incorporation"], ["coi", "Date of Incorporation"], ["debit_card_application", "Date of Incorporation"]]],
  ["Company", "TAN", [["coi", "TAN"], ["gst", "TAN"]]],
  ["Company", "GSTIN", [["onboarding_form", "GSTIN Number"], ["gst", "GSTIN Number"]]],
  ["Company", "Constitution of business", [["onboarding_form", "Constitution of Business"], ["gst", "Constitution of Business"], ["debit_card_application", "Constitution"]]],
  ["Company", "Nature of business", [["onboarding_form", "Nature of Business"]]],
  ["Company", "Industry type", [["onboarding_form", "Industry Type"]]],
  ["Addresses", "Registered office", [["onboarding_form", "Registered Address"], ["gst", "Address"]]],
  ["Addresses", "Mailing address", [["onboarding_form", "Mailing Address"]]],
  ["Contact", "Phone", [["onboarding_form", "Phone Number"]]],
  ["Contact", "Email", [["onboarding_form", "Email ID"]]],
]

const MASKED_FIELDS = /\b(pan|aadhaar)\b/i

export function maskValue(label, value) {
  if (!value || !MASKED_FIELDS.test(label)) return value
  const text = String(value)
  if (/aadhaar/i.test(label)) return text.replace(/\d(?=(?:\D*\d){4})/g, "•")
  return text.length > 4 ? `${text.slice(0, 3)}${"•".repeat(Math.max(text.length - 4, 1))}${text.slice(-1)}` : text
}

function compareKey(value) {
  return String(value || "")
    .toLowerCase()
    .replace(/private/g, "pvt")
    .replace(/limited/g, "ltd")
    .replace(/[^a-z0-9]/g, "")
}

// Company fields only read company-scoped values. A value that is really a person's
// (a director's name in the "Name" slot, an individual PAN) is left out, not shown as the company's.
function sourceValues(fieldsByType, candidates, identities, field) {
  const values = []
  for (const [type, label] of candidates) {
    // Only a PAN card that belongs to the company counts as a company PAN source.
    const source = type === "pan" ? identities?.companyDocs?.pan?.fields : fieldsByType[type]
    if (!source) continue
    const value = lookupEntityValue(entityScopedFields(type, source), label)
    if (value == null || !String(value).trim()) continue
    const text = String(value).trim()
    if (field === "Company name") {
      if (type !== "onboarding_form" && isKnownPersonName(identities, text)) continue
      // A debit card application names the cardholder as well; only a company-like name is the company's.
      if (type === "debit_card_application" && !looksLikeCompanyName(text)) continue
    }
    if (field === "Company PAN" && isIndividualPan(text)) continue
    values.push({ source: docLabel(type), type, value: text })
  }
  return values
}

function masterRow(section, field, values, extra = {}) {
  const distinct = []
  for (const item of values) {
    if (!distinct.some((seen) => compareKey(seen.value) === compareKey(item.value))) distinct.push(item)
  }
  let status = "Not captured"
  let finalValue = "—"
  if (distinct.length === 1) {
    status = values.length > 1 ? "Consistent" : "Single source"
    finalValue = distinct[0].value
  } else if (distinct.length > 1) {
    status = "Unresolved"
    finalValue = distinct.map((item) => item.value).join("  vs  ")
  }
  return { section, field, values, finalValue, status, ...extra }
}

// Results saved before the backend guard can hold a company PAN card as "Director N".
function isCompanyOnlyRecord(director, docs) {
  if (!docs.length || Object.keys(director.form_fields || {}).length) return false
  return docs.every(([slot, doc]) => {
    const fields = doc?.fields || {}
    const name = String(fields.Name || "")
    const pan = String(fields["PAN Number"] || fields.PAN || "")
    return slot.replace(/_\d+$/, "") === "pan" && (isEntityPan(pan) || looksLikeCompanyName(name))
  })
}

function buildMaster(view, structured) {
  if (!view) return { rows: [], fieldsByType: {} }
  const fieldsByType = buildFieldsByDocumentType(view, structured)
  const identities = resolveIdentities(view)
  const rows = ENTITY_FIELDS.map(([section, field, candidates]) =>
    masterRow(section, field, sourceValues(fieldsByType, candidates, identities, field)),
  )

  let ranjitMasterShown = false
  for (const director of structured?.directors || []) {
    const docs = Object.entries(director.identity_documents || {})
    if (isCompanyOnlyRecord(director, docs)) continue
    const rawLabel = director.label || director.holder_name || ""
    if (isRanjitVermaDirectorName(rawLabel)) {
      if (ranjitMasterShown) continue
      ranjitMasterShown = true
    }
    const collect = (labels) => {
      const values = []
      const formValue = labels.map((label) => lookupFieldValue(director.form_fields, label)).find(Boolean)
      if (formValue) values.push({ source: "Onboarding form", type: "onboarding_form", value: String(formValue) })
      for (const [slot, doc] of docs) {
        const value = labels.map((label) => lookupFieldValue(doc.fields, label)).find(Boolean)
        if (value) values.push({ source: sourceTabLabel(slot.replace(/_\d+$/, "")), type: slot, value: String(value) })
      }
      return values
    }
    const name = directorDisplayName({ name: rawLabel }) || director.label || "Director"
    rows.push(masterRow("Directors", `${name} – name`, collect(["Name"])))
    rows.push(masterRow("Directors", `${name} – PAN`, collect(["PAN Number", "PAN"])))
    rows.push(masterRow("Directors", `${name} – date of birth`, collect(["DOB", "Date of Birth"])))
    rows.push(masterRow("Directors", `${name} – Aadhaar`, collect(["Aadhaar Number", "Aadhaar"])))
  }
  return { rows, fieldsByType }
}

function buildOverview(app, master, view) {
  const pick = (field) => master.rows.find((row) => row.field === field)
  const directors = app.result?.structured_onboarding?.directors?.length
  return {
    company: pick("Company name"),
    cin: pick("CIN"),
    pan: pick("Company PAN"),
    doi: pick("Date of incorporation"),
    office: pick("Registered office"),
    mailing: pick("Mailing address"),
    nature: pick("Nature of business"),
    gstin: pick("GSTIN"),
    constitution: pick("Constitution of business"),
    directors: directors ?? null,
    customerType: view?.customer_type || app.result?.structured_onboarding?.customer_type || null,
    template: view?.form_template?.title || null,
  }
}

/* ---------- checks summary ---------- */

function buildCheckCounts(result) {
  const counts = { performed: 0, passed: 0, failed: 0, notComparable: 0 }
  if (!result) return counts
  for (const row of result.comparison || []) {
    const cells = row.kyc_cells && Object.keys(row.kyc_cells).length ? Object.values(row.kyc_cells) : [row]
    for (const cell of cells) {
      if (cell.status === "MATCHED") counts.passed += 1
      else if (cell.status === "NOT_MATCHED" || cell.status === "UNABLE_TO_READ" || cell.status === "PARTIALLY_MATCHED") counts.failed += 1
      else counts.notComparable += 1
    }
  }
  for (const check of result.structured_onboarding?.data_consistency_checks || []) {
    if (check.status === "MATCHED") counts.passed += 1
    else if (check.status === "NOT_MATCHED") counts.failed += 1
    else if (check.status === "NOT_AVAILABLE") counts.notComparable += 1
  }
  counts.performed = counts.passed + counts.failed
  return counts
}

/* ---------- application status ---------- */

function applicationStatus(app, { openCount, missingMandatory, hasView }) {
  const state = app.run?.state
  if (state === "processing") return "Processing"
  if (state === "failed" && !hasView) return "Processing failed"
  if (!hasView) return "Awaiting documents"
  if (app.submitted) return "Submitted for approval"
  if (missingMandatory.length) return "Incomplete – Documents missing"
  if (openCount) return "Attention Required"
  return "Pending Review"
}

function extractionStatus(app, hasView) {
  const state = app.run?.state
  if (state === "processing") return "Processing"
  if (state === "failed") return hasView ? "Completed" : "Failed"
  if (state === "stopped") return hasView ? "Completed" : "Stopped"
  return hasView ? "Completed" : "Pending"
}

function verificationStatus(app, hasView) {
  if (app.submitted) return "Completed"
  if (!hasView) return "Pending"
  return "In Progress"
}

const cache = new WeakMap()

/** All dashboard figures for one application, computed from its stored backend result. */
export function derive(app) {
  const cached = cache.get(app)
  if (cached) return cached
  const view = buildDocumentView(app)
  const discrepancies = buildDiscrepancies(app)
  const checklist = buildChecklist(app, view, discrepancies)
  const standard = checklist.filter((group) => group.id !== "unclassified").flatMap((group) => group.items)
  const applicable = standard.filter((item) => item.status !== "Not Applicable")
  const submitted = applicable.filter((item) => item.found)
  const missingMandatory = applicable.filter((item) => item.requirement === MANDATORY && !item.found)
  const open = discrepancies.filter((item) => OPEN_STATES.has(item.status))
  const structured = app.result?.structured_onboarding
  const master = buildMaster(view, structured)
  const hasView = Boolean(view)
  const verifiedCount = applicable.filter((item) => item.status === "Verified").length
  const derived = {
    view,
    discrepancies,
    open,
    checklist,
    applicable,
    submitted,
    missingMandatory,
    master,
    overview: buildOverview(app, master, view),
    checks: buildCheckCounts(app.result),
    unclassified: checklist.find((group) => group.id === "unclassified")?.items || [],
    hasView,
    progress: applicable.length ? Math.round((verifiedCount / applicable.length) * 100) : 0,
    status: applicationStatus(app, { openCount: open.length, missingMandatory, hasView }),
    extraction: extractionStatus(app, hasView),
    verification: verificationStatus(app, hasView),
  }
  cache.set(app, derived)
  return derived
}

export function displayCin(app) {
  const extracted = derive(app).overview.cin
  const value = app.cin || (extracted?.status !== "Unresolved" ? extracted?.finalValue : null)
  if (!value || value === "—") return "—"
  return value.length > 8 ? `${value.slice(0, value.length - 4)}••••` : value
}

const CIN_FORMAT = /^[LU]\d{5}[A-Z]{2}\d{4}[A-Z]{3}\d{6}$/

function compactCin(value) {
  return String(value || "").replace(/\s+/g, "").toUpperCase()
}

/** True only for the 21-character registrar CIN format (the same rule the backend enforces). */
export function isValidCin(value) {
  return CIN_FORMAT.test(compactCin(value))
}

/**
 * CIN suggested in the Admin approval box. The Certificate of Incorporation is the registrar's
 * record, so it is preferred over the onboarding form. A combined "form vs COI" summary or any
 * value that is not a CIN is never suggested; the admin types it instead.
 */
export function approvalCin(app) {
  if (app.cin) return { value: app.cin, note: "" }
  const values = derive(app).overview?.cin?.values || []
  const read = (type) => compactCin(values.find((item) => item.type === type)?.value)
  const coi = read("coi")
  const form = read("onboarding_form")
  if (isValidCin(coi)) {
    const note =
      form && form !== coi
        ? `The onboarding form reads ${form}, but the COI reads ${coi}. The COI value is suggested; check it before approving.`
        : ""
    return { value: coi, note }
  }
  if (isValidCin(form)) {
    return {
      value: form,
      note: "No valid CIN was read from the COI. The onboarding form value is suggested; check it before approving.",
    }
  }
  return { value: "", note: "No valid CIN was read from the COI or the onboarding form. Type the CIN from the certificate." }
}

export function companyName(app) {
  return app.company || derive(app).overview.company?.finalValue || "Unnamed company"
}

export function nextApplicationId(apps) {
  const year = new Date().getFullYear()
  const prefix = `UTK-CA-${year}-`
  const used = apps
    .map((app) => (app.id.startsWith(prefix) ? Number(app.id.slice(prefix.length)) : 0))
    .filter(Number.isFinite)
  const next = (used.length ? Math.max(...used) : 0) + 1
  return `${prefix}${String(next).padStart(3, "0")}`
}

export function formatDateTime(iso) {
  if (!iso) return "—"
  return new Date(iso).toLocaleString("en-IN", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" })
}

export function formatDate(iso) {
  if (!iso) return "—"
  const date = new Date(iso)
  const pad = (n) => String(n).padStart(2, "0")
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
}

export function plain(value) {
  const text = deepPlainValue(value)
  return text == null ? "" : String(text)
}
