"""COI-only helpers. GST, MOA, AOA, and other document types are not handled here."""

from __future__ import annotations

import logging
from typing import Any

from app.services.normalization_service import compact_label, stringify

logger = logging.getLogger(__name__)

_MAX_TRAILING_WEDGE_PAGES = 2

_COI_TITLE_HINTS = (
    "certificate of incorporation",
    "cert of incorporation",
    "corporate identity",
    " coi",
    "coi ",
)

_COI_CANONICAL_LABELS = {
    "name": "Name",
    "date_of_incorporation": "Date of Incorporation",
    "pan_number": "PAN Number",
    "cin": "Corporate Identity Number (CIN)",
    "tan": "TAN",
}

_COI_KEY_ALIASES = {
    "company_name": "name",
    "name_of_company": "name",
    "name_of_the_company": "name",
    "incorporated_name": "name",
    "date_of_incorporation": "date_of_incorporation",
    "incorporation_date": "date_of_incorporation",
    "date_of_registration": "date_of_incorporation",
    "date_of_company_registration": "date_of_incorporation",
    "incorporated_on": "date_of_incorporation",
    "doi": "date_of_incorporation",
    "pan": "pan_number",
    "pan_no": "pan_number",
    "pan_number": "pan_number",
    "permanent_account_number": "pan_number",
    "permanent_account_no": "pan_number",
    "company_pan": "pan_number",
    "cin": "cin",
    "cin_number": "cin",
    "corporate_identity_number": "cin",
    "corporate_identification_number": "cin",
    "tan": "tan",
    "tan_no": "tan",
    "tan_number": "tan",
    "tax_deduction_and_collection_account_number": "tan",
    "tax_deduction_account_number": "tan",
    "tax_deduction_and_collection_account_no": "tan",
}

_COI_BLANK_TEXT = frozenset({"-", "--", "—", "–", "n/a", "n.a", "n.a.", "null", "none"})

_BLOCKED_FOLLOWING = frozenset({"gst", "moa", "aoa"})


def consolidate_coi_segments(segments: list[dict]) -> list[dict]:
    """Join split COI pages into one certificate. Does not change other rule keys."""
    if not segments or not any(segment.get("rule_key") == "coi" for segment in segments):
        return segments

    out: list[dict] = []
    index = 0
    total = len(segments)
    while index < total:
        segment = segments[index]
        if segment.get("rule_key") != "coi":
            out.append(segment)
            index += 1
            continue

        pages = list(segment.get("page_numbers") or [])
        merged = False
        cursor = index + 1
        while cursor < total:
            nxt = segments[cursor]
            nxt_key = nxt.get("rule_key")
            if nxt_key == "coi":
                if nxt.get("explicit_new_document"):
                    break
                pages.extend(nxt.get("page_numbers") or [])
                merged = True
                cursor += 1
                continue
            if nxt_key != "unknown":
                break

            wedge_end = cursor
            while wedge_end < total and segments[wedge_end].get("rule_key") == "unknown":
                wedge_end += 1
            if (
                wedge_end < total
                and segments[wedge_end].get("rule_key") == "coi"
                and not segments[wedge_end].get("explicit_new_document")
            ):
                for wedge in segments[cursor:wedge_end]:
                    pages.extend(wedge.get("page_numbers") or [])
                merged = True
                cursor = wedge_end
                continue

            wedge_pages = list(nxt.get("page_numbers") or [])
            following_key = segments[wedge_end].get("rule_key") if wedge_end < total else None
            if (
                wedge_pages
                and len(wedge_pages) <= _MAX_TRAILING_WEDGE_PAGES
                and _trailing_wedge_is_coi(nxt, following_key)
            ):
                pages.extend(wedge_pages)
                merged = True
                cursor += 1
                logger.info("coi extract absorb trailing unknown pages=%s", wedge_pages)
            break

        if merged:
            out.append({**segment, "page_numbers": sorted(set(pages)), "coi_extract_pages_absorbed": True})
        else:
            out.append(segment)
        index = cursor
    return out


