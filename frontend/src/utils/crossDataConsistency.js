import gridSpec from "../data/cross_data_consistency_grid.json"

import { deepPlainValue } from "./display.js"

const INDIVIDUAL_DOC_TYPES = new Set([
  "individual",
  "aadhaar",
  "pan",
  "passport",
  "driving_licence",
])

const GROUP_KEYS = [
  "Director",
  "Directors",
  "subscriber_details",
  "Details of Managing Directors",
  "managing_directors",
  "directors_mentioned",
  "Signatory",
  "signatory",
  "users",
]

export { gridSpec }

export function buildFieldsByDocumentType(validationView, structured = null) {
  const byType = {}
  for (const doc of validationView?.documents || []) {
    const type = doc.type || doc.document_type
    if (!type) continue
    const fields =
      type === "moa"
        ? moaFieldsFromDocument(doc)
        : type === "gst"
          ? gstFieldsFromDocument(doc)
          : type === "coi"
            ? coiFieldsFromDocument(doc)
            : type === "aoa"
              ? aoaFieldsFromDocument(doc)
              : type === "ubo_ca"
                ? uboFieldsFromDocument(doc)
                : type === "onboarding_form"
                  ? onboardingEntityFields(doc)
                  : type === "br"
                    ? brFieldsFromDocument(doc)
                    : fieldsFromDocument(doc)
    if (!byType[type]) {
      byType[type] = fields
    } else if (type === "moa") {
      byType[type] = enrichFields(mergeMoaFieldMaps(byType[type], fields))
    } else if (type === "gst") {
      byType[type] = enrichFields(mergeGstFieldMaps(byType[type], fields))
    } else if (type === "coi") {
      byType[type] = enrichFields(mergeCoiFieldMaps(byType[type], fields))
    } else if (type === "aoa") {
      byType[type] = enrichFields(mergeAoaFieldMaps(byType[type], fields))
    } else if (type === "br") {
      byType[type] = enrichFields(mergeBrFieldMaps(byType[type], fields))
    } else {
      Object.assign(byType[type], fields)
    }
  }

  byType.onboarding_form = enrichFields(
    byType.onboarding_form ||
      findDoc(validationView, (d) => d.type === "onboarding_form")?.all_fields ||
      {},
  )

  byType.individual = enrichFields(resolveIndividualFields(validationView, structured, byType))

  for (const type of [
    "gst",
    "coi",
    "moa",
    "aoa",
    "ubo_ca",
    "br",
    "debit_card_application",
    "cib",
  ]) {
    if (!byType[type]) {
      const match = findDoc(validationView, (d) => d.type === type)
      if (match) byType[type] = enrichFields({ ...(match.all_fields || {}) })
    }
  }

  return byType
}

function enrichFields(fields) {
  const out = { ...fields }
  for (const key of GROUP_KEYS) {
    const group = fields[key]
    if (!group) continue
    if (Array.isArray(group)) {
      group.forEach((row, index) => {
        if (row && typeof row === "object") {
          // Row values stay addressable per person (`Director[0].Name`). They are never
          // promoted to top-level keys: a director's Name/Address/PAN must not become the
          // entity's Name/Address/PAN.
          for (const [subKey, subVal] of Object.entries(row)) {
            const flatKey = `${key}[${index}].${subKey}`
            if (out[flatKey] == null) out[flatKey] = subVal
          }
        } else {
          const v = deepPlainValue(row)
          if (v) out[`${key}[${index}]`] = row
        }
      })
    }
  }
  return out
}

// Entity column only. Signatory pages stay out of this bag so a person's name
// cannot replace the entity name, and page extras are not matched twice.
function onboardingEntityFields(doc) {
  const source =
    doc.entity_fields && Object.keys(doc.entity_fields).length ? doc.entity_fields : doc.all_fields || {}
  return enrichFields({ ...source })
}

const FORM_INDIVIDUAL_LABELS = [
  "Name",
  "Designation",
  "DOB",
  "Address",
  "Phone Number",
  "PAN Number",
  "PAN",
  "Aadhaar Number",
  "Aadhaar",
  "Email",
]

function fieldsFromDocument(doc) {
  const fields = enrichFields({ ...(doc.all_fields || {}) })
  mergePagesInto(fields, doc.pages)
  return fields
}

// A board-resolution page lists only the people and address found on that page.
// Those fragments must not replace the full director list or a longer office address.
function brFieldsFromDocument(doc) {
  return enrichFields(mergeBrFieldMaps(doc.all_fields || {}, ...pageFieldMaps(doc.pages)))
}

