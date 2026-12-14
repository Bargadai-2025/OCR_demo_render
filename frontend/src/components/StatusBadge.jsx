import { statusLabel } from "../utils/display.js"

const TONE = {
  MATCHED: "text-[#24AA4D]",
  NOT_MATCHED: "text-rose-400",
}

export default function StatusBadge({ status }) {
  return (
    <span className={`text-[11px] font-bold tracking-wide ${TONE[status] || "text-neutral-300"}`}>
      {status ? statusLabel(status) : "—"}
    </span>
  )
}
