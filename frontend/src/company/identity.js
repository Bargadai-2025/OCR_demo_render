/**
 * Entity vs person identification.
 *
 * Existing extraction output is reused as-is. This module only decides, from that
 * output, which values belong to the company and which belong to which person:
 *
 *  - The company is read from the onboarding form entity pages (pages 1-2). Other
 *    documents only supply supporting values for the same company.
 *  - People come from documents that name them with a role: the onboarding form
 *    personal-details pages, AOA/MOA/GST director rows, board resolution directors,
 *    the CA/UBO shareholding table, and signatory/user tables. One person may hold
 *    several roles; the record is the same person with the same linked details.
 *  - Anyone named a director (onboarding, MOA, AOA, BR, GST, …) appears under Directors
 *    with every value read for them across those documents and linked PAN/Aadhaar rows.
 *  - KYC attaches only on PAN, DIN, passport, DOB/address support, or identical full
 *    name plus a new PAN/DIN on that one record — never onto the wrong director.
 *  - Unmatched KYC stays a separate unconfirmed record for review.
 *  - KYC holder names are Roman (English); Hindi on Aadhaar is transliterated for matching,
 *    while the original text is kept on the linked director row.
 *  - Aadhaar number, PAN, DIN, passport, DOB, or glued full name plus DOB may link KYC.
 *  - Different directors are never merged except on the same PAN or DIN, or glued name with same DOB.
 *  - Nothing is guessed: unknown designations, unlinked KYC documents, ambiguous
 *    names and company names inside person records are reported as review flags.
 */

import { deepPlainValue } from "../utils/display.js"
import { lookupEntityValue } from "../utils/crossDataConsistency.js"
import { addressesLikelySame } from "./comparison.js"
import { gluedNamesMatch, normalizeAadhaar, pickHolderName } from "./personName.js"

export const ROLE_LABEL = {
  director: "Director",
  beneficial: "Beneficial Owner",
  signatory: "Authorised Signatory",
}

// Row groups that list people, and the role each one establishes.
const GROUP_ROLE = {
  Director: "director",
  Directors: "director",
  "Details of Managing Directors": "director",
  managing_directors: "director",
  directors_mentioned: "director",
  subscriber_details: "director",
  directors: "director",
  Individual: "director",
  individuals: "director",
  "UBO Disclosure": "beneficial",
  Signatory: "signatory",
  signatory: "signatory",
  users: "signatory",
}

// Lists a person may be found in, but which do not by themselves give a role.
const ATTACH_ONLY_GROUPS = []

const PERSON_ONLY_COLUMNS = {
  aoa: ["Name", "Address", "DIN/ PAN/ Passport No."],
  ubo_ca: ["Stake held in entity", "Address", "DOB", "PAN Number", "UBO Disclosure"],
  br: ["Directors Name", "Name"],
}
const ALL_GROUP_KEYS = [...Object.keys(GROUP_ROLE), ...ATTACH_ONLY_GROUPS, "Director", "Directors"]

const INDIVIDUAL_DOCS = new Set(["pan", "aadhaar", "passport", "driving_licence"])
const BLANK = new Set(["", "-", "--", "—", "–", "n/a", "na", "nil", "none", "null", "?"])
const TITLES = new Set(["mr", "mrs", "ms", "miss", "shri", "smt", "sri", "dr", "mx", "shrimati"])
const INDIAN_STATES = new Set([
  "andhra pradesh",
  "arunachal pradesh",
  "assam",
  "bihar",
  "chhattisgarh",
  "goa",
  "gujarat",
  "haryana",
  "himachal pradesh",
  "jharkhand",
  "karnataka",
  "kerala",
  "ladakh",
  "madhya pradesh",
  "maharashtra",
  "manipur",
  "meghalaya",
  "mizoram",
  "nagaland",
  "odisha",
  "orissa",
  "punjab",
  "rajasthan",
  "sikkim",
  "tamil nadu",
  "telangana",
  "tripura",
  "uttar pradesh",
  "uttarakhand",
  "west bengal",
  "delhi",
  "nct",
  "jammu and kashmir",
  "puducherry",
  "chandigarh",
])
const NON_NAME_LABELS = new Set([
  "director",
  "managing",
  "whole",
  "time",
  "additional",
  "independent",
  "nominee",
  "proprietor",
  "partner",
  "status",
  "resident",
  "state",
  "yes",
  "no",
])

const COMPANY_WORDS =
  /\b(pvt|private|ltd|limited|llp|llc|inc|incorporated|corp|corporation|company|co|enterprises?|industries|traders|trading|proprietorship|foundation|trust|bank|associates|holdings|ventures|infrastructure|technologies|solutions|services)\b/i

/* ------------------------------------------------------------------ text */

function text(value) {
  const plain = deepPlainValue(value)
  if (plain == null) return ""
  const out = String(typeof plain === "object" ? "" : plain).trim()
  return BLANK.has(out.toLowerCase()) ? "" : out
}

export function looksLikeCompanyName(value) {
  return COMPANY_WORDS.test(String(value || ""))
}

function nameTokens(value) {
  return String(value || "")
    .toLowerCase()
    .replace(/[^a-z\s]/g, " ")
    .split(/\s+/)
    .filter((token) => token && !TITLES.has(token))
}

/** Compatible spellings of one person: same words, an initial, or a dropped middle/surname. */
export function samePersonName(a, b) {
  if (looksLikeCompanyName(a) || looksLikeCompanyName(b)) return false
  const ta = nameTokens(a)
  const tb = nameTokens(b)
  if (!ta.length || !tb.length) return false
  if ([...ta].sort().join(" ") === [...tb].sort().join(" ")) return true
  const [short, long] = ta.length <= tb.length ? [ta, tb] : [tb, ta]
  if (short.length < 2) return false
  const pool = [...long]
  for (const token of short) {
    const at = pool.findIndex(
      (other) => other === token || (token.length === 1 && other.startsWith(token)) || (other.length === 1 && token.startsWith(other)),
    )
    if (at < 0) return false
    pool.splice(at, 1)
  }
  return true
}

function compactName(value) {
  return String(value || "")
    .toLowerCase()
    .replace(/private/g, "pvt")
    .replace(/limited/g, "ltd")
    .replace(/[^a-z0-9]/g, "")
}

export function sameEntityName(a, b) {
  const ca = compactName(a)
  const cb = compactName(b)
  return Boolean(ca && cb && ca === cb)
}

const LEGAL_SUFFIX = new Set(["private", "pvt", "limited", "ltd", "llp", "llc", "inc", "co", "company", "the", "and", "of"])

function companyCore(value) {
  return String(value || "")
    .toLowerCase()
    .replace(/[^a-z0-9\s]/g, " ")
    .split(/\s+/)
    .filter((token) => token && !LEGAL_SUFFIX.has(token))
}

/**
 * The PAN holder / document name is the company named on the onboarding form: same words,
 * ignoring Pvt/Private and Ltd/Limited, or a shorter form of the same name (two or more words).
 */
export function matchesCompanyName(name, companyNameOnForm) {
  const a = companyCore(name)
  const b = companyCore(companyNameOnForm)
  if (!a.length || !b.length) return false
  if ([...a].sort().join(" ") === [...b].sort().join(" ")) return true
  const [short, long] = a.length <= b.length ? [a, b] : [b, a]
  return short.length >= 2 && short.every((token) => long.includes(token))
}

