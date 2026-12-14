"""UBO extraction profile + recovery entrypoints."""

from __future__ import annotations


def apply_ubo_profile(document: dict, rule_key: str = "ubo_ca") -> dict:
    from app.services.business_document_extraction_service import apply_business_document_profile

    return apply_business_document_profile(document, rule_key or "ubo_ca")


def recover_ubo_fields(segment_records, segment_images, extract_image):
    from app.services.ubo_recovery_service import recover_missing_ubo_fields

    return recover_missing_ubo_fields(segment_records, segment_images, extract_image)
