"""Onboarding-form-owned classification rules: aliases, key matches, and title recovery."""

from __future__ import annotations

ONBOARDING_RULE_KEY = "onboarding_form"

# Model / OCR document_type strings that mean the bank onboarding / account-opening form.
ONBOARDING_ALIASES: dict[str, str] = {
    "onboarding_form": ONBOARDING_RULE_KEY,
    "account_opening_form": ONBOARDING_RULE_KEY,
    "account_opening": ONBOARDING_RULE_KEY,
    "bank_account_opening_form": ONBOARDING_RULE_KEY,
    "customer_onboarding_form": ONBOARDING_RULE_KEY,
    "non_individual_account_opening": ONBOARDING_RULE_KEY,
    "nonindividual_account_opening": ONBOARDING_RULE_KEY,
}

ONBOARDING_TITLE_HINTS = (
    "account opening",
    "onboarding form",
    "customer onboarding",
    "non individual",
    "non-individual",
)


def normalize_onboarding_key(key: str) -> str | None:
    """Return ``onboarding_form`` when a normalized classifier key is a form alias or phrase."""
    text = (key or "").strip().lower()
    if not text:
        return None
    if text in ONBOARDING_ALIASES:
        return ONBOARDING_ALIASES[text]
    if "onboarding" in text and "form" in text:
        return ONBOARDING_RULE_KEY
    if "account" in text and "opening" in text:
        return ONBOARDING_RULE_KEY
    if "nonindividual" in text.replace("_", "") or (
        "non" in text and "individual" in text and "opening" in text
    ):
        return ONBOARDING_RULE_KEY
    return None


def rule_key_from_onboarding_title(title: str | None) -> str | None:
    """Recover ``onboarding_form`` from a visible page title (account opening / onboarding form).

    Returns None when the title is empty or clearly a GST registration header so the
    shared classifier can leave the model type alone.
    """
    blob = (title or "").strip().lower()
    if not blob:
        return None
    compact = blob.replace("-", " ")
    if ("goods" in compact and "service" in compact and "tax" in compact) or "gst reg" in compact:
        return None
    if "account opening" in compact:
        return ONBOARDING_RULE_KEY
    if "onboarding form" in compact or "customer onboarding" in compact:
        return ONBOARDING_RULE_KEY
    if "non individual" in compact or "nonindividual" in compact.replace(" ", ""):
        return ONBOARDING_RULE_KEY
    return None
