"""GST field schema helpers."""

from __future__ import annotations


def gst_field_spec() -> dict:
    from app.prompts.business_document_prompt import load_business_field_specs

    return load_business_field_specs().get("gst") or {}
