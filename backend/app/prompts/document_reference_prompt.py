"""Glue between business extraction prompts and document reference profiles."""

from __future__ import annotations

from app.services.document_reference_service import reference_extraction_appendix


def append_document_reference_to_prompt(
    base_prompt: str | None,
    rule_key: str,
    *,
    page_index_in_document: int = 1,
    pages_in_document: int = 1,
) -> str | None:
    if not base_prompt:
        return None
    appendix = reference_extraction_appendix(
        rule_key,
        page_index_in_document=page_index_in_document,
        pages_in_document=pages_in_document,
    )
    if not appendix:
        return base_prompt
    return f"{base_prompt}{appendix}"
