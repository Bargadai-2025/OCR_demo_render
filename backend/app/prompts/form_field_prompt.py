"""Short second-pass prompts for form pages. These are not used for PAN cards."""

FORM_PAN_PROMPT = """This image is one page of a filled form, not a PAN card.

Read ONLY the customer's Permanent Account Number (PAN) if it is clearly filled in.
Format: five letters, four digits, one letter (shape AAAAA9999A).

Ignore instructions, sample numbers, and other IDs.
Do not guess or complete a partial number.
If no PAN is clearly readable on this page, return null.

Return ONLY valid JSON:

{
  "document_type": "form",
  "fields": {
    "pan_number": {"value": "string or null", "semantic_field": "pan"}
  }
}
"""

FORM_GENDER_PROMPT = """This image is one page of a filled form.

Read ONLY the gender or sex selection.
Return "Female" or "Male" only when that option is clearly selected.
If neither option is selected, both are selected, or the mark is unclear, return null.

Do not infer gender from the person's name or title.
Do not default to Male.

Return ONLY valid JSON:

{
  "document_type": "form",
  "fields": {
    "gender": {"value": "Female, Male, or null", "semantic_field": "gender"}
  }
}
"""


def build_form_handwriting_field_prompt(field_id: str, label: str, kind: str) -> str:
    """Short crop prompt for one onboarding-form handwriting field."""
    hints = {
        "pan": "Read the handwritten PAN only. Shape AAAAA9999A. Never return Yes/No.",
        "phone": "Read the handwritten mobile/phone digits only. Never return Yes/No.",
        "email": "Read the handwritten email only. It must contain @. Never return Yes/No.",
        "name": (
            "Read the handwritten name from the character boxes left-to-right, "
            "row by row. Skip empty boxes. Never return Yes/No."
        ),
        "address": "Read the full handwritten address in this crop, every visible line through PIN if present.",
        "text": (
            "Read only the handwritten alphanumeric value in the character boxes "
            "(e.g. CIN/LLPIN). Ignore printed labels. Never return Yes/No."
        ),
        "date": (
            "Read the handwritten date digits from the boxes left-to-right "
            "(usually DDMMYYYY). Digits only. Never return Yes/No."
        ),
    }
    hint = hints.get(kind, hints["text"])
    return f"""This image is a cropped value box from a filled account-opening form.

Field: {label} (field_id={field_id})
{hint}
Prefer ink handwriting over printed text. If blank or unreadable, return null. Do not invent.

Return ONLY valid JSON:

{{
  "document_type": "form",
  "fields": {{
    "{field_id}": {{"value": "string or null", "semantic_field": "{field_id}"}}
  }}
}}
"""


def build_form_resolve_prompt(
    field_id: str,
    label: str,
    kind: str,
    reading_a: str | None,
    reading_b: str | None,
) -> str:
    """Third-pass prompt when two readings disagree — never invent."""
    hints = {
        "pan": "PAN shape AAAAA9999A only.",
        "phone": "Digits only for mobile/phone.",
        "email": "Must contain @ and a domain.",
        "name": "Person or entity name ink only from character boxes.",
        "address": "Full address through PIN if visible.",
        "text": "Exact alphanumeric value (CIN/LLPIN) from character boxes.",
        "date": "Date digits only, usually DDMMYYYY.",
    }
    hint = hints.get(kind, hints["text"])
    return f"""This image is a high-resolution crop of one form field.

Field: {label} (field_id={field_id})
Two earlier readings disagreed:
- reading_a: {reading_a!r}
- reading_b: {reading_b!r}

Re-inspect ONLY the handwritten ink in this crop.
{hint}
Return the value only when it is clearly readable.
If the ink is unclear, ambiguous, or blank, return null.
Never guess. Never invent. Never pick a candidate unless the crop clearly shows it.

Return ONLY valid JSON:

{{
  "document_type": "form",
  "fields": {{
    "{field_id}": {{"value": "string or null", "semantic_field": "{field_id}"}}
  }}
}}
"""


def build_form_char_cell_prompt(kind: str, index: int, total: int) -> str:
    """Single boxed character from an onboarding-form comb cell."""
    if kind == "pan":
        if index < 5 or index == 9:
            expect = "one English letter A-Z"
        else:
            expect = "one digit 0-9"
    elif kind in {"phone", "date"}:
        expect = "one digit 0-9"
    elif kind == "name":
        expect = "one letter, digit, or punctuation character (& . , - /) — or null if empty"
    else:
        # CIN / other alphanumeric boxed IDs
        expect = "one English letter A-Z or digit 0-9"
    return f"""This image is ONE character box from a filled account-opening form ({index + 1} of {total}).

Read ONLY the handwritten or ink character in the box.
Return {expect}.
If the box is empty or unreadable, return null.
Do not return more than one character. Do not invent.

Return ONLY valid JSON:

{{
  "document_type": "form",
  "fields": {{
    "char": {{"value": "single character or null", "semantic_field": "char"}}
  }}
}}
"""
