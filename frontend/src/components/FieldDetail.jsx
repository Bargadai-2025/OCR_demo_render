import { displayValue, fieldLabel, scoreClass } from "../utils/display.js"
import StatusBadge from "./StatusBadge.jsx"

export default function FieldDetail({ row }) {
  if (!row) {
    return (
      <aside className="border border-neutral-800 bg-neutral-950 px-6 py-6 text-sm text-neutral-400">
        Select a comparison row to inspect original labels and values.
      </aside>
    )
  }

  const name = row.display_name || fieldLabel(row.canonical_field || row.field)

  return (
    <aside className="border border-neutral-800 bg-neutral-950 px-6 py-5">
      <h3 className="border-b border-neutral-800 pb-3 text-xs font-bold uppercase tracking-wide text-neutral-400">Field details</h3>
      <dl className="mt-4 space-y-3.5 text-sm">
        <Item label="Field" value={name} />
        <Item label="Canonical field" value={row.canonical_field || row.field} mono />
        <Item label="Form field" value={row.form_field || "—"} mono />
        <Item label="KYC field" value={row.kyc_field || "—"} mono />
        <Item label="Form value" value={displayValue(row.form_value)} />
        <Item label="KYC value" value={displayValue(row.kyc_conflict ? row.kyc_values : row.kyc_value)} />
        <div>
          <dt className="text-xs text-neutral-400">Match score</dt>
          <dd className={scoreClass(row.match_confidence)}>{row.match_confidence == null ? "—" : `${row.match_confidence}%`}</dd>
        </div>
        <div>
          <dt className="mb-1 text-xs text-neutral-400">Status</dt>
          <dd>
            <StatusBadge status={row.status} />
          </dd>
        </div>
      </dl>
    </aside>
  )
}

function Item({ label, value, mono }) {
  return (
    <div>
      <dt className="text-xs text-neutral-400">{label}</dt>
      <dd className={`break-words text-white ${mono ? "font-mono text-xs" : "font-medium"}`}>{value}</dd>
    </div>
  )
}
