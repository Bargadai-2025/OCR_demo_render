"""MOA extraction profile entrypoint (delegates to shared business profiler for now)."""

from __future__ import annotations


def apply_moa_profile(document: dict, rule_key: str = "moa") -> dict:
    from app.services.business_document_extraction_service import apply_business_document_profile

    return apply_business_document_profile(document, rule_key or "moa")
