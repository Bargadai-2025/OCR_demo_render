/**
 * Rule-based comparison of the same field across documents. No model calls: it only reads the
 * values extraction already produced. Every document keeps its own value; this module only
 * decides how two values relate:
 *
 *   same    identical once case, spacing and punctuation are ignored
 *   format  the same fact written differently (date style, a dropped middle name, address detail)
 *   review  close but not equal (a likely typo, free text that differs); a person decides
 *   differ  a different value
 */

import { matchesCompanyName, normalizePan, samePersonName } from "./identity.js"

const SEVERITY = { same: 0, format: 1, review: 2, differ: 3 }
const STATUS = {
  same: "Match",
  format: "Formatting Difference",
  review: "Requires Review",
  differ: "Mismatch",
}

export const worse = (a, b) => (SEVERITY[a] >= SEVERITY[b] ? a : b)

/* ----------------------------------------------------------------- text */

function normText(value) {
  return String(value ?? "")
    .toLowerCase()
    .replace(/&/g, " and ")
    .replace(/[^a-z0-9]+/g, " ")
    .trim()
}

function compact(value) {
  return normText(value).replace(/\s+/g, "").replace(/private/g, "pvt").replace(/limited/g, "ltd")
}

export const compactText = compact

function editDistance(a, b, limit = 3) {
  if (a === b) return 0
  if (Math.abs(a.length - b.length) > limit) return limit + 1
  let prev = Array.from({ length: b.length + 1 }, (_, i) => i)
  for (let i = 1; i <= a.length; i += 1) {
    const row = [i]
    let best = row[0]
    for (let j = 1; j <= b.length; j += 1) {
      row[j] = Math.min(prev[j] + 1, row[j - 1] + 1, prev[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1))
      best = Math.min(best, row[j])
    }
    if (best > limit) return limit + 1
    prev = row
  }
  return prev[b.length]
}

/* ---------------------------------------------------------------- dates */

const MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]
const UNITS = {
  zero: 0, one: 1, two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7, eight: 8, nine: 9, ten: 10, eleven: 11,
  twelve: 12, thirteen: 13, fourteen: 14, fifteen: 15, sixteen: 16, seventeen: 17, eighteen: 18, nineteen: 19,
}
const TENS = { twenty: 20, thirty: 30, forty: 40, fifty: 50, sixty: 60, seventy: 70, eighty: 80, ninety: 90 }
const ORDINALS = {
  first: 1, second: 2, third: 3, fourth: 4, fifth: 5, sixth: 6, seventh: 7, eighth: 8, ninth: 9, tenth: 10,
  eleventh: 11, twelfth: 12, thirteenth: 13, fourteenth: 14, fifteenth: 15, sixteenth: 16, seventeenth: 17,
  eighteenth: 18, nineteenth: 19, twentieth: 20, thirtieth: 30,
}

function wordsToNumber(words) {
  let total = 0
  let seen = false
  for (const word of words) {
    if (word in UNITS) total += UNITS[word]
    else if (word in TENS) total += TENS[word]
    else if (word in ORDINALS) total += ORDINALS[word]
    else if (word === "hundred") total = (total || 1) * 100
    else if (word === "thousand") total = (total || 1) * 1000
    else if (word === "and" || word === "day" || word === "of") continue
    else return null
    seen = true
  }
  return seen ? total : null
}

function yearFromWords(words) {
  if (words[0] === "two" && words[1] === "thousand") {
    const rest = words.slice(2).filter((word) => word !== "and")
    const value = rest.length ? wordsToNumber(rest) : 0
    return value == null ? null : 2000 + value
  }
  if (words[0] === "nineteen") {
    const rest = words.slice(1).filter((word) => word !== "and")
    const value = rest.length ? wordsToNumber(rest) : 0
    return value == null ? null : 1900 + value
  }
  if (words[0] === "twenty" && words.length > 1) {
    const value = wordsToNumber(words.slice(1))
    return value == null ? null : 2000 + value
  }
  return null
}

const iso = (y, m, d) =>
  y >= 1800 && y <= 2200 && m >= 1 && m <= 12 && d >= 1 && d <= 31
    ? `${y}-${String(m).padStart(2, "0")}-${String(d).padStart(2, "0")}`
    : null

