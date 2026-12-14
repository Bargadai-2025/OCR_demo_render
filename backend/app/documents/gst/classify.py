"""GST-owned classification rules: aliases, normalized-key matches, and title recovery."""

from __future__ import annotations

GST_RULE_KEY = "gst"

# Model / OCR document_type strings that mean GST.
GST_ALIASES: dict[str, str] = {
    "gst_registration": GST_RULE_KEY,
    "gst_registration_certificate": GST_RULE_KEY,
    "goods_and_service_tax": GST_RULE_KEY,
    "goods_and_services_tax": GST_RULE_KEY,
}

GST_TITLE_HINTS = (
    "goods and service tax",
    "goods and services tax",
    "gst reg",
    "form gst",
    "gstin",
)


def normalize_gst_key(key: str) -> str | None:
    """Return ``gst`` when a normalized classifier key is a GST alias or phrase."""
    text = (key or "").strip().lower()
    if not text:
        return None
    if text in GST_ALIASES:
        return GST_ALIASES[text]
    if "gst" in text and "registration" in text:
        return GST_RULE_KEY
    if "goods" in text and "service" in text and "tax" in text:
        return GST_RULE_KEY
    return None


def rule_key_from_gst_title(title: str | None) -> str | None:
    """Recover ``gst`` from a visible page title (GST REG / Goods and Service Tax).

    Matches the historical shared-classifier GST header guard so MOA/AOA title
    recovery does not claim GST registration pages.
    """
    blob = (title or "").strip().lower()
    if not blob:
        return None
    compact = blob.replace("-", " ")
    if ("goods" in compact and "service" in compact and "tax" in compact) or "gst reg" in compact:
        return GST_RULE_KEY
    return None
