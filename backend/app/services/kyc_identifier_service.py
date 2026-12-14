"""Recover PAN / Aadhaar on KYC documents when the main pass misses or mis-reads IDs."""

import logging

from app.services.field_mapping_service import (
    _is_form_document,
    field_raw_value,
    identifier_label_disqualified,
    map_extracted_fields,
    resolve_canonical,
    unpack_extracted_field,
)
from app.services.kyc_document_classifier import expected_pan_aadhaar_targets
from app.services.normalization_service import (
    acceptable_kyc_aadhaar_value,
    canonicalize_pan,
    stringify,
    valid_pan_value,
)

logger = logging.getLogger(__name__)

_AADHAAR_LABEL_SCORES = (
    ("aadhaar", 100),
    ("uid", 90),
    ("uidai", 85),
)
_PAN_LABEL_SCORES = (
    ("pan", 100),
    ("permanentaccount", 95),
)


def expected_kyc_identifiers(
    document_type: str | None,
    filename: str | None = None,
    fields: dict | None = None,
) -> frozenset[str]:
    return expected_pan_aadhaar_targets(document_type, filename, fields)


def reconcile_identifiers_in_fields(
    fields: dict | None,
    document_type: str | None = None,
    filename: str | None = None,
) -> dict:
    """Pick a valid PAN/Aadhaar from any labelled field before per-field validation drops bad aliases."""
    if _is_form_document(document_type):
        return dict(fields or {})
    updated = {key: _copy_field(value) for key, value in (fields or {}).items()}
    targets = expected_kyc_identifiers(document_type, filename, updated)
    for target in targets:
        if _has_valid_mapped_identifier(updated, target, document_type):
            continue
        candidate = _best_raw_identifier(updated, target, updated)
        if not candidate:
            continue
        label, value = candidate
        destination = _destination_key(updated, label, target)
        updated[destination] = {
            "value": value,
            "raw_value": value,
            "semantic_field": target,
            "canonical_field": target,
            "extraction_source": "identifier_reconcile",
        }
    return updated


def pan_recovery_needed(
    fields: dict | None,
    document_type: str | None,
    filename: str | None = None,
) -> bool:
    """True when a PAN number slot or PAN document has no valid number yet."""
    if _has_valid_mapped_identifier(fields, "pan", document_type):
        return False
    if _has_pan_number_slot(fields):
        return True
    from app.services.normalization_service import compact_label

    blob = compact_label(f"{document_type or ''} {filename or ''}")
    return any(token in blob for token in ("pan", "permanentaccount", "incometax", "taxdepartment"))


def has_valid_pan(fields: dict | None, document_type: str | None = None) -> bool:
    return _has_valid_mapped_identifier(fields, "pan", document_type)


def apply_pan_fallback(
    original_fields: dict | None,
    fallback_fields: dict | None,
    document_type: str | None,
    filename: str | None = None,
    accept_without_slot: bool = False,
) -> dict:
    """Insert one valid fallback PAN. Does not replace a PAN that is already valid."""
    merged = {key: _copy_field(value) for key, value in (original_fields or {}).items()}
    if has_valid_pan(merged, document_type):
        logger.info("pan recovery skipped reason=already_valid")
        return merged
    if not accept_without_slot and not pan_recovery_needed(merged, document_type, filename):
        logger.info("pan recovery skipped reason=not_expected")
        return merged
    if not isinstance(fallback_fields, dict):
        logger.info("pan recovery missed fallback_valid=false")
        return merged

    for key, raw in (fallback_fields or {}).items():
        record = unpack_extracted_field(key, raw)
        canonical = resolve_canonical(
            record["original_field_name"],
            record["original_value"],
            semantic_field=record["semantic_field"] or record["model_canonical"],
            document_type=document_type,
        )
        if canonical != "pan":
            continue
        pan = canonicalize_pan(record["original_value"])
        if not pan:
            continue
        label = record["original_field_name"]
        destination = label if label in merged else _destination_key(merged, label, "pan")
        merged[destination] = {
            "value": pan,
            "raw_value": pan,
            "semantic_field": "pan",
            "canonical_field": "pan",
            "extraction_source": "pan_fallback",
        }
        logger.info("pan recovery applied length=%s", len(pan))
        return merged

    logger.info("pan recovery missed fallback_valid=false")
    return merged


