import { displayValue, fieldLabel, rowKey, sourceTabLabel } from "../utils/display.js"
import { compactColumnTitle } from "../utils/tableLayout.js"
import StatusBadge from "./StatusBadge.jsx"

export default function ComparisonTable({ rows, kycColumns = [] }) {
  if (!rows.length) return null

  const columns = kycColumns.length
    ? kycColumns
    : [{ source: "kyc", label: "KYC value" }]
 
  const wide = rows.some((row) => row.kyc_cells && Object.keys(row.kyc_cells).length > 0)
  const kycColCount = columns.length

  return (
    <div className="max-w-full overflow-x-auto overscroll-x-contain">
      <table className="w-max min-w-full border-collapse text-left text-sm">
        <thead className="bg-black text-[11px] font-bold uppercase tracking-wide text-neutral-400">
          <tr>
            <th className="sticky left-0 z-20 min-w-[9rem] max-w-[11rem] border-b border-r border-neutral-700 bg-black px-3 py-3 align-bottom">
              Field
            </th>
            <th className="min-w-[10rem] max-w-[14rem] border-b border-neutral-800 px-3 py-3 align-bottom">
              Form value
            </th>
            {columns.map((column) => (
              <th
                key={column.source}
                className="min-w-[8.5rem] max-w-[10.5rem] border-b border-neutral-800 px-2 py-3 align-bottom"
                title={column.label || sourceTabLabel(column.source)}
              >
                <span className="block whitespace-normal leading-snug">
                  {compactColumnTitle(column.label || sourceTabLabel(column.source))}
                </span>
              </th>
            ))}
            <th className="min-w-[5.5rem] border-b border-neutral-800 px-2 py-3 align-bottom">Match</th>
            <th className="min-w-[6.5rem] border-b border-neutral-800 px-2 py-3 align-bottom">Status</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={rowKey(row)} className="border-b border-neutral-800 bg-neutral-950">
              <td className="sticky left-0 z-10 min-w-[9rem] max-w-[11rem] border-r border-neutral-800 bg-neutral-950 px-3 py-3 align-top font-bold leading-snug text-white">
                {row.display_name || fieldLabel(row.canonical_field || row.field)}
              </td>
              <td className="min-w-[10rem] max-w-[14rem] px-3 py-3 align-top leading-snug text-neutral-100">
                <span className="block whitespace-normal break-words">{displayValue(row.form_value)}</span>
              </td>
              {wide
                ? columns.map((column) => (
                    <td
                      key={column.source}
                      className="min-w-[8.5rem] max-w-[10.5rem] px-2 py-3 align-top leading-snug text-neutral-100"
                    >
                      <span className="block whitespace-normal break-words">
                        {displayValue(row.kyc_cells?.[column.source]?.value)}
                      </span>
                    </td>
                  ))
                : (
                    <td className="min-w-[8.5rem] px-2 py-3 align-top leading-snug text-neutral-100">
                      <span className="block whitespace-normal break-words">
                        {displayValue(row.kyc_conflict ? row.kyc_values : row.kyc_value)}
                      </span>
                    </td>
                  )}
              <td className="min-w-[5.5rem] px-2 py-3 align-top text-neutral-100">
                {row.match_summary || (row.match_confidence == null ? "—" : `${row.match_confidence}%`)}
              </td>
              <td className="min-w-[6.5rem] px-2 py-3 align-top">
                <StatusBadge status={row.status} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {kycColCount > 4 ? (
        <p className="border-t border-neutral-800 px-3 py-2 text-[11px] text-neutral-500">
          Scroll horizontally to see all {kycColCount} KYC columns →
        </p>
      ) : null}
    </div>
  )
}
