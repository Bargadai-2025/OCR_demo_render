import { guessDocumentLabel } from "../utils/display.js"

export default function ProcessingStatus({ documents, active }) {
  if (!active || !documents.length) return null

  return (
    <section className="rounded-xl border border-neutral-800 bg-neutral-950 px-6 py-5">
      <div className="flex flex-wrap items-baseline justify-between gap-3 border-b border-neutral-800 pb-4">
        <h2 className="text-sm font-bold text-white">Verification in progress</h2>
        <p className="text-xs text-neutral-400"></p>
      </div>
      <ul className="mt-5 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {documents.map((document) => (
          <li key={document.key} className="rounded-xl border border-neutral-800 bg-black px-5 py-4">
            <p className="text-sm font-bold text-white">
              {document.role === "form" ? "Form" : guessDocumentLabel(document.filename)}
            </p>
            <ul className="mt-3 space-y-2.5 text-sm">
              {stepsFor(document).map((step) => (
                <li key={step.label} className="flex items-center gap-2.5">
                  <Mark state={step.state} />
                  <span className={step.state === "pending" ? "text-neutral-500" : "text-neutral-100"}>{step.label}</span>
                </li>
              ))}
            </ul>
          </li>
        ))}
      </ul>
    </section>
  )
}

function stepsFor(document) {
  const steps = [{ label: "Uploaded", state: document.uploaded || "done" }]
  if (document.extracted === "done") {
    steps.push({ label: "OCR completed", state: "done" })
    steps.push({ label: "Fields extracted", state: "done" })
    return steps
  }
  if (document.ocr === "active") {
    steps.push({ label: "Reading document", state: "active" })
    return steps
  }
  steps.push({ label: "Waiting", state: "pending" })
  return steps
}

function Mark({ state }) {
  if (state === "done") {
    return <span className="text-xs font-bold text-[#24AA4D]">✓</span>
  }
  if (state === "active") {
    return <span className="inline-block h-2.5 w-2.5 animate-pulse rounded-full bg-amber-400" />
  }
  return <span className="inline-block h-2.5 w-2.5 rounded-full border border-neutral-600 bg-black" />
}
