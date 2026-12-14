import { companyName, derive, displayCin, docLabel, formatDate } from "../dashboard/model.js"
import { deepPlainValue, displayValue } from "../utils/display.js"
import { buildFieldsByDocumentType, lookupEntityValue } from "../utils/crossDataConsistency.js"
import {
  ROLE_LABEL,
  entityScopedFields,
  isIndividualPan,
  isKnownPersonName,
  looksLikeCompanyName,
  formatDobDisplay,
  lookupPersonValue,
  resolveIdentities,
} from "./identity.js"
import { CONSISTENCY_TABS, EXPECTED_ROLES, KYC_DOCS, TAB_NAMES, applicability } from "./consistencySchema.js"
import { compactText, fingerprint, normalizedValue, resolveStatuses } from "./comparison.js"
import {
  directorDisplayName,
  isRanjitVermaDirectorName,
  sameDirectorPerson,
} from "./directorDisplay.js"

const OPEN = new Set(["Open", "Escalated", "Re-upload requested"])

export function statusMeta(app) {
  const derived = derive(app)
  if (app.submitted || derived.verification === "Completed") {
    return { label: "Completed", tone: "ok", status: derived.status }
  }
  if (derived.open.length > 0 || derived.status === "Attention Required") {
    return { label: "Needs attention", tone: "alert", status: derived.status }
  }
  return { label: "Pending with me", tone: "warn", status: derived.status }
}

export function toUploadRows(apps) {
  return apps
    .map((app) => {
      const meta = statusMeta(app)
      return {
        id: app.id,
        company: companyName(app),
        date: formatLongDate(app.createdAt) || formatDate(app.createdAt),
        meta,
        app,
      }
    })
    .sort((a, b) => String(b.app.createdAt).localeCompare(String(a.app.createdAt)))
}

export function uploadStats(apps) {
  const rows = toUploadRows(apps)
  return {
    total: rows.length,
    completed: rows.filter((r) => r.meta.tone === "ok").length,
    pending: rows.filter((r) => r.meta.tone === "warn").length,
    attention: rows.filter((r) => r.meta.tone === "alert").length,
  }
}

/** Human-readable entity type for the case sidebar (not internal ``entity`` / ``individual`` codes). */
export function entityTypeLabel(app) {
  if (!app) return "-"
  const derived = derive(app)
  const constitution = derived.overview?.constitution?.finalValue
  if (constitution && constitution !== "—") return constitution

  const formSection = derived.view?.documents?.find((section) => section.type === "onboarding_form")
  const fields = formSection?.entity_fields || formSection?.all_fields || {}
  for (const label of ["Entity Type", "Type of Entity", "Constitution of Business", "Constitution"]) {
    const raw = fields[label]
    const text = displayValue(deepPlainValue(raw)).trim()
    if (text && text !== "—") return text
  }

  const code = String(derived.overview?.customerType || app.result?.structured_onboarding?.customer_type || "").toLowerCase()
  if (code === "individual") return "Individual / Sole Proprietor"
  if (code === "entity") return "Private Limited Company"
  return "Private Limited Company"
}

export function caseInfo(app) {
  if (!app) {
    return {
      company: "XXXX",
      caseNumber: "-",
      entityType: "-",
      cin: "-",
      open: false,
      progress: 0,
      steps: emptySteps(),
    }
  }
  const derived = derive(app)
  const created = app.createdAt ? Date.parse(app.createdAt) : null
  const uploaded = app.run?.startedAt ? Date.parse(app.run.startedAt) : created
  const extracted = derived.hasView ? Date.parse(app.run?.finishedAt || app.createdAt) : null
  const reviewed = derived.open.length === 0 && derived.hasView ? Date.parse(app.run?.finishedAt || app.createdAt) : null
  const closed = app.submitted?.at ? Date.parse(app.submitted.at) : null
  return {
    company: companyName(app),
    caseNumber: app.id,
    entityType: entityTypeLabel(app),
    cin: displayCin(app),
    open: !app.submitted,
    progress: derived.progress || 0,
    steps: [
      ["Application received", created],
      ["Documents uploaded", uploaded],
      ["Extraction completed", extracted],
      ["Consistency reviewed", reviewed],
      ["Closed", closed],
    ],
  }
}

function emptySteps() {
  return [
    ["Application received", null],
    ["Documents uploaded", null],
    ["Extraction completed", null],
    ["Consistency reviewed", null],
    ["Closed", null],
  ]
}

