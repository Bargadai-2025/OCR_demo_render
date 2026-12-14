/** Prefer Roman holder names on KYC; transliterate Devanagari when English is missing. */

const DEVA = /[\u0900-\u097F]/
const LATIN = /[A-Za-z]/

const ENGLISH_KEYS = /^(nameenglish|englishname|nameinenglish|nameineng|nameasinenglish|holdernameenglish)$/i
const HINDI_KEYS = /^(namehindi|hindiname|nameinhindi|namdev|nameindevanagari|namehindioncard)$/i

/** @type {Record<string, string>} */
const CONS = {
  "\u0915": "ka",
  "\u0916": "kha",
  "\u0917": "ga",
  "\u0918": "gha",
  "\u0919": "nga",
  "\u091a": "cha",
  "\u091b": "chha",
  "\u091c": "ja",
  "\u091d": "jha",
  "\u091e": "nya",
  "\u091f": "ta",
  "\u0920": "tha",
  "\u0921": "da",
  "\u0922": "dha",
  "\u0923": "na",
  "\u0924": "ta",
  "\u0925": "tha",
  "\u0926": "da",
  "\u0927": "dha",
  "\u0928": "na",
  "\u092a": "pa",
  "\u092b": "pha",
  "\u092c": "ba",
  "\u092d": "bha",
  "\u092e": "ma",
  "\u092f": "ya",
  "\u0930": "ra",
  "\u0932": "la",
  "\u0935": "va",
  "\u0936": "sha",
  "\u0937": "sha",
  "\u0938": "sa",
  "\u0939": "ha",
  "\u0915\u094d\u0937": "ksha",
  "\u0924\u094d\u0930": "tra",
  "\u091c\u094d\u091e": "gya",
}
/** @type {Record<string, string>} */
const VOWELS = {
  "\u0905": "",
  "\u0906": "a",
  "\u0907": "i",
  "\u0908": "i",
  "\u0909": "u",
  "\u090a": "u",
  "\u090b": "ri",
  "\u090f": "e",
  "\u0910": "ai",
  "\u0913": "o",
  "\u0914": "au",
}
/** @type {Record<string, string>} */
const MATRA = {
  "\u093e": "a",
  "\u093f": "i",
  "\u0940": "i",
  "\u0941": "u",
  "\u0942": "u",
  "\u0943": "ri",
  "\u0947": "e",
  "\u0948": "ai",
  "\u094b": "o",
  "\u094c": "au",
  "\u0949": "o",
}

export function hasDevanagari(text) {
  return Boolean(text && DEVA.test(String(text)))
}

export function hasLatin(text) {
  return Boolean(text && LATIN.test(String(text)))
}

export function devanagariToLatin(text) {
  const raw = String(text || "").trim()
  if (!raw || !hasDevanagari(raw)) return raw
  const parts = []
  let i = 0
  while (i < raw.length) {
    const ch = raw[i]
    if (ch === " " || ch === ".") {
      parts.push(" ")
      i += 1
      continue
    }
    if (VOWELS[ch] != null) {
      parts.push(VOWELS[ch])
      i += 1
      continue
    }
    const digraph = raw.slice(i, i + 2)
    let base = ""
    if (CONS[digraph]) {
      base = CONS[digraph]
      i += 2
    } else if (CONS[ch]) {
      base = CONS[ch]
      i += 1
    } else if (ch === "\u0902") {
      parts.push("n")
      i += 1
      continue
    } else if (ch === "\u0903" || ch === "\u094d") {
      i += 1
      continue
    } else if (MATRA[ch]) {
      parts.push(MATRA[ch])
      i += 1
      continue
    } else if (LATIN.test(ch)) {
      parts.push(ch)
      i += 1
      continue
    } else {
      i += 1
      continue
    }
    let vowel = ""
    if (i < raw.length && MATRA[raw[i]]) {
      vowel = MATRA[raw[i]]
      i += 1
    } else if (i < raw.length && VOWELS[raw[i]]) {
      vowel = VOWELS[raw[i]]
      i += 1
    }
    parts.push((base + vowel).trim())
  }
  const joined = parts.join("").replace(/\s+/g, " ").trim()
  return joined
    .split(/\s+/)
    .filter(Boolean)
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1).toLowerCase())
    .join(" ")
}

function compactKey(key) {
  return String(key || "")
    .toLowerCase()
    .replace(/[^a-z0-9]/g, "")
}

export function normalizeAadhaar(value) {
  const digits = String(value || "").replace(/\D/g, "")
  return digits.length === 12 ? digits : ""
}

/** @returns {{ displayName: string, rawHindi: string }} */
export function pickHolderName(fields) {
  if (!fields || typeof fields !== "object") return { displayName: "", rawHindi: "" }
  const english = []
  const latin = []
  const hindi = []
  for (const [key, cell] of Object.entries(fields)) {
    const value = String(cell ?? "").trim()
    if (!value) continue
    const ck = compactKey(key)
    if (ENGLISH_KEYS.test(ck) || (hasLatin(value) && !hasDevanagari(value) && /name/i.test(key))) {
      if (ENGLISH_KEYS.test(ck) || ck === "name" || ck === "fullname") english.push(value)
      else if (hasLatin(value)) latin.push(value)
      continue
    }
    if (HINDI_KEYS.test(ck) || hasDevanagari(value)) {
      hindi.push(value)
      continue
    }
    if ((ck === "name" || ck === "fullname") && hasLatin(value)) latin.push(value)
  }
  if (english.length) return { displayName: english.sort((a, b) => b.length - a.length)[0], rawHindi: "" }
  if (latin.length) return { displayName: latin.sort((a, b) => b.length - a.length)[0], rawHindi: "" }
  if (hindi.length) {
    const raw = hindi.sort((a, b) => b.length - a.length)[0]
    return { displayName: devanagariToLatin(raw), rawHindi: raw }
  }
  const fallback = String(fields.Name ?? fields.name ?? fields["Full Name"] ?? "").trim()
  if (hasDevanagari(fallback)) return { displayName: devanagariToLatin(fallback), rawHindi: fallback }
  return { displayName: fallback, rawHindi: "" }
}

export function compactPersonName(value) {
  return String(value || "")
    .toLowerCase()
    .replace(/[^a-z]/g, "")
}

/** Same person when glued OCR drops spaces; requires length to avoid trivial matches. */
export function gluedNamesMatch(a, b) {
  const ca = compactPersonName(a)
  const cb = compactPersonName(b)
  if (!ca || !cb || Math.min(ca.length, cb.length) < 8) return false
  return ca === cb
}