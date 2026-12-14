"""Infer attachment document type from OCR when header splitting is uncertain."""

from __future__ import annotations

from app.prompts.business_document_prompt import business_rule_keys, load_business_field_specs
from app.services.data_consistency_service import _RULE_DOC_PATTERNS, classify_rule_document_type, matrix_title
from app.services.normalization_service import compact_label


_IDENTITY_KEYS = frozenset({"aadhaar", "pan", "passport", "driving_licence"})


def resolve_attachment_rule_key(document: dict, fallback: str | None = None) -> str:
    """Return a catalog rule_key when classifiers can identify the attachment."""
    if fallback in business_rule_keys() or fallback in _IDENTITY_KEYS:
        return fallback
    key = classify_rule_document_type(document)
    if key and key in business_rule_keys():
        return key
    if key and key not in ("unknown",):
        return key

    blob = compact_label(
        f"{document.get('document_type') or ''} "
        f"{document.get('filename') or ''} "
        f"{document.get('packet_label') or ''}"
    )
    for page in document.get("pages") or []:
        blob += compact_label(str(page.get("document_type") or ""))
        for field_key in (page.get("fields") or {}):
            blob += compact_label(str(field_key))

    best_key = None
    best_score = 0
    for rule_key, tokens in _RULE_DOC_PATTERNS.items():
        score = 0
        for token in tokens:
            if token in blob:
                score += len(token)
        if score > best_score:
            best_score = score
            best_key = rule_key
    if best_score >= 6 and best_key:
        return best_key

    identity = compact_label(
        f"{document.get('document_type') or ''} {document.get('filename') or ''} {document.get('packet_label') or ''}"
    )
    if "aadhaar" in identity or "uidai" in identity:
        return "aadhaar"
    if identity in {"pan", "pancard"} or "pancard" in identity or "incometax" in identity:
        return "pan"
    if "passport" in identity:
        return "passport"
    if "driving" in identity:
        return "driving_licence"

    return fallback or "unknown"


def display_label_for_rule(rule_key: str) -> str:
    if rule_key in load_business_field_specs():
        return load_business_field_specs()[rule_key].get("title") or matrix_title(rule_key)
    title = matrix_title(rule_key)
    if title and title != rule_key:
        return title
    return rule_key.replace("_", " ").title()
