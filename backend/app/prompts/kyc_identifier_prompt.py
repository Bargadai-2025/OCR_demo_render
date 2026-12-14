AADHAAR_NUMBER_PROMPT = """This crop is from an Aadhaar card. Read ONLY the labelled 12-digit Aadhaar / UID number.

The Aadhaar number:
- Has exactly 12 digits (often shown as four groups: 1234 5678 9012)
- May be partially masked (e.g. XXXX XXXX 1234)
- Is NOT the 16-digit Virtual ID (VID)
- Is NOT the enrollment number (EID)

Ignore completely:
- Any 16-digit Virtual ID (VID) line
- Enrollment ID / EID
- QR codes, barcodes, phone numbers, dates

Read the digits beside the Aadhaar / UID label only. Do not truncate VID to 12 digits.

Re-read every digit. Distinguish O/0, I/1, S/5, B/8.

If the true 12-digit Aadhaar is not clearly readable, return null.

Return ONLY valid JSON:

{
  "document_type": "aadhaar",
  "fields": {
    "aadhaar_number": {
      "value": "string or null",
      "semantic_field": "aadhaar"
    }
  }
}
"""

PAN_NUMBER_PROMPT = """Read ONLY the 10-character Permanent Account Number (PAN) printed on this PAN card.

Format: five letters, four digits, one letter (example shape AAAAA9999A).

Do not return name, date of birth, or father's name.

Re-read every character. Distinguish O/0, I/1, S/5, B/8.

If PAN is not clearly readable, return null.

Return ONLY valid JSON:

{
  "document_type": "pan_card",
  "fields": {
    "pan_number": {
      "value": "string or null",
      "semantic_field": "pan"
    }
  }
}
"""
