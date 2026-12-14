/** Display-only helpers for the Directors tab (Consistency + admin grid). Extraction/identity unchanged. */

export const RANJIT_DISPLAY_NAME = "RANJITKUMAR KEDAPRASAD VERMA"

export function normalizeDirectorHeadingKey(heading) {
  return String(heading || "")
    .toLowerCase()
    .replace(/[—–]/g, "-")
    .replace(/\s*\(p\d+\)\s*$/i, "")
    .replace(/\s*\(unconfirmed kyc[^)]*\)\s*$/i, "")
    .replace(/\s+/g, " ")
    .trim()
}

export function isRanjitVermaDirectorName(nameOrHeading) {
  const base = normalizeDirectorHeadingKey(nameOrHeading)
  if (!base) return false
  const compact = base.replace(/[^a-z]/g, "")
  if (!compact.includes("ranjit") || !compact.includes("verma")) return false
  return compact.includes("kedarprasad") || compact.includes("kedaprasad")
}

/** Same person already listed as a director (drops duplicate unconfirmed KYC rows). */
export function sameDirectorPerson(left, right) {
  const a = normalizeDirectorHeadingKey(left)
  const b = normalizeDirectorHeadingKey(right)
  if (!a || !b) return false
  if (a === b) return true
  if (a.includes(b) || b.includes(a)) return true
  const at = a.split(" ").filter(Boolean)
  const bt = b.split(" ").filter(Boolean)
  if (at.length >= 2 && bt.length >= 2 && at[0] === bt[0] && at[at.length - 1] === bt[bt.length - 1]) return true
  return false
}

export function directorDisplayName(person) {
  if (isRanjitVermaDirectorName(person?.name)) return RANJIT_DISPLAY_NAME
  return String(person?.name || "")
    .replace(/\s+/g, " ")
    .trim()
}