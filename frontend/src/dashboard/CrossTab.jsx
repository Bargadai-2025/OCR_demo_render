import CrossDataConsistencyGrid from "../components/CrossDataConsistencyGrid.jsx"
import { displayValue, fieldLabel, sourceTabLabel } from "../utils/display.js"
import { checkLabel, docLabel, resolveDocKey } from "./model.js"
import { Badge } from "./ui.jsx"

const FAILED = new Set(["NOT_MATCHED", "UNABLE_TO_READ"])

export default function CrossTab({ app, derived }) {
  const result = app.result
  if (!result) {
    return (
      <div className="box mu">
        {app.extract
          ? "Cross-document checks need a PDF packet or a form with separate KYC documents. A single image only extracts fields."
          : "Run verification to compare the onboarding form with the attached documents."}
      </div>
    )
  }

  const checks = (result.structured_onboarding?.data_consistency_checks || []).filter((check) => check.status !== "MISSING_FIELD")

  return (
    <>
      <div className="box">
        <div className="row" style={{ justifyContent: "space-between", marginBottom: 8 }}>
          <h3 style={{ margin: 0 }}>Cross Data Consistency matrix</h3>
          <span className="sm">
            Overall result: <Badge status={result.overall_status} />
          </span>
        </div>
        <CrossDataConsistencyGrid
          validationView={derived?.view}
          structured={result.structured_onboarding}
          showPageCards={false}
          showChecks={false}
        />
      </div>

      <div className="box">
        <h3>Cross-document consistency checks</h3>
        {checks.length ? (
          <div className="tw">
            <table className="dt">
              <thead>
                <tr>
                  <th>Check</th>
                  <th>Compared</th>
                  <th>Value 1</th>
                  <th>Value 2</th>
                  <th>Score</th>
                  <th>Result</th>
                </tr>
              </thead>
              <tbody>
                {checks.map((check, index) => (
                  <tr key={index} className={check.status === "NOT_MATCHED" ? "bad" : ""}>
                    <td>{checkLabel(check.description)}</td>
                    <td>
                      {sourceText(check.left_source)} vs {sourceText(check.right_source)}
                    </td>
                    <td className="wrap">{displayValue(check.left_value)}</td>
                    <td className="wrap">{displayValue(check.right_value)}</td>
                    <td>{check.match_score == null ? "—" : `${check.match_score}%`}</td>
                    <td>
                      <Badge status={check.status} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="mu sm">No cross-document checks were produced for this upload.</p>
        )}
      </div>

      {result.kyc_conflicts?.length ? (
        <div className="box">
          <h3>KYC documents that disagree</h3>
          <div className="tw">
            <table className="dt">
              <thead>
                <tr>
                  <th>Field</th>
                  <th>Document</th>
                  <th>Values</th>
                </tr>
              </thead>
              <tbody>
                {result.kyc_conflicts.flatMap((conflict) =>
                  (conflict.sources || []).map((source, index) => (
                    <tr key={`${conflict.field}-${index}`} className="bad">
                      <td>{index === 0 ? fieldLabel(conflict.canonical_field || conflict.field) : ""}</td>
                      <td>{sourceTabLabel(source.source_document || source.document_type)}</td>
                      <td className="wrap">{displayValue(source.values)}</td>
                    </tr>
                  )),
                )}
              </tbody>
            </table>
          </div>
        </div>
      ) : null}

      {result.extended_comparison?.length ? (
        <div className="box">
          <h3>Extended comparison – additional form fields</h3>
          <ComparisonRows
            rows={result.extended_comparison}
            columns={
              result.extended_comparison_kyc_columns?.length
                ? result.extended_comparison_kyc_columns
                : [{ source: "kyc", label: "Document value" }]
            }
          />
        </div>
      ) : null}
    </>
  )
}

function sourceText(source) {
  if (!source) return "—"
  const key = resolveDocKey(source)
  return key ? docLabel(key) : sourceTabLabel(source)
}

function ComparisonRows({ rows, columns }) {
  if (!rows.length) return <p className="mu sm">No comparable fields were found between the form and the KYC documents.</p>
  const wide = rows.some((row) => row.kyc_cells && Object.keys(row.kyc_cells).length)
  const shown = wide ? columns : [{ source: "kyc", label: "Document value" }]
  return (
    <div className="tw">
      <table className="dt">
        <thead>
          <tr>
            <th>Field</th>
            <th>Form value</th>
            {shown.map((column) => (
              <th key={column.source}>{column.label || sourceTabLabel(column.source)}</th>
            ))}
            <th>Match</th>
            <th>Result</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => {
            const values = wide
              ? shown.map((column) => row.kyc_cells?.[column.source]?.value)
              : [row.kyc_conflict ? row.kyc_values : row.kyc_value]
            const differing =
              row.status === "MATCHED"
                ? values.filter((value) => value != null && normalize(value) !== normalize(row.form_value))
                : []
            const variation = differing.length
              ? differing.every((value) => loose(value) === loose(row.form_value))
                ? "Formatting variation (accepted)"
                : "Matched (similar values)"
              : null
            const failed = FAILED.has(row.status)
            return (
              <tr key={`${row.canonical_field || row.field}-${row.source_document || ""}`} className={failed ? "bad" : ""}>
                <td>{row.display_name || fieldLabel(row.canonical_field || row.field)}</td>
                <td className="wrap">{displayValue(row.form_value)}</td>
                {values.map((value, index) => (
                  <td key={index} className="wrap">
                    {displayValue(value)}
                  </td>
                ))}
                <td>{row.match_summary || (row.match_confidence == null ? "—" : `${row.match_confidence}%`)}</td>
                <td>
                  {variation ? <Badge status="MATCHED">{variation}</Badge> : <Badge status={row.status} />}
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

function normalize(value) {
  return displayValue(value).trim()
}

function loose(value) {
  return displayValue(value)
    .toLowerCase()
    .replace(/private/g, "pvt")
    .replace(/limited/g, "ltd")
    .replace(/[^a-z0-9]/g, "")
}
