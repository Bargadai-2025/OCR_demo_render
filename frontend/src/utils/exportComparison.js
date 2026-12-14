import * as XLSX from "xlsx"

import { displayValue, fieldLabel, sourceTabLabel, statusLabel } from "./display.js"

export function downloadComparisonXlsx({ rows, kycColumns, filename, sheetName }) {
  if (!rows?.length) return

  const columns = kycColumns?.length ? kycColumns : [{ source: "kyc", label: "KYC value" }]
  const wide = rows.some((row) => row.kyc_cells && Object.keys(row.kyc_cells).length > 0)

  const headers = [
    "Field",
    "Form value",
    ...columns.map((column) => column.label || sourceTabLabel(column.source)),
    "Match",
    "Status",
  ]

  const body = rows.map((row) => {
    const field = row.display_name || fieldLabel(row.canonical_field || row.field)
    const form = cellText(row.form_value)
    const kycValues = wide
      ? columns.map((column) => cellText(row.kyc_cells?.[column.source]?.value))
      : [cellText(row.kyc_conflict ? row.kyc_values : row.kyc_value)]
    const match =
      row.match_summary || (row.match_confidence == null ? "" : `${row.match_confidence}%`)
    const status = statusLabel(row.status) || row.status || ""
    return [field, form, ...kycValues, match, status]
  })

  const sheet = XLSX.utils.aoa_to_sheet([headers, ...body])
  const workbook = XLSX.utils.book_new()
  XLSX.utils.book_append_sheet(workbook, sheet, sheetName || "Comparison")
  XLSX.writeFile(workbook, filename || "verification-results.xlsx")
}

function cellText(value) {
  const text = displayValue(value)
  return text === "—" ? "" : text
}
