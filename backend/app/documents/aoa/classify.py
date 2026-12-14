"""AOA-owned classification rules: aliases, normalized-key matches, and title recovery."""

from __future__ import annotations

from app.documents.ownership import AOA_RECLAIM_SOURCES

AOA_RULE_KEY = "aoa"
# Re-export single source of truth for reclaim (do not redefine pan/passport here).
AOA_RECLAIM_FROM = AOA_RECLAIM_SOURCES

# Model / OCR document_type strings that mean AOA.
AOA_ALIASES: dict[str, str] = {
    "articles_of_association": AOA_RULE_KEY,
    "article_of_association": AOA_RULE_KEY,
    "e_aoa": AOA_RULE_KEY,
    "eaoa": AOA_RULE_KEY,
    "e_articles_of_association": AOA_RULE_KEY,
    "e_article_of_association": AOA_RULE_KEY,
}

AOA_TITLE_HINTS = (
    "articles of association",
    "e-aoa",
    "eaoa",
    "articlesofassociation",
)


def normalize_aoa_key(key: str) -> str | None:
    """Return ``aoa`` when a normalized classifier key is an AOA alias or phrase."""
    text = (key or "").strip().lower()
    if not text:
        return None
    if text in AOA_ALIASES:
        return AOA_ALIASES[text]
    if "articles" in text and "association" in text:
        return AOA_RULE_KEY
    return None


def rule_key_from_aoa_title(title: str | None) -> str | None:
    """Recover ``aoa`` from a visible page title (e-AOA / Articles of Association).

    Returns None when the title is empty or clearly a GST registration header so the
    shared classifier can leave the model type alone.
    """
    blob = (title or "").strip().lower()
    if not blob:
        return None
    compact = blob.replace("-", " ")
    if ("goods" in compact and "service" in compact and "tax" in compact) or "gst reg" in compact:
        return None
    if "e-aoa" in blob or "eaoa" in blob.replace(" ", ""):
        return AOA_RULE_KEY
    if "articles" in compact and "association" in compact:
        return AOA_RULE_KEY
    return None