function pageFieldMaps(pages) {
  return (pages || []).map((page) => page?.fields || {})
}

function mergeBrFieldMaps(base, ...incomingMaps) {
  const out = { ...(base || {}) }
  for (const incoming of incomingMaps) {
    for (const [key, value] of Object.entries(incoming || {})) {
      if (key === "Address") out.Address = preferFullerText(out.Address, value)
      else if (key === "Directors Name" || key === "Name" || key === "Entity Name") {
        out[key] = unionBrNames(out[key], value)
      } else if (isBlankBr(out[key]) && !isBlankBr(value)) out[key] = value
    }
  }
  return out
}

function preferFullerText(current, incoming) {
  const left = brText(current)
  const right = brText(incoming)
  if (!right) return current
  if (!left) return incoming
  if (left.toLowerCase().includes(right.toLowerCase())) return current
  if (right.toLowerCase().includes(left.toLowerCase())) return incoming
  return right.length > left.length ? incoming : current
}

function unionBrNames(current, incoming) {
  const names = []
  const seen = new Set()
  for (const text of [brText(current), brText(incoming)]) {
    for (const part of text.split(/[;\n]/)) {
      const name = part.trim()
      const key = name.toLowerCase()
      if (!name || seen.has(key)) continue
      seen.add(key)
      names.push(name)
    }
  }
  if (!names.length) return current || incoming || ""
  return names.join("; ")
}

function brText(value) {
  const text = deepPlainValue(value)
  return text == null ? "" : String(text).trim()
}

function isBlankBr(value) {
  return brText(value) === ""
}

// UBO / CA: Stake, Address, DOB and PAN are already one value per individual on all_fields.
// The entity's own address is dropped here so it can never fill an individual's Address cell.
function uboFieldsFromDocument(doc) {
  const out = { ...(doc.all_fields || {}) }
  delete out["Entity Address"]
  return out
}

function aoaFieldsFromDocument(doc) {
  let raw = mergeAoaFieldMaps({}, doc.all_fields || {})
  for (const page of doc.pages || []) {
    raw = mergeAoaFieldMaps(raw, page.fields || {})
  }
  return enrichFields(raw)
}

function mergeAoaFieldMaps(base, incoming) {
  const out = { ...base }
  const incomingDirectors = Array.isArray(incoming?.Director) ? incoming.Director : []
  if (incomingDirectors.length) {
    out.Director = mergeAoaDirectors(Array.isArray(out.Director) ? out.Director : [], incomingDirectors)
  }
  for (const key of ["Name (entity)", "Name", "Address", "DIN/ PAN/ Passport No."]) {
    if (isBlankCoiValue(out[key]) && !isBlankCoiValue(incoming?.[key])) out[key] = incoming[key]
  }
  return out
}

function mergeAoaDirectors(existing, incoming) {
  const rows = []
  const seen = new Map()
  for (const row of [...existing, ...incoming]) {
    if (!row || typeof row !== "object") continue
    const name = compactLabel(row.Name || row.name || "")
    if (!name && isBlankCoiValue(row)) continue
    if (name && seen.has(name)) {
      const current = rows[seen.get(name)]
      for (const [key, cell] of Object.entries(row)) {
        if (isBlankCoiValue(current[key])) current[key] = cell
      }
      continue
    }
    if (name) seen.set(name, rows.length)
    rows.push({ ...row })
  }
  return rows
}

function coiFieldsFromDocument(doc) {
  let raw = mergeCoiFieldMaps({}, doc.all_fields || {})
  for (const page of doc.pages || []) {
    raw = mergeCoiFieldMaps(raw, page.fields || {})
  }
  return enrichFields(raw)
}

function mergeCoiFieldMaps(base, incoming) {
  const out = { ...base }
  for (const [key, value] of Object.entries(incoming || {})) {
    if (key.includes("[") && key.includes("]")) continue
    if (isBlankCoiValue(value)) continue
    const canonical = canonicalCoiLabel(key)
    if (!canonical) continue
    if (isBlankCoiValue(out[canonical])) out[canonical] = value
  }
  return out
}