export function normalizePan(value) {
  const match = String(value || "")
    .toUpperCase()
    .replace(/[^A-Z0-9]/g, "")
    .match(/[A-Z]{5}\d{4}[A-Z]/)
  return match ? match[0] : ""
}

/** 4th PAN letter: P = individual; C, F, H, A, T, B, L, J, G = a company or other entity. */
export function isIndividualPan(value) {
  const pan = normalizePan(value)
  return Boolean(pan) && pan[3] === "P"
}

export function isEntityPan(value) {
  const pan = normalizePan(value)
  return Boolean(pan) && pan[3] !== "P"
}

function normalizeDob(value) {
  const digits = String(value || "").replace(/\D/g, "")
  if (digits.length !== 8) return ""
  return Number(digits.slice(0, 4)) > 1900 ? `${digits.slice(6)}${digits.slice(4, 6)}${digits.slice(0, 4)}` : digits
}

/** Show DOB as DD/MM/YYYY in the consistency matrix (form column and matches). */
export function formatDobDisplay(value) {
  const raw = text(value)
  if (!raw) return ""
  const slash = raw.match(/^(\d{1,2})\/(\d{1,2})\/(\d{4})$/)
  if (slash) {
    return `${slash[1].padStart(2, "0")}/${slash[2].padStart(2, "0")}/${slash[3]}`
  }
  const digits = raw.replace(/\D/g, "")
  if (digits.length !== 8) return raw
  if (Number(digits.slice(0, 4)) > 1900) {
    return `${digits.slice(6, 8)}/${digits.slice(4, 6)}/${digits.slice(0, 4)}`
  }
  return `${digits.slice(0, 2)}/${digits.slice(2, 4)}/${digits.slice(4, 8)}`
}

const KYC_DOC_TYPES = new Set(["pan", "aadhaar", "passport", "driving_licence"])
const GST_DIRECTOR_GROUP_KEYS = new Set(["Details of Managing Directors", "managing_directors"])

function rowName(row) {
  return text(row?.Name ?? row?.name ?? row?.["Full Name"] ?? row?.["Directors Name"])
}

/** True when `name` could be a natural person (not a state, label, or company). */
export function isPlausiblePersonName(name) {
  const raw = String(name || "").trim()
  if (!raw || raw.length < 3) return false
  if (/^(director|user|signatory|individual)\s*\d*$/i.test(raw)) return false
  if (looksLikeCompanyName(raw)) return false
  const lower = raw.toLowerCase()
  if (INDIAN_STATES.has(lower) || NON_NAME_LABELS.has(lower)) return false
  const words = lower.split(/\s+/).filter(Boolean)
  if (words.length && words.every((word) => INDIAN_STATES.has(word) || NON_NAME_LABELS.has(word))) return false
  if (/[\u0900-\u097F]/.test(raw)) return raw.replace(/[^\u0900-\u097Fa-zA-Z\s.]/g, "").trim().length >= 3
  const tokens = nameTokens(raw)
  if (!tokens.length) return false
  if (tokens.length === 1 && (INDIAN_STATES.has(tokens[0]) || tokens[0].length < 4)) return false
  return tokens.some((token) => token.length >= 3 && !NON_NAME_LABELS.has(token))
}

function usableName(name) {
  return isPlausiblePersonName(name)
}

function flatRow(row) {
  const out = {}
  for (const [key, cell] of Object.entries(row || {})) {
    if (key.includes("[")) continue
    const value = text(cell)
    if (value) out[key] = value
  }
  return out
}

function fillRow(target, incoming) {
  for (const [key, value] of Object.entries(incoming || {})) {
    if (!target[key] && value) target[key] = value
  }
  return target
}

/* ------------------------------------------------------- role parsing */

export function rolesFromDesignation(designation) {
  const value = String(designation || "").toLowerCase()
  const roles = []
  if (
    /(^|[^a-z])director(s)?([^a-z]|$)/.test(value) ||
    /managing\s*director/.test(value) ||
    /whole[\s-]*time\s*director/.test(value) ||
    /\b(md|wtd)\b/.test(value)
  ) {
    roles.push("director")
  }
  if (/authori[sz]ed|signator|\bsignatory\b/.test(value)) roles.push("signatory")
  if (/beneficial|\bubo\b|shareholder|promoter|owner|partner|proprietor|trustee/.test(value)) roles.push("beneficial")
  return roles
}

/* ------------------------------------------------------------ registry */

const DOC_LABEL = {
  onboarding_form: "onboarding form",
  gst: "GST",
  moa: "MOA",
  aoa: "AOA",
  ubo_ca: "UBO / CA certificate",
  br: "board resolution",
  debit_card_application: "debit card application",
  pan: "PAN card",
  aadhaar: "Aadhaar",
  passport: "passport",
  driving_licence: "driving licence",
}

const docLabel = (type) => DOC_LABEL[type] || String(type || "document").toUpperCase()

const ID_NAMES = {
  pan: "PAN",
  din: "DIN",
  passport: "passport number",
  dob: "date of birth",
  aadhaar: "Aadhaar number",
}

/** Identifiers both records carry and that disagree. Any one keeps the two people apart. */
function identifierConflicts(person, info) {
  return ["pan", "din", "passport", "dob", "aadhaar"].filter((key) => info[key] && person[key] && info[key] !== person[key]).map((key) => ID_NAMES[key])
}

function addressWords(value) {
  return String(value || "").split(/[^A-Za-z0-9]+/).filter((word) => word.length > 1).length
}

/** A supporting identifier that agrees: the same date of birth, or the same full address (not just a state). */
function supportsIdentity(person, info) {
  if (info.dob && person.dob && info.dob === person.dob) return true
  if (!info.address || addressWords(info.address) < 4) return false
  return person.addresses.some(
    (known) => addressWords(known) >= 4 && addressesLikelySame(known, info.address),
  )
}

/** Identical full name (same words, any order, titles ignored); initials or a missing word do not count. */
function sameFullName(a, b) {
  const ta = nameTokens(a)
  const tb = nameTokens(b)
  return ta.length > 0 && [...ta].sort().join(" ") === [...tb].sort().join(" ")
}

function addFlag(person, flag) {
  if (!person.flags.some((item) => item.message === flag.message)) person.flags.push(flag)
}

/** Review flags for how `info` was (or was not) matched. Nothing is merged on a guess. */
function reportMatch(person, info, found) {
  const where = info.where ? ` in the ${info.where}` : ""
  if (found.nameOnly) {
    addFlag(person, {
      code: "name-only-link",
      message: `"${info.name}"${where} was linked to this person by the identical full name only (no PAN, DIN, passport or date of birth to confirm). Confirm it is the same person.`,
    })
  }
  if (found.ambiguous) {
    addFlag(person, {
      code: "ambiguous-name",
      message: `"${info.name}"${where} fits more than one listed person and was kept separate. Confirm which person this is.`,
    })
  }
  if (found.partial && found.partial !== person) {
    addFlag(person, {
      code: "partial-name",
      message: `"${info.name}"${where} may be ${found.partial.name}, but only part of the name matches and no PAN, DIN, passport or date of birth confirms it, so it is kept as a separate person. Confirm.`,
    })
  }
  for (const { person: other, differs } of found.conflicts || []) {
    if (other === person) continue
    addFlag(person, {
      code: "same-name-different-id",
      message: `"${info.name}"${where} has the same name as ${other.name} but a different ${differs.join(", ")}, so they are kept as separate people. Confirm.`,
    })
  }
}

