import { useState } from "react"
import { deepPlainValue } from "../utils/display"

function CopyIcon({ className }) {
  return (
    <svg
      className={className}
      xmlns="http://www.w3.org/2000/svg"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
    >
      <rect width="14" height="14" x="8" y="8" rx="2" ry="2" />
      <path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2" />
    </svg>
  )
}

function CheckIcon({ className }) {
  return (
    <svg
      className={className}
      xmlns="http://www.w3.org/2000/svg"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
    >
      <path d="M20 6 9 17l-5-5" />
    </svg>
  )
}

export default function StructuredOnboardingView({ data, raw = null }) {
  const [copied, setCopied] = useState(false)
  const [showTechnical, setShowTechnical] = useState(false)

  if (!data) {
    return (
      <section className="rounded-lg border border-neutral-800 bg-neutral-950 px-4 py-10 text-sm text-neutral-400">
        Structured onboarding data is not available for this result.
      </section>
    )
  }

  const isValidationView = Array.isArray(data.documents)
  const text = safeStringify(showTechnical && raw ? raw : data)

  async function handleCopy() {
    try {
      await navigator.clipboard.writeText(text)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 2000)
    } catch {
      const area = document.createElement("textarea")
      area.value = text
      area.style.position = "fixed"
      area.style.left = "-9999px"
      document.body.appendChild(area)
      area.select()
      document.execCommand("copy")
      document.body.removeChild(area)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 2000)
    }
  }

  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm font-semibold uppercase tracking-wide text-neutral-400">
          {isValidationView ? "Validation summary (page-wise)" : "Entity, directors & business documents"}
        </p>
        {raw ? (
          <button
            type="button"
            onClick={() => setShowTechnical((value) => !value)}
            className="rounded-md border border-neutral-700 px-3 py-1 text-xs font-semibold text-neutral-300 hover:border-neutral-500"
          >
            {showTechnical ? "Show simple view" : "Show technical JSON"}
          </button>
        ) : null}
      </div>

      {isValidationView && !showTechnical ? <ValidationCards view={data} /> : null}

      <div className="relative overflow-hidden rounded-lg border border-neutral-800 bg-neutral-950">
        <button
          type="button"
          onClick={handleCopy}
          title={copied ? "Copied" : "Copy JSON"}
          aria-label={copied ? "JSON copied to clipboard" : "Copy entire JSON"}
          className="absolute right-3 top-3 z-10 flex h-9 w-9 items-center justify-center rounded-md border border-neutral-700 bg-neutral-900 text-neutral-300 transition hover:border-neutral-500 hover:bg-neutral-800 hover:text-white focus:outline-none focus-visible:ring-2 focus-visible:ring-neutral-500"
        >
          {copied ? <CheckIcon className="h-5 w-5 text-emerald-400" /> : <CopyIcon className="h-5 w-5" />}
        </button>
        <pre className="max-h-[70vh] overflow-auto p-5 pr-14 text-left font-mono text-base leading-7 text-neutral-100 sm:text-lg sm:leading-8">
          {text}
        </pre>
      </div>
    </section>
  )
}

export function ValidationCards({ view }) {
  return (
    <div className="space-y-4">
      {view.how_to_read ? (
        <p className="rounded-lg border border-neutral-800 bg-neutral-950 px-4 py-3 text-sm text-neutral-300">
          {view.how_to_read}
        </p>
      ) : null}
      {(view.documents || []).map((doc) => (
        <article key={`${doc.type}-${doc.document}`} className="rounded-lg border border-neutral-800 bg-black p-4">
          <header className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
            <h3 className="text-base font-bold text-white">{doc.document}</h3>
            <span className="text-xs text-neutral-500">PDF pages {formatPages(doc.pdf_pages)}</span>
          </header>
          {(doc.pages || []).map((page) => (
            <div key={page.page} className="mb-4 last:mb-0 rounded-md border border-neutral-800 bg-neutral-950 p-3">
              <p className="mb-2 text-xs font-bold uppercase tracking-wide text-[#24AA4D]">Page {page.page}</p>
              <FieldList fields={page.fields} />
            </div>
          ))}
          {doc.missing_fields?.length ? (
            <p className="mt-2 text-xs text-amber-300">Missing: {doc.missing_fields.join(", ")}</p>
          ) : null}
        </article>
      ))}
    </div>
  )
}

function FieldList({ fields }) {
  if (!fields || !Object.keys(fields).length) {
    return <p className="text-sm text-neutral-500">No fields on this page.</p>
  }
  return (
    <dl className="space-y-2">
      {Object.entries(fields).map(([label, value]) => (
        <FormRow key={label} label={label} value={value} />
      ))}
    </dl>
  )
}

function FormRow({ label, value }) {
  if (Array.isArray(value)) {
    return (
      <div>
        <dt className="text-xs font-semibold text-neutral-400">{label}</dt>
        <dd className="mt-1 space-y-2">
          {value.map((row, index) => (
            <div key={index} className="rounded border border-neutral-800 bg-black p-2 text-sm text-white">
              {typeof row === "object" && row !== null ? <NestedFields row={row} /> : displayValue(row)}
            </div>
          ))}
        </dd>
      </div>
    )
  }
  if (typeof value === "object" && value !== null) {
    return (
      <div>
        <dt className="text-xs font-semibold text-neutral-400">{label}</dt>
        <dd className="mt-1 text-sm text-white">
          <NestedFields row={value} />
        </dd>
      </div>
    )
  }
  return (
    <div>
      <dt className="text-xs font-semibold text-neutral-400">{label}</dt>
      <dd className="text-sm text-white">{displayValue(value)}</dd>
    </div>
  )
}

function NestedFields({ row }) {
  if (!row || typeof row !== "object") {
    return <span className="text-sm text-neutral-500">—</span>
  }
  return (
    <span className="block space-y-1">
      {Object.entries(row).map(([key, val]) => (
        <span key={key} className="block">
          <span className="text-neutral-400">{key}: </span>
          {val == null ? "—" : deepPlainValue(val) ?? "—"}
        </span>
      ))}
    </span>
  )
}

function formatPages(pages) {
  if (!pages?.length) return "—"
  if (pages.length <= 8) return pages.join(", ")
  return `${pages.slice(0, 6).join(", ")}…`
}

function displayValue(value) {
  if (value == null || value === "") return "—"
  if (typeof value === "object") {
    try {
      return JSON.stringify(value)
    } catch {
      return "—"
    }
  }
  return String(value)
}

function safeStringify(value) {
  try {
    return JSON.stringify(value, jsonReplacer, 2)
  } catch {
    return JSON.stringify({ error: "Could not display this result as JSON." }, null, 2)
  }
}

function jsonReplacer(_key, val) {
  if (typeof val === "bigint") return val.toString()
  return val
}
