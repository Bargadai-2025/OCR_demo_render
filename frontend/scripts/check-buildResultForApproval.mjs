import { buildResultForApproval, lookupCorrection } from "../src/dashboard/model.js"

const app = {
  result: {
    session_id: "sess-1",
    form: {
      filename: "form.pdf",
      pages: [{ page: 1, fields: { CIN: { value: "L11111MH2010PLC000001", raw_value: "L11111MH2010PLC000001" } } }],
      fields: { CIN: { value: "L11111MH2010PLC000001", raw_value: "L11111MH2010PLC000001" } },
    },
    kyc_documents: [],
    validation_view: {
      documents: [
        {
          document: "form.pdf",
          type: "onboarding_form",
          pdf_pages: [1],
          pages: [{ page: 1, fields: { CIN: "L11111MH2010PLC000001" } }],
          all_fields: { CIN: "L11111MH2010PLC000001" },
        },
      ],
    },
  },
  review: {
    corrections: {
      "0::CIN": { original: "L11111MH2010PLC000001", value: "L22222MH2010PLC000002", by: "admin", at: "2026-01-01" },
    },
  },
}

const out = buildResultForApproval(app)
const formCin = out.form.fields.CIN.value
const viewCin = out.validation_view.documents[0].all_fields.CIN
const audit = out.admin_field_corrections?.[0]

if (formCin !== "L22222MH2010PLC000002") {
  console.error("FAIL form CIN", formCin)
  process.exit(1)
}
if (viewCin !== "L22222MH2010PLC000002") {
  console.error("FAIL view CIN", viewCin)
  process.exit(1)
}
if (audit?.original !== "L11111MH2010PLC000001" || audit?.value !== "L22222MH2010PLC000002") {
  console.error("FAIL audit", audit)
  process.exit(1)
}
if (!lookupCorrection(app.review.corrections, 0, "CIN")) {
  console.error("FAIL lookupCorrection")
  process.exit(1)
}
console.log("OK buildResultForApproval")