/** Elapsed case time (ms) while the operator has the application open (Next → upload home pauses). */
export function caseTimerElapsedMs(app, nowMs = Date.now()) {
  if (!app) return 0
  const base = app.caseTimer || { elapsedMs: 0, runningSince: null }
  let elapsed = base.elapsedMs || 0
  if (base.runningSince) elapsed += Math.max(0, nowMs - base.runningSince)
  return elapsed
}

export function caseTimerTicking(app) {
  return Boolean(app?.caseTimer?.runningSince)
}

/** Horizontal sidebar milestones (Received → Reviewed). */
export function caseMilestones(info) {
  const steps = info?.steps || emptySteps()
  return [
    { label: "Received", at: steps[0]?.[1] ?? null },
    { label: "Uploaded", at: steps[1]?.[1] ?? null },
    { label: "Extraction", at: steps[2]?.[1] ?? null },
    { label: "Reviewed", at: steps[3]?.[1] ?? null },
  ]
}

export function elapsedTimerParts(elapsedMs) {
  let seconds = Math.max(0, Math.floor(elapsedMs / 1000))
  const days = Math.floor(seconds / 86400)
  seconds %= 86400
  const hours = Math.floor(seconds / 3600)
  seconds %= 3600
  const minutes = Math.floor(seconds / 60)
  return [days, hours, minutes, seconds % 60]
}

export function toChecklistGroups(derived) {
  return (derived?.checklist || []).map((group) => ({
    id: group.id,
    title: group.title,
    items: group.items.map((item) => ({
      key: item.key,
      label: item.label,
      requirement: item.requirement,
      status: item.status,
      pages: item.pages?.length || 0,
      issues: item.issues || 0,
      found: item.found,
      extracted: item.extracted,
      sectionIndex: item.sections?.[0] ?? null,
      needsReview: Boolean(item.issues) || item.status === "Discrepancy Found",
    })),
  }))
}

// Display-only. These rows are left out of the Consistency grid (operator and admin dashboard).
// The mapping, extraction and the other tabs are unchanged.
const HIDDEN_COMPANY_FIELDS = new Set(["Company Type", "Type of Account", "Mode of Operation", "Company Email", "Company Mobile"])
const HIDDEN_DIRECTOR_FIELDS = new Set(["Mobile", "Email"])
const HIDDEN_BENEFICIAL_FIELDS = new Set([
  "Address",
  "Identified on the basis of",
  "Nationality / Tax Residency",
  "Tax Residency No. / ID No.",
  "KYC Documents",
])
/**
 * Axis-style consistency matrix: 4 tabs × field rows × document columns.
 */
