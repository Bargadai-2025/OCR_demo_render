"""Fill a missing applicant name from a focused extraction. Never replace a readable name."""

from app.services.field_mapping_service import (
    NAME_PART_FIELDS,
    map_extracted_fields,
    resolve_canonical,
    unpack_extracted_field,
)
from app.services.normalization_service import normalize_for_compare, stringify

_APPLICANT_CANONICALS = NAME_PART_FIELDS | {"account_holder_name"}
_RELATIVE_CANONICALS = {"father_name", "mother_name", "nominee_name"}
_PARTS_REQUIRED = ("applicant_first_name", "applicant_last_name")


def applicant_name_needs_fallback(fields: dict | None) -> bool:
    """True when no readable account-holder name or complete first+last name is present."""
    readable = _readable_canonicals(fields)
    if "account_holder_name" in readable:
        return False
    return not all(part in readable for part in _PARTS_REQUIRED)


def merge_name_fallback(original_fields: dict | None, fallback_fields: dict | None) -> dict:
    """Add fallback applicant-name values only where the original is missing or unreadable."""
    merged = {key: _copy_field(value) for key, value in (original_fields or {}).items()}
    if not applicant_name_needs_fallback(merged):
        return merged

    relatives = _relative_norms(merged)
    readable = _readable_canonicals(merged)
    for key, raw in (fallback_fields or {}).items():
        record = unpack_extracted_field(key, raw)
        canonical = resolve_canonical(
            record["original_field_name"],
            record["original_value"],
            semantic_field=record["semantic_field"] or record["model_canonical"],
        )
        if canonical not in _APPLICANT_CANONICALS or canonical in readable:
            continue
        text = stringify(record["original_value"])
        if not text:
            continue
        compared = normalize_for_compare("account_holder_name", text)
        if compared and compared in relatives:
            continue
        if canonical != "applicant_title" and not compared:
            continue
        destination = _unique_key(merged, record["original_field_name"], canonical)
        merged[destination] = {
            "value": text,
            "semantic_field": record["semantic_field"] or canonical,
            "canonical_field": canonical,
            "extraction_source": "name_fallback",
        }
        readable.add(canonical)

    if applicant_name_needs_fallback(merged):
        _mark_name_unreadable(merged)
    return merged


def _mark_name_unreadable(fields: dict) -> None:
    """The name was sought and still could not be read. That is not an absent field."""
    present = _present_canonicals(fields)
    for canonical in _PARTS_REQUIRED:
        if canonical in present:
            continue
        fields[canonical] = {
            "value": None,
            "semantic_field": canonical,
            "canonical_field": canonical,
            "extraction_source": "name_fallback",
        }


def _readable_canonicals(fields: dict | None) -> set[str]:
    found = set()
    for item in map_extracted_fields(fields):
        if item["canonical"] in _APPLICANT_CANONICALS and stringify(item["original_value"]):
            found.add(item["canonical"])
    return found


def _present_canonicals(fields: dict | None) -> set[str]:
    return {
        item["canonical"]
        for item in map_extracted_fields(fields)
        if item["canonical"] in _APPLICANT_CANONICALS
    }


def _relative_norms(fields: dict) -> set[str]:
    found = set()
    for item in map_extracted_fields(fields):
        if item["canonical"] not in _RELATIVE_CANONICALS:
            continue
        text = normalize_for_compare(item["canonical"], item["original_value"])
        if text:
            found.add(text)
    return found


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
