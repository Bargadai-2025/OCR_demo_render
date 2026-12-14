import { useEffect, useState } from "react"

import FieldRegionOverlay from "./FieldRegionOverlay.jsx"

export default function DocumentPreviewModal({ open, title, filename, pages, onClose }) {
  const [pageIndex, setPageIndex] = useState(0)

  const safePages = pages?.length ? pages : []
  const page = safePages[Math.min(pageIndex, Math.max(safePages.length - 1, 0))]

  useEffect(() => {
    if (open) setPageIndex(0)
  }, [open, filename])

  useEffect(() => {
    if (!open) return undefined
    function onKeyDown(event) {
      if (event.key === "Escape") onClose()
    }
    window.addEventListener("keydown", onKeyDown)
    return () => window.removeEventListener("keydown", onKeyDown)
  }, [open, onClose])

  if (!open) return null

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/85 p-4"
      role="dialog"
      aria-modal="true"
      aria-label={title || "Document preview"}
      onClick={onClose}
    >
      <div
        className="flex max-h-[92vh] w-full max-w-4xl flex-col overflow-hidden rounded-xl border border-neutral-700 bg-neutral-950 shadow-xl"
        onClick={(event) => event.stopPropagation()}
      >
        <header className="flex shrink-0 items-center justify-between gap-3 border-b border-neutral-800 px-4 py-3">
          <div className="min-w-0">
            <p className="text-xs font-bold uppercase tracking-wide text-[#24AA4D]">{title}</p>
            <p className="truncate text-sm text-neutral-100">{filename || "—"}</p>
          </div>
          <button
            type="button"
            className="ml-2 rounded-lg px-2 py-1 text-sm text-neutral-400 hover:bg-neutral-800 hover:text-white"
            onClick={onClose}
            aria-label="Close preview"
          >
            ✕
          </button>
        </header>

        {safePages.length > 1 ? (
          <div className="flex shrink-0 flex-wrap gap-1 border-b border-neutral-800 px-4 py-2">
            {safePages.map((item, index) => (
              <button
                key={`${item.page ?? index}-${index}`}
                type="button"
                className={`rounded px-2.5 py-1 text-xs font-bold ${
                  index === pageIndex ? "bg-[#24AA4D] text-white" : "bg-neutral-800 text-neutral-300"
                }`}
                onClick={() => setPageIndex(index)}
              >
                Page {item.page ?? index + 1}
              </button>
            ))}
          </div>
        ) : null}

        <div className="min-h-0 flex-1 overflow-auto bg-black p-4">
          {!page?.url ? (
            <p className="py-16 text-center text-sm text-neutral-500">No preview available for this file.</p>
          ) : page.isPdf ? (
            <iframe
              key={`${String(page.url).split("#")[0]}-${page.page || 1}`}
              title={filename}
              src={`${String(page.url).split("#")[0]}#page=${page.page || 1}&navpanes=0&toolbar=0&statusbar=0&messages=0&scrollbar=0&view=Fit`}
              className="h-[70vh] w-full rounded border border-neutral-800 bg-white"
            />
          ) : (
            <div className="flex min-h-[50vh] items-center justify-center">
              <div className="relative inline-block">
                <img src={page.url} alt="" className="max-w-full" draggable={false} />
                <FieldRegionOverlay overlays={page.field_overlays} />
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
