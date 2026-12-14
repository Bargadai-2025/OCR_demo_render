"""Shared KYC identity helpers used by PAN / Aadhaar modules."""

from __future__ import annotations

from app.documents.protocol import DocumentModule


def build_module() -> tuple[DocumentModule, dict]:
    # Synthetic registry entry for shared identity utilities (not a packet rule_key).
    module = DocumentModule(
        rule_key="kyc",
        label="KYC identity helpers",
    )
    return module, {}
