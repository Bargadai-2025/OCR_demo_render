import ComparisonTable from "./ComparisonTable.jsx"
import { sourceTabLabel } from "../utils/display.js"

export default function DocumentViewer({ kycDocuments, comparison, comparisonKycColumns }) {
  const rows = comparison || []
  const documents = kycDocuments || []
  const kycColumns = comparisonKycColumns?.length
    ? comparisonKycColumns
    : documents.map((document, index) => ({
        source: document.document_type || `kyc-${index}`,
        label: sourceTabLabel(document.document_type) || `KYC ${index + 1}`,
      }))

  return (
    <section className="space-y-5">
      <p className="text-xs font-semibold uppercase tracking-wide text-neutral-400">
        Form vs {kycHeading(documents)}
      </p>

      <div className="max-w-full overflow-hidden border border-neutral-800 bg-neutral-950">
        {rows.length ? (
          <ComparisonTable rows={rows} kycColumns={kycColumns} />
        ) : (
          <p className="px-6 py-10 text-sm text-neutral-400">No comparable fields for this document.</p>
        )}
      </div>
    </section>
  )
}

function kycHeading(documents) {
  const labels = documents.map((document, index) => sourceTabLabel(document?.document_type) || `KYC ${index + 1}`)
  if (!labels.length) return "KYC"
  if (labels.length === 1) return labels[0]
  return `${labels.slice(0, -1).join(", ")} and ${labels[labels.length - 1]}`
}