class Registry {
  constructor() {
    this.people = []
    this.flags = []
  }

  flag(code, message, extra = {}) {
    this.flags.push({ code, message, ...extra })
  }

  /**
   * Who `info` is. A name alone never decides it:
   *  1. the same PAN, DIN or passport number is the same person;
   *  2. a compatible name counts only when no PAN/DIN/passport/DOB contradicts it, and
   *     - a supporting identifier agrees (DOB, or a matching address) → linked, or
   *     - the full name is identical and nothing else is known → linked, flagged "name only";
   *  3. a partial name (initials, a missing middle name) with no support, or more than one fit,
   *     stays a separate person and is flagged.
   */
  find(info) {
    const { name, pan, dob, din, passport, aadhaar } = info
    const byId =
      (pan && this.people.find((person) => person.pan === pan)) ||
      (din && this.people.find((person) => person.din === din)) ||
      (passport && this.people.find((person) => person.passport === passport)) ||
      (aadhaar && this.people.find((person) => person.aadhaar === aadhaar))
    if (byId) return { person: byId, byId: true }
    if (dob && name) {
      const glued = this.people.filter(
        (person) =>
          person.roles.length &&
          person.dob === dob &&
          !identifierConflicts(person, info).length &&
          person.names.some((known) => gluedNamesMatch(known, name)),
      )
      if (glued.length === 1) return { person: glued[0], byId: false, glued: true }
      if (glued.length > 1) return { person: null, ambiguous: true }
    }
    if (!name) return { person: null }

    const named = this.people.filter((person) => person.names.some((known) => sameFullName(known, name)))
    const conflicts = []
    const open = []
    for (const person of named) {
      const differs = identifierConflicts(person, info)
      if (differs.length) conflicts.push({ person, differs })
      else open.push(person)
    }
    const supported = open.filter((person) => supportsIdentity(person, info))
    if (supported.length === 1) return { person: supported[0], conflicts }
    if (supported.length > 1) return { person: null, ambiguous: true, conflicts }
    if (open.length === 1) return { person: open[0], nameOnly: true, conflicts }
    if (open.length > 1) return { person: null, ambiguous: true, conflicts }
    const partial = this.people.filter(
      (person) => person.roles.length && person.names.some((known) => samePersonName(known, name)),
    )
    if (partial.length === 1 && !identifierConflicts(partial[0], info).length) {
      return { person: null, partial: partial[0], conflicts }
    }
    return { person: null, partial: partial[0] || null, conflicts }
  }

  /**
   * One existing director receives a PAN/DIN from a new document only when IDs agree
   * or the full name is identical and the identifier was missing on that record.
   */
  panConfirmedMatch(info) {
    if (info.pan) {
      const hit = this.people.find((person) => person.pan === info.pan)
      if (hit) return hit
    }
    if (info.din) {
      const hit = this.people.find((person) => person.din === info.din)
      if (hit) return hit
    }
    if (!info.name || (!info.pan && !info.din)) return null
    const exact = this.people.filter(
      (person) =>
        person.roles.length &&
        !identifierConflicts(person, info).length &&
        person.names.some((known) => sameFullName(known, info.name)),
    )
    if (exact.length !== 1) return null
    const target = exact[0]
    if (info.pan && !target.pan) return target
    if (info.din && !target.din) return target
    return null
  }

  create({ name, pan, dob, din, passport, aadhaar, address }) {
    const person = {
      id: `P${this.people.length + 1}`,
      name,
      names: [name],
      pan: pan || "",
      dob: dob || "",
      din: din || "",
      passport: passport || "",
      aadhaar: aadhaar || "",
      addresses: address ? [address] : [],
      roles: [],
      evidence: [],
      rows: {},
      identityDocs: [],
      formPage: null,
      flags: [],
    }
    this.people.push(person)
    return person
  }

  /** Link `info` to a known person when the evidence allows it, otherwise create a separate person. */
  upsert(info) {
    let found = this.find(info)
    if (!found.person) {
      const confirmed = this.panConfirmedMatch(info)
      if (confirmed) found = { person: confirmed, panConfirmed: true, conflicts: found.conflicts }
    }
    const person = found.person || this.create(info)
    reportMatch(person, info, found)
    this.absorb(person, info)
    return person
  }

  mergePeople(target, source) {
    if (target === source) return target
    this.absorb(target, {
      name: source.name,
      pan: source.pan,
      dob: source.dob,
      din: source.din,
      passport: source.passport,
      aadhaar: source.aadhaar,
      address: source.addresses[0],
    })
    for (const role of source.roles) if (role && !target.roles.includes(role)) target.roles.push(role)
    target.evidence.push(...source.evidence)
    target.identityDocs.push(...source.identityDocs)
    target.flags.push(...source.flags.filter((flag) => !target.flags.some((item) => item.message === flag.message)))
    for (const [type, row] of Object.entries(source.rows || {})) this.setRow(target, type, row)
    for (const known of source.names) if (!target.names.includes(known)) target.names.push(known)
    if (source.formPage) target.formPage = target.formPage || source.formPage
    if (source.formPages?.length) target.formPages = [...new Set([...(target.formPages || []), ...source.formPages])]
    return target
  }

  absorb(person, { name, pan, dob, din, passport, aadhaar, address }) {
    if (name && !person.names.some((known) => known === name)) {
      person.names.push(name)
      if (nameTokens(name).length > nameTokens(person.name).length && sameFullName(person.name, name)) person.name = name
    }
    if (pan && !person.pan) person.pan = pan
    if (dob && !person.dob) person.dob = dob
    if (din && !person.din) person.din = din
    if (passport && !person.passport) person.passport = passport
    if (aadhaar && !person.aadhaar) person.aadhaar = aadhaar
    if (address && !person.addresses.includes(address)) person.addresses.push(address)
  }

  addRole(person, role, evidence) {
    if (role && !person.roles.includes(role)) person.roles.push(role)
    person.evidence.push({ role: role || null, ...evidence })
  }

  setRow(person, type, row) {
    if (!row || !Object.keys(row).length) return
    person.rows[type] = fillRow(person.rows[type] || {}, row)
  }
}

/* ------------------------------------------------------------- sources */

function docPages(doc) {
  return Array.isArray(doc?.pdf_pages) ? doc.pdf_pages.filter((page) => Number.isInteger(page)) : []
}

function unwrapDirectorGroup(group) {
  if (group == null) return []
  let current = group
  for (let depth = 0; depth < 5; depth += 1) {
    if (Array.isArray(current)) {
      return current.filter((row) => row && typeof row === "object")
    }
    if (current && typeof current === "object" && "value" in current && Object.keys(current).length <= 6) {
      current = current.value
      continue
    }
    break
  }
  if (current && typeof current === "object" && !Array.isArray(current)) return [current]
  return []
}

