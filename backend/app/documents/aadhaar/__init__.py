"""Aadhaar document module."""

from __future__ import annotations

from app.documents.protocol import ClassificationContrib, DocumentModule


def build_module() -> tuple[DocumentModule, dict]:
    from app.documents.aadhaar.classify import (
        AADHAAR_ALIASES,
        normalize_aadhaar_key,
        rule_key_from_aadhaar_title,
    )
    from app.documents.aadhaar.extract import apply_aadhaar_profile

    module = DocumentModule(
        rule_key="aadhaar",
        label="Aadhaar",
        apply_profile=apply_aadhaar_profile,
        classification=ClassificationContrib(
            aliases=dict(AADHAAR_ALIASES),
            normalize_key=normalize_aadhaar_key,
            from_title=rule_key_from_aadhaar_title,
        ),
    )
    return module, {}
