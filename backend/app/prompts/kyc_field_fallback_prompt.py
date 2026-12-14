KYC_DEMOGRAPHICS_PROMPT = """Read the holder's name and date of birth from this identity document image crop.

Return the person's own name (not father, mother, spouse, or organisation name).
Return date of birth in the format shown on the document.

Do not guess. Return null for anything not clearly readable.

Return ONLY valid JSON:

{
  "document_type": "identity_document",
  "fields": {
    "name": {"value": "string or null", "semantic_field": "account_holder_name"},
    "date_of_birth": {"value": "string or null", "semantic_field": "date_of_birth"}
  }
}
"""

DRIVING_LICENCE_NUMBER_PROMPT = """Read ONLY the driving licence number from this driving licence image crop.

Do not return name, address, or dates.

Do not guess. Return null if the licence number is not clearly readable.

Return ONLY valid JSON:

{
  "document_type": "driving_licence",
  "fields": {
    "dl_number": {"value": "string or null", "semantic_field": "driving_licence_number"}
  }
}
"""

PASSPORT_NUMBER_PROMPT = """Read ONLY the passport number from this passport image crop.

Do not return name, nationality, or dates.

Do not guess. Return null if the passport number is not clearly readable.

Return ONLY valid JSON:

{
  "document_type": "passport",
  "fields": {
    "passport_number": {"value": "string or null", "semantic_field": "passport_number"}
  }
}
"""