def _has_pan_number_slot(fields: dict | None) -> bool:
    for key in fields or {}:
        if resolve_canonical(str(key), None) == "pan":
            return True
    return False


def kyc_identifier_needs_fallback(
    fields: dict | None,
    document_type: str | None,
    filename: str | None = None,
) -> frozenset[str]:
    if _is_form_document(document_type):
        return frozenset()
    missing: set[str] = set()
    for target in expected_kyc_identifiers(document_type, filename, fields):
        if not _has_valid_mapped_identifier(fields, target, document_type):
            missing.add(target)
    return frozenset(missing)


def merge_kyc_identifier_fallback(
    original_fields: dict | None,
    fallback_fields: dict | None,
    document_type: str | None,
    filename: str | None = None,
) -> dict:
    merged = reconcile_identifiers_in_fields(original_fields, document_type, filename)
    needed = set(kyc_identifier_needs_fallback(merged, document_type, filename))
    if not needed:
        return merged

    for key, raw in (fallback_fields or {}).items():
        record = unpack_extracted_field(key, raw)
        canonical = resolve_canonical(
            record["original_field_name"],
            record["original_value"],
            semantic_field=record["semantic_field"] or record["model_canonical"],
            document_type=document_type,
        )
        if canonical not in needed:
            continue
        text = stringify(record["original_value"])
        if not text or not _valid_for(canonical, text, merged):
            continue
        if _has_valid_mapped_identifier(merged, canonical, document_type):
            continue
        destination = _destination_key(merged, record["original_field_name"], canonical)
        merged[destination] = {
            "value": text,
            "raw_value": text,
            "semantic_field": record["semantic_field"] or canonical,
            "canonical_field": canonical,
            "extraction_source": "identifier_fallback",
        }
        needed.discard(canonical)
        if not needed:
            break
    return merged


def _has_valid_mapped_identifier(fields: dict | None, target: str, document_type: str | None) -> bool:
    for item in map_extracted_fields(fields, document_type=document_type):
        if item["canonical"] != target:
            continue
        if stringify(item["original_value"]) and _valid_for(
            target, item["original_value"], fields
        ):
            return True
    return False


def _best_raw_identifier(
    fields: dict, target: str, context: dict | None = None
) -> tuple[str, str] | None:
    best: tuple[str, str] | None = None
    best_score = -1
    ctx = context if context is not None else fields
    for key, raw in fields.items():
        if identifier_label_disqualified(key) or _enrollment_label(key):
            continue
        value = stringify(field_raw_value(raw))
        if not value or not _valid_for(target, value, ctx):
            continue
        score = _label_score(key, target)
        if score > best_score:
            best_score = score
            best = (key, value)
    return best


def _label_score(label: str, target: str) -> int:
    from app.services.normalization_service import compact_label

    compact = compact_label(label)
    table = _AADHAAR_LABEL_SCORES if target == "aadhaar" else _PAN_LABEL_SCORES
    score = 10
    for token, points in table:
        if token in compact:
            score = max(score, points)
    return score


def _enrollment_label(label: str) -> bool:
    from app.services.normalization_service import compact_label

    compact = compact_label(label)
    return any(token in compact for token in ("enrol", "enrollment", "enrolment", "eid"))


def _valid_for(target: str, value, fields: dict | None = None) -> bool:
    if target == "aadhaar":
        return acceptable_kyc_aadhaar_value(value, fields)
    if target == "pan":
        return valid_pan_value(value)
    return False


def _destination_key(fields: dict, label: str, canonical: str) -> str:
    if label not in fields:
        return label
    if canonical not in fields:
        return canonical
    return f"{canonical}_recovered"


def _copy_field(value):
    if isinstance(value, dict):
        return dict(value)
    return value
