"""Aadhaar identity extraction helpers."""

from __future__ import annotations


def apply_aadhaar_profile(document: dict, rule_key: str = "aadhaar") -> dict:
    return document


def sanitize_aadhaar_fields(fields: dict, document_type: str | None) -> dict:
    from app.services.kyc_aadhaar_extraction_service import sanitize_document_aadhaar_values

    return sanitize_document_aadhaar_values(fields, document_type)