function canonicalCoiLabel(label) {
  const compact = compactLabel(label)
  if (!compact) return null
  if (compact === "name" || compact === "companyname" || compact === "nameofthecompany") return "Name"
  if (compact.includes("dateofincorporation") || compact.includes("incorporationdate") || compact === "incorporatedon") {
    return "Date of Incorporation"
  }
  if (compact.includes("permanentaccount") || compact === "pan" || compact === "pannumber" || compact === "panno") {
    return "PAN Number"
  }
  if (compact.includes("corporateidentity") || compact.includes("corporateidentification") || compact === "cin") {
    return "Corporate Identity Number (CIN)"
  }
  if (compact.includes("taxdeduction") || compact === "tan" || compact === "tannumber" || compact === "tanno") {
    return "TAN"
  }
  if (
    [
      "name",
      "dateofincorporation",
      "pannumber",
      "corporateidentitynumbercin",
      "tan",
    ].includes(compact)
  ) {
    return label
  }
  return null
}

function isBlankCoiValue(value) {
  if (value == null || value === "") return true
  if (Array.isArray(value)) return value.length === 0 || value.every((item) => isBlankCoiValue(item))
  if (typeof value === "object") {
    const entries = Object.values(value)
    return entries.length === 0 || entries.every((item) => isBlankCoiValue(item))
  }
  const text = String(value).trim().toLowerCase()
  return text === "" || text === "—" || text === "-" || text === "--" || text === "–" || text === "n/a" || text === "null" || text === "none"
}

function gstFieldsFromDocument(doc) {
  let raw = mergeGstFieldMaps({}, doc.all_fields || {})
  for (const page of doc.pages || []) {
    raw = mergeGstFieldMaps(raw, page.fields || {})
  }
  return enrichFields(raw)
}

function mergeGstFieldMaps(base, incoming) {
  const out = { ...base }
  for (const [key, value] of Object.entries(incoming || {})) {
    if (key.includes("[") && key.includes("]")) continue
    if (isBlankGstValue(value)) continue
    if (isBlankGstValue(out[key])) {
      out[key] = value
      continue
    }
    if (key === "Details of Managing Directors" && Array.isArray(out[key]) && Array.isArray(value)) {
      out[key] = mergeGstDirectors(out[key], value)
      continue
    }
    if (key === "Address" && typeof out[key] === "string" && typeof value === "string" && value.includes(out[key]) && value !== out[key]) {
      out[key] = value
    }
  }
  return out
}

function splitGstDirectorNames(text) {
  const body = String(text ?? "").trim()
  if (!body) return []
  const chunks = []
  for (const segment of body.split(/[\n;]+/)) {
    const part = segment.trim()
    if (!part) continue
    const numbered = part.split(/\s*\d{1,2}[.)]\s+/).map((item) => item.trim()).filter(Boolean)
    if (numbered.length >= 2) chunks.push(...numbered)
    else {
      const andParts = part.split(/\s+(?:and|&)\s+/i).map((item) => item.trim()).filter(Boolean)
      chunks.push(...(andParts.length >= 2 ? andParts : [part]))
    }
  }
  const out = []
  const seen = new Set()
  for (const chunk of chunks) {
    const key = chunk.toLowerCase()
    if (!chunk || seen.has(key)) continue
    seen.add(key)
    out.push(chunk)
  }
  return out
}

function normalizeGstDirectorRow(row) {
  if (!row || typeof row !== "object") return row
  const out = { ...row }
  const name = out.Name ?? out.name
  if (name != null && String(name).trim()) {
    out.Name = String(name).trim()
    delete out.name
  }
  return out
}

function expandGstDirectorRows(row) {
  const normalized = normalizeGstDirectorRow(row)
  const names = splitGstDirectorNames(normalized.Name || normalized.name || "")
  if (names.length <= 1) return [normalized]
  const shared = { ...normalized }
  delete shared.Name
  delete shared.name
  return names.map((name) => ({ ...shared, Name: name }))
}

function mergeGstDirectors(existing, incoming) {
  const rows = []
  const seen = new Map()
  for (const row of [...existing, ...incoming]) {
    if (!row || typeof row !== "object" || isBlankGstValue(row)) continue
    for (const variant of expandGstDirectorRows(row)) {
      const name = compactLabel(variant.Name || variant.name || "")
      if (name && seen.has(name)) {
        const current = rows[seen.get(name)]
        for (const [key, cell] of Object.entries(variant)) {
          if (isBlankGstValue(current[key])) current[key] = cell
        }
        continue
      }
      if (name) seen.set(name, rows.length)
      rows.push({ ...variant })
    }
  }
  return rows
}