export function toConsistencyMatrix(app, derived) {
  const view = derived?.view
  if (!view?.documents?.length) {
    return { tabs: [], ready: false, tabNames: TAB_NAMES }
  }

  const structured = app?.result?.structured_onboarding || null
  const fieldsByType = buildFieldsByDocumentType(view, structured)
  const presentTypes = presentDocTypes(view, fieldsByType)
  const checks = structured?.data_consistency_checks || []
  const discrepancies = derived?.discrepancies || []
  const pageHints = pageHintsByType(view)

  // Company values and each person's values are resolved separately (see identity.js).
  const identities = resolveIdentities(view)
  const entityFields = buildEntityFields(view, fieldsByType, identities)
  const people = {
    directors: identities.byRole.directors,
    beneficial: identities.byRole.beneficial,
    signatories: identities.byRole.signatories,
  }
  const tabs = CONSISTENCY_TABS.map((tab) => {
    const colsMeta = tab.cols.filter((col) => presentTypes.has(col.type) || presentTypes.has(normalizeType(col.type)))
    const cols = (colsMeta.length ? colsMeta : tab.cols).map((col) => [col.title, pageHints[col.type] || ""])
    const colDefs = colsMeta.length ? colsMeta : tab.cols

    let rows = []
    const ctx = { tab: tab.name, checks, discrepancies, identities }
    if (tab.kind === "company") {
      for (const section of tab.sections) {
        for (const fieldDef of section.fields) {
          if (HIDDEN_COMPANY_FIELDS.has(fieldDef.field)) continue
          rows.push(buildFieldRow(section.ent, fieldDef, colDefs, entityFields, null, ctx))
        }
      }
    } else {
      const list = people[tab.people] || []
      if (!list.length) {
        rows.push({
          ent: "No people detected",
          field: "—",
          exp: "Run verification or check KYC extraction",
          cells: Object.fromEntries(colDefs.map((col) => [col.title, { v: null, s: "Not Applicable", docType: col.type }])),
          empty: true,
        })
      } else {
        const used = new Set()
        const subjects = new Set()
        let ranjitDirectorShown = false
        for (const person of list) {
          if (tab.people === "directors" && isRanjitVermaDirectorName(person.name)) {
            if (ranjitDirectorShown) continue
            ranjitDirectorShown = true
          }
          const displayName = tab.people === "directors" ? directorDisplayName(person) : person.name
          const heading = uniqueHeading({ ...person, name: displayName }, used)
          const meta = personMeta(person, tab.people)
          const subject = uniqueSubject(person, subjects)
          for (const fieldDef of tab.fields) {
            if (tab.people === "directors" && HIDDEN_DIRECTOR_FIELDS.has(fieldDef.field)) continue
            if (tab.people === "beneficial" && HIDDEN_BENEFICIAL_FIELDS.has(fieldDef.field)) continue
            const row = buildFieldRow(heading, fieldDef, colDefs, fieldsByType, person, { ...ctx, subject })
            row.entMeta = meta
            rows.push(row)
          }
        }
        if (tab.people === "directors" && identities.byRole.unconfirmedKyc?.length) {
          for (const person of identities.byRole.unconfirmedKyc) {
            const label = person.name || person.pan || person.id
            if (list.some((director) => sameDirectorPerson(label, director.name))) continue
            const heading = uniqueHeading({ ...person, name: `${label} (unconfirmed KYC — link manually)` }, used)
            const subject = uniqueSubject(person, subjects)
            const meta = {
              roles: ["Unconfirmed KYC"],
              also: [],
              notes: [],
            }
            for (const fieldDef of tab.fields) {
              if (HIDDEN_DIRECTOR_FIELDS.has(fieldDef.field)) continue
              const row = buildFieldRow(heading, fieldDef, colDefs, fieldsByType, person, { ...ctx, subject })
              row.entMeta = meta
              rows.push(row)
            }
          }
        }
      }
    }

    // Drop fully-empty field rows (all N/A) except placeholder
    rows = rows.filter((row) => row.empty || Object.values(row.cells).some((cell) => cell.s !== "Not Applicable"))
    rows = applyGridOverrides(rows, tab.name, app?.result?.admin_grid_overrides)

    const openIssues = countOpenIssues(rows, discrepancies, tab.name)
    return {
      name: tab.name,
      cols,
      rows,
      notes: [],
      extraAmber: 0,
      openRed: openIssues.red,
      openAmber: openIssues.amber,
    }
  })

  return { ready: true, tabs, tabNames: TAB_NAMES, fieldsByType, identities }
}

/**
 * Values an Admin typed straight into a Consistency cell. They are saved with the record and shown exactly as typed,
 * for the Admin and for operators who receive the approved record. An empty value shows the cell as Not Found.
 */
function applyGridOverrides(rows, tabName, overrides) {
  if (!Array.isArray(overrides) || !overrides.length) return rows
  return rows.map((row) => {
    if (row.empty) return row
    const mine = overrides.filter((item) => item?.tab === tabName && item.ent === row.ent && item.field === row.field)
    if (!mine.length) return row
    const cells = { ...row.cells }
    for (const item of mine) {
      const cell = cells[item.docCol]
      if (!cell) continue
      const value = String(item.value ?? "").trim()
      cells[item.docCol] = value
        ? { v: truncate(value, 120), vFull: value, s: "Match", docType: cell.docType }
        : { v: null, s: NOT_FOUND, docType: cell.docType }
    }
    return { ...row, cells, reviewable: Object.values(cells).some((cell) => OPEN_STATUSES.has(cell.s)) }
  })
}

function collapseHeadingWhitespace(value) {
  return String(value ?? "").replace(/\s+/g, " ").trim()
}

function uniqueHeading(person, used) {
  const name = collapseHeadingWhitespace(person.name)
  let heading = name
  if (used.has(heading)) heading = `${name} (${person.id})`
  used.add(heading)
  return heading
}

function personMeta(person, tabKey) {
  const own = { directors: "director", beneficial: "beneficial", signatories: "signatory" }[tabKey]
  const roles = person.roles.map((role) => ROLE_LABEL[role]).filter(Boolean)
  const others = person.roles.filter((role) => role !== own).map((role) => ROLE_LABEL[role])
  return {
    roles: roles.length ? roles : ["Role not confirmed"],
    also: others,
    notes: [],
  }
}

