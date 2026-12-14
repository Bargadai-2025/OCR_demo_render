"""KYC kind constants."""

from app.services.kyc_document_classifier import (
    KYC_KIND_AADHAAR,
    KYC_KIND_DRIVING_LICENCE,
    KYC_KIND_PAN,
    KYC_KIND_PASSPORT,
)

IDENTITY_RULE_KEYS = frozenset({"aadhaar", "pan", "passport", "driving_licence"})