function isBlankGstValue(value) {
  if (value == null || value === "") return true
  if (Array.isArray(value)) return value.length === 0 || value.every((item) => isBlankGstValue(item))
  if (typeof value === "object") {
    const entries = Object.values(value)
    return entries.length === 0 || entries.every((item) => isBlankGstValue(item))
  }
  const text = String(value).trim().toLowerCase()
  return text === "" || text === "—" || text === "-" || text === "--" || text === "–" || text === "n/a" || text === "null" || text === "none"
}

function moaFieldsFromDocument(doc) {
  let raw = mergeMoaFieldMaps({}, doc.all_fields || {})
  for (const page of doc.pages || []) {
    raw = mergeMoaFieldMaps(raw, page.fields || {})
  }
  return enrichFields(raw)
}

function mergeMoaFieldMaps(base, incoming) {
  const out = { ...base }
  for (const [key, value] of Object.entries(incoming || {})) {
    if (key.includes("[") && key.includes("]")) continue
    if (isBlankMoaValue(value)) continue
    if (isBlankMoaValue(out[key])) {
      out[key] = value
      continue
    }
    if (key === "Director" && Array.isArray(out[key]) && Array.isArray(value)) {
      out[key] = mergeDirectorLists(out[key], value)
      continue
    }
    if (
      (key === "Name (entity)" || String(key).startsWith("Objects pursued")) &&
      typeof out[key] === "string" &&
      typeof value === "string" &&
      !out[key].includes(value)
    ) {
      out[key] = `${out[key]}\n${value}`
    }
  }
  return out
}

function mergeDirectorLists(existing, incoming) {
  const rows = []
  const seen = new Map()
  for (const row of [...existing, ...incoming]) {
    if (!row || typeof row !== "object" || isBlankMoaValue(row)) continue
    const name = compactLabel(row.Name || row.name || "")
    const din = compactLabel(row["DIN/ PAN/ Passport No."] || "")
    const ident = name ? `name:${name}` : `din:${din}`
    if (seen.has(ident)) {
      const current = rows[seen.get(ident)]
      for (const [key, cell] of Object.entries(row)) {
        if (isBlankMoaValue(current[key])) current[key] = cell
      }
      continue
    }
    seen.set(ident, rows.length)
    rows.push({ ...row })
  }
  return rows
}

function isBlankMoaValue(value) {
  if (value == null || value === "") return true
  if (Array.isArray(value)) return value.length === 0 || value.every((item) => isBlankMoaValue(item))
  if (typeof value === "object") {
    const entries = Object.values(value)
    if (!entries.length) return true
    return entries.every((item) => isBlankMoaValue(item))
  }
  const text = String(value).trim().toLowerCase()
  return (
    text === "" ||
    text === "—" ||
    text === "-" ||
    text === "--" ||
    text === "–" ||
    text === "n/a" ||
    text === "na" ||
    text === "null" ||
    text === "none"
  )
}

function mergePagesInto(target, pages) {
  for (const page of pages || []) {
    Object.assign(target, enrichFields(page.fields || {}))
  }
}

function findDoc(validationView, predicate) {
  return (validationView?.documents || []).find(predicate)
}

function resolveIndividualFields(validationView, structured, byType) {
  const merged = {}
  const summary = validationView?.directors_summary || []
  const form = findDoc(validationView, (doc) => doc.type === "onboarding_form")
  const people = Array.isArray(form?.individuals) ? form.individuals : []

  if (!people.length) {
    for (const director of summary) {
      Object.assign(merged, director.form_details || {})
    }
  }
  for (const director of summary) {
    for (const slot of Object.values(director.kyc_documents || {})) {
      Object.assign(merged, slot.fields || {})
    }
  }
  for (const doc of validationView?.documents || []) {
    if (INDIVIDUAL_DOC_TYPES.has(doc.type)) {
      Object.assign(merged, doc.all_fields || {})
      mergePagesInto(merged, doc.pages)
    }
  }
  if (people.length) fillFormIndividuals(merged, people)
  if (Object.keys(merged).length) return merged
  return byType.individual || {}
}

function formPersonValue(person, label) {
  const source = label === "PAN" ? "PAN Number" : label === "Aadhaar" ? "Aadhaar Number" : label
  const groups = [person["Form Details"], person.PAN, person.Aadhaar, person]
  for (const group of groups) {
    if (!group || typeof group !== "object") continue
    const text = deepPlainValue(group[source])
    if (text != null && String(text).trim() !== "") return String(text)
  }
  return ""
}

