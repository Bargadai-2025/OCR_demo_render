import { deepPlainValue } from "../utils/display.js"
import {
  buildFieldsByDocumentType,
  buildGridContext,
  cellContent,
  gridSpec,
  isSectionBanner,
} from "../utils/crossDataConsistency.js"

const HEADER_BLUE = "bg-[#B4C6E7]"
const SUBJECT_YELLOW = "bg-[#FFE699]"
const CELL_BORDER = "border border-[#808080]"
const VALUE_GREEN = "bg-[#C6EFCE]"
const EMPTY_WHITE = "bg-white"
const COL_WIDTH = "w-[10.25rem] min-w-[10.25rem] max-w-[12rem]"

export default function CrossDataConsistencyGrid({
  validationView,
  structured = null,
  showPageCards = true,
  showChecks = true,
}) {
  if (!validationView?.documents?.length) {
    return (
      <section className="rounded-lg border border-neutral-800 bg-neutral-950 px-4 py-10 text-sm text-neutral-400">
        Document extract grid is not available for this result.
      </section>
    )
  }

  const fieldsByType = buildFieldsByDocumentType(validationView, structured)
  const gridContext = buildGridContext()
  const headers = gridSpec?.headers ?? []
  const rows = gridSpec?.rows ?? []

  const docHeaders = headers.filter((h) => h.col >= 2)

  const presentDocs = (validationView.documents || []).filter((d) => d.type)

  const visibleGridRows = rows.filter((gridRow) =>
    gridRow.cells.some((c) => docHeaders.some((h) => h.col === c.col)),
  )

  return (
    <section className="space-y-4">
      <p className="text-sm opacity-80">
        Cross Data Consistency matrix — extracted values by document type (matches the bank Excel template).
      </p>

      {showPageCards && presentDocs.length ? <DocumentSummaryStrip documents={presentDocs} /> : null}

      {visibleGridRows.length === 0 ? (
        <p className="rounded-lg border border-neutral-800 bg-neutral-950 px-4 py-6 text-sm text-neutral-400">
          No matrix rows matched this packet. Check the documents strip above or use Tab 3 for the full
          validation JSON.
        </p>
      ) : null}

      {visibleGridRows.length > 0 ? (
        <div className="relative max-w-full rounded-md border border-neutral-600 bg-white shadow-lg">
          <div
            className="overflow-x-auto overscroll-x-contain pb-1"
            style={{ WebkitOverflowScrolling: "touch" }}
          >
            <table className="w-max border-collapse text-sm text-black">
              <thead>
                <tr>
                  {docHeaders.map((header) => (
                    <th
                      key={header.type}
                      className={`${CELL_BORDER} ${HEADER_BLUE} ${COL_WIDTH} px-2 py-2 text-center text-xs font-bold leading-snug`}
                    >
                      {header.document}
                    </th>
                  ))}
                </tr>
                <tr>
                  {docHeaders.map((header) => (
                    <th
                      key={`${header.type}-subject`}
                      className={`${CELL_BORDER} ${SUBJECT_YELLOW} ${COL_WIDTH} px-2 py-1.5 text-center text-[11px] font-bold uppercase`}
                    >
                      {header.subject || "—"}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {visibleGridRows.map((gridRow) => (
                  <tr key={gridRow.row} className="align-top">
                    {docHeaders.map((header) => {
                      const cell = gridRow.cells.find((c) => c.col === header.col)
                      if (!cell) {
                        return (
                          <td
                            key={`${gridRow.row}-${header.col}`}
                            className={`${CELL_BORDER} ${EMPTY_WHITE} ${COL_WIDTH} h-9`}
                          />
                        )
                      }
                      const content = cellContent(cell, fieldsByType, gridContext)
                      return (
                        <ExcelCell
                          key={`${gridRow.row}-${header.col}`}
                          cell={cell}
                          content={content}
                        />
                      )
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="border-t border-[#808080] bg-[#f3f3f3] px-3 py-1.5 text-[11px] text-neutral-600">
            Scroll horizontally to view all document columns →
          </p>
        </div>
      ) : null}

      {showChecks && validationView.consistency_checks?.length ? (
        <ConsistencyChecks checks={validationView.consistency_checks} />
      ) : null}
    </section>
  )
}

function DocumentSummaryStrip({ documents }) {
  return (
    <div className="max-w-full overflow-x-auto overscroll-x-contain rounded-lg border border-neutral-800 bg-neutral-950 p-3">
      <p className="mb-2 text-[11px] font-bold uppercase tracking-wide text-neutral-500">Documents in packet</p>
      <div className="flex w-max gap-3">
        {documents.map((doc) => (
          <div
            key={`${doc.type}-${doc.document}`}
            className="w-52 shrink-0 rounded border border-neutral-700 bg-black px-3 py-2"
          >
            <p className="text-sm font-bold text-white">{doc.document}</p>
            <p className="text-[10px] uppercase text-neutral-500">{doc.type}</p>
            <p className="mt-1 text-xs text-neutral-400">
              {Object.keys(doc.all_fields || {}).length} fields · pages{" "}
              {(doc.pdf_pages || []).join(", ") || "—"}
            </p>
          </div>
        ))}
      </div>
    </div>
  )
}

function ExcelCell({ cell, content }) {
  if (!content) {
    return (
      <td className={`${CELL_BORDER} ${EMPTY_WHITE} ${COL_WIDTH} px-2 py-2 align-top text-xs text-neutral-500`}>
        —
      </td>
    )
  }
  if (content.kind === "section") {
    return (
      <td
        className={`${CELL_BORDER} ${SUBJECT_YELLOW} ${COL_WIDTH} px-2 py-2 text-center text-xs font-bold uppercase`}
      >
        {content.title}
      </td>
    )
  }

  const lines = content.lines ?? []
  const hasAnyValue = lines.some((line) => line.value)
  const blockLabels = (cell.label_text || "").includes("\n") && lines.length > 1

  if (blockLabels && !isSectionBanner(cell)) {
    return (
      <td className={`${CELL_BORDER} ${hasAnyValue ? VALUE_GREEN : EMPTY_WHITE} ${COL_WIDTH} px-2 py-2 align-top`}>
        <div className="space-y-2">
          {lines.map((line) => (
            <FieldBlock key={`${line.label}-${line.value}`} line={line} compact={lines.length > 3} />
          ))}
        </div>
      </td>
    )
  }

  const single = lines.length === 1 ? lines[0] : null
  if (single) {
    return (
      <td
        className={`${CELL_BORDER} ${single.value ? VALUE_GREEN : EMPTY_WHITE} ${COL_WIDTH} px-2 py-2 align-top`}
      >
        <p className="text-[11px] font-medium leading-snug text-black">{single.label}</p>
        <p className="mt-1 min-h-[1.25rem] text-xs font-semibold leading-snug text-[#1a1a1a]">
          {single.value || <span className="font-normal text-neutral-400">—</span>}
        </p>
      </td>
    )
  }

  return (
    <td className={`${CELL_BORDER} ${hasAnyValue ? VALUE_GREEN : EMPTY_WHITE} ${COL_WIDTH} px-2 py-2 align-top`}>
      {(lines.length ? lines : [{ label: cell.label_text, value: null }]).map((line) => (
        <FieldBlock key={`${line.label}-${line.value}`} line={line} compact />
      ))}
    </td>
  )
}

function FieldBlock({ line, compact = false }) {
  return (
    <div className={compact ? "mb-1 last:mb-0" : "mb-2 last:mb-0"}>
      <p className="text-[11px] font-medium leading-tight text-black">{line.label}</p>
      <p className="mt-0.5 min-h-[1rem] whitespace-normal break-words text-xs font-semibold text-[#1a1a1a]">
        {line.value || <span className="font-normal text-neutral-400">—</span>}
      </p>
    </div>
  )
}

function ConsistencyChecks({ checks }) {
  return (
    <div className="rounded-lg border border-neutral-800 bg-neutral-950 p-4">
      <h3 className="mb-3 text-sm font-bold uppercase tracking-wide text-neutral-400">
        Cross-document checks (optional)
      </h3>
      <ul className="space-y-2">
        {checks.map((check, index) => (
          <li
            key={index}
            className="flex flex-wrap items-baseline justify-between gap-2 border-b border-neutral-800 pb-2 text-sm last:border-0"
          >
            <span className="text-neutral-300">{check.description}</span>
            <StatusBadge status={check.status} />
            <span className="w-full text-xs text-neutral-500">
              {formatPair(check.left, check.right)}
            </span>
          </li>
        ))}
      </ul>
    </div>
  )
}

function formatPair(left, right) {
  const a = left == null ? "—" : deepPlainValue(left) ?? String(left)
  const b = right == null ? "—" : deepPlainValue(right) ?? String(right)
  return `${a} ↔ ${b}`
}

function StatusBadge({ status }) {
  const normalized = String(status || "").toLowerCase()
  const tone =
    normalized === "match" || normalized === "ok"
      ? "text-emerald-400 border-emerald-700"
      : normalized === "mismatch" || normalized === "fail"
        ? "text-rose-300 border-rose-700"
        : "text-amber-300 border-amber-700"
  return (
    <span className={`rounded border px-2 py-0.5 text-[10px] font-bold uppercase ${tone}`}>
      {status || "—"}
    </span>
  )
}
