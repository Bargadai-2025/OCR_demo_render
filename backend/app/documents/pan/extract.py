"""PAN identity extraction helpers."""

from __future__ import annotations


def apply_pan_profile(document: dict, rule_key: str = "pan") -> dict:
    # Identity docs use shared KYC enrichment, not business field specs.
    return document
