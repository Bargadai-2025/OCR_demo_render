"""AOA extraction profile entrypoint."""

from __future__ import annotations


def apply_aoa_profile(document: dict, rule_key: str = "aoa") -> dict:
    from app.services.business_document_extraction_service import apply_business_document_profile

    return apply_business_document_profile(document, rule_key or "aoa")
