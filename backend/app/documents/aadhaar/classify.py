"""Aadhaar-owned classification rules: aliases, normalized-key matches, and title recovery."""

from __future__ import annotations

AADHAAR_RULE_KEY = "aadhaar"

# Model / OCR document_type strings that mean Aadhaar.
AADHAAR_ALIASES: dict[str, str] = {
    "aadhaar": AADHAAR_RULE_KEY,
    "aadhar": AADHAAR_RULE_KEY,
    "aadhaar_card": AADHAAR_RULE_KEY,
    "aadhar_card": AADHAAR_RULE_KEY,
    "uidai": AADHAAR_RULE_KEY,
    "unique_identification_authority": AADHAAR_RULE_KEY,
    "unique_identification_authority_of_india": AADHAAR_RULE_KEY,
}

AADHAAR_TITLE_HINTS = (
    "aadhaar",
    "aadhar",
    "uidai",
    "unique identification authority",
)


def normalize_aadhaar_key(key: str) -> str | None:
    """Return ``aadhaar`` when a normalized classifier key is an Aadhaar alias or phrase."""
    text = (key or "").strip().lower()
    if not text:
        return None
    if text in AADHAAR_ALIASES:
        return AADHAAR_ALIASES[text]
    if "aadhaar" in text or "aadhar" in text:
        return AADHAAR_RULE_KEY
    if "uidai" in text:
        return AADHAAR_RULE_KEY
    if "unique" in text and "identification" in text:
        return AADHAAR_RULE_KEY
    return None


def rule_key_from_aadhaar_title(title: str | None) -> str | None:
    """Recover ``aadhaar`` from a visible page title (Aadhaar / UIDAI).

    Returns None when the title is empty or clearly a GST registration header so the
    shared classifier can leave the model type alone.
    """
    blob = (title or "").strip().lower()
    if not blob:
        return None
    compact = blob.replace("-", " ")
    if ("goods" in compact and "service" in compact and "tax" in compact) or "gst reg" in compact:
        return None
    if "aadhaar" in compact or "aadhar" in compact:
        return AADHAAR_RULE_KEY
    if "uidai" in compact:
        return AADHAAR_RULE_KEY
    if "unique identification" in compact:
        return AADHAAR_RULE_KEY
    return None
