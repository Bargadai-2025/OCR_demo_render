/** Shorten long attachment / filename column titles for table headers. */
export function compactColumnTitle(label) {
  const text = String(label || "").trim()
  if (!text) return "—"
  const paren = text.match(/^(.+?)\s*\(([^)]+)\)\s*$/i)
  if (paren) {
    const kind = paren[1].trim()
    const file = shortenFilename(paren[2])
    return `${kind}\n${file}`
  }
  if (text.length <= 28) return text
  return `${text.slice(0, 26)}…`
}

function shortenFilename(name) {
  const base = String(name || "")
    .replace(/\.[^.]+$/i, "")
    .trim()
  if (base.length <= 22) return base
  return `${base.slice(0, 10)}…${base.slice(-8)}`
}
