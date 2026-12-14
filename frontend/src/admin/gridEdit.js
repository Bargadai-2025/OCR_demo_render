import { toConsistencyMatrix } from "../company/adapters.js"
import { CONSISTENCY_TABS } from "../company/consistencySchema.js"
import { derive, emptyReview } from "../dashboard/model.js"
import { buildValidationViewFromResult } from "../utils/validationViewFallback.js"

/** A synthetic app around a saved record so the existing derive() and Consistency matrix can render it. */
export function recordToApp(record, json) {
  const isExtract = record.result_kind === "extraction"
  return {
    id: `ADMIN-RECORD-${record.id}`,
    company: record.company_name || "Saved record",
    cin: record.cin && record.cin !== "-" ? record.cin : "",
    mode: isExtract ? null : "packet",
    files: [{ name: record.document_name }],
    run: { state: "completed" },
    result: isExtract ? null : json,
    extract: isExtract ? json : null,
    review: emptyReview(),
    submitted: null,
    audit: [],
  }
}

function clone(value) {
  return JSON.parse(JSON.stringify(value))
}

const typeOf = (section) => String(section?.type || "").replace(/_\d+$/, "")
const compact = (value) => String(value || "").toLowerCase().replace(/[^a-z0-9]/g, "")
const textOf = (cell) => String(cell?.vFull ?? cell?.v ?? "").trim()

function fieldDefFor(tabName, field) {
  const tab = CONSISTENCY_TABS.find((item) => item.name === tabName)
  if (!tab) return null
  for (const section of tab.sections || []) {
    const hit = (section.fields || []).find((item) => item.field === field)
    if (hit) return hit
  }
  return (tab.fields || []).find((item) => item.field === field) || null
}

function setCell(target, label, value) {
  if (!target || typeof target !== "object" || Array.isArray(target)) return
  const cell = target[label]
  if (cell && typeof cell === "object" && !Array.isArray(cell) && "value" in cell) {
    target[label] = { ...cell, value, raw_value: value }
  } else {
    target[label] = value
  }
}

/** Write the value under every alias the document already uses for this field, or the primary alias if none exists. */
function writeField(target, labels, value) {
  if (!target || typeof target !== "object") return
  const present = labels.filter((label) => label in target)
  if (present.length) present.forEach((label) => setCell(target, label, value))
  else setCell(target, labels[0], value)
}

function strings(value, depth = 0, out = []) {
  if (value == null || depth > 3) return out
  if (typeof value === "string") out.push(value)
  else if (Array.isArray(value)) for (const item of value) strings(item, depth + 1, out)
  else if (typeof value === "object") for (const item of Object.values(value)) strings(item, depth + 1, out)
  return out
}

function mentionsPerson(entry, heading) {
  const wanted = compact(heading)
  if (!wanted) return false
  return strings(entry).some((text) => {
    const have = compact(text)
    return have.length >= 4 && (wanted === have || wanted.includes(have))
  })
}

/** The matrix cell the Admin clicked, as the existing grid builds it. */
export function matrixCell(app, patch) {
  const matrix = toConsistencyMatrix(app, derive(app))
  const tab = (matrix.tabs || []).find((item) => item.name === patch.tab)
  const row = (tab?.rows || []).find((item) => item.ent === patch.ent && item.field === patch.field)
  return row?.cells?.[patch.docCol] || null
}

function candidates(json, patch, labels, personRow) {
  const out = []
  const documents = json.validation_view?.documents || []
  documents.forEach((section, index) => {
    if (typeOf(section) !== patch.docType) return
    if (!personRow) {
      out.push((draft) => {
        const target = draft.validation_view.documents[index]
        writeField(target.all_fields, labels, patch.value)
        if (target.entity_fields && typeof target.entity_fields === "object") writeField(target.entity_fields, labels, patch.value)
      })
      return
    }
    ;(section.individuals || []).forEach((entry, entryIndex) => {
      if (!mentionsPerson(entry, patch.ent)) return
      out.push((draft) => writeField(draft.validation_view.documents[index].individuals[entryIndex], labels, patch.value))
    })
    if (patch.docType !== "onboarding_form" && mentionsPerson(section.all_fields, patch.ent)) {
      out.push((draft) => writeField(draft.validation_view.documents[index].all_fields, labels, patch.value))
    }
  })
  return out
}

const sameCell = (item, patch) =>
  item?.tab === patch.tab && item.ent === patch.ent && item.field === patch.field && item.docCol === patch.docCol

