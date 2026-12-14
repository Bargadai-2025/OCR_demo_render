import ComparisonTable from "./ComparisonTable.jsx"

export default function ExtendedComparisonView({ comparison, comparisonKycColumns }) {
  const rows = comparison || []
  const columns = comparisonKycColumns || []

  return (
    <section className="space-y-4">
      <p className="text-xs font-semibold uppercase tracking-wide text-neutral-400">
        Extended comparison — form vs Aadhaar &amp; PAN
      </p>
      <div className="overflow-hidden border border-neutral-800 bg-neutral-950">
        {rows.length ? (
          <ComparisonTable rows={rows} kycColumns={columns} />
        ) : (
          <p className="px-6 py-10 text-sm text-neutral-400">
            Upload at least one Aadhaar or PAN document to see extended comparisons.
          </p>
        )}
      </div>
    </section>
  )
}
