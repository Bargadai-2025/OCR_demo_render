"""COI-owned classification rules: aliases, normalized-key matches, and title recovery."""

from __future__ import annotations

COI_RULE_KEY = "coi"

# Model / OCR document_type strings that mean COI.
COI_ALIASES: dict[str, str] = {
    "certificate_of_incorporation": COI_RULE_KEY,
    "incorporation_certificate": COI_RULE_KEY,
    "e_coi": COI_RULE_KEY,
    "ecoi": COI_RULE_KEY,
    "e_certificate_of_incorporation": COI_RULE_KEY,
}

COI_TITLE_HINTS = (
    "certificate of incorporation",
    "incorporation certificate",
    "e-coi",
    "ecoi",
)


def normalize_coi_key(key: str) -> str | None:
    """Return ``coi`` when a normalized classifier key is a COI alias or phrase."""
    text = (key or "").strip().lower()
    if not text:
        return None
    if text in COI_ALIASES:
        return COI_ALIASES[text]
    if "certificate" in text and "incorporation" in text:
        return COI_RULE_KEY
    if text.startswith("e_coi") or text.startswith("ecoi"):
        return COI_RULE_KEY
    return None


def rule_key_from_coi_title(title: str | None) -> str | None:
    """Recover ``coi`` from a visible page title (e-COI / Certificate of Incorporation).

    Returns None when the title is empty or clearly a GST registration header so the
    shared classifier can leave the model type alone.
    """
    blob = (title or "").strip().lower()
    if not blob:
        return None
    compact = blob.replace("-", " ")
    if ("goods" in compact and "service" in compact and "tax" in compact) or "gst reg" in compact:
        return None
    if "e-coi" in blob or "ecoi" in blob.replace(" ", ""):
        return COI_RULE_KEY
    if "certificate" in compact and "incorporation" in compact:
        return COI_RULE_KEY
    return None
