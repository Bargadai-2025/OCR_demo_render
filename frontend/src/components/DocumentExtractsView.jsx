import CrossDataConsistencyGrid from "./CrossDataConsistencyGrid.jsx"
import { ValidationCards } from "./StructuredOnboardingView.jsx"
import { buildValidationViewFromResult } from "../utils/validationViewFallback.js"

export default function DocumentExtractsView({ result }) {
  const validationView = buildValidationViewFromResult(result)

  if (!validationView.documents?.length) {
    return (
      <section className="rounded-lg border border-neutral-800 bg-neutral-950 px-4 py-10 text-sm text-neutral-400">
        No extracted documents to show. Run verification on a PDF packet first.
      </section>
    )
  }

  return (
    <section className="space-y-8">
      <ValidationCards view={validationView} />
      <CrossDataConsistencyGrid
        validationView={validationView}
        structured={result.structured_onboarding}
        showPageCards={false}
      />
    </section>
  )
}
