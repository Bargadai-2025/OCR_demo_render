"""BR-owned classification rules: aliases, normalized-key matches, and title recovery."""

from __future__ import annotations

BR_RULE_KEY = "br"

# Model / OCR document_type strings that mean Board Resolution.
BR_ALIASES: dict[str, str] = {
    "board_resolution": BR_RULE_KEY,
    "resolution_of_the_board": BR_RULE_KEY,
    "certified_true_copy_of_resolution": BR_RULE_KEY,
    "board_resolution_certificate": BR_RULE_KEY,
}

BR_TITLE_HINTS = (
    "board resolution",
    "resolution of the board",
    "certified true copy of resolution",
)


def normalize_br_key(key: str) -> str | None:
    """Return ``br`` when a normalized classifier key is a BR alias or phrase."""
    text = (key or "").strip().lower()
    if not text:
        return None
    if text in BR_ALIASES:
        return BR_ALIASES[text]
    if "board" in text and "resolution" in text:
        return BR_RULE_KEY
    if "certified" in text and "resolution" in text:
        return BR_RULE_KEY
    return None


def rule_key_from_br_title(title: str | None) -> str | None:
    """Recover ``br`` from a visible page title (Board Resolution).

    Returns None when the title is empty or clearly a GST registration header so the
    shared classifier can leave the model type alone.
    """
    blob = (title or "").strip().lower()
    if not blob:
        return None
    compact = blob.replace("-", " ")
    if ("goods" in compact and "service" in compact and "tax" in compact) or "gst reg" in compact:
        return None
    if "board" in compact and "resolution" in compact:
        return BR_RULE_KEY
    if "resolution of the board" in compact:
        return BR_RULE_KEY
    if "certified true copy" in compact and "resolution" in compact:
        return BR_RULE_KEY
    return None