/**
 * Admin edit of one Consistency cell. Any cell can be edited, and the edit is always kept.
 * First the value is written into the saved record's own data when that can be done safely (the unchanged grid logic
 * then shows exactly that value in that same cell). When it cannot, the value is saved as an Admin override for that
 * cell, which the grid shows exactly as typed. An empty value clears the cell.
 */
export function editGridCell(json, record, patch) {
  const before = matrixCell(recordToApp(record, json), patch)
  if (!before) return { ok: false, message: "That cell is not part of the Consistency grid." }
  if (before.s === "Not Applicable") return { ok: false, message: "Not Applicable cells cannot be edited." }
  if (textOf(before) === patch.value) return { ok: false, message: "The value is unchanged." }

  const base = clone(json)
  const previous = (base.admin_grid_overrides || []).filter((item) => sameCell(item, patch))
  base.admin_grid_overrides = (base.admin_grid_overrides || []).filter((item) => !sameCell(item, patch))
  const originalValue = previous.length
    ? previous[0].original
    : before.s === "Not Found" || before.s === "Not Applicable"
      ? ""
      : textOf(before)

  const fieldDef = fieldDefFor(patch.tab, patch.field)
  const labels = fieldDef ? (fieldDef.docLabels?.[patch.docType] || fieldDef.labels || []).filter(Boolean) : []

  // Preferred: put the value where the document keeps it, so every view of the record agrees.
  if (patch.value && labels.length) {
    if (!base.validation_view?.documents?.length) base.validation_view = clone(buildValidationViewFromResult(base))
    const personRow = patch.tab !== "Company Details"
    for (const apply of candidates(base, patch, labels, personRow)) {
      const draft = clone(base)
      apply(draft)
      const after = matrixCell(recordToApp(record, draft), patch)
      if (after && after.s !== "Not Applicable" && after.s !== "Not Found" && textOf(after) === patch.value) {
        draft.admin_field_corrections = [
          ...(draft.admin_field_corrections || []),
          {
            tab: patch.tab,
            field: patch.field,
            entity: patch.ent,
            document_type: patch.docType,
            label: labels[0],
            original: originalValue,
            value: patch.value,
            by: "admin",
            at: new Date().toISOString(),
          },
        ]
        return { ok: true, json: draft }
      }
    }
  }

  // Otherwise keep exactly what the Admin typed for this cell.
  const draft = clone(base)
  draft.admin_grid_overrides = [
    ...(draft.admin_grid_overrides || []),
    {
      tab: patch.tab,
      field: patch.field,
      ent: patch.ent,
      docCol: patch.docCol,
      docType: patch.docType,
      original: originalValue,
      value: patch.value,
      by: "admin",
      at: new Date().toISOString(),
    },
  ]

  // Also write the value into the document's own data, so the document views (Checklist View, Viewer, Final Review)
  // show it too. This is kept only when no other cell of any Consistency tab changes because of it.
  if (patch.value && labels.length) {
    const baseline = cellSnapshot(recordToApp(record, draft), patch)
    for (const apply of candidates(draft, patch, labels, patch.tab !== "Company Details")) {
      const attempt = clone(draft)
      apply(attempt)
      if (sameSnapshot(baseline, cellSnapshot(recordToApp(record, attempt), patch))) {
        attempt.admin_field_corrections = [
          ...(attempt.admin_field_corrections || []),
          {
            tab: patch.tab,
            field: patch.field,
            entity: patch.ent,
            document_type: patch.docType,
            label: labels[0],
            original: originalValue,
            value: patch.value,
            by: "admin",
            at: new Date().toISOString(),
          },
        ]
        return { ok: true, json: attempt }
      }
    }
  }
  return { ok: true, json: draft }
}

/** Every Consistency cell (status and value) except the one being edited. */
function cellSnapshot(app, patch) {
  const snapshot = new Map()
  const matrix = toConsistencyMatrix(app, derive(app))
  for (const tab of matrix.tabs || []) {
    for (const row of tab.rows || []) {
      for (const [col, cell] of Object.entries(row.cells || {})) {
        if (tab.name === patch.tab && row.ent === patch.ent && row.field === patch.field && col === patch.docCol) continue
        snapshot.set(`${tab.name}|${row.ent}|${row.field}|${col}`, `${cell?.s}|${cell?.vFull ?? cell?.v ?? ""}`)
      }
    }
  }
  return snapshot
}

function sameSnapshot(a, b) {
  if (a.size !== b.size) return false
  for (const [key, value] of a) if (b.get(key) !== value) return false
  return true
}
