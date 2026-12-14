JSON_CORRECTION_PROMPT = """Your previous answer was not valid JSON or was cut off.

Return ONLY one valid JSON object for document extraction. No markdown fences, no comments, no text before or after.

Rules:
- Every semantic_field and every value must be a JSON string or null (use "unknown", never bare unknown).
- Checkbox ticks: use "checked" or "unchecked" as quoted strings, never bare checked.
- Use null for missing values.
- Prefer clearly visible filled fields; omit boilerplate and unreadable fields instead of long null lists.
- Keep the JSON complete and closed.

Use this shape:

{{
  "document_type": "string",
  "fields": {{
    "field_name": {{
      "value": "string or null",
      "semantic_field": "string or unknown"
    }}
  }}
}}

Previous invalid or truncated output (fix and complete):
{failed_excerpt}
"""
