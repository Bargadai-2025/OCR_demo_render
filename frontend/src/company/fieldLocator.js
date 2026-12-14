/**
 * Where a value sits on the document page.
 *
 * Existing coordinates are reused, in this order of accuracy:
 *   exact  - the value's own box (`bbox_norm` on the extracted value), or the printed
 *            value area of an onboarding-form template field (`value_region_norm`).
 *   region - the stored extraction region of the page (GST certificate panel,
 *            MOA/AOA subscriber table, ...). It contains the value, it is not the value.
 *   page   - no coordinates are stored; only the page is known.
 *
 * Boxes are normalized [x0, y0, x1, y1] in page space (0-1).
 */

import { ROLE_LABEL } from "./identity.js"

const templateCache = new Map()

export function formTemplateId(app) {
  const form = app?.result?.form
  if (!form) return null
  if (form.form_template_id) return form.form_template_id
  const page = (form.pages || []).find((item) => item?.form_template_id)
  return page?.form_template_id || null
}

export function loadFormTemplate(id) {
  if (!id) return Promise.resolve(null)
  if (!templateCache.has(id)) {
    templateCache.set(
      id,
      fetch(`/api/form-templates/${encodeURIComponent(id)}`)
        .then((response) => (response.ok ? response.json() : null))
        .catch(() => null),
    )
  }
  return templateCache.get(id)
}

/* ------------------------------------------------------------ geometry */

export function toCorners(raw) {
  if (!Array.isArray(raw) || raw.length < 4) return null
  const [a, b, c, d] = raw.map(Number)
  if ([a, b, c, d].some((n) => !Number.isFinite(n))) return null
  const box = c < a || d < b ? [a, b, a + c, b + d] : [a, b, c, d]
  return box.map((n) => Math.min(1, Math.max(0, n)))
}

function union(boxes) {
  const valid = boxes.map(toCorners).filter(Boolean)
  if (!valid.length) return null
  return [
    Math.min(...valid.map((box) => box[0])),
    Math.min(...valid.map((box) => box[1])),
    Math.max(...valid.map((box) => box[2])),
    Math.max(...valid.map((box) => box[3])),
  ]
}

/* ------------------------------------------------- form template boxes */

