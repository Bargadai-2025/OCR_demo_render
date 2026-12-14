"""PAN-owned classification rules: aliases, normalized-key matches, and title recovery."""

from __future__ import annotations

PAN_RULE_KEY = "pan"

# Model / OCR document_type strings that mean PAN card.
PAN_ALIASES: dict[str, str] = {
    "pan": PAN_RULE_KEY,
    "pancard": PAN_RULE_KEY,
    "pan_card": PAN_RULE_KEY,
    "permanent_account_number": PAN_RULE_KEY,
    "permanent_account_number_card": PAN_RULE_KEY,
    "income_tax_pan": PAN_RULE_KEY,
}

PAN_TITLE_HINTS = (
    "permanent account number",
    "income tax department",
    "pan card",
    "pancard",
)


def normalize_pan_key(key: str) -> str | None:
    """Return ``pan`` when a normalized classifier key is a PAN alias or phrase."""
    text = (key or "").strip().lower()
    if not text:
        return None
    if text in PAN_ALIASES:
        return PAN_ALIASES[text]
    if "pan" in text and "card" in text:
        return PAN_RULE_KEY
    if "permanent" in text and "account" in text:
        return PAN_RULE_KEY
    return None


def rule_key_from_pan_title(title: str | None) -> str | None:
    """Recover ``pan`` from a visible page title (PAN card / Permanent Account Number).

    Returns None when the title is empty or clearly a GST registration header so the
    shared classifier can leave the model type alone. Avoids bare ``pan`` tokens that
    appear in subscriber DIN/PAN/Passport column headers.
    """
    blob = (title or "").strip().lower()
    if not blob:
        return None
    compact = blob.replace("-", " ")
    if ("goods" in compact and "service" in compact and "tax" in compact) or "gst reg" in compact:
        return None
    # Subscriber / director tables often list DIN/PAN/Passport — not a PAN card.
    if "din" in compact and "pan" in compact:
        return None
    if "passport" in compact and "pan" in compact and "card" not in compact:
        return None
    if "permanent account" in compact or "pancard" in compact.replace(" ", ""):
        return PAN_RULE_KEY
    if "pan card" in compact:
        return PAN_RULE_KEY
    if "income tax department" in compact and "pan" in compact:
        return PAN_RULE_KEY
    tokens = set(compact.replace("/", " ").split())
    if "pancard" in tokens:
        return PAN_RULE_KEY
    return None
