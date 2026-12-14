"""UBO field schema helpers."""

from __future__ import annotations


def ubo_field_spec() -> dict:
    from app.prompts.business_document_prompt import load_business_field_specs

    return load_business_field_specs().get("ubo_ca") or {}
