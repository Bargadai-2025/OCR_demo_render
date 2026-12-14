import { countFieldStatuses, formatDuration, formatOverall } from "../utils/display.js"

const BANNER = {
  MATCHED: "border-[#24AA4D] bg-[#12361f] text-white",
  REVIEW_REQUIRED: "border-amber-500/80 bg-amber-950/70 text-amber-100",
  NOT_MATCHED: "border-rose-500/80 bg-rose-950/70 text-rose-100",
}

const BADGE = {
  MATCHED: "bg-[#24AA4D] text-white",
  REVIEW_REQUIRED: "bg-amber-500 text-black",
  NOT_MATCHED: "bg-rose-500 text-white",
}

export default function ResultSummary({ status, duration, rows }) {
  const counts = countFieldStatuses(rows || [])

  return (
    <section className={`border px-6 py-5 ${BANNER[status] || "border-neutral-800 bg-neutral-950 text-white"}`}>
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <span className={`inline-block px-2.5 py-1 text-xs font-bold tracking-wide ${BADGE[status] || "bg-neutral-700 text-white"}`}>
            {formatOverall(status)}
          </span>
          <p className="mt-3 text-sm text-neutral-200">
            <strong>{counts.total}</strong> {counts.total === 1 ? "field" : "fields"} checked
          </p>
        </div>
        {duration ? <p className="text-xs text-neutral-400">Completed in {duration}</p> : null}
      </div>
      <dl className="mt-5 grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
        <Stat label="Matched" value={counts.MATCHED} />
        <Stat label="Partially matched" value={counts.PARTIALLY_MATCHED} />
        <Stat label="Not matched" value={counts.NOT_MATCHED} />
        <Stat label="Not available" value={counts.NOT_AVAILABLE + counts.UNABLE_TO_READ} />
      </dl>
    </section>
  )
}

function Stat({ label, value }) {
  return (
    <div className="border border-white/5 bg-black/35 px-4 py-3">
      <dt className="text-xs text-neutral-400">{label}</dt>
      <dd className="mt-1 text-lg font-bold text-white">{value}</dd>
    </div>
  )
}