/** A calendar date in any common written style, as YYYY-MM-DD, or null. Numeric dates are day-first. */
export function parseDate(value) {
  const text = String(value ?? "").trim()
  if (!text) return null
  let m = text.match(/\b(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})\b/)
  if (m) return iso(Number(m[1]), Number(m[2]), Number(m[3]))
  m = text.match(/\b(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})\b/)
  if (m) return iso(Number(m[3]), Number(m[2]), Number(m[1]))
  const words = text.toLowerCase().replace(/[^a-z0-9\s-]/g, " ").replace(/-/g, " ").split(/\s+/).filter(Boolean)
  const monthAt = words.findIndex((word) => MONTHS.some((month) => month === word || (word.length >= 3 && month.startsWith(word))))
  if (monthAt < 0) return null
  const month = MONTHS.findIndex((name) => name === words[monthAt] || (words[monthAt].length >= 3 && name.startsWith(words[monthAt]))) + 1
  const before = words.slice(0, monthAt)
  const after = words.slice(monthAt + 1)
  let day = null
  const digitDay = before.map((word) => word.match(/^(\d{1,2})(st|nd|rd|th)?$/)).filter(Boolean).pop()
  if (digitDay) day = Number(digitDay[1])
  else {
    const dayWords = before.filter((word) => word in ORDINALS || word in UNITS || word in TENS)
    day = dayWords.length ? wordsToNumber(dayWords) : null
  }
  let year = null
  const digitYear = after.find((word) => /^\d{4}$/.test(word))
  if (digitYear) year = Number(digitYear)
  if (year == null) year = yearFromWords(after)
  if (day == null && after.length) {
    const lead = after.map((word) => word.match(/^(\d{1,2})(st|nd|rd|th)?$/)).filter(Boolean)[0]
    if (lead) day = Number(lead[1])
  }
  return day != null && year != null ? iso(year, month, day) : null
}

/* ------------------------------------------------------------- addresses */

const ADDRESS_FILLER = new Set(["c", "o", "co", "no", "the", "and", "of", "near", "opp", "opposite", "behind", "india"])

function addressTokens(value) {
  const tokens = normText(value)
    .split(" ")
    .filter((token) => token && !ADDRESS_FILLER.has(token) && (token.length > 1 || /\d/.test(token)))
  return [...new Set(tokens)]
}

function sameToken(a, b) {
  return a === b || (a.length >= 5 && b.length >= 5 && editDistance(a, b, 1) <= 1)
}

function compareAddress(a, b) {
  const ta = addressTokens(a)
  const tb = addressTokens(b)
  if (!ta.length || !tb.length) return "review"
  const [short, long] = ta.length <= tb.length ? [ta, tb] : [tb, ta]
  const exact = short.filter((token) => long.includes(token)).length
  // Exactly the same words (case, order, punctuation and filler words aside).
  if (exact === short.length && short.length === long.length) return "same"
  const matched = short.filter((token) => long.some((other) => sameToken(token, other))).length
  // Same number of words and every word lines up, but a word is spelt slightly differently: a person decides.
  if (matched === short.length && short.length === long.length) return "review"
  // A state or city on its own is consistent with a full address that contains it.
  if (exact === short.length && short.length <= 2) return "same"
  // Part of the address is missing or different: never shown as a match.
  const ratio = matched / long.length
  if (ratio >= 0.4) return "review"
  return "differ"
}

/**
 * Lenient address check used only to decide whether two records belong to the same person
 * (identity.js). It is not shown in the grid; the grid uses the stricter compareAddress above.
 */
export function addressesLikelySame(a, b) {
  const ta = addressTokens(a)
  const tb = addressTokens(b)
  if (!ta.length || !tb.length) return false
  const [short, long] = ta.length <= tb.length ? [ta, tb] : [tb, ta]
  const matched = short.filter((token) => long.some((other) => sameToken(token, other))).length
  if (matched === short.length) return true
  return matched / long.length >= 0.6
}

/* --------------------------------------------------------------- numbers */

function digitsOnly(value) {
  return String(value ?? "").replace(/\D/g, "")
}

function firstNumber(value, preferPercent = false) {
  const text = String(value ?? "")
  if (preferPercent) {
    const percent = text.match(/(\d+(?:\.\d+)?)\s*%/)
    if (percent) return Number(percent[1])
  }
  const match = text.match(/\d[\d,]*(?:\.\d+)?/)
  return match ? Number(match[0].replace(/,/g, "")) : null
}

function nameWithoutPrefix(value) {
  return String(value ?? "").replace(/^\s*(?:c\/o|s\/o|d\/o|w\/o|shri|smt|mr|mrs|ms)\.?\s+/i, "")
}

/* --------------------------------------------------------------- compare */

const COMPANY_SUFFIX = new Set(["private", "pvt", "limited", "ltd", "llp", "llc", "inc", "co", "company", "the", "and", "of"])

const idKey = (value) => String(value ?? "").toUpperCase().replace(/[^A-Z0-9]/g, "")