function splitGstDirectorNames(body) {
  const text = String(body ?? "").trim()
  if (!text) return []
  const chunks = []
  for (const segment of text.split(/[\n;]+/)) {
    const part = segment.trim()
    if (!part) continue
    const numbered = part
      .split(/\s*\d{1,2}[.)]\s+/)
      .map((item) => item.trim())
      .filter(Boolean)
    if (numbered.length >= 2) chunks.push(...numbered)
    else {
      const andParts = part
        .split(/\s+(?:and|&)\s+/i)
        .map((item) => item.trim())
        .filter(Boolean)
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

function expandGstDirectorRow(row) {
  if (!row || typeof row !== "object") return []
  const flat = normalizeDirectorRowKeys(flatRow(row))
  const names = splitGstDirectorNames(flat.Name || flat.name || "")
  if (names.length <= 1) return [flat]
  const shared = { ...flat }
  delete shared.Name
  delete shared.name
  return names.map((name) => ({ ...shared, Name: name }))
}

function groupRowsOf(doc, key) {
  const rows = []
  const push = (group) => {
    rows.push(...unwrapDirectorGroup(group))
  }
  push(doc?.all_fields?.[key])
  for (const page of doc?.pages || []) push(page?.fields?.[key])
  if (doc?.business_fields?.[key] != null) push(doc.business_fields[key])
  if (doc?.type === "gst" && GST_DIRECTOR_GROUP_KEYS.has(key)) {
    return rows.flatMap((row) => expandGstDirectorRow(row))
  }
  return rows
}

function formPeopleWithPages(form) {
  const pagePeople = []
  for (const page of form?.pages || []) {
    const number = page?.page
    if (Number.isInteger(number) && number <= 2) continue
    const fields = page?.fields || {}
    if (Array.isArray(fields.Directors)) {
      for (const item of fields.Directors) if (item && typeof item === "object") pagePeople.push({ page: number, item })
    } else if (fields["Form Details"] || fields.PAN || fields.Aadhaar) {
      pagePeople.push({ page: number, item: fields })
    }
  }
  const people = Array.isArray(form?.individuals) ? form.individuals : []
  if (people.length) {
    return people.map((person, index) => ({
      person,
      page: pagePeople[index]?.page ?? (pagePeople.length === people.length ? pagePeople[index]?.page : null),
    }))
  }
  return pagePeople.map(({ page, item }) => ({ person: item, page }))
}

const FORM_PERSON_DROP = new Set(["Aadhaar Number", "Aadhaar", "Father / Spouse / Guardian Name", "Father's Name"])

function formPersonFlat(person) {
  const flat = {}
  for (const group of ["Form Details", "PAN"]) {
    if (person?.[group] && typeof person[group] === "object") fillRow(flat, flatRow(person[group]))
  }
  if (!Object.keys(flat).length && person && typeof person === "object") {
    fillRow(flat, flatRow(person))
  }
  for (const label of FORM_PERSON_DROP) delete flat[label]
  return flat
}

/** Attach each onboarding personal-details page to the director it belongs to (by page, PAN, DIN, or full name). */
function findFormRowOwner(registry, flat, page) {
  const info = { name: text(flat.Name), ...rowIdentifiers(flat) }
  if (page != null) {
    const onPage = registry.people.filter((p) => p.formPage === page || (p.formPages || []).includes(page))
    if (onPage.length === 1) return onPage[0]
  }
  if (info.pan) {
    const hit = registry.people.find((p) => p.pan === info.pan)
    if (hit) return hit
  }
  if (info.din) {
    const hit = registry.people.find((p) => p.din === info.din)
    if (hit) return hit
  }
  if (!info.name) return null
  const named = registry.people.filter((p) => p.names.some((n) => sameFullName(n, info.name)))
  if (named.length === 1) return named[0]
  const directors = named.filter((p) => p.roles.includes("director"))
  return directors.length === 1 ? directors[0] : null
}

function synchronizeFormRows(registry, form) {
  if (!form) return
  for (const { person: raw, page } of formPeopleWithPages(form)) {
    const flat = formPersonFlat(raw)
    if (!Object.keys(flat).length) continue
    const info = { name: text(flat.Name), ...rowIdentifiers(flat) }
    if (!usableName(info.name) && !info.pan && !info.din) continue
    const match = findFormRowOwner(registry, flat, page ?? null)
    if (!match) continue
    registry.setRow(match, "onboarding_form", flat)
    if (info.name) registry.absorb(match, info)
    if (page != null) {
      match.formPage = match.formPage || page
      match.formPages = [...new Set([...(match.formPages || []), page])]
    }
    const designation = text(flat.Designation)
    for (const role of rolesFromDesignation(designation)) {
      registry.addRole(match, role, { docType: "onboarding_form", page: page ?? null, detail: "Form Details" })
    }
    const orphan = registry.people.find(
      (p) =>
        p !== match &&
        !p.roles.includes("director") &&
        !p.roles.includes("beneficial") &&
        !p.roles.includes("signatory") &&
        p.rows.onboarding_form &&
        ((info.pan && p.pan === info.pan) ||
          (info.name && p.names.some((n) => sameFullName(n, info.name)))),
    )
    if (orphan) registry.mergePeople(match, orphan)
  }
}

function addFormPeople(registry, form) {
  for (const { person: raw, page } of formPeopleWithPages(form)) {
    const flat = formPersonFlat(raw)
    const info = rowIdentifiers(flat)
    let name = text(flat.Name)
    const where = page ? `form page ${page}` : "the onboarding form"
    if (!usableName(name)) {
      if (info.pan) name = `Director (PAN ${info.pan})`
      else if (info.din) name = `Director (DIN ${info.din})`
      else {
        registry.flag("form-person-unnamed", `A personal-details entry on ${where} has no readable name.`, { page })
        continue
      }
    }
    if (looksLikeCompanyName(name)) {
      registry.flag(
        "company-in-person",
        `"${name}" on ${where} looks like a company name, so it was not treated as a person. Review that page.`,
        { page },
      )
      continue
    }
    const person = registry.upsert({ name, ...info, where: page ? `onboarding form (page ${page})` : "onboarding form" })
    person.formPage = person.formPage || page
    if (page) person.formPages = [...new Set([...(person.formPages || []), page])]
    registry.setRow(person, "onboarding_form", flat)

    const designation = text(flat.Designation)
    const roles = rolesFromDesignation(designation)
    if (!roles.length) {
      person.flags.push({
        code: "role-unknown",
        message: designation
          ? `Designation "${designation}" on ${where} does not state a director, beneficial owner or signatory role.`
          : `No designation was read on ${where}, so the role is not confirmed.`,
      })
      registry.addRole(person, null, { docType: "onboarding_form", page, detail: designation || "no designation" })
    }
    for (const role of roles) {
      registry.addRole(person, role, { docType: "onboarding_form", page, detail: designation })
    }
  }
}

function normalizePersonNameRow(flat) {
  if (!flat || typeof flat !== "object") return flat
  const name = flat.Name ?? flat.name ?? flat["Full Name"] ?? flat["Directors Name"] ?? flat.director_name
  if (name != null && String(name).trim() && flat.Name == null) {
    flat.Name = String(name).trim()
  }
  return flat
}

/** PAN / Aadhaar / passport cards: English and Hindi name keys, standard label aliases. */
function normalizeKycRow(flat) {
  if (!flat || typeof flat !== "object") return flat
  const out = { ...flat }
  const { displayName, rawHindi } = pickHolderName(out)
  if (displayName && !text(out.Name)) out.Name = displayName
  if (rawHindi && !out["Name (as on card)"]) out["Name (as on card)"] = rawHindi
  const pan = normalizePan(out["PAN Number"] || out.PAN)
  if (pan) {
    if (!out.PAN) out.PAN = pan
    if (!out["PAN Number"]) out["PAN Number"] = pan
  }
  const aadhaar = normalizeAadhaar(out["Aadhaar Number"] ?? out.Aadhaar ?? out.aadhaar_number)
  if (aadhaar) out["Aadhaar Number"] = aadhaar
  const dob = text(out.DOB ?? out["Date of Birth"] ?? out.dob)
  if (dob) {
    if (!out.DOB) out.DOB = dob
    if (!out["Date of Birth"]) out["Date of Birth"] = dob
  }
  const addr = text(out.Address ?? out.address ?? out["Residential Address"] ?? out.resident_of_state)
  if (addr) {
    if (!out.Address) out.Address = addr
    if (!out["Residential Address"]) out["Residential Address"] = addr
  }
  return normalizePersonNameRow(out)
}

/** MOA/AOA/GST tables often use snake_case keys from OCR (`name`, `din_pan_passport`, …). */
function normalizeDirectorRowKeys(flat) {
  if (!flat || typeof flat !== "object") return flat
  const out = { ...flat }
  if (out.Address == null && out.address != null) out.Address = text(out.address)
  if (out["Residential Address"] == null && (out.resident_of_state != null || out["Resident of State"] != null)) {
    out["Residential Address"] = text(out.resident_of_state ?? out["Resident of State"])
  }
  if (out.Address == null && out["Residential Address"]) out.Address = out["Residential Address"]
  if (out.Mobile == null && (out.mobile != null || out.phone != null || out["Mobile Number"] != null)) {
    out.Mobile = text(out.mobile ?? out.phone ?? out["Mobile Number"])
  }
  if (out.Email == null && (out.email != null || out["Email ID"] != null)) {
    out.Email = text(out.email ?? out["Email ID"])
  }
  if (out.Designation == null && (out.designation != null || out.status != null)) {
    out.Designation = text(out.designation ?? out.status)
  }
  const id =
    out["DIN/ PAN/ Passport No."] ??
    out.din_pan_passport ??
    out.din ??
    out["DIN Number"] ??
    out.PAN
  if (id != null && out["DIN/ PAN/ Passport No."] == null) out["DIN/ PAN/ Passport No."] = text(id)
  return normalizePersonNameRow(out)
}

function normalizeRow(type, role, row) {
  const flat = normalizeDirectorRowKeys(flatRow(row))
  if (type === "ubo_ca") {
    if (flat["Stake held in entity"]) flat["Ownership %"] = flat["Stake held in entity"]
    if (flat["PAN Number"]) flat.PAN = flat["PAN Number"]
    flat["Beneficial Owner"] = "Yes"
  }
  return flat
}

/** PAN, DIN, passport, DOB and address of one row, each recognised by its own label or format. */
function rowIdentifiers(flat) {
  const combined = flat["DIN/ PAN/ Passport No."] || ""
  return {
    pan: normalizePan(flat["PAN Number"] || flat.PAN || combined),
    din: identifierOf(flat.DIN || flat["DIN Number"] || combined, "din"),
    passport: identifierOf(flat.Passport || flat["Passport No."] || flat["Passport Number"] || combined, "passport"),
    aadhaar: normalizeAadhaar(flat["Aadhaar Number"] ?? flat.Aadhaar),
    dob: normalizeDob(flat.DOB ?? flat["Date of Birth"]),
    address: text(flat.Address ?? flat["Residential Address"]),
  }
}

function addGroupPeople(registry, doc) {
  const type = doc.type
  const pages = docPages(doc)
  // The same row is often repeated (whole-document fields and page fields). People already taken from
  // this document, by name, so a repeat is merged with its own row and never re-matched by name.
  const fromDoc = new Map()
  const consume = (key, role, attachOnly) => {
    for (const row of groupRowsOf(doc, key)) {
      const flat = normalizeRow(type, role, row)
      const name = rowName(flat)
      if (!usableName(name)) continue
      const signature = `${key}|${compactName(name)}`
      const info = { name, ...rowIdentifiers(flat), where: `${docLabel(type)} ${key} list` }
      const repeats = fromDoc.get(signature) || []
      const repeat = repeats.find((person) => !identifierConflicts(person, info).length)
      if (repeat) {
        registry.absorb(repeat, info)
        registry.setRow(repeat, type, flat)
        continue
      }
      if (looksLikeCompanyName(name)) {
        if (!repeats.length) {
          registry.flag(
            "company-in-person",
            `"${name}" in the ${type.toUpperCase()} ${key} list is a company, not an individual, so it was not treated as a person.`,
            { docType: type },
          )
        }
        fromDoc.set(signature, repeats)
        continue
      }
      if (attachOnly) {
        const found = registry.find(info)
        if (found.person) {
          reportMatch(found.person, info, found)
          registry.absorb(found.person, info)
          registry.setRow(found.person, type, flat)
          fromDoc.set(signature, [...repeats, found.person])
        }
        continue
      }
      // A second row with this name but a different PAN/DIN/DOB is a different person, never dropped.
      const person = registry.upsert(info)
      registry.setRow(person, type, flat)
      registry.addRole(person, role, { docType: type, page: pages[0] ?? null, detail: key })
      fromDoc.set(signature, [...repeats, person])
    }
  }
  for (const [key, role] of Object.entries(GROUP_ROLE)) consume(key, role, false)
  for (const key of ATTACH_ONLY_GROUPS) consume(key, null, true)
}

function addBoardResolutionPeople(registry, doc) {
  const names = []
  const sources = [doc.all_fields, ...(doc.pages || []).map((page) => page?.fields)]
  for (const fields of sources) {
    const raw = text(fields?.["Directors Name"])
    for (const part of raw.split(/[;\n]/)) {
      const name = part.trim()
      if (usableName(name) && !names.includes(name)) names.push(name)
    }
  }
  for (const key of ["Individual", "individuals", "directors_mentioned", "authorised_signatories", "authorized_signatories"]) {
    for (const row of groupRowsOf(doc, key)) {
      const flat = normalizePersonNameRow(flatRow(row))
      const designation = text(flat.Designation ?? flat.designation ?? flat.Status ?? "")
      const role = /director/i.test(designation) ? "director" : designation ? "" : "director"
      if (role !== "director") continue
      const name = rowName(flat)
      if (usableName(name) && !names.includes(name)) names.push(name)
    }
  }
  const pages = docPages(doc)
  for (const name of names) {
    if (looksLikeCompanyName(name)) {
      registry.flag("company-in-person", `"${name}" in the board resolution directors is a company name, so it was not treated as a person.`, {
        docType: "br",
      })
      continue
    }
    const person = registry.upsert({ name, where: docLabel("br") })
    registry.setRow(person, "br", { Name: name, "Directors Name": name })
    registry.addRole(person, "director", { docType: "br", page: pages[0] ?? null, detail: "Directors Name" })
  }
}

function kycLinkAllowed(person, info, found) {
  if (!person) return false
  if (found.byId) return true
  if (found.glued && person.roles.length) return true
  if (info.pan && person.pan === info.pan) return true
  if (info.din && person.din === info.din) return true
  if (info.passport && person.passport === info.passport) return true
  if (info.aadhaar && person.aadhaar === info.aadhaar) return true
  if (
    person.roles.length &&
    info.dob &&
    person.dob === info.dob &&
    info.name &&
    person.names.some((known) => gluedNamesMatch(known, info.name))
  ) {
    return true
  }
  if (supportsIdentity(person, info)) return true
  if (
    person.roles.length &&
    info.pan &&
    !person.pan &&
    !identifierConflicts(person, info).length &&
    person.names.some((known) => sameFullName(known, info.name))
  ) {
    return true
  }
  return false
}

function dedupePeople(registry) {
  const drop = new Set()
  const list = registry.people
  for (let i = 0; i < list.length; i++) {
    const left = list[i]
    if (drop.has(left)) continue
    for (let j = i + 1; j < list.length; j++) {
      const right = list[j]
      if (drop.has(right)) continue
      if (left.pan && right.pan && left.pan === right.pan && !identifierConflicts(left, right).length) {
        registry.mergePeople(left, right)
        drop.add(right)
        continue
      }
      if (left.din && right.din && left.din === right.din && !identifierConflicts(left, right).length) {
        registry.mergePeople(left, right)
        drop.add(right)
      }
    }
  }
  registry.people = registry.people.filter((person) => !drop.has(person))
}

function hasEstablishedRole(person) {
  return person.roles.some((role) => role === "director" || role === "beneficial" || role === "signatory")
}

/** Merge director duplicates where OCR glued names (RANJITKUMAR vs RANJIT KUMAR) with the same DOB. */
function dedupeGluedNames(registry) {
  const drop = new Set()
  const list = registry.people
  for (let i = 0; i < list.length; i++) {
    const left = list[i]
    if (drop.has(left)) continue
    for (let j = i + 1; j < list.length; j++) {
      const right = list[j]
      if (drop.has(right)) continue
      if (!left.dob || !right.dob || left.dob !== right.dob) continue
      if (identifierConflicts(left, right).length) continue
      if (left.pan && right.pan && left.pan !== right.pan) continue
      const glued = left.names.some((a) => right.names.some((b) => gluedNamesMatch(a, b)))
      if (!glued) continue
      if (!hasEstablishedRole(left) && !hasEstablishedRole(right)) continue
      const target = hasEstablishedRole(left) ? left : right
      const source = target === left ? right : left
      registry.mergePeople(target, source)
      drop.add(source)
    }
  }
  registry.people = registry.people.filter((person) => !drop.has(person))
}

/** Attach KYC-only rows to an existing role-holder when PAN, Aadhaar, DIN, or DOB+name confirms them. */
function absorbUnconfirmedKyc(registry) {
  let progressed = true
  while (progressed) {
    progressed = false
    for (const person of [...registry.people]) {
      if (person.roles.length) continue
      const hasKyc = person.identityDocs.length > 0 || person.rows.aadhaar || person.rows.pan
      if (!hasKyc) continue
      const match = registry.people.find(
        (other) =>
          other !== person &&
          other.roles.length > 0 &&
          !identifierConflicts(other, person).length &&
          ((person.pan && other.pan === person.pan) ||
            (person.aadhaar && other.aadhaar === person.aadhaar) ||
            (person.din && other.din === person.din) ||
            (person.dob &&
              other.dob === person.dob &&
              other.names.some((a) => person.names.some((b) => sameFullName(a, b) || gluedNamesMatch(a, b))))),
      )
      if (!match) continue
      const linkFound = {
        byId: Boolean(
          (person.pan && match.pan === person.pan) ||
            (person.aadhaar && match.aadhaar === person.aadhaar) ||
            (person.din && match.din === person.din),
        ),
      }
      if (!kycLinkAllowed(match, person, linkFound)) continue
      registry.mergePeople(match, person)
      progressed = true
      break
    }
  }
}

function addIdentityDocument(registry, doc, docIndex, companyDocs, formCompany = "") {
  const fields = doc.all_fields || {}
  const flatFields = flatRow(fields)
  const { displayName, rawHindi } = pickHolderName(flatFields)
  if (rawHindi) flatFields["Name (as on card)"] = rawHindi
  const name = text(displayName || fields.Name || fields["Full Name"])
  const pan = normalizePan(fields["PAN Number"] || fields.PAN)
  const dob = normalizeDob(fields.DOB ?? fields["Date of Birth"])
  // The holder name is compared with the company named on the onboarding form first.
  const matchesForm = Boolean(name && formCompany && matchesCompanyName(name, formCompany))
  // An individual PAN (4th letter P) is never a company PAN, whatever the name looks like.
  const individualPan = doc.type === "pan" && isIndividualPan(pan)
  const entity =
    !individualPan &&
    (matchesForm ||
      doc.holder_kind === "company" ||
      (doc.type === "pan" && isEntityPan(pan)) ||
      (Boolean(name) && looksLikeCompanyName(name)))
  if (entity) {
    const current = companyDocs[doc.type]
    if (!current || (matchesForm && !current.matchesForm)) {
      companyDocs[doc.type] = { fields, docIndex, pages: docPages(doc), name, matchesForm }
    }
    return
  }
  if (individualPan && matchesForm) {
    registry.flag(
      "pan-company-name-individual",
      `The PAN for "${name}" has the company's name but an individual PAN number (4th letter P). It was not used as the company PAN; review it.`,
      { docType: doc.type },
    )
  }
  if (!usableName(name) && !pan) {
    registry.flag("kyc-unnamed", `A ${doc.type} document has no readable name or PAN, so it could not be linked to a person.`, {
      docType: doc.type,
    })
    return
  }
  const flat = fillRow(flatFields, flatRow(fields))
  const info = { ...rowIdentifiers(flat), name, pan, dob, where: docLabel(doc.type) }
  if (doc.type !== "passport") info.passport = ""
  let found = registry.find(info)
  let person = found.person && kycLinkAllowed(found.person, info, found) ? found.person : null
  if (!person) {
    const confirmed = registry.panConfirmedMatch(info)
    if (confirmed) {
      const linkFound = {
        person: confirmed,
        panConfirmed: true,
        byId: Boolean((info.pan && confirmed.pan === info.pan) || (info.din && confirmed.din === info.din)),
      }
      if (kycLinkAllowed(confirmed, info, linkFound)) {
        person = confirmed
        found = linkFound
      }
    }
  }
  if (!person) {
    person = registry.create({ ...info, name: name || pan })
    person.flags.push({
      code: "kyc-unlinked",
      message: found.ambiguous
        ? `The ${doc.type.toUpperCase()} for "${name}" fits more than one listed person, so it was not linked to either.`
        : `The ${doc.type.toUpperCase()} for "${name || pan}" does not match any director, beneficial owner or signatory by PAN, DIN, passport or confirmed identity. It is kept unconfirmed.`,
    })
    registry.addRole(person, null, { docType: doc.type, page: docPages(doc)[0] ?? null, detail: "identity document only" })
    reportMatch(person, info, { ...found, ambiguous: false })
  } else {
    reportMatch(person, info, found)
    registry.absorb(person, info)
  }
  const rowStore = normalizeKycRow(flatFields)
  if (name) rowStore.Name = rowStore.Name || name
  if (pan) {
    rowStore.PAN = rowStore.PAN || pan
    rowStore["PAN Number"] = rowStore["PAN Number"] || pan
  }
  const aadhaarNo = normalizeAadhaar(flatFields["Aadhaar Number"] ?? flatFields.Aadhaar)
  if (aadhaarNo) rowStore["Aadhaar Number"] = rowStore["Aadhaar Number"] || aadhaarNo
  if (dob) {
    rowStore.DOB = rowStore.DOB || text(dob)
    rowStore["Date of Birth"] = rowStore["Date of Birth"] || text(dob)
  }
  registry.setRow(person, doc.type, rowStore)
  person.identityDocs.push({ type: doc.type, docIndex, pages: docPages(doc) })
}

/* ---------------------------------------------------------- entity side */

/**
 * Company-scoped fields of a document: the person lists and the person columns that the
 * extraction promotes to the top level (AOA Name/Address/DIN, UBO Stake/PAN/DOB, BR Directors Name)
 * are removed, so a company lookup can never return a person's value.
 */
export function entityScopedFields(type, fields) {
  const strip = new Set(ALL_GROUP_KEYS)
  const aoaHasPeople = type === "aoa" && ALL_GROUP_KEYS.some((key) => Array.isArray(fields?.[key]) && fields[key].length)
  for (const key of PERSON_ONLY_COLUMNS[type] || []) {
    if (type === "aoa" && !aoaHasPeople) continue
    strip.add(key)
  }
  const out = {}
  for (const [key, value] of Object.entries(fields || {})) {
    if (key.includes("[") || strip.has(key)) continue
    out[key] = value
  }
  return out
}

const ENTITY_NAME_LABELS = {
  coi: ["Name", "Name of the Company", "Company Name"],
  gst: ["Legal Name", "Legal Name of Business", "Name"],
  moa: ["Name (entity)", "Name"],
  aoa: ["Name (entity)"],
  br: ["Entity Name"],
  ubo_ca: ["Name"],
  debit_card_application: ["Company Name", "Name of the Company"],
}

function resolveEntity(view, registry, companyDocs) {
  const documents = view?.documents || []
  const form = documents.find((doc) => doc.type === "onboarding_form")
  const entityFields = form?.entity_fields && Object.keys(form.entity_fields).length ? form.entity_fields : null
  const flags = []

  let name = entityFields ? text(lookupEntityValue(entityFields, "Name")) : ""
  let source = name ? { docType: "onboarding_form", pages: [1, 2] } : null

  const aliases = []
  for (const doc of documents) {
    const labels = ENTITY_NAME_LABELS[doc.type]
    if (!labels) continue
    const fields = entityScopedFields(doc.type, { ...(doc.all_fields || {}) })
    for (const label of labels) {
      const value = text(lookupEntityValue(fields, label))
      if (value) {
        aliases.push({ docType: doc.type, value, pages: docPages(doc) })
        break
      }
    }
  }
  for (const [type, doc] of Object.entries(companyDocs)) {
    if (doc.name) aliases.push({ docType: type, value: doc.name, pages: doc.pages, kind: "company-identity" })
  }

  if (!name) {
    const fallback = aliases.find((item) => looksLikeCompanyName(item.value)) || aliases[0]
    if (fallback) {
      name = fallback.value
      source = { docType: fallback.docType, pages: fallback.pages }
      flags.push({
        code: "entity-not-from-form",
        message: `The company name was not read from onboarding form pages 1-2. "${name}" comes from ${fallback.docType.toUpperCase()}; review it.`,
      })
    } else {
      flags.push({ code: "entity-missing", message: "No company name was read from the onboarding form entity pages." })
    }
  }

  if (name) {
    const clash = registry.people.find((person) => person.names.some((known) => compactName(known) === compactName(name)))
    if (clash) {
      flags.push({
        code: "entity-equals-person",
        message: `The company name "${name}" is also recorded as the name of ${clash.name}. Review which is correct.`,
      })
    }
    if (!looksLikeCompanyName(name) && entityFields && nameTokens(name).length <= 3) {
      const personLike = registry.people.some((person) => samePersonName(person.name, name))
      if (personLike) {
        flags.push({
          code: "entity-looks-like-person",
          message: `The company name "${name}" matches a listed person. Review the entity name on form pages 1-2.`,
        })
      }
    }
  }

  const pan = entityFields ? text(lookupEntityValue(entityFields, "PAN Number")) : ""
  if (pan && isIndividualPan(pan)) {
    flags.push({
      code: "entity-pan-individual",
      message: `The company PAN ${normalizePan(pan)} is an individual PAN (4th letter P). Review the company PAN on the form.`,
    })
  }

  return {
    name,
    source,
    aliases,
    fields: entityFields || {},
    flags,
    key: compactName(name),
  }
}

/* --------------------------------------------------------------- public */

const CACHE = new WeakMap()

export function resolveIdentities(view) {
  if (!view || typeof view !== "object") return emptyIdentities()
  if (CACHE.has(view)) return CACHE.get(view)

  const registry = new Registry()
  const companyDocs = {}
  const documents = view.documents || []

  // 1. People named on the onboarding form (one personal-details page = one person).
  for (const doc of documents) {
    if (doc.type === "onboarding_form") addFormPeople(registry, doc)
  }
  // 2. People named, with a role, in the other documents.
  for (const doc of documents) {
    if (!doc.type || doc.type === "onboarding_form" || INDIVIDUAL_DOCS.has(doc.type)) continue
    if (doc.type === "br") addBoardResolutionPeople(registry, doc)
    addGroupPeople(registry, doc)
  }
  // 3. Identity documents are linked to people, never the other way round.
  const formDoc = documents.find((doc) => doc.type === "onboarding_form")
  const formCompany =
    formDoc?.entity_fields && Object.keys(formDoc.entity_fields).length
      ? text(lookupEntityValue(formDoc.entity_fields, "Name"))
      : ""
  documents.forEach((doc, index) => {
    if (INDIVIDUAL_DOCS.has(doc.type)) addIdentityDocument(registry, doc, index, companyDocs, formCompany)
  })

  dedupePeople(registry)
  dedupeGluedNames(registry)
  absorbUnconfirmedKyc(registry)

  synchronizeFormRows(registry, formDoc)
  absorbUnconfirmedKyc(registry)

  for (const person of registry.people) {
    // A designation the form left unclear is settled once another document names the role.
    if (person.roles.length) person.flags = person.flags.filter((flag) => flag.code !== "role-unknown")
    const explained = person.flags.some((flag) => flag.code === "role-unknown" || flag.code === "kyc-unlinked")
    if (!person.roles.length && !explained) {
      person.flags.push({
        code: "role-unestablished",
        message: "No document establishes this person as a director, beneficial owner or authorised signatory.",
      })
    }
    // A person who only has unknown-role evidence stays visible, flagged.
    person.roles = person.roles.filter(Boolean)
  }

  const entity = resolveEntity(view, registry, companyDocs)
  const flags = [
    ...entity.flags.map((flag) => ({ ...flag, scope: "entity" })),
    ...registry.flags.map((flag) => ({ ...flag, scope: "person" })),
    ...registry.people.flatMap((person) => person.flags.map((flag) => ({ ...flag, scope: "person", person: person.name }))),
  ]

  const byRole = {
    directors: registry.people.filter((person) => person.roles.includes("director")),
    beneficial: registry.people.filter((person) => person.roles.includes("beneficial")),
    signatories: registry.people.filter((person) => person.roles.includes("signatory")),
    unassigned: registry.people.filter((person) => !person.roles.length),
    unconfirmedKyc: registry.people.filter(
      (person) =>
        !person.roles.length &&
        (person.identityDocs.length > 0 || person.rows.pan || person.rows.aadhaar || person.rows.passport),
    ),
  }

  const resolved = { entity, people: registry.people, byRole, companyDocs, flags }
  CACHE.set(view, resolved)
  return resolved
}

function emptyIdentities() {
  return {
    entity: { name: "", source: null, aliases: [], fields: {}, flags: [], key: "" },
    people: [],
    byRole: { directors: [], beneficial: [], signatories: [], unassigned: [], unconfirmedKyc: [] },
    companyDocs: {},
    flags: [],
  }
}

// Labels that name the same attribute. Everything else must match exactly: "Father's Name"
// is never answered by the person's own "Name", and "DIN" never by an ownership figure.
const compactKey = (value) => String(value || "").toLowerCase().replace(/[^a-z0-9]/g, "")

const SAME_ATTRIBUTE = [
  ["name", "fullname", "directorsname", "signatoryname", "nameenglish", "nameinenglish", "holdername", "nameasinenglish"],
  ["dob", "dateofbirth"],
  ["pan", "pannumber"],
  ["aadhaar", "aadhaarnumber", "aadhaarno", "uid"],
  ["designation", "designationstatus", "status"],
  ["mobile", "mobilenumber", "phonenumber", "phone"],
  ["fathersname", "fathername", "fatherspouseguardianname"],
  ["email", "emailid"],
  ["din", "dinnumber"],
  ["passport", "passportno", "passportnumber"],
  ["address", "residentialaddress", "permanentaddress", "currentaddress", "communicationaddress"],
]

function attributeKeys(label) {
  const key = compactKey(label)
  const group = SAME_ATTRIBUTE.find((names) => names.includes(key))
  return new Set(group || [key])
}

/**
 * One identifier of the requested kind from a text: PAN (AAAAA9999A), DIN (8 digits) or an Indian
 * passport (1 letter + 7 digits). Each is recognised by its own format so they are never mixed.
 */
export function identifierOf(value, kind) {
  const raw = String(value ?? "").toUpperCase()
  if (kind === "pan") return normalizePan(raw)
  if (kind === "din") {
    const match = raw.match(/(?<!\d)\d{8}(?!\d)/) || raw.replace(/\s/g, "").match(/^\d{8}$/)
    return match ? match[0] : ""
  }
  if (kind === "passport") {
    const match = raw.match(/(?<![A-Z0-9])[A-Z]\d{7}(?![A-Z0-9])/)
    return match ? match[0] : ""
  }
  return ""
}

const IDENTIFIER_KINDS = ["pan", "din", "passport"]

function otherIdentifier(value, kind) {
  return IDENTIFIER_KINDS.some((other) => other !== kind && identifierOf(value, other))
}

/**
 * Value of one person from one document type; only that person's own row is read, labels match exactly.
 * `identifier` ("pan" | "din" | "passport") reads that identifier by format, so a DIN is never shown as a
 * PAN or a passport, even when a document prints all three in one column.
 */
function labelsWant(labels, ...keys) {
  for (const label of labels || []) {
    const wanted = attributeKeys(label)
    if (keys.some((key) => wanted.has(key))) return true
  }
  return false
}

function labelsWantName(labels) {
  return labelsWant(
    labels,
    "name",
    "fullname",
    "directorsname",
    "signatoryname",
    "nameenglish",
    "nameinenglish",
    "holdername",
    "nameasinenglish",
  )
}

function personRowForLookup(type, stored) {
  if (!stored) return null
  const flat = flatRow(stored)
  if (KYC_DOC_TYPES.has(type)) return normalizeKycRow(flat)
  return normalizeDirectorRowKeys(flat)
}

export function lookupPersonValue(person, type, labels, identifier = null) {
  if (!person) return null
  const row = personRowForLookup(type, person.rows?.[type])
  if (row) {
    for (const label of labels || []) {
      const wanted = attributeKeys(label)
      for (const [key, cell] of Object.entries(row)) {
        if (!wanted.has(compactKey(key))) continue
        const value = text(cell)
        if (!value) continue
        if (!identifier) {
          if (labelsWant(labels, "dob", "dateofbirth")) return formatDobDisplay(value)
          return value
        }
        const own = identifierOf(value, identifier)
        if (own) return own
        if (!otherIdentifier(value, identifier)) return value
      }
    }
    if (!identifier && labelsWantName(labels)) {
      const name = rowName(row)
      if (name) return name
    }
    const combined = text(row["DIN/ PAN/ Passport No."])
    if (combined && identifier) {
      const found = identifierOf(combined, identifier)
      if (found) return found
    }
  }
  if (identifier === "pan" && person.pan && (type === "pan" || labelsWant(labels, "pan", "pannumber"))) {
    return person.pan
  }
  if (identifier === "passport" && person.passport && type === "passport") return person.passport
  if (identifier === "din" && person.din) return person.din
  if (labelsWant(labels, "aadhaar", "aadhaarnumber", "aadhaarno", "uid") && person.aadhaar && type === "aadhaar") {
    return person.aadhaar
  }
  if (labelsWant(labels, "dob", "dateofbirth")) {
    const fromRow = row ? text(row.DOB ?? row["Date of Birth"]) : ""
    const raw = fromRow || (type === "onboarding_form" || type === "pan" || type === "aadhaar" ? person.dob : "")
    return raw ? formatDobDisplay(raw) : null
  }
  if (!identifier && labelsWantName(labels) && (KYC_DOC_TYPES.has(type) || type === "br")) {
    const name = row ? rowName(row) : person.names?.find((n) => isPlausiblePersonName(n))
    if (name) return name
  }
  if (row) {
    const combined = text(row["DIN/ PAN/ Passport No."])
    if (combined) {
      const asked = (labels || []).map((label) => compactKey(label))
      const kind =
        identifier ||
        (asked.some((key) => key === "pan" || key === "pannumber") ? "pan" : asked.includes("din") ? "din" : null)
      if (kind) {
        const found = identifierOf(combined, kind)
        if (found) return found
      }
    }
  }
  return null
}

/** True when `value` is the name of a listed person (so it cannot be a company name). */
export function isKnownPersonName(identities, value) {
  if (!value || looksLikeCompanyName(value)) return false
  return (identities?.people || []).some((person) => person.names.some((known) => samePersonName(known, value)))
}

/** Identity flags are kept internally; consistency matrix does not show ⚑ review banners. */
export function personReviewNotes(_person) {
  return []
}
