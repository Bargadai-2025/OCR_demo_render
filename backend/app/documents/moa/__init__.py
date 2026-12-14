"""MOA document module."""

from __future__ import annotations

from app.documents.protocol import ClassificationContrib, DocumentModule


def build_module() -> tuple[DocumentModule, dict]:
    from app.documents.moa.classify import (
        MOA_ALIASES,
        normalize_moa_key,
        rule_key_from_moa_title,
    )
    from app.documents.moa.extract import apply_moa_profile
    from app.documents.moa.ownership import absorb_unknown_neighbors_for_moa

    module = DocumentModule(
        rule_key="moa",
        label="MOA (Memorandum of Association)",
        apply_profile=apply_moa_profile,
        region_enhance=True,
        classification=ClassificationContrib(
            aliases=dict(MOA_ALIASES),
            normalize_key=normalize_moa_key,
            from_title=rule_key_from_moa_title,
        ),
    )
    processors = {"absorb": absorb_unknown_neighbors_for_moa}
    return module, processors