// Fill a label only when every director with that label has the same value.
// Different directors are not joined into one cell.
function fillFormIndividuals(merged, people) {
  for (const label of FORM_INDIVIDUAL_LABELS) {
    if (!isBlankIndividual(merged[label])) continue
    if (label === "PAN Number" && !isBlankIndividual(merged.PAN)) continue
    if (label === "PAN" && !isBlankIndividual(merged["PAN Number"])) continue
    if (label === "Aadhaar Number" && !isBlankIndividual(merged.Aadhaar)) continue
    if (label === "Aadhaar" && !isBlankIndividual(merged["Aadhaar Number"])) continue
    const values = []
    for (const person of people) {
      const text = formPersonValue(person, label)
      if (!text || values.includes(text)) continue
      values.push(text)
    }
    if (values.length === 1) merged[label] = values[0]
  }
}

function isBlankIndividual(value) {
  const text = deepPlainValue(value)
  return text == null || String(text).trim() === ""
}

function compactLabel(text) {
  return String(text || "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "")
}

function tokenSimilarity(a, b) {
  const ca = compactLabel(a)
  const cb = compactLabel(b)
  if (!ca || !cb) return 0
  if (ca === cb) return 100
  if (ca.includes(cb) || cb.includes(ca)) return 92
  const ta = new Set(ca.match(/.{1,3}/g) || [])
  const tb = new Set(cb.match(/.{1,3}/g) || [])
  let inter = 0
  for (const t of ta) if (tb.has(t)) inter += 1
  const union = ta.size + tb.size - inter
  return union ? Math.round((inter / union) * 100) : 0
}

const PERSON_KEY_RE =
  /director|father|mother|spouse|guardian|signator|holder|applicant|user|nominee|shareholder|subscriber|owner|partner|cardholder/i

/**
 * Look a label up for the company/entity itself. Person groups are not searched and a
 * label such as "Name" is never answered by a person-scoped key ("Directors Name").
 */
const CONTACT_KEY_RE = /e-?\s?mail|phone|mobile|\btel(?:ephone)?\b|contact/i

function keyHasWord(key, word) {
  return compactLabel(key) === word || String(key).toLowerCase().split(/[^a-z0-9]+/).includes(word)
}

/**
 * Company-scoped fuzzy matching guard: an address label never reads an email/phone key, and the
 * registered address never reads the mailing address (or the other way round).
 */
function entityKeyAllowed(label, labelCompact, key) {
  if (CONTACT_KEY_RE.test(key) && !CONTACT_KEY_RE.test(label)) return false
  if (labelCompact.includes("address")) {
    const keyCompact = compactLabel(key)
    const wantsMailing = labelCompact.includes("mailing")
    if (keyCompact.includes("mailing") && !wantsMailing) return false
    if (wantsMailing && keyCompact.includes("registered")) return false
  }
  return true
}

export function lookupEntityValue(fields, label) {
  return lookupFieldValue(fields, label, null, { entity: true })
}

export function lookupFieldValue(fields, label, visited = null, options = null) {
  if (!fields || !label) return null
  const trimmed = String(label).trim().replace(/:$/, "")
  if (!trimmed) return null
  if (/^USER \d+$/i.test(trimmed)) return null

  const seen = visited || new Set()
  const labelCompact = compactLabel(trimmed)
  if (seen.has(labelCompact)) return null
  seen.add(labelCompact)

  const direct = readField(fields, trimmed)
  if (direct != null && direct !== "") return direct

  let bestKey = null
  let bestScore = 0
  for (const key of Object.keys(fields)) {
    if (key.includes("[") && key.includes("]")) continue
    if (options?.entity && PERSON_KEY_RE.test(key) && !PERSON_KEY_RE.test(trimmed)) continue
    if (options?.entity && !entityKeyAllowed(trimmed, labelCompact, key)) continue
    // A short label (PAN, TAN, DIN) is never a fragment of another word ("Company" contains "pan").
    if (labelCompact.length <= 3 && !keyHasWord(key, labelCompact)) continue
    const score = tokenSimilarity(trimmed, key)
    if (score > bestScore) {
      bestScore = score
      bestKey = key
    }
  }
  if (bestScore >= 72 && bestKey) {
    const v = readField(fields, bestKey)
    if (v != null && v !== "") return v
  }

  if (!options?.entity) {
    const fromGroups = lookupInGroups(fields, trimmed, seen)
    if (fromGroups != null && fromGroups !== "") return fromGroups
  }

  const aliases = FIELD_ALIASES[labelCompact]
  if (aliases) {
    for (const alias of aliases) {
      const aliasCompact = compactLabel(alias)
      if (seen.has(aliasCompact)) continue
      const v = lookupFieldValue(fields, alias, seen, options)
      if (v != null && v !== "") return v
    }
  }

  return null
}

const FIELD_ALIASES = {
  cin: ["Corporate Identity Number (CIN)", "CIN", "Corporate Identity Number"],
  gstin: ["GSTIN Number", "Goods and Services Tax Identification Number"],
  gstinnumber: ["GSTIN", "Goods and Services Tax Identification Number"],
  registrationnumber: ["Registration No", "Registration No."],
  constitutionofbusiness: ["Constitution of Business", "Constitution"],
  designationstatus: ["Status", "Designation", "Designation/Status"],
  pan: ["PAN Number", "PAN"],
  pannumber: ["PAN", "PAN Number"],
  dob: ["Date of Birth", "DOB"],
  directorsname: ["Directors Name", "Director"],
  dinpanpassportno: ["DIN/ PAN/ Passport No.", "DIN", "PAN", "Passport"],
}

function readField(fields, key) {
  if (!Object.prototype.hasOwnProperty.call(fields, key)) return null
  const v = deepPlainValue(fields[key])
  if (v == null || v === "") return null
  if (typeof v === "object") {
    try {
      return JSON.stringify(v)
    } catch {
      return null
    }
  }
  return String(v)
}

function lookupInGroups(fields, label, visited) {
  const parts = []
  const labelCompact = compactLabel(label)
  for (const key of GROUP_KEYS) {
    const group = fields[key]
    if (!group) continue
    if (Array.isArray(group)) {
      for (const row of group) {
        if (row && typeof row === "object") {
          const v = lookupValueOnRow(row, label, labelCompact)
          if (v) parts.push(v)
        } else {
          const v = deepPlainValue(row)
          if (v) parts.push(String(v))
        }
      }
    } else if (typeof group === "object" && !Array.isArray(group)) {
      const v = lookupValueOnRow(group, label, labelCompact)
      if (v) parts.push(v)
    }
  }
  if (!parts.length) return null
  return [...new Set(parts)].join("\n")
}

function lookupValueOnRow(row, label, labelCompact) {
  if (!row || typeof row !== "object") return null
  for (const [key, val] of Object.entries(row)) {
    if (compactLabel(key) === labelCompact) {
      const v = deepPlainValue(val)
      if (v != null && v !== "") return String(v)
    }
  }
  const scoreBest = { key: null, score: 0 }
  for (const key of Object.keys(row)) {
    const score = tokenSimilarity(label, key)
    if (score > scoreBest.score) {
      scoreBest.score = score
      scoreBest.key = key
    }
  }
  if (scoreBest.score >= 72 && scoreBest.key) {
    const v = deepPlainValue(row[scoreBest.key])
    if (v != null && v !== "") return String(v)
  }
  return null
}

export function isSectionBanner(cell) {
  const text = (cell.label_text || "").trim()
  if (text === "DIRECTOR" || text === "USER 2" || text === "USER 1") return true
  if (cell.labels?.length === 1 && /^(DIRECTOR|USER \d+)$/i.test(cell.labels[0])) return true
  return false
}

export function isSignatoryBlock(cell) {
  return (cell.label_text || "").startsWith("Signatory:")
}

export function cellContent(cell, fieldsByType, context = {}) {
  if (isSectionBanner(cell)) {
    return { kind: "section", title: cell.labels?.[0] || cell.label_text }
  }

  const fields = pickFieldsForCell(cell, fieldsByType, context)
  const labels = effectiveLabels(cell)
  const lines = labels.map((label) => {
    const value = lookupFieldValue(fields, label)
    return {
      label,
      value: value == null || value === "" ? null : String(value),
    }
  })

  return { kind: "fields", lines, multiline: labels.length > 1 || isSignatoryBlock(cell) }
}

function effectiveLabels(cell) {
  const raw = cell.labels || []
  const filtered = raw.filter((label) => {
    const t = String(label).trim()
    if (!t || t === "DIRECTOR" || /^USER \d+$/i.test(t)) return false
    if (t === "Signatory:") return false
    return true
  })
  if (filtered.length) return filtered
  if (raw.length === 1) return raw
  return []
}

function pickFieldsForCell(cell, fieldsByType, context) {
  const type = cell.type
  if (type === "cib" && cell.labels?.[0] === "USER 2") {
    return fieldsByType.cib_user_2 || fieldsByType.cib || {}
  }
  return fieldsByType[type] || {}
}

export function buildGridContext() {
  return {}
}