const compact = (value) =>
  String(value || "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "")

// Same field ids the backend routes to the entity block (onboarding_form_sections._ENTITY_KEYS).
const ENTITY_FIELD_LABEL = {
  entityname: "Name",
  nameofentity: "Name",
  companyname: "Name",
  cinllpin: "CIN",
  cin: "CIN",
  entitypan: "PAN Number",
  mailingaddress: "Mailing Address",
  registeredaddress: "Registered Address",
  constitution: "Constitution of Business",
  industrytype: "Industry Type",
  natureofbusiness: "Nature of Business",
  entitymobile: "Phone Number",
  entityphone: "Phone Number",
  entityemail: "Email ID",
  chequeno: "Cheque Number",
  modeofoperation: "Mode of Operation",
  dateofincorporation: "Date of Incorporation",
  gstin: "GSTIN Number",
  undertaking: "Undertaking (If <5 Crs)",
  accountnumber: "Account Number/Name",
}

const PERSON_FIELD_IDS = {
  Name: ["title", "first_name", "middle_name", "last_name"],
  Designation: ["designation"],
  DOB: ["date_of_birth"],
  Address: ["current_address"],
  "Permanent Address": ["permanent_address"],
  "Phone Number": ["mobile"],
  "PAN Number": ["pan"],
  Email: ["email"],
  Gender: ["gender"],
  Nationality: ["nationality"],
}

function templateFieldsOnPage(template, page) {
  const entry = (template?.pages || []).find((item) => item.page === page)
  if (entry?.fields?.length) return entry.fields
  const block = (template?.signatory_blocks || []).find((item) => item.page === page)
  if (block?.fields?.length) return block.fields
  // Extra personal-details sheets after the printed form repeat the first person layout.
  const count = template?.page_count || 0
  if (page > count && template?.signatory_blocks?.length) return template.signatory_blocks[0].fields || []
  return []
}

function fieldBox(field) {
  return toCorners(field?.value_region_norm) || toCorners(field?.label_bbox_norm)
}

/** Entity label -> { page, box } from the printed form (pages 1-2). */
function entityBoxes(template) {
  const out = {}
  for (const page of [1, 2]) {
    for (const field of templateFieldsOnPage(template, page)) {
      const label = ENTITY_FIELD_LABEL[compact(field.field_id)]
      const box = fieldBox(field)
      if (label && box && !out[label]) out[label] = { page, box }
    }
  }
  return out
}

function personBox(template, page, label) {
  const ids = PERSON_FIELD_IDS[label]
  if (!ids) return null
  const fields = templateFieldsOnPage(template, page)
  const boxes = ids.map((id) => fieldBox(fields.find((field) => field.field_id === id)))
  return union(boxes)
}

/* ---------------------------------------------------- form field list */

/**
 * Onboarding-form fields that are not shown in the Document Checklist 2/2 viewer or the Final Review
 * field panel (company and person alike). Display only: the extracted values stay as they are.
 */
const HIDDEN_FORM_FIELDS = new Set([
  "emailid",
  "phonenumber",
  "modeofoperation",
  "mailingaddressemailid",
  "accountnumbername",
  "undertakingif5crs",
  "chequenumber",
  "gender",
  "email",
  "mobile",
  "mobilenumber",
])

export function isHiddenFormField(label) {
  return HIDDEN_FORM_FIELDS.has(compact(label))
}

function plainText(value) {
  if (value == null) return ""
  if (typeof value === "object" && value && "value" in value) return plainText(value.value)
  return typeof value === "object" ? "" : String(value).trim()
}

function flattenIndividual(person) {
  const flat = {}
  const absorb = (block) => {
    if (!block || typeof block !== "object" || Array.isArray(block)) return
    for (const [label, raw] of Object.entries(block)) {
      const text = plainText(raw)
      if (text) flat[label] = text
    }
  }
  absorb(person?.["Form Details"])
  absorb(person?.PAN)
  if (!Object.keys(flat).length && person && typeof person === "object") {
    for (const [label, raw] of Object.entries(person)) {
      if (label === "Form Details" || label === "PAN" || label === "Aadhaar") continue
      const text = plainText(raw)
      if (text) flat[label] = text
    }
  }
  return flat
}

function personalDetailPages(section) {
  const pages = []
  for (const page of section?.pages || []) {
    const number = page?.page
    if (!Number.isInteger(number) || number <= 2) continue
    const fields = page?.fields || {}
    if (fields["Form Details"] || fields.PAN || fields.Aadhaar || Array.isArray(fields.Directors)) {
      pages.push(number)
    }
  }
  return pages
}

function mergePersonRecord(individual, pageFields) {
  const base = individual && typeof individual === "object" ? individual : {}
  if (!pageFields) return base
  return {
    "Form Details": pageFields["Form Details"] || base["Form Details"],
    PAN: pageFields.PAN || base.PAN,
    Aadhaar: pageFields.Aadhaar || base.Aadhaar,
    ...(pageFields.Directors ? {} : {}),
  }
}

function individualsOnSection(section) {
  const listed = []
  const individuals = Array.isArray(section?.individuals) ? section.individuals : []
  const detailPages = personalDetailPages(section)
  const usedPages = new Set()

  for (const page of section?.pages || []) {
    const number = page?.page
    if (!Number.isInteger(number) || number <= 2) continue
    const fields = page?.fields || {}
    const pageIndex = detailPages.indexOf(number)
    if (Array.isArray(fields.Directors)) {
      fields.Directors.forEach((row, offset) => {
        if (row && typeof row === "object") {
          listed.push({ person: row, page: number, ordinal: `${number}-${offset}` })
          usedPages.add(number)
        }
      })
      continue
    }
    if (fields["Form Details"] || fields.PAN || fields.Aadhaar) {
      const person = mergePersonRecord(pageIndex >= 0 ? individuals[pageIndex] : null, fields)
      listed.push({ person, page: number, ordinal: String(number) })
      usedPages.add(number)
    }
  }

  individuals.forEach((person, index) => {
    const page = detailPages[index] ?? null
    if (page != null && usedPages.has(page)) return
    if (person) listed.push({ person, page, ordinal: page != null ? String(page) : `extra-${index}` })
  })

  return listed
}

function stripEntityAddress(flat, entityFields) {
  const addr = plainText(flat.Address)
  if (!addr) return flat
  const compact = addr.toLowerCase().replace(/[^a-z0-9]/g, "")
  for (const label of ["Mailing Address", "Registered Address"]) {
    const entityAddr = plainText(entityFields?.[label])
    if (!entityAddr || /same as mailing/i.test(entityAddr)) continue
    const compactEntity = entityAddr.toLowerCase().replace(/[^a-z0-9]/g, "")
    if (compact === compactEntity || (compact.length > 24 && (compact.includes(compactEntity) || compactEntity.includes(compact)))) {
      const out = { ...flat }
      delete out.Address
      return out
    }
  }
  return flat
}

function identityForIndividual(identities, flat) {
  const name = plainText(flat.Name)
  if (!name) return null
  return (identities?.people || []).find((person) =>
    person.names?.some((known) => String(known).toLowerCase().replace(/[^a-z0-9]/g, "") === name.toLowerCase().replace(/[^a-z0-9]/g, "")),
  )
}

/**
 * Onboarding form fields grouped by who they belong to: the company (pages 1-2) and
 * each person on their own personal-details page. Boxes come from the matched template.
 */
export function buildFormFieldList(section, identities, template) {
  const out = []
  const company = entityBoxes(template)
  const entityFields = section?.entity_fields || {}
  const entityLabel = identities?.entity?.name ? `Company · ${identities.entity.name}` : "Company (form pages 1-2)"

  for (const [label, raw] of Object.entries(entityFields)) {
    const value = plainText(raw)
    const spot = company[label]
    out.push({
      key: `entity:${label}`,
      group: entityLabel,
      label,
      value: value || null,
      page: spot?.page ?? null,
      overlay: spot ? { label, field_key: label, bbox_norm: spot.box } : null,
      accuracy: spot ? "exact" : "page",
    })
  }
  for (const label of section?.missing_entity || section?.missing_fields || []) {
    if (!out.some((item) => item.key === `entity:${label}`)) {
      const spot = company[label]
      out.push({
        key: `entity:${label}`,
        group: entityLabel,
        label,
        value: null,
        page: spot?.page ?? null,
        overlay: spot ? { label, field_key: label, bbox_norm: spot.box } : null,
        accuracy: spot ? "exact" : "page",
      })
    }
  }

  const seenPersonKeys = new Set()
  for (const { person, page: pageNumber, ordinal } of individualsOnSection(section)) {
    let flat = stripEntityAddress(flattenIndividual(person), entityFields)
    const identity = identityForIndividual(identities, flat)
    const fromIdentity = identity?.rows?.onboarding_form || {}
    const row = {
      ...fromIdentity,
      ...flat,
      ...(plainText(flat.Address) ? { Address: plainText(flat.Address) } : {}),
      ...(plainText(flat["Permanent Address"]) ? { "Permanent Address": plainText(flat["Permanent Address"]) } : {}),
    }
    const formPage = identity?.formPage ?? pageNumber
    const name =
      plainText(row.Name) ||
      plainText(identity?.name) ||
      (formPage ? `Person (page ${formPage})` : `Person ${ordinal || ""}`.trim())
    const roles = (identity?.roles || []).map((role) => ROLE_LABEL[role]).filter(Boolean)
    const group = `${name} · ${roles.length ? roles.join(", ") : "Personal details"}${
      formPage ? ` (page ${formPage})` : ""
    }`
    const personKey = `${pageNumber ?? ordinal ?? "x"}:${name.toLowerCase().replace(/[^a-z0-9]/g, "") || "person"}`
    for (const label of Object.keys(PERSON_FIELD_IDS)) {
      const key = `${personKey}:${label}`
      if (seenPersonKeys.has(key)) continue
      seenPersonKeys.add(key)
      const value = plainText(row[label])
      const box = formPage ? personBox(template, formPage, label) : null
      out.push({
        key,
        group,
        label,
        value: value || null,
        page: formPage ?? null,
        overlay: box ? { label: `${name} · ${label}`, field_key: label, bbox_norm: box } : null,
        accuracy: box ? "exact" : "page",
      })
    }
    for (const [label, value] of Object.entries(row)) {
      if (PERSON_FIELD_IDS[label]) continue
      const key = `${personKey}:extra:${label}`
      if (seenPersonKeys.has(key)) continue
      seenPersonKeys.add(key)
      out.push({
        key,
        group,
        label,
        value: plainText(value) || null,
        page: formPage ?? null,
        overlay: null,
        accuracy: "page",
      })
    }
  }
  return out
}

/* --------------------------------------------- other documents' regions */

const norm = compact

// Which stored page region holds which kind of value, per document type.
const REGION_FOR = {
  gst: (label) => (/managing|director|status|resident/i.test(label) ? ["managing_directors", "certificate_panel"] : ["certificate_panel"]),
  moa: (label) =>
    /^name/i.test(label)
      ? ["name"]
      : /object/i.test(label)
        ? ["objects_pursued"]
        : ["subscriber_details"],
  aoa: (label) => (/^name \(entity\)/i.test(label) ? ["company_name", "name"] : ["subscriber_details"]),
}

/**
 * Best stored box for a field on one page. Exact when the value carries its own box or an
 * overlay is keyed by the field; otherwise the page region that contains the value.
 */
export function locateInOverlays(type, label, overlays) {
  const list = (overlays || []).filter((item) => toCorners(item.bbox_norm))
  const needle = norm(label)
  // Page overlays are extraction regions: they hold the value but are wider than it.
  const keyed = list.find((item) => norm(item.label) === needle || norm(item.field_key) === needle)
  if (keyed) return { overlay: keyed, accuracy: "region" }
  const wanted = REGION_FOR[type]?.(label) || []
  for (const key of wanted) {
    const hit = list.find((item) => norm(item.field_key) === norm(key))
    if (hit) return { overlay: { ...hit, label: `${label} (extraction region)` }, accuracy: "region" }
  }
  return null
}