/** How two values of one field relate. `kind` is the field's `compare` rule from the mapping. */
export function compareValues(kind, a, b) {
  switch (kind) {
    case "id": {
      const panA = normalizePan(a)
      const panB = normalizePan(b)
      if (panA && panB) return panA === panB ? "same" : "differ"
      return idKey(a) === idKey(b) ? "same" : "differ"
    }
    case "company-name": {
      if (compact(a) === compact(b)) return "same"
      if (matchesCompanyName(a, b)) {
        // Pvt/Private, Ltd/Limited or word order is only writing; a missing or extra word is not.
        const core = (value) => normText(value).split(" ").filter((word) => word && !COMPANY_SUFFIX.has(word)).length
        return core(a) === core(b) ? "format" : "review"
      }
      const ca = compact(a)
      const cb = compact(b)
      return ca.length >= 10 && cb.length >= 10 && editDistance(ca, cb, 2) <= 2 ? "review" : "differ"
    }
    case "person-name": {
      const na = nameWithoutPrefix(a)
      const nb = nameWithoutPrefix(b)
      if (compact(na) === compact(nb)) return "same"
      const sa = normText(na).split(" ").sort().join(" ")
      const sb = normText(nb).split(" ").sort().join(" ")
      if (sa === sb) return "format"
      if (samePersonName(na, nb)) {
        // Same number of words (an initial against a full word) is only writing; a missing word is not.
        const words = (value) => normText(value).split(" ").filter(Boolean).length
        return words(na) === words(nb) ? "format" : "review"
      }
      const ca = compact(na)
      const cb = compact(nb)
      return ca.length >= 6 && editDistance(ca, cb, 1) <= 1 ? "review" : "differ"
    }
    case "date": {
      const da = parseDate(a)
      const db = parseDate(b)
      if (da && db) {
        if (da !== db) return "differ"
        return compact(a) === compact(b) ? "same" : "format"
      }
      return compact(a) === compact(b) ? "same" : "review"
    }
    case "phone": {
      const pa = digitsOnly(a).slice(-10)
      const pb = digitsOnly(b).slice(-10)
      if (pa.length < 7 || pb.length < 7) return compact(a) === compact(b) ? "same" : "review"
      return pa === pb ? "same" : "differ"
    }
    case "email":
      return String(a).trim().toLowerCase() === String(b).trim().toLowerCase() ? "same" : "differ"
    case "address":
      return compareAddress(a, b)
    case "percent": {
      const na = firstNumber(a, true)
      const nb = firstNumber(b, true)
      if (na == null || nb == null) return compact(a) === compact(b) ? "same" : "review"
      return Math.abs(na - nb) < 0.01 ? "same" : "differ"
    }
    case "amount": {
      const na = firstNumber(a)
      const nb = firstNumber(b)
      if (na == null || nb == null) return compact(a) === compact(b) ? "same" : "review"
      return na === nb ? "same" : "differ"
    }
    case "company-type": {
      const strip = (value) => compact(value).replace(/company/g, "")
      const ca = strip(a)
      const cb = strip(b)
      if (ca === cb) return "same"
      return ca && cb && (ca.includes(cb) || cb.includes(ca)) ? "review" : "differ"
    }
    case "semantic":
    case "text":
    default: {
      const ca = compact(a)
      const cb = compact(b)
      if (ca === cb) return "same"
      // One value inside the other (a word added or missing) is close but not equal: a person decides.
      if (ca.length >= 3 && cb.length >= 3 && (ca.includes(cb) || cb.includes(ca))) return "review"
      return kind === "semantic" ? "review" : "differ"
    }
  }
}

/** Normalised form of a value, used to fingerprint what a reviewer actually saw. */
export function normalizedValue(kind, value) {
  switch (kind) {
    case "id":
      return normalizePan(value) || idKey(value)
    case "date":
      return parseDate(value) || compact(value)
    case "phone":
      return digitsOnly(value).slice(-10) || compact(value)
    case "email":
      return String(value ?? "").trim().toLowerCase()
    case "percent":
    case "amount": {
      const n = firstNumber(value, kind === "percent")
      return n == null ? compact(value) : String(n)
    }
    default:
      return compact(value)
  }
}

/**
 * Status of every present value in a row. `entries` is [{ key, docType, value }] for the cells that
 * have a value. Each value is compared with every other value in the same row (never across rows).
 */
export function resolveStatuses(entries, kind) {
  const out = new Map()
  if (entries.length <= 1) {
    for (const entry of entries) out.set(entry.key, "Match")
    return out
  }
  // Row rule: each value is compared with every other value in the same row.
  //   0 disagreeing values -> Match (or Formatting Difference when a difference is only in writing)
  //   1 disagreeing value  -> Requires Review
  //   2+ disagreeing values -> Mismatch
  // "same" and "format" both agree; "review" and "differ" disagree.
  for (const entry of entries) {
    let disagree = 0
    let writingOnly = false
    for (const other of entries) {
      if (other === entry) continue
      const code = compareValues(kind, entry.value, other.value)
      if (code === "review" || code === "differ") disagree += 1
      else if (code === "format") writingOnly = true
    }
    let status = "Match"
    if (disagree >= 2) status = STATUS.differ
    else if (disagree === 1) status = STATUS.review
    else if (writingOnly) status = STATUS.format
    out.set(entry.key, status)
  }
  return out
}

/** Short stable hash, for a mismatch fingerprint. */
export function fingerprint(text) {
  let h1 = 0x811c9dc5
  let h2 = 0x01000193
  for (let i = 0; i < text.length; i += 1) {
    const c = text.charCodeAt(i)
    h1 = Math.imul(h1 ^ c, 0x01000193) >>> 0
    h2 = Math.imul(h2 + c, 0x85ebca6b) >>> 0
  }
  return `${h1.toString(16).padStart(8, "0")}${h2.toString(16).padStart(8, "0")}`
}
