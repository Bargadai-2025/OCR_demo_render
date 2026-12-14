"""Shared KYC identity classification / identifier helpers."""

from __future__ import annotations


def classify_kyc_document(document_type, filename=None, fields=None):
    from app.services.kyc_document_classifier import classify_kyc_document as _classify

    return _classify(document_type, filename, fields)
