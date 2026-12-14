/** Build a validation_view-shaped payload when the API omits it (older runs / partial responses). */

function flatPageFields(fields) {
  const out = {}
  if (!fields || typeof fields !== "object") return out
  for (const [key, raw] of Object.entries(fields)) {
    if (raw && typeof raw === "object" && "value" in raw) {
      out[key] = raw.value
    } else {
      out[key] = raw
    }
  }
  return out
}

function individualsFromFormPages(form) {
  const people = []
  for (const page of form?.pages || []) {
    const number = page?.page
    if (typeof number === "number" && number <= 2) continue
    const fields = flatPageFields(page?.fields)
    if (!fields["Form Details"] && !fields.PAN && !fields.Aadhaar && !Array.isArray(fields.Directors)) continue
    if (Array.isArray(fields.Directors)) {
      for (const row of fields.Directors) {
        if (row && typeof row === "object") people.push(row)
      }
      continue
    }
    people.push({
      "Form Details": fields["Form Details"],
      PAN: fields.PAN,
      Aadhaar: fields.Aadhaar,
    })
  }
  return people
}

function mergedDocFields(doc) {
  const out = {}
  for (const page of doc?.pages || []) {
    Object.assign(out, flatPageFields(page.fields))
  }
  Object.assign(out, flatPageFields(doc?.fields))
  if (doc?.business_fields) Object.assign(out, flatPageFields(doc.business_fields))
  return out
}

export function buildValidationViewFromResult(result) {
  if (result?.validation_view?.documents?.length) {
    return result.validation_view
  }

  const documents = []

  if (result?.form) {
    const form = result.form
    const individuals =
      Array.isArray(form.individuals) && form.individuals.length
        ? form.individuals
        : individualsFromFormPages(form)
    documents.push({
      document: form.filename || "Onboarding form",
      type: "onboarding_form",
      pdf_pages: (form.pages || []).map((p) => p.page),
      pages: (form.pages || []).map((p) => ({
        page: p.page,
        fields: flatPageFields(p.fields),
      })),
      all_fields: mergedDocFields(form),
      entity_fields: form.entity_fields && Object.keys(form.entity_fields).length ? form.entity_fields : {},
      individuals,
      missing_entity: form.missing_entity || form.missing_entity_fields || [],
      missing_fields: form.missing_entity_fields || [],
    })
  }

  for (const doc of result?.kyc_documents || []) {
    const ruleType = doc.rule_document_type || doc.document_type || "attachment"
    const aoaOnly = ruleType === "aoa"
    const pageSource = aoaOnly
      ? doc.business_pages || []
      : doc.business_pages?.length
        ? doc.business_pages
        : doc.pages || []
    documents.push({
      document: doc.packet_label || doc.filename || ruleType,
      type: ruleType,
      pdf_pages: doc.packet_pages || (doc.pages || []).map((p) => p.page),
      pages: pageSource.map((p) => ({
        page: p.page,
        fields: flatPageFields(p.fields),
      })),
      all_fields: mergedDocFields(doc),
      missing_fields: doc.missing_expected_fields || [],
    })
  }

  return {
    how_to_read:
      "Each section is one document from this verification. Values are what OCR captured on each page.",
    documents,
    directors_summary: [],
    consistency_checks: result?.structured_onboarding?.data_consistency_checks || [],
  }
}

/** Rebuild validation_view from form/kyc after in-place field edits (admin corrections). */
export function refreshValidationViewFromSources(result) {
  if (!result || (!result.form && !(result.kyc_documents || []).length)) {
    return result
  }
  const prior = result.validation_view
  const rebuilt = buildValidationViewFromResult({ ...result, validation_view: undefined })
  result.validation_view = {
    ...rebuilt,
    how_to_read: prior?.how_to_read || rebuilt.how_to_read,
    customer_type: prior?.customer_type,
    form_template: prior?.form_template,
    directors_summary: prior?.directors_summary?.length ? prior.directors_summary : rebuilt.directors_summary,
    consistency_checks:
      result?.structured_onboarding?.data_consistency_checks || prior?.consistency_checks || rebuilt.consistency_checks,
  }
  return result
}
