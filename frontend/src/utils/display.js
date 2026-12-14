export function fieldLabel(field) {
  const known = {
    account_holder_name: "Account Holder Name",
    name: "Name",
    date_of_birth: "Date of Birth",
    father_name: "Father's Name",
    mother_name: "Mother's Name",
    nominee_name: "Nominee Name",
    pan: "PAN",
    aadhaar: "Aadhaar",
    passport_number: "Passport",
    driving_licence_number: "Driving Licence",
    phone: "Mobile",
    email: "Email",
    address: "Address",
    permanent_address: "Permanent Address",
    pin_code: "PIN Code",
    account_number: "Account Number",
    ifsc: "IFSC",
    gender: "Gender",
    branch_name: "Branch Name",
    bank_name: "Bank Name",
  }
  if (known[field]) return known[field]
  return String(field || "")
    .replaceAll("_", " ")
    .replace(/^\w/, (letter) => letter.toUpperCase())
}

export function displayValue(value) {
  const text = readValue(value)
  return text == null || text === "" ? "—" : text
}

export function deepPlainValue(value) {
  return readValue(value)
}

function readValue(value) {
  if (value == null || value === "") return null
  if (Array.isArray(value)) {
    const parts = value.map((item) => readValue(item)).filter(Boolean)
    return parts.length ? parts.join(" | ") : null
  }
  if (typeof value === "object") {
    if ("value" in value) return readValue(value.value)
    if ("original_value" in value) return readValue(value.original_value)
    return null
  }
  const text = String(value)
  return text === "[object Object]" ? null : text
}

export function statusLabel(status) {
  const labels = {
    MATCHED: "Matched",
    PARTIALLY_MATCHED: "Partial",
    NOT_MATCHED: "Not matched",
    NOT_AVAILABLE: "Not available",
    UNABLE_TO_READ: "Unable to read",
  }
  return labels[status] || status
}

export function formatDuration(durationMs) {
  if (!durationMs && durationMs !== 0) return ""
  const seconds = Math.max(0, Math.round(durationMs / 1000))
  const minutes = Math.floor(seconds / 60)
  const rest = seconds % 60
  if (minutes < 1) return `${rest}s`
  return `${minutes}m ${rest}s`
}

export function formatFileSize(bytes) {
  if (bytes == null) return ""
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

export function fileKind(file) {
  const name = file?.name || file || ""
  if (/\.pdf$/i.test(name)) return "PDF"
  if (/\.png$/i.test(name)) return "PNG"
  if (/\.webp$/i.test(name)) return "WebP"
  if (/\.jpe?g$/i.test(name)) return "JPEG"
  return "File"
}

export function guessDocumentLabel(name) {
  const blob = String(name || "").toLowerCase()
  if (blob.includes("aadhaar") || blob.includes("uidai")) return "Aadhaar"
  if (blob.includes("passport")) return "Passport"
  if (blob.includes("voter")) return "Voter ID"
  if (blob.includes("driving") || blob.includes("licence") || blob.includes("license") || /(^|[^a-z])dl([^a-z]|$)/.test(blob)) {
    return "DL"
  }
  if (blob.includes("pan")) return "PAN"
  return fileKind(name)
}

export function sourceTabLabel(source) {
  const known = {
    aadhaar: "Aadhaar",
    pan: "PAN",
    passport: "Passport",
    driving_licence: "DL",
    voter_id: "Voter ID",
  }
  if (known[source]) return known[source]
  return String(source || "KYC")
    .replaceAll("_", " ")
    .replace(/^\w/, (letter) => letter.toUpperCase())
}

export function formatOverall(status) {
  if (status === "REVIEW_REQUIRED") return "REVIEW REQUIRED"
  if (status === "NOT_MATCHED") return "NOT MATCHED"
  if (status === "MATCHED") return "MATCHED"
  return status || ""
}

export function countFieldStatuses(rows) {
  const counts = {
    total: rows.length,
    MATCHED: 0,
    PARTIALLY_MATCHED: 0,
    NOT_MATCHED: 0,
    NOT_AVAILABLE: 0,
    UNABLE_TO_READ: 0,
  }
  for (const row of rows) {
    if (counts[row.status] != null) counts[row.status] += 1
  }
  return counts
}

export function rowKey(row) {
  if (row.kyc_cells) return row.canonical_field || row.field
  return [row.canonical_field || row.field, row.source_document || "", row.source_filename || "", row.kyc_field || ""].join("::")
}

export function scoreClass(score) {
  if (score == null) return "font-semibold text-neutral-400"
  if (score >= 80) return "font-semibold text-[#24AA4D]"
  if (score >= 40) return "font-semibold text-amber-400"
  return "font-semibold text-rose-400"
}
