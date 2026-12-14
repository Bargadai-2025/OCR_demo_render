"""KYC Aadhaar extraction: reject VID fragments, cross-check main vs crop fallback."""

from app.services.field_mapping_service import (
    field_raw_value,
    map_extracted_fields,
    resolve_canonical,
    unpack_extracted_field,
)
from app.services.kyc_document_classifier import expected_pan_aadhaar_targets
from app.services.normalization_service import (
    aadhaar_digit_string,
    acceptable_kyc_aadhaar_value,
    is_aadhaar_vid_twelve_digit_prefix,
    stringify,
    valid_aadhaar_value,
)

_AADHAAR_CANONICAL = "aadhaar"

# Back-compat alias for tests/imports
acceptable_kyc_aadhaar = acceptable_kyc_aadhaar_value
is_vid_twelve_digit_prefix = is_aadhaar_vid_twelve_digit_prefix


def primary_aadhaar_digits(fields: dict | None, document_type: str | None) -> str | None:
    for item in map_extracted_fields(fields, document_type=document_type):
        if item["canonical"] != _AADHAAR_CANONICAL:
            continue
        digits = aadhaar_digit_string(item["original_value"])
        if digits and acceptable_kyc_aadhaar_value(item["original_value"], fields):
            return digits
    return None


def aadhaar_digits_from_fallback_fields(fallback_fields: dict | None) -> str | None:
    for key, raw in (fallback_fields or {}).items():
        record = unpack_extracted_field(key, raw)
        text = stringify(record["original_value"])
        if not text or not valid_aadhaar_value(text):
            continue
        return aadhaar_digit_string(text)
    return None


def null_kyc_aadhaar_values(fields: dict, document_type: str | None) -> dict:
    """Drop validated Aadhaar values; keep raw_value for diagnosis."""
    updated = {key: _copy_field(value) for key, value in fields.items()}
    for key, raw in list(updated.items()):
        record = unpack_extracted_field(key, raw)
        canonical = resolve_canonical(
            record["original_field_name"],
            field_raw_value(raw),
            semantic_field=record["semantic_field"] or record["model_canonical"],
            document_type=document_type,
        )
        if canonical != _AADHAAR_CANONICAL:
            continue
        if isinstance(raw, dict):
            entry = dict(raw)
            entry["value"] = None
            updated[key] = entry
        else:
            updated[key] = {"value": None, "raw_value": raw, "semantic_field": "aadhaar"}
    return updated


def sanitize_document_aadhaar_values(fields: dict, document_type: str | None) -> dict:
    """Remove Aadhaar values that fail KYC checks against full document context."""
    updated = {key: _copy_field(value) for key, value in fields.items()}
    for key, raw in list(updated.items()):
        record = unpack_extracted_field(key, raw)
        canonical = resolve_canonical(
            record["original_field_name"],
            field_raw_value(raw),
            semantic_field=record["semantic_field"] or record["model_canonical"],
            document_type=document_type,
        )
        if canonical != _AADHAAR_CANONICAL:
            continue
        model_text = field_raw_value(raw)
        validated = record["original_value"]
        chosen = validated if stringify(validated) else model_text
        if not acceptable_kyc_aadhaar_value(chosen, updated):
            if isinstance(raw, dict):
                entry = dict(raw)
                entry["value"] = None
                updated[key] = entry
            else:
                updated[key] = {"value": None, "raw_value": raw, "semantic_field": "aadhaar"}
    return updated


def apply_aadhaar_cross_check(
    fields: dict,
    document_type: str | None,
    filename: str | None,
    main_digits: str | None,
    fallback_digits: str | None,
) -> dict:
    """Keep Aadhaar only when main and fallback agree, or a single trusted pass exists."""
    fields = sanitize_document_aadhaar_values(fields, document_type)

    if main_digits and is_aadhaar_vid_twelve_digit_prefix(main_digits, fields):
        main_digits = None

    if fallback_digits and is_aadhaar_vid_twelve_digit_prefix(fallback_digits, fields):
        fallback_digits = None

    if main_digits and fallback_digits:
        if main_digits != fallback_digits:
            return null_kyc_aadhaar_values(fields, document_type)
        return sanitize_document_aadhaar_values(fields, document_type)

    if fallback_digits and not main_digits:
        from app.services.kyc_identifier_service import merge_kyc_identifier_fallback

        merged = merge_kyc_identifier_fallback(
            fields,
            {
                "aadhaar_number": {
                    "value": fallback_digits,
                    "raw_value": fallback_digits,
                    "semantic_field": "aadhaar",
                }
            },
            document_type,
            filename,
        )
        return sanitize_document_aadhaar_values(merged, document_type)

    if main_digits and not fallback_digits:
        return sanitize_document_aadhaar_values(fields, document_type)

    return null_kyc_aadhaar_values(fields, document_type)


def refine_kyc_aadhaar_extraction(
    fields: dict,
    document_type: str | None,
    filename: str | None,
    fallback_fields: dict | None,
) -> dict:
    """Reconcile, compare main pass vs targeted crop pass, sanitize VID fragments."""
    from app.services.kyc_identifier_service import reconcile_identifiers_in_fields

    if "aadhaar" not in expected_pan_aadhaar_targets(document_type, filename, fields):
        return fields

    fields = reconcile_identifiers_in_fields(fields, document_type, filename)
    main_digits = primary_aadhaar_digits(fields, document_type)
    fallback_digits = aadhaar_digits_from_fallback_fields(fallback_fields)
    if fallback_digits and not acceptable_kyc_aadhaar_value(fallback_digits, fields):
        fallback_digits = None

    return apply_aadhaar_cross_check(fields, document_type, filename, main_digits, fallback_digits)


def _copy_field(value):
    if isinstance(value, dict):
        return dict(value)
    return value
