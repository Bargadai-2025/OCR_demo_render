"""UBO/CA-owned classification rules: aliases, normalized-key matches, and title recovery."""

from __future__ import annotations

UBO_RULE_KEY = "ubo_ca"

# Model / OCR document_type strings that mean UBO / CA certificate.
UBO_ALIASES: dict[str, str] = {
    "ubo": UBO_RULE_KEY,
    "ubo_ca": UBO_RULE_KEY,
    "ubo_ca_certificate": UBO_RULE_KEY,
    "ca_certificate": UBO_RULE_KEY,
    "ultimate_beneficial_owner": UBO_RULE_KEY,
    "beneficial_owner": UBO_RULE_KEY,
    "chartered_accountant": UBO_RULE_KEY,
    "chartered_accountant_certificate": UBO_RULE_KEY,
}

UBO_TITLE_HINTS = (
    "ultimate beneficial owner",
    "beneficial owner",
    "ubo",
    "chartered accountant",
    "ca certificate",
)


def normalize_ubo_key(key: str) -> str | None:
    """Return ``ubo_ca`` when a normalized classifier key is a UBO/CA alias or phrase."""
    text = (key or "").strip().lower()
    if not text:
        return None
    if text in UBO_ALIASES:
        return UBO_ALIASES[text]
    if "beneficial" in text and "owner" in text:
        return UBO_RULE_KEY
    if "chartered" in text and "accountant" in text:
        return UBO_RULE_KEY
    if "ca" in text.split("_") and "certificate" in text:
        return UBO_RULE_KEY
    if text == "ubo" or text.startswith("ubo_"):
        return UBO_RULE_KEY
    return None


def rule_key_from_ubo_title(title: str | None) -> str | None:
    """Recover ``ubo_ca`` from a visible page title (UBO / CA certificate).

    Returns None when the title is empty or clearly a GST registration header so the
    shared classifier can leave the model type alone.
    """
    blob = (title or "").strip().lower()
    if not blob:
        return None
    compact = blob.replace("-", " ")
    if ("goods" in compact and "service" in compact and "tax" in compact) or "gst reg" in compact:
        return None
    if "ultimate beneficial" in compact or ("beneficial" in compact and "owner" in compact):
        return UBO_RULE_KEY
    if "chartered accountant" in compact:
        return UBO_RULE_KEY
    if "ca certificate" in compact or "ca cert" in compact:
        return UBO_RULE_KEY
    # Standalone UBO token (avoid matching longer unrelated words).
    tokens = set(compact.replace("/", " ").split())
    if "ubo" in tokens:
        return UBO_RULE_KEY
    return None
