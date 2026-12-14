"""COI document module."""

from __future__ import annotations

from app.documents.protocol import ClassificationContrib, DocumentModule


def build_module() -> tuple[DocumentModule, dict]:
    from app.documents.coi.classify import (
        COI_ALIASES,
        normalize_coi_key,
        rule_key_from_coi_title,
    )
    from app.documents.coi.extract import apply_coi_profile
    from app.documents.coi.ownership import consolidate_coi_segments

    module = DocumentModule(
        rule_key="coi",
        label="COI (Certificate of Incorporation)",
        apply_profile=apply_coi_profile,
        classification=ClassificationContrib(
            aliases=dict(COI_ALIASES),
            normalize_key=normalize_coi_key,
            from_title=rule_key_from_coi_title,
        ),
    )
    return module, {"consolidate": consolidate_coi_segments}
