NAME_FALLBACK_PROMPT = """Read only the applicant or account holder's own name from this bank form.

The name may be handwritten and split into title, first name, middle name, and last name.

Do not use the father's name, mother's name, spouse name, nominee name, branch name, bank name, or firm name.

Do not guess. If a component is not visible or not readable, return null for that component. Do not invent missing parts.

Return ONLY this JSON:

{
  "document_type": "string",
  "fields": {
    "title": {"value": "string or null", "semantic_field": "applicant_title"},
    "first_name": {"value": "string or null", "semantic_field": "applicant_first_name"},
    "middle_name": {"value": "string or null", "semantic_field": "applicant_middle_name"},
    "last_name": {"value": "string or null", "semantic_field": "applicant_last_name"}
  }
}
"""
