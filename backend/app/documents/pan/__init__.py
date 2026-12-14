"""PAN card document module."""

from __future__ import annotations

from app.documents.protocol import ClassificationContrib, DocumentModule


def build_module() -> tuple[DocumentModule, dict]:
    from app.documents.pan.classify import (
        PAN_ALIASES,
        normalize_pan_key,
        rule_key_from_pan_title,
    )
    from app.documents.pan.extract import apply_pan_profile

    module = DocumentModule(
        rule_key="pan",
        label="PAN card",
        apply_profile=apply_pan_profile,
        classification=ClassificationContrib(
            aliases=dict(PAN_ALIASES),
            normalize_key=normalize_pan_key,
            from_title=rule_key_from_pan_title,
        ),
    )
    return module, {}