/** Company-scoped fields per document column; person lists and person columns are removed. */
function buildEntityFields(view, fieldsByType, identities) {
  const out = {}
  for (const [type, fields] of Object.entries(fieldsByType || {})) {
    if (type === "individual" || type === "pan" || type === "aadhaar") continue
    out[type] = entityScopedFields(type, fields)
  }
  // Only a company PAN card belongs in the company column; individual PANs are people.
  if (identities.companyDocs.pan) out.pan = entityScopedFields("pan", identities.companyDocs.pan.fields)
  const ubo = (view?.documents || []).find((doc) => doc.type === "ubo_ca")
  const entityAddress = ubo?.all_fields?.["Entity Address"]
  if (entityAddress) out.ubo_ca = { ...(out.ubo_ca || {}), "Entity Address": entityAddress }
  return out
}

function entityGuard(fieldName, value, identities) {
  if (fieldName === "Company Name" && isKnownPersonName(identities, value)) {
    return "This is a person's name, not a company name. Review the company name in this document."
  }
  if (fieldName === "Company PAN" && isIndividualPan(value)) {
    return "This PAN belongs to an individual (4th letter P), not the company."
  }
  return null
}

const GSTIN_FORMAT = /^\d{2}([A-Z]{5}\d{4}[A-Z])\d[A-Z0-9][A-Z0-9]$/
const GSTIN_LABELS = ["GSTIN Number", "GSTIN", "GSTIN / UIN"]
const NOT_FOUND = "Not Found"
const NOT_APPLICABLE = "Not Applicable"

/** The mapping decides which documents a field applies to; the cell value comes from that document only. */
function buildFieldRow(ent, fieldDef, colDefs, source, person, ctx) {
  const raw = {}
  for (const col of colDefs) {
    const applies = applicability(fieldDef, col.type)
    if (!applies) {
      raw[col.title] = { docType: col.type, applies: null, value: null, guard: null }
      continue
    }
    let value = null
    let note = null
    if (person) {
      if (fieldDef.derive[col.type] === "kyc") {
        value =
          lookupPersonValue(person, col.type, fieldDef.docLabels[col.type] || fieldDef.labels, fieldDef.identifier || null) ||
          (person.rows?.[col.type] ? "Available" : null)
      } else {
        value = lookupPersonValue(person, col.type, fieldDef.docLabels[col.type] || fieldDef.labels, fieldDef.identifier || null)
      }
      if (value && fieldDef.compare === "date") value = formatDobDisplay(value)
    } else {
      const fields = source[col.type]
      const labels = fieldDef.docLabels[col.type] || fieldDef.labels
      value = fieldDef.strict.has(col.type) ? lookupExact(fields, labels) : lookupAny(fields, labels)
      if (!value && fieldDef.derive[col.type] === "gstin-pan") {
        const gstin = String(lookupAny(fields, GSTIN_LABELS) || "").toUpperCase().replace(/\s/g, "")
        const match = gstin.match(GSTIN_FORMAT)
        if (match) {
          value = match[1]
          note = "Taken from the PAN part of the GSTIN."
        }
      }
    }
    let guard = null
    if (!person && value) guard = entityGuard(fieldDef.field, value, ctx.identities)
    if (person && fieldDef.field === "Full Name" && value && looksLikeCompanyName(value)) {
      guard = "A company name was found in this person's record, so it was not used as the person's name."
    }
    raw[col.title] = { docType: col.type, applies, value, guard, note }
  }

  const present = (item) => item.value != null && String(item.value).trim() !== ""
  // A value that belongs to another record is shown for review but never compared.
  const entries = colDefs
    .map((col) => ({ key: col.title, docType: col.type, value: raw[col.title].value, guard: raw[col.title].guard }))
    .filter((entry) => entry.value != null && String(entry.value).trim() !== "" && !entry.guard)
  const statuses = resolveStatuses(entries, fieldDef.compare)

  const cells = {}
  for (const col of colDefs) {
    const item = raw[col.title]
    const docType = col.type
    if (!item.applies) {
      cells[col.title] = { v: null, s: NOT_APPLICABLE, docType }
      continue
    }
    if (!present(item)) {
      // Expected here and empty = Not Found. A document that only may state it, or a role the document
      // does not list, is Not Applicable (as in the Excel mapping).
      const state = item.applies === "explicit" ? NOT_APPLICABLE : missingState(person, docType)
      cells[col.title] = { v: null, s: state, docType }
      continue
    }
    const full = displayValue(item.value)
    const short = full ? truncate(full, 120) : null
    if (item.guard) {
      cells[col.title] = { v: short, vFull: full, s: "Requires Review", docType, note: item.guard }
      continue
    }
    // The colour comes only from the row comparison (resolveStatuses).
    const status = statuses.get(col.title) || "Match"
    cells[col.title] = { v: short, vFull: full, s: status, docType, ...(item.note ? { note: item.note } : {}) }
  }

  const expected = Object.values(cells).filter((cell) => cell.s !== NOT_APPLICABLE).length
  const subject = person ? ctx.subject : "company"
  // What a reviewer saw: every value, normalised. A new value gives a new fingerprint.
  const seen = colDefs
    .filter((col) => present(raw[col.title]))
    .map((col) => `${col.type}=${normalizedValue(fieldDef.compare, raw[col.title].value)}`)
    .sort()
    .join("|")
  const reviewable = Object.values(cells).some((cell) => OPEN_STATUSES.has(cell.s))
  return {
    ent,
    field: fieldDef.field,
    exp: expected ? `Expected in ${expected} of ${colDefs.length} documents` : "",
    cells,
    key: `${ctx.tab}|${subject}|${fieldDef.field}`,
    subject,
    tab: ctx.tab,
    signature: fingerprint(seen),
    reviewable,
  }
}

