import { displayValue } from "../utils/display.js"

export default function ExtractResultView({ documentType, fields, filename }) {
  const rows = flattenFields(fields || {})

  return (
    <section className="space-y-4">
      <div className="rounded-lg border border-neutral-800 bg-neutral-950 px-4 py-3">
        <p className="text-xs font-bold uppercase tracking-wide text-neutral-400">Document type</p>
        <p className="mt-1 text-sm font-medium text-white">{documentType || "—"}</p>
        {filename ? (
          <p className="mt-2 text-[10px] text-neutral-500">{filename}</p>
        ) : null}
      </div>
      <div className="overflow-hidden rounded-lg border border-neutral-800 bg-black">
        <table className="w-full border-collapse text-left text-xs">
          <thead>
            <tr className="border-b border-neutral-800 bg-neutral-950 text-[10px] font-bold uppercase tracking-wide text-neutral-400">
              <th className="px-4 py-3">Field</th>
              <th className="px-4 py-3">Value</th>
            </tr>
          </thead>
          <tbody>
            {rows.length ? (
              rows.map((row) => (
                <tr key={row.key} className="border-b border-neutral-900 text-white">
                  <td className="px-4 py-2.5 font-mono text-[11px] text-neutral-300">{row.label}</td>
                  <td className="px-4 py-2.5">{displayValue(row.value)}</td>
                </tr>
              ))
            ) : (
              <tr>
                <td colSpan={2} className="px-4 py-8 text-sm text-neutral-500">
                  No fields were extracted.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </section>
  )
}

function flattenFields(fields) {
  return Object.entries(fields).map(([key, raw]) => {
    if (raw && typeof raw === "object" && "value" in raw) {
      return { key, label: key, value: raw.value }
    }
    return { key, label: key, value: raw }
  })
}
