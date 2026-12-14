"""MOA-owned classification rules: aliases, normalized-key matches, and title recovery."""

from __future__ import annotations

MOA_RULE_KEY = "moa"

# Model / OCR document_type strings that mean MOA.
MOA_ALIASES: dict[str, str] = {
    "memorandum_of_association": MOA_RULE_KEY,
    "e_moa": MOA_RULE_KEY,
    "emoa": MOA_RULE_KEY,
    "e_memorandum_of_association": MOA_RULE_KEY,
}

MOA_TITLE_HINTS = (
    "memorandum of association",
    "e-moa",
    "emoa",
    "memorandumofassociation",
)


def normalize_moa_key(key: str) -> str | None:
    """Return ``moa`` when a normalized classifier key is an MOA alias or phrase."""
    text = (key or "").strip().lower()
    if not text:
        return None
    if text in MOA_ALIASES:
        return MOA_ALIASES[text]
    if "memorandum" in text and "association" in text:
        return MOA_RULE_KEY
    return None


def rule_key_from_moa_title(title: str | None) -> str | None:
    """Recover ``moa`` from a visible page title (e-MOA / Memorandum of Association).

    Returns None when the title is empty or clearly a GST registration header so the
    shared classifier can leave the model type alone.
    """
    blob = (title or "").strip().lower()
    if not blob:
        return None
    compact = blob.replace("-", " ")
    if ("goods" in compact and "service" in compact and "tax" in compact) or "gst reg" in compact:
        return None
    if "e-moa" in blob or "emoa" in blob.replace(" ", ""):
        return MOA_RULE_KEY
    if "memorandum" in compact and "association" in compact:
        return MOA_RULE_KEY
    return None
