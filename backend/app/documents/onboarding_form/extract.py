"""Onboarding form mapping entrypoints."""

from __future__ import annotations


def apply_onboarding_profile(document: dict, rule_key: str = "onboarding_form") -> dict:
    return document


def map_onboarding_form(fields):
    from app.services.onboarding_form_sections import map_onboarding_form as _map

    return _map(fields)


def enhance_handwriting_pages(temp_dir, pages, page_results, form_template):
    """Template crop second-pass for weak handwritten form fields."""
    from app.documents.onboarding_form.handwriting import enhance_onboarding_form_pages

    enhance_onboarding_form_pages(temp_dir, pages, page_results, form_template)