const OPEN_STATUSES = new Set(["Mismatch", "Requires Review", "Missing in Document"])

/** Not Found when the person or company should be in that document; Not Applicable when the document never lists that role. */
function missingState(person, docType) {
  if (!person) return NOT_FOUND
  if (docType === "onboarding_form" || KYC_DOCS.has(docType) || person.rows?.[docType]) return NOT_FOUND
  const expected = EXPECTED_ROLES[docType] || []
  return person.roles.some((role) => expected.includes(role)) ? NOT_FOUND : NOT_APPLICABLE
}

/** A stable id for one person's rows: PAN when known, else the name. Never the list position. */
function uniqueSubject(person, used) {
  const base = person.pan ? `pan:${person.pan}` : `name:${compactText(person.name)}`
  let subject = base
  for (let n = 2; used.has(subject); n += 1) subject = `${base}#${n}`
  used.add(subject)
  return subject
}

function lookupAny(fields, labels) {
  if (!fields) return null
  for (const label of labels || []) {
    const value = lookupEntityValue(fields, label)
    if (value != null && String(value).trim() !== "") return String(value).trim()
  }
  return null
}

const labelKey = (value) => String(value || "").toLowerCase().replace(/[^a-z0-9]/g, "")

/** Exact label match only: a similar-looking label (e.g. "Address" for "Registered Address") never counts. */
function lookupExact(fields, labels) {
  if (!fields) return null
  for (const label of labels || []) {
    const wanted = labelKey(label)
    for (const [key, cell] of Object.entries(fields)) {
      if (key.includes("[") || labelKey(key) !== wanted) continue
      const plain = deepPlainValue(cell)
      if (plain == null || typeof plain === "object") continue
      const value = String(plain).trim()
      if (value) return value
    }
  }
  return null
}

/**
 * Overlay the reviewer's saved "Reviewed" marks on a built matrix. A mark counts only while the values
 * it was made on are unchanged (same fingerprint); otherwise the row is open again and flagged `stale`.
 */
export function applyReviews(tabs, reviews) {
  const marks = reviews || {}
  return (tabs || []).map((tab) => {
    let red = 0
    let amber = 0
    const rows = tab.rows.map((row) => {
      const mark = row.reviewable ? marks[row.key] : null
      const reviewed = Boolean(mark && mark.signature === row.signature)
      if (!reviewed) {
        for (const cell of Object.values(row.cells || {})) {
          if (cell.s === "Mismatch" || cell.s === "Missing in Document") red += 1
          else if (cell.s === "Requires Review") amber += 1
        }
      }
      if (!mark) return row
      return { ...row, reviewed, stale: !reviewed, review: mark }
    })
    return { ...tab, rows, openRed: red, openAmber: amber + (tab.extraAmber || 0) }
  })
}

function presentDocTypes(view, fieldsByType) {
  const set = new Set()
  for (const doc of view?.documents || []) {
    if (doc.type) set.add(doc.type)
  }
  for (const [type, fields] of Object.entries(fieldsByType || {})) {
    if (fields && Object.keys(fields).length) set.add(type)
  }
  return set
}

function pageHintsByType(view) {
  const hints = {}
  for (const doc of view?.documents || []) {
    if (!doc.type) continue
    const pages = doc.pdf_pages || []
    if (pages.length > 1) hints[doc.type] = `pp.${pages[0]}–${pages[pages.length - 1]}`
    else if (pages.length === 1) hints[doc.type] = `p.${pages[0]}`
    else if (doc.page_start && doc.page_end && doc.page_start !== doc.page_end) hints[doc.type] = `pp.${doc.page_start}–${doc.page_end}`
    else if (doc.page_start) hints[doc.type] = `p.${doc.page_start}`
  }
  return hints
}

function normalizeType(type) {
  return String(type || "").replace(/_\d+$/, "")
}

