import greenTick from "../assets/green_tick.svg"

export default function KycScanner({ items, active, phase = "classify" }) {
  if (!active && !items.length) return null

  return (
    <section className="relative overflow-hidden rounded-lg border border-neutral-800 bg-neutral-950 px-5 py-4">
      {active ? <div className="scan-line" aria-hidden="true" /> : null}
      <p className="text-xs font-bold uppercase tracking-wide text-neutral-400">
        {active
          ? phase === "extract"
            ? "Extracting fields"
            : "Classifying document headers"
          : "Documents in PDF"}
      </p>
      <p className="mt-1 text-[11px] text-neutral-500">
        {active && phase === "classify"
          ? "Vision model reads each page title first. Green outline = detected; tick = OCR done."
          : "A green tick means field extraction finished for that section."}
      </p>
      {!items.length ? (
        <p className="mt-3 text-sm text-neutral-300">Reading the PDF…</p>
      ) : (
        <ul className="mt-3 space-y-2">
          {items.map((item) => (
            <li
              key={item.key ?? item.index}
              className="flex items-center justify-between gap-3 rounded-md border border-neutral-800 bg-black px-3 py-2.5"
            >
              <div className="min-w-0 flex-1">
                <span className="text-sm font-bold text-white">{item.name}</span>
                {item.pages?.length ? (
                  <span className="mt-0.5 block text-[10px] text-neutral-500">
                    Pages {formatPages(item.pages)}
                  </span>
                ) : null}
              </div>
              <StatusIcon done={item.done} found={item.found} active={active} />
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

function StatusIcon({ done, found, active }) {
  if (done) {
    return <img src={greenTick} alt="" className="h-5 w-5 shrink-0" title="Extracted" />
  }
  if (found) {
    return (
      <span
        className="inline-flex h-5 w-5 shrink-0 items-center justify-center rounded border border-[#24AA4D] bg-[#24AA4D]/15 text-[#24AA4D]"
        title="Identified in PDF"
        aria-label="Identified"
      >
        ✓
      </span>
    )
  }
  if (active) {
    return <span className="text-xs font-semibold text-neutral-500">{found ? "Reading…" : "Not in PDF"}</span>
  }
  return <span className="text-xs font-semibold text-neutral-500">Not in PDF</span>
}

function formatPages(pages) {
  if (pages.length <= 6) return pages.join(", ")
  return `${pages.slice(0, 5).join(", ")}… (${pages.length} pages)`
}
