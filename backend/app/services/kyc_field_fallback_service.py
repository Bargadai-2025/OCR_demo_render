"""Merge focused KYC fallbacks for holder name, DOB, and document numbers."""

from app.services.field_mapping_service import (
    CUSTOMER_FIELDS,
    map_extracted_fields,
    resolve_canonical,
    unpack_extracted_field,
)
from app.services.kyc_document_classifier import (
    KYC_KIND_AADHAAR,
    KYC_KIND_DRIVING_LICENCE,
    KYC_KIND_PAN,
    KYC_KIND_PASSPORT,
    classify_kyc_document,
)
from app.services.normalization_service import parse_date, stringify

_NAME_CANONICAL = "account_holder_name"
_DOB_CANONICAL = "date_of_birth"
_DL_CANONICAL = "driving_licence_number"
_PASSPORT_CANONICAL = "passport_number"


def kyc_field_fallback_plan(
    fields: dict | None,
    document_type: str | None,
    filename: str | None = None,
) -> frozenset[str]:
    kinds = classify_kyc_document(document_type, filename, fields)
    if not kinds:
        return frozenset()
    plan: set[str] = set()
    if kinds & {KYC_KIND_AADHAAR, KYC_KIND_PAN, KYC_KIND_PASSPORT, KYC_KIND_DRIVING_LICENCE}:
        if not _has_readable(fields, document_type, _NAME_CANONICAL):
            plan.add(_NAME_CANONICAL)
        if not _has_readable(fields, document_type, _DOB_CANONICAL):
            plan.add(_DOB_CANONICAL)
    if KYC_KIND_DRIVING_LICENCE in kinds and not _has_readable(fields, document_type, _DL_CANONICAL):
        plan.add(_DL_CANONICAL)
    if KYC_KIND_PASSPORT in kinds and not _has_readable(fields, document_type, _PASSPORT_CANONICAL):
        plan.add(_PASSPORT_CANONICAL)
    return frozenset(plan)


def merge_kyc_field_fallback(
    original_fields: dict | None,
    fallback_fields: dict | None,
    document_type: str | None,
    filename: str | None = None,
) -> dict:
    merged = {key: _copy_field(value) for key, value in (original_fields or {}).items()}
    allowed = set(kyc_field_fallback_plan(merged, document_type, filename))
    if not allowed:
        return merged

    for key, raw in (fallback_fields or {}).items():
        record = unpack_extracted_field(key, raw)
        canonical = resolve_canonical(
            record["original_field_name"],
            record["original_value"],
            semantic_field=record["semantic_field"] or record["model_canonical"],
            document_type=document_type,
        )
        if canonical not in allowed or canonical not in CUSTOMER_FIELDS:
            continue
        text = stringify(record["original_value"])
        if not text or not _acceptable(canonical, text):
            continue
        if _has_readable(merged, document_type, canonical):
            continue
        destination = _unique_key(merged, record["original_field_name"], canonical)
        merged[destination] = {
            "value": text,
            "raw_value": text,
            "semantic_field": record["semantic_field"] or canonical,
            "canonical_field": canonical,
            "extraction_source": "kyc_field_fallback",
        }
        allowed.discard(canonical)
        if not allowed:
            break
    return merged


def _has_readable(fields: dict | None, document_type: str | None, canonical: str) -> bool:
    for item in map_extracted_fields(fields, document_type=document_type):
        if item["canonical"] != canonical:
            continue
        if stringify(item["original_value"]):
            return True
    return False


def _acceptable(canonical: str, text: str) -> bool:
    if canonical == _DOB_CANONICAL:
        return parse_date(text) is not None
    if canonical == _NAME_CANONICAL:
        return len(text.strip()) >= 2
    if canonical in {_DL_CANONICAL, _PASSPORT_CANONICAL}:
        cleaned = "".join(ch for ch in text if ch.isalnum())
        return len(cleaned) >= 5
    return True


def _unique_key(fields: dict, label: str, canonical: str) -> str:
    if label not in fields:
        return label
    if canonical not in fields:
        return canonical
    return f"{canonical}_fallback"


def _copy_field(value):
    if isinstance(value, dict):
        return dict(value)
    return value