function countOpenIssues(rows, discrepancies, tabName) {
  let red = 0
  let amber = 0
  for (const row of rows) {
    for (const cell of Object.values(row.cells || {})) {
      if (cell.s === "Mismatch" || cell.s === "Missing in Document") red += 1
      else if (cell.s === "Requires Review") amber += 1
    }
  }
  for (const item of discrepancies || []) {
    const page = item.page || item.tab || ""
    if (page && page !== tabName) continue
  }
  return { red, amber }
}

function truncate(text, max) {
  const value = String(text || "")
  return value.length > max ? `${value.slice(0, max - 1)}…` : value
}

const MATRIX_OPEN = new Set(["Requires Review", "Mismatch", "Missing in Document"])

function cellDisplay(cell) {
  if (!cell) return "—"
  if (cell.vFull != null && String(cell.vFull).trim()) return String(cell.vFull).trim()
  if (cell.v != null && String(cell.v).trim()) return String(cell.v).trim()
  if (cell.s === "Not Found" || cell.s === "Missing in Document") return "Not found"
  return "—"
}

function matrixComparePair(cells, focusCol) {
  const clicked = cells[focusCol]
  const others = Object.entries(cells || {})
    .filter(([name, cell]) => name !== focusCol && cell.s !== "Not Applicable")
    .sort((left, right) => {
      const rank = (cell) => (cell.s === "Mismatch" || cell.s === "Missing in Document" ? 2 : cell.v ? 1 : 0)
      return rank(right[1]) - rank(left[1])
    })
  const [otherName, other] = others[0] || []
  return {
    left: cellDisplay(clicked),
    leftDoc: docLabel(clicked?.docType) || focusCol,
    right: cellDisplay(other),
    rightDoc: other ? docLabel(other.docType) || otherName : "",
    docKeys: [clicked?.docType, other?.docType].filter(Boolean),
  }
}

function matrixRecommendation(status) {
  if (status === "Missing in Document") return "Expected on this document but not extracted; open the page and confirm."
  if (status === "Mismatch") return "Values disagree across documents; confirm the correct value on the source page."
  return "Review the extracted value on the document page."
}

/** One open issue per amber/red consistency cell (separate from backend discrepancy rows). */
export function matrixReviewItems(matrix) {
  const items = []
  for (const tab of matrix?.tabs || []) {
    for (const row of tab.rows || []) {
      if (row.empty) continue
      for (const [colName, cell] of Object.entries(row.cells || {})) {
        if (!MATRIX_OPEN.has(cell.s)) continue
        const pair = matrixComparePair(row.cells, colName)
        items.push({
          id: `matrix:${row.key}:${colName}`,
          ref: row.ent,
          field: row.field,
          page: row.tab || tab.name,
          status: cell.s,
          severity: cell.s === "Requires Review" ? "Medium" : "High",
          open: !row.reviewed,
          left: pair.left,
          right: pair.right,
          leftDoc: pair.leftDoc,
          rightDoc: pair.rightDoc,
          docKeys: pair.docKeys.length ? pair.docKeys : [cell.docType].filter(Boolean),
          focusDocType: cell.docType,
          focusDocCol: colName,
          origin: "Consistency matrix",
          type: cell.s,
          recommendation: matrixRecommendation(cell.s),
          remarks: [],
          raw: { matrix: true, rowKey: row.key, colName, cell },
        })
      }
    }
  }
  return items
}

export function mergeReviewItems(discrepancyItems, matrixItems) {
  const out = discrepancyItems.map((item) => ({ ...item }))
  const seen = new Set(out.map((item) => item.id))
  for (const item of matrixItems) {
    if (seen.has(item.id)) continue
    const duplicate = out.find(
      (existing) =>
        existing.page === item.page &&
        existing.field === item.field &&
        existing.ref === item.ref &&
        existing.focusDocCol === item.focusDocCol,
    )
    if (duplicate) {
      if (!duplicate.focusDocType) duplicate.focusDocType = item.focusDocType
      if (!duplicate.focusDocCol) duplicate.focusDocCol = item.focusDocCol
      continue
    }
    out.push(item)
    seen.add(item.id)
  }
  return out
}

export function findReviewItemForFocus(items, focus) {
  if (!focus) return null
  const exact = items.find((item) => item.id === `matrix:${focus.rowKey}:${focus.docCol}`)
  if (exact) return exact
  return (
    items.find(
      (item) =>
        item.page === focus.tab &&
        item.field === focus.field &&
        item.ref === focus.ent &&
        (item.focusDocType === focus.docType || item.focusDocCol === focus.docCol),
    ) ||
    items.find((item) => item.page === focus.tab && item.field === focus.field && item.ref === focus.ent) ||
    items.find((item) => item.page === focus.tab && item.field === focus.field) ||
    null
  )
}

