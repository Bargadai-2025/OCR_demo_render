"""GST document module."""

from __future__ import annotations

from app.documents.protocol import ClassificationContrib, DocumentModule


def build_module() -> tuple[DocumentModule, dict]:
    from app.documents.gst.classify import (
        GST_ALIASES,
        normalize_gst_key,
        rule_key_from_gst_title,
    )
    from app.documents.gst.extract import apply_gst_profile
    from app.documents.gst.ownership import consolidate_gst_segments

    module = DocumentModule(
        rule_key="gst",
        label="GST",
        apply_profile=apply_gst_profile,
        region_enhance=True,
        classification=ClassificationContrib(
            aliases=dict(GST_ALIASES),
            normalize_key=normalize_gst_key,
            from_title=rule_key_from_gst_title,
        ),
    )
    return module, {"consolidate": consolidate_gst_segments}
