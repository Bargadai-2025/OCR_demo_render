"""Onboarding form document module."""

from __future__ import annotations

from app.documents.protocol import ClassificationContrib, DocumentModule


def build_module() -> tuple[DocumentModule, dict]:
    from app.documents.onboarding_form.classify import (
        ONBOARDING_ALIASES,
        normalize_onboarding_key,
        rule_key_from_onboarding_title,
    )
    from app.documents.onboarding_form.extract import apply_onboarding_profile

    module = DocumentModule(
        rule_key="onboarding_form",
        label="Onboarding form",
        apply_profile=apply_onboarding_profile,
        classification=ClassificationContrib(
            aliases=dict(ONBOARDING_ALIASES),
            normalize_key=normalize_onboarding_key,
            from_title=rule_key_from_onboarding_title,
        ),
    )
    return module, {}