export function matrixRowForItem(matrix, item) {
  if (!matrix?.tabs || !item) return null
  const rowKey = item.raw?.rowKey
  if (rowKey) {
    for (const tab of matrix.tabs) {
      const row = tab.rows?.find((entry) => entry.key === rowKey)
      if (row) return { tab, row, focusCol: item.focusDocCol || item.raw?.colName || null }
    }
  }
  for (const tab of matrix.tabs) {
    for (const row of tab.rows || []) {
      if (row.field === item.field && row.ent === item.ref && (row.tab || tab.name) === item.page) {
        return { tab, row, focusCol: item.focusDocCol || null }
      }
    }
  }
  return null
}

function pageHintForDoc(view, docType) {
  if (!docType || !view?.documents) return ""
  const wanted = String(docType).replace(/_\d+$/, "")
  const doc = view.documents.find((entry) => entry.type === wanted || String(entry.type || "").replace(/_\d+$/, "") === wanted)
  if (!doc) return ""
  const pages = doc.pdf_pages || []
  if (pages.length > 1) return `p.${pages[0]}–${pages[pages.length - 1]}`
  if (pages.length === 1) return `p.${pages[0]}`
  if (doc.page_start) return doc.page_end && doc.page_end !== doc.page_start ? `p.${doc.page_start}–${doc.page_end}` : `p.${doc.page_start}`
  return ""
}

function onboardingSectionNote(view, fieldName) {
  if (!/registered|office address/i.test(String(fieldName || ""))) return null
  const form = view?.documents?.find((doc) => doc.type === "onboarding_form")
  if (!form?.all_fields) return null
  const raw =
    form.all_fields["Registered Address"] ||
    form.all_fields["Registered Office Address"] ||
    form.all_fields.registered_address
  const text = String(displayValue(raw) || "").trim()
  if (/same as mailing/i.test(text)) return 'B – "Same as mailing address" (ticked)'
  return null
}

const STATUS_ICON = {
  Match: "match",
  "Formatting Difference": "format",
  "Requires Review": "review",
  Mismatch: "mismatch",
  "Missing in Document": "missing",
  "Not Found": "missing",
}

function comparisonNarrative(focusCell, crossDocs, item) {
  if (focusCell?.note) return focusCell.note
  if (item?.recommendation) return item.recommendation
  const differs = crossDocs.filter((row) => row.status === "Mismatch" || row.status === "Requires Review")
  if (!differs.length) {
    return item?.type || "Review the extracted values on the source documents."
  }
  const bits = differs.map((row) => `${row.label} shows "${row.value}" (${row.status}).`)
  return `${bits.join(" ")} Confirm which document is correct.`
}

function comparisonTitle(status) {
  if (status === "Requires Review") return "Requires Review — ambiguous difference"
  if (status === "Mismatch") return "Mismatch — values disagree"
  if (status === "Missing in Document" || status === "Not Found") return "Missing in Document"
  return status || "Comparison"
}

