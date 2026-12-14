"""Board Resolution document module."""

from __future__ import annotations

from app.documents.protocol import ClassificationContrib, DocumentModule


def build_module() -> tuple[DocumentModule, dict]:
    from app.documents.br.classify import (
        BR_ALIASES,
        normalize_br_key,
        rule_key_from_br_title,
    )
    from app.documents.br.extract import apply_br_profile
    from app.documents.br.ownership import consolidate_br_segments

    module = DocumentModule(
        rule_key="br",
        label="Board Resolution (BR)",
        apply_profile=apply_br_profile,
        classification=ClassificationContrib(
            aliases=dict(BR_ALIASES),
            normalize_key=normalize_br_key,
            from_title=rule_key_from_br_title,
        ),
    )
    return module, {"consolidate": consolidate_br_segments}
