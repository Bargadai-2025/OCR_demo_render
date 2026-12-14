"""UBO / CA certificate document module."""

from __future__ import annotations

from app.documents.protocol import ClassificationContrib, DocumentModule


def build_module() -> tuple[DocumentModule, dict]:
    from app.documents.ubo.classify import (
        UBO_ALIASES,
        normalize_ubo_key,
        rule_key_from_ubo_title,
    )
    from app.documents.ubo.extract import apply_ubo_profile
    from app.documents.ubo.ownership import consolidate_ubo_segments

    module = DocumentModule(
        rule_key="ubo_ca",
        label="UBO / CA certificate",
        apply_profile=apply_ubo_profile,
        recovery=True,
        classification=ClassificationContrib(
            aliases=dict(UBO_ALIASES),
            normalize_key=normalize_ubo_key,
            from_title=rule_key_from_ubo_title,
        ),
    )
    return module, {"consolidate": consolidate_ubo_segments}