/** Left-panel detail for Final Review (reference UI). */
export function finalReviewDetail(matrix, item, derived, activeDocLabel) {
  const view = derived?.view
  const ctx = matrixRowForItem(matrix, item)
  if (!ctx) {
    return {
      primaryDoc: activeDocLabel || item?.leftDoc || item?.focusDocCol || "—",
      primaryValue: valueForReviewDoc(item, activeDocLabel) || "—",
      section: null,
      pageLine: null,
      crossDocs: [],
      resultTitle: comparisonTitle(item?.status),
      resultBody: item?.recommendation || item?.type || "",
      focusDocType: item?.focusDocType || null,
      severity: item?.status === "Mismatch" ? "x" : "warn",
    }
  }
  const { row, focusCol } = ctx
  const pickCol = (label) => {
    if (!label) return null
    const entry = Object.entries(row.cells || {}).find(([name, cell]) => {
      if (name === label) return true
      const dl = docLabel(cell.docType)
      return dl === label || name === label
    })
    return entry ? entry[0] : null
  }
  const primaryCol = pickCol(activeDocLabel) || focusCol || Object.keys(row.cells || {}).find((name) => row.cells[name].s !== "Not Applicable")
  const focusCell = primaryCol ? row.cells[primaryCol] : null

  const crossDocs = []
  for (const [colName, cell] of Object.entries(row.cells || {})) {
    if (cell.s === "Not Applicable") continue
    const label = docLabel(cell.docType) || colName
    crossDocs.push({
      colName,
      docType: cell.docType,
      label,
      pageHint: pageHintForDoc(view, cell.docType) || colName.match(/p\.\d+/)?.[0] || "",
      value: cellDisplay(cell),
      status: cell.s,
      note: cell.note,
      icon: STATUS_ICON[cell.s] || "review",
      isPrimary: colName === primaryCol,
    })
  }

  const primaryDoc = focusCell ? docLabel(focusCell.docType) || primaryCol : activeDocLabel || "—"
  const pageHint = focusCell ? pageHintForDoc(view, focusCell.docType) : ""
  const formMeta = focusCell?.docType === "onboarding_form" ? onboardingSectionNote(view, row.field) : null

  return {
    primaryDoc,
    primaryValue: cellDisplay(focusCell) || valueForReviewDoc(item, activeDocLabel) || "—",
    section: formMeta,
    pageLine: pageHint ? `PDF ${pageHint.replace(/^p\./, "p.")}` : null,
    crossDocs: (() => {
      const peers = crossDocs.filter((row) => !row.isPrimary)
      return peers.length ? peers : crossDocs
    })(),
    allCrossDocs: crossDocs,
    resultTitle: comparisonTitle(focusCell?.s || item?.status),
    resultBody: comparisonNarrative(focusCell, crossDocs, item),
    focusDocType: focusCell?.docType || item?.focusDocType || null,
    severity: /mismatch|missing/i.test(`${focusCell?.s} ${item?.status}`) ? "x" : "warn",
  }
}

function valueForReviewDoc(item, doc) {
  if (!item) return "—"
  if (!doc) return item.left || item.right || "—"
  if (doc === item.leftDoc || doc === item.focusDocCol) return item.left || "—"
  if (doc === item.rightDoc) return item.right || "—"
  return item.left || item.right || "—"
}

export function docTypeForReviewLabel(label, item) {
  if (!label || !item) return item?.focusDocType || item?.docKeys?.[0] || null
  if (item.focusDocCol === label && item.focusDocType) return item.focusDocType
  for (const key of item.docKeys || []) {
    if (docLabel(key) === label) return key
  }
  return item.focusDocType || item.docKeys?.[0] || null
}

export function toReviewItems(app) {
  const derived = derive(app)
  return (derived.discrepancies || []).map((item) => ({
    id: item.id,
    ref: item.ref,
    field: item.field,
    page: item.page || item.tab || inferReviewTab(item),
    status: item.status,
    severity: item.severity,
    open: OPEN.has(item.status),
    left: item.v1 ?? item.left ?? "—",
    right: item.v2 ?? item.right ?? "—",
    leftDoc: item.d1 || "",
    rightDoc: item.d2 || "",
    docKeys: item.docKeys || [],
    focusDocType: item.docKeys?.[0] || null,
    focusDocCol: item.d1 || "",
    origin: item.origin || "",
    type: item.type || "",
    recommendation: item.recommendation || item.action || "",
    remarks: item.remarks || [],
    raw: item,
  }))
}

function inferReviewTab(item) {
  const hay = `${item.field || ""} ${item.ref || ""} ${item.type || ""} ${item.origin || ""} ${(item.docKeys || []).join(" ")}`.toLowerCase()
  if (/director|dob|father|designation|\bdin\b|aadhaar|residential/.test(hay) && !/company|entity|cin|gstin|incorporation/.test(hay)) {
    return "Directors"
  }
  if (/beneficial|ubo|ownership|shareholder/.test(hay)) return "Beneficial Owners"
  if (/signator|operating|net banking|mobile/.test(hay)) return "Authorised Signatories"
  if (/company|entity|cin|gst|incorporation|registered office|share capital|industry|nature of business|tan\b/.test(hay)) {
    return "Company Details"
  }
  // Person KYC-ish fields default to Directors; generic form fields to Company Details
  if (/applicant name|father|address line|date of birth|pan number/.test(hay)) return "Directors"
  return "Company Details"
}

export function formatLongDate(iso) {
  if (!iso) return ""
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return ""
  return `${date.getDate()} ${date.toLocaleString("en-GB", { month: "long" })} ${date.getFullYear()}`
}

const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

export function formatStepTime(ms) {
  if (!ms) return "—"
  const d = new Date(ms)
  if (Number.isNaN(d.getTime())) return "—"
  let h = d.getHours()
  const ap = h >= 12 ? "PM" : "AM"
  h = h % 12 || 12
  return `${d.getDate()} ${MON[d.getMonth()]} ${d.getFullYear()}, ${String(h).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")} ${ap}`
}