def _trailing_wedge_is_coi(wedge: dict, following_key: str | None) -> bool:
    if following_key in _BLOCKED_FOLLOWING:
        return False
    label = f" {str(wedge.get('label') or '').lower()} "
    return any(hint in label for hint in _COI_TITLE_HINTS)


def remap_coi_field_keys(fields: dict) -> dict:
    """Map PAN / TAN / incorporation-date wording onto COI keys. Other documents are not passed here."""
    out: dict = {}
    for key, payload in (fields or {}).items():
        target = _coi_canonical_key(compact_label(key)) or key
        if target in out and not coi_value_blank(_unwrap(payload)) and coi_value_blank(_unwrap(out[target])):
            out[target] = payload
            continue
        if target in out and coi_value_blank(_unwrap(payload)):
            continue
        out[target] = payload
    return out


def _coi_canonical_key(compact: str) -> str | None:
    if not compact:
        return None
    if compact in _COI_KEY_ALIASES:
        return _COI_KEY_ALIASES[compact]
    for alias, target in _COI_KEY_ALIASES.items():
        if compact == compact_label(alias):
            return target
    if "permanentaccount" in compact or compact in {"pan", "panno", "pannumber", "companypan"}:
        return "pan_number"
    if "taxdeduction" in compact or "collectionaccount" in compact or compact in {"tan", "tanno", "tannumber"}:
        return "tan"
    if "dateofincorporation" in compact or "incorporationdate" in compact or compact in {"incorporatedon", "doi"}:
        return "date_of_incorporation"
    if "corporateidentity" in compact or "corporateidentification" in compact or compact in {"cin", "cinnumber"}:
        return "cin"
    return None


def canonical_coi_label(label: str) -> str | None:
    compact = compact_label(label)
    key = _coi_canonical_key(compact)
    if key and key in _COI_CANONICAL_LABELS:
        return _COI_CANONICAL_LABELS[key]
    for display in _COI_CANONICAL_LABELS.values():
        if compact == compact_label(display):
            return display
    return None


def coi_value_blank(value: Any) -> bool:
    if value is None or value == "" or value == [] or value == {}:
        return True
    if isinstance(value, str):
        return not value.strip() or value.strip().lower() in _COI_BLANK_TEXT
    if isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        return False
    if isinstance(value, dict):
        if "value" in value and set(value) <= {"value", "bbox_norm", "label", "original_value", "confidence"}:
            return coi_value_blank(value.get("value"))
        return all(coi_value_blank(item) for item in value.values()) if value else True
    if isinstance(value, list):
        return all(coi_value_blank(item) for item in value)
    text = stringify(value)
    return text is None or text.strip().lower() in _COI_BLANK_TEXT


def _unwrap(value: Any) -> Any:
    current = value
    for _ in range(6):
        if isinstance(current, dict) and "value" in current and set(current) <= {
            "value",
            "bbox_norm",
            "label",
            "original_value",
            "confidence",
        }:
            current = current.get("value")
            continue
        break
    return current


def collect_coi_fields(*sources: dict | None) -> dict[str, Any]:
    found: dict[str, Any] = {}
    for source in sources:
        if not isinstance(source, dict):
            continue
        for label, value in source.items():
            if coi_value_blank(value):
                continue
            canonical = canonical_coi_label(str(label))
            if not canonical:
                continue
            if canonical not in found or coi_value_blank(found.get(canonical)):
                found[canonical] = _unwrap(value)
    return found


def pages_field_maps(pages: list | None) -> list[dict]:
    maps = []
    for page in pages or []:
        fields = page.get("fields") if isinstance(page, dict) else None
        if isinstance(fields, dict):
            maps.append(fields)
    return maps


def coi_missing_labels(found: dict, expected: list[str]) -> list[str]:
    missing = []
    for label in expected:
        canonical = canonical_coi_label(label) or label
        if coi_value_blank(found.get(canonical)) and coi_value_blank(found.get(label)):
            missing.append(label)
    return missing


def fill_blank_coi_fields(target: dict, found: dict) -> dict:
    out = dict(target or {})
    for label, value in found.items():
        if coi_value_blank(out.get(label)):
            out[label] = value
    return out
