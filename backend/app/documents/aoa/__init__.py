"""AOA document module."""

from __future__ import annotations

from app.documents.protocol import ClassificationContrib, DocumentModule


def build_module() -> tuple[DocumentModule, dict]:
    from app.documents.aoa.classify import (
        AOA_ALIASES,
        normalize_aoa_key,
        rule_key_from_aoa_title,
    )
    from app.documents.aoa.extract import apply_aoa_profile
    from app.documents.aoa.ownership import (
        associate_aoa_attachments,
        consolidate_aoa_segments,
        reclaim_subscriber_pages,
        return_leading_subscriber_pages,
    )
    from app.documents.ownership import AOA_RECLAIM_SOURCES

    module = DocumentModule(
        rule_key="aoa",
        label="AOA (Articles of Association)",
        apply_profile=apply_aoa_profile,
        reclaim_from=AOA_RECLAIM_SOURCES,
        region_enhance=True,
        classification=ClassificationContrib(
            aliases=dict(AOA_ALIASES),
            normalize_key=normalize_aoa_key,
            from_title=rule_key_from_aoa_title,
        ),
    )
    processors = {
        "consolidate": consolidate_aoa_segments,
        "reclaim": reclaim_subscriber_pages,
        "associate_attachments": associate_aoa_attachments,
        "return_leading_subscriber": return_leading_subscriber_pages,
    }
    return module, processors
