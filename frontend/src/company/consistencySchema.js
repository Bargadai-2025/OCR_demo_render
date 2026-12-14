/**
 * Consistency Check layout (4 tabs). The field-to-document applicability comes from
 * `consistencyMapping.json`, which is derived from Axis_Consistency_Check.xlsx.
 * Add a field, a document column or an applicable document there; no extraction code changes.
 *
 * cols[].type     → document type key used by buildFieldsByDocumentType
 * fields[].labels → lookup aliases (first hits win)
 * fields[].docs   → documents where the field is expected ("Not Found" when no value)
 * fields[].also   → documents that may state it explicitly (otherwise "Not Applicable")
 */

import mapping from "./consistencyMapping.json"

export const TAB_NAMES = [
  ["Company Details", "Company details"],
  ["Directors", "Directors"],
  ["Beneficial Owners", "Beneficial owners"],
  ["Authorised Signatories", "Authorised Signatories"],
]

export const EXPECTED_ROLES = mapping.expectedRoles || {}
export const KYC_DOCS = new Set(mapping.kycDocs || [])

function field(def) {
  const docs = def.docs || []
  const also = (def.also || []).filter((type) => !docs.includes(type))
  return {
    ...def,
    docs,
    also,
    strict: new Set(def.strict || []),
    docLabels: def.docLabels || {},
    derive: def.derive || {},
  }
}

export function applicability(fieldDef, type) {
  if (fieldDef.docs.includes(type)) return "expected"
  if (fieldDef.also.includes(type)) return "explicit"
  return null
}

export const CONSISTENCY_TABS = mapping.tabs.map((tab) => ({
  ...tab,
  sections: tab.sections?.map((section) => ({ ...section, fields: section.fields.map(field) })),
  fields: tab.fields?.map(field),
}))
