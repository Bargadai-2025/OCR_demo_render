"""Normalize targeted business-document OCR into canonical labels."""

from __future__ import annotations

import re
from typing import Any

from rapidfuzz import fuzz

from app.prompts.business_document_prompt import load_business_field_specs
from app.services.data_consistency_service import expected_fields_for
from app.services.document_reference_service import get_reference_for_rule
from app.services.normalization_service import compact_label, stringify


def prompt_suffix_for_rule(
    rule_key: str | None,
    page_number: int,
    *,
    page_index_in_document: int = 1,
    pages_in_document: int = 1,
) -> str | None:
    if not rule_key:
        return None
    from app.prompts.business_document_prompt import build_business_extraction_prompt
    from app.prompts.document_reference_prompt import append_document_reference_to_prompt

    base = build_business_extraction_prompt(
        rule_key,
        page_number,
        page_index_in_document=page_index_in_document,
        pages_in_document=pages_in_document,
    )
    return append_document_reference_to_prompt(
        base,
        rule_key,
        page_index_in_document=page_index_in_document,
        pages_in_document=pages_in_document,
    )


def apply_business_document_profile(document: dict, rule_key: str) -> dict:
    """Merge multi-page targeted keys into human labels on the document."""
    spec = load_business_field_specs().get(rule_key)
    if not spec:
        return document

    scalar_map = {item["key"]: item["label"] for item in spec.get("scalar_fields") or []}
    group_map = {g["key"]: g for g in spec.get("repeating_groups") or []}

    labeled: dict[str, Any] = {}
    pages_out: list[dict] = []
    gst_shown: set[str] = set()
    gst_owner: dict[str, dict] = {}
    coi_shown: set[str] = set()
    aoa_seen_names: set[str] = set()
    ubo_accumulator = None
    br_accumulator = None
    if rule_key == "ubo_ca":
        from app.services.ubo_extraction_service import UboAccumulator

        ubo_accumulator = UboAccumulator()
    elif rule_key == "br":
        from app.services.br_extraction_service import BrAccumulator

        br_accumulator = BrAccumulator()

    for page in document.get("pages") or []:
        page_labeled: dict[str, Any] = {}
        if rule_key == "br" and br_accumulator is not None:
            from app.services.br_extraction_service import parse_br_fields

            page_view = br_accumulator.add_page(parse_br_fields(page.get("fields") or {}))
            if page_view:
                pages_out.append({"page": page.get("page"), "fields": page_view})
            labeled = br_accumulator.document_fields()
            continue
        raw = _remap_raw_field_keys(page.get("fields") or {}, rule_key)
        if rule_key == "coi":
            from app.services.coi_extraction_service import remap_coi_field_keys

            raw = remap_coi_field_keys(raw)
        elif rule_key == "aoa":
            from app.services.aoa_extraction_service import remap_aoa_fields

            raw = remap_aoa_fields(raw)
        elif rule_key == "ubo_ca":
            from app.services.ubo_extraction_service import remap_ubo_fields

            raw = remap_ubo_fields(raw)
        for key, payload in raw.items():
            label = _scalar_label(key, scalar_map)
            if label:
                page_labeled[label] = _unwrap(payload)
                continue
            lookup_key = key
            if lookup_key == "directors" and "subscriber_details" in group_map:
                lookup_key = "subscriber_details"
            if lookup_key in {"ubo_beneficial_owners", "beneficial_owners"} and "ubo_disclosure" in group_map:
                lookup_key = "ubo_disclosure"
            if lookup_key in group_map:
                if rule_key == "gst" and lookup_key == "managing_directors":
                    payload = _coerce_gst_directors_payload(payload)
                page_labeled[group_map[lookup_key]["label"]] = _normalize_group(payload, group_map[lookup_key])
                continue
            page_labeled[_title_key(key)] = _unwrap(payload)
        page_labeled = _filter_to_profile(page_labeled, spec)
        if rule_key == "moa":
            page_labeled = _clean_moa_page_fields(page_labeled)
            pages_out.append({"page": page.get("page"), "fields": page_labeled})
            for label, value in page_labeled.items():
                labeled = _merge_field(labeled, label, value, rule_key=rule_key)
            continue
        if rule_key == "gst":
            page_labeled = _clean_gst_page_fields(page_labeled)
            page_view: dict[str, Any] = {}
            for label, value in page_labeled.items():
                if _gst_blank(value):
                    continue
                if label in gst_shown:
                    # Printed again on a later page: keep one record, remember the page.
                    owner = gst_owner[label]
                    pages_of = owner.setdefault("field_pages", {}).setdefault(label, [owner.get("page")])
                    if page.get("page") not in pages_of:
                        pages_of.append(page.get("page"))
                    continue
                page_view[label] = value
                gst_shown.add(label)
            if page_view:
                entry = {"page": page.get("page"), "fields": page_view}
                for label in page_view:
                    gst_owner[label] = entry
                pages_out.append(entry)
            for label, value in page_labeled.items():
                labeled = _merge_gst_field(labeled, label, value)
            continue
        if rule_key == "coi":
            from app.services.coi_extraction_service import coi_value_blank

            page_view: dict[str, Any] = {}
            for label, value in page_labeled.items():
                if coi_value_blank(value) or label in coi_shown:
                    continue
                page_view[label] = value
                coi_shown.add(label)
            if page_view:
                pages_out.append({"page": page.get("page"), "fields": page_view})
            for label, value in page_labeled.items():
                if coi_value_blank(value):
                    continue
                if label not in labeled or coi_value_blank(labeled.get(label)):
                    labeled[label] = value
            continue
        if rule_key == "ubo_ca" and ubo_accumulator is not None:
            page_view = ubo_accumulator.add_page(page_labeled)
            if page_view:
                pages_out.append({"page": page.get("page"), "fields": page_view})
            labeled = ubo_accumulator.document_fields()
            continue
        if rule_key == "aoa":
            from app.services.aoa_extraction_service import director_rows, merge_director_rows, new_director_rows

            rows = director_rows(page_labeled.get("Director"))
            fresh = new_director_rows(aoa_seen_names, rows)
            page_view_fields: dict[str, Any] = {}
            company = _clean_entity_name(page_labeled.get("Name (entity)"))
            if company and "Name (entity)" not in labeled:
                labeled["Name (entity)"] = company
                page_view_fields["Name (entity)"] = company
            if fresh:
                page_view_fields["Director"] = fresh
            if page_view_fields:
                pages_out.append({"page": page.get("page"), "fields": page_view_fields})
            if rows:
                labeled["Director"] = merge_director_rows(labeled.get("Director"), rows)
            continue
        if page_labeled:
            pages_out.append({"page": page.get("page"), "fields": page_labeled})
        for label, value in page_labeled.items():
            labeled = _merge_field(labeled, label, value, rule_key=rule_key)

    labeled = _filter_to_profile(_merge_br_directors(labeled, rule_key), spec)
    labeled = _merge_moa_scalars(labeled, rule_key)
    labeled = _finalize_moa_fields(labeled, rule_key)
    labeled = _finalize_entity_name(labeled, rule_key)
    labeled = _finalize_gst_fields(labeled, rule_key)

    document = dict(document)
    ref = get_reference_for_rule(rule_key)
    if ref:
        document["document_reference_id"] = ref.get("reference_id")
    document["business_fields"] = labeled
    document["business_pages"] = pages_out
    document["expected_fields"] = _expected_labels(rule_key, spec)
    if rule_key == "gst":
        from app.services.gst_extraction_service import (
            collect_gst_fields,
            fill_blank_gst_fields,
            gst_missing_labels,
            pages_field_maps,
        )

        found = collect_gst_fields(
            labeled,
            *pages_field_maps(pages_out),
            *pages_field_maps(document.get("pages")),
        )
        document["business_fields"] = fill_blank_gst_fields(labeled, found)
        document["missing_expected_fields"] = gst_missing_labels(found, document["expected_fields"])
    elif rule_key == "coi":
        from app.services.coi_extraction_service import (
            coi_missing_labels,
            collect_coi_fields,
            fill_blank_coi_fields,
            pages_field_maps,
        )

        found = collect_coi_fields(
            labeled,
            *pages_field_maps(pages_out),
            *pages_field_maps(document.get("pages")),
        )
        document["business_fields"] = fill_blank_coi_fields(labeled, found)
        document["missing_expected_fields"] = coi_missing_labels(found, document["expected_fields"])
    elif rule_key == "aoa":
        from app.services.aoa_extraction_service import aoa_missing_labels, promote_aoa_columns

        labeled = promote_aoa_columns(labeled)
        document["business_fields"] = labeled
        document["missing_expected_fields"] = aoa_missing_labels(labeled, document["expected_fields"])
    elif rule_key == "ubo_ca" and ubo_accumulator is not None:
        from app.services.ubo_extraction_service import ubo_missing_labels

        labeled = ubo_accumulator.document_fields()
        # Entity Address is kept for display but is not one of the required individual fields.
        document["expected_fields"] = expected_fields_for(rule_key)
        document["business_fields"] = labeled
        document["missing_expected_fields"] = ubo_missing_labels(labeled, document["expected_fields"])
    elif rule_key == "br" and br_accumulator is not None:
        labeled = br_accumulator.document_fields()
        document["expected_fields"] = expected_fields_for(rule_key)
        document["business_fields"] = labeled
        document["missing_expected_fields"] = br_accumulator.missing(document["expected_fields"])
    else:
        document["missing_expected_fields"] = _missing(labeled, document["expected_fields"])
    return document


# Read when printed, but never reported as missing (a GST certificate usually has no TAN, and the
# AOA company name is only a link to the other documents).
_OPTIONAL_LABELS = {"gst": frozenset({"TAN"}), "aoa": frozenset({"Name (entity)"})}


def _expected_labels(rule_key: str, spec: dict) -> list[str]:
    optional = _OPTIONAL_LABELS.get(rule_key, frozenset())
    labels = [item["label"] for item in spec.get("scalar_fields") or [] if item["label"] not in optional]
    for group in spec.get("repeating_groups") or []:
        labels.append(group["label"])
    matrix = expected_fields_for(rule_key)
    for label in matrix:
        if label not in labels:
            labels.append(label)
    return labels


def _missing(labeled: dict, expected: list[str]) -> list[str]:
    missing = []
    for label in expected:
        val = labeled.get(label)
        if val is None or val == "" or val == []:
            missing.append(label)
    return missing


_MOA_ENTITY_NAME_KEYS = frozenset(
    {
        "name",
        "companyname",
        "nameofcompany",
        "nameofthecompany",
        "nameofentity",
        "nameoftheentity",
        "entityname",
        "corporatename",
        "company",
        "limitedcompanyname",
    }
)


def _scalar_label(key: str, scalar_map: dict[str, str]) -> str | None:
    if key in scalar_map:
        return scalar_map[key]
    compact = compact_label(key)
    # MOA entity name often comes back as company_name / name_of_the_company.
    if "Name (entity)" in scalar_map.values() and compact in _MOA_ENTITY_NAME_KEYS:
        return "Name (entity)"
    for spec_key, label in scalar_map.items():
        if compact == compact_label(spec_key) or compact == compact_label(label):
            return label
        if fuzz.token_set_ratio(compact, compact_label(label)) >= 88:
            return label
    return None


def _normalize_group(payload: Any, group: dict) -> list[dict]:
    raw = _unwrap(payload)
    if not isinstance(raw, list):
        return []
    labels = {item["key"]: item["label"] for item in group.get("item_fields") or []}
    out: list[dict] = []
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        row = {}
        for key, label in labels.items():
            if key in entry:
                row[label] = _deep_unwrap(entry[key])
            elif key == "status" and "designation" in entry:
                row[label] = _deep_unwrap(entry["designation"])
            else:
                for ek, ev in entry.items():
                    if compact_label(ek) == compact_label(key) or compact_label(ek) == compact_label(label):
                        row[label] = _deep_unwrap(ev)
                        break
                if key == "status" and label not in row:
                    for ek, ev in entry.items():
                        if "designation" in compact_label(ek):
                            row[label] = _deep_unwrap(ev)
                            break
        if row:
            out.append(row)
    return out


def _unwrap(payload: Any) -> Any:
    return _deep_unwrap(payload)


def _deep_unwrap(payload: Any) -> Any:
    value = payload
    for _ in range(8):
        if isinstance(value, dict) and "value" in value:
            value = value.get("value")
            continue
        if isinstance(value, dict) and "original_value" in value and len(value) <= 3:
            value = value.get("original_value")
            continue
        break
    return value


_GST_RAW_KEY_ALIASES = {
    "registration_no": "registration_number",
    "regn_number": "registration_number",
    "registration": "registration_number",
    "registration_number": "registration_number",
    "gst_registration_number": "registration_number",
    "gstin": "gstin_number",
    "gstin_no": "gstin_number",
    "gstin_number": "gstin_number",
    "gst_in": "gstin_number",
    "goodsandservicestaxidentificationnumber": "gstin_number",
    "goodsandservicetaxidentificationnumber": "gstin_number",
    "gstidentificationnumber": "gstin_number",
    "tan": "tan",
    "tan_no": "tan",
    "tan_number": "tan",
    "tax_deduction_account_number": "tan",
    "tax_deduction_and_collection_account_number": "tan",
    "legal_name": "legal_name",
    "legal_name_of_business": "legal_name",
    "name_of_business": "legal_name",
    "trade_name": "trade_name",
    "tradename": "trade_name",
    "trade_name_if_any": "trade_name",
    "trade_name_of_business": "trade_name",
    "constitution": "constitution_of_business",
    "constitution_of_business": "constitution_of_business",
    "constitution_of_business_type": "constitution_of_business",
    "address": "address",
    "principal_place_of_business": "address",
    "principal_place_of_business_address": "address",
    "address_of_principal_place_of_business": "address",
    "address_of_principal_place": "address",
    "principal_address": "address",
    "place_of_business": "address",
    "additional_places_of_business": "additional_places_of_business_count",
    "additional_place_of_business": "additional_places_of_business_count",
    "additional_places_of_business_count": "additional_places_of_business_count",
    "total_number_of_additional_places_of_business": "additional_places_of_business_count",
    "total_no_of_additional_places_of_business": "additional_places_of_business_count",
    "no_of_additional_places_of_business": "additional_places_of_business_count",
    "number_of_additional_places_of_business": "additional_places_of_business_count",
    "additional_places": "additional_places_of_business_count",
    "managing_directors": "managing_directors",
    "managing_director": "managing_directors",
    "managing_director_details": "managing_directors",
    "managing_directors_details": "managing_directors",
    "details_of_managing_directors": "managing_directors",
    "details_of_managing_director": "managing_directors",
}

_GST_DIRECTOR_CELL_ALIASES = {
    "director_name": "name",
    "md_name": "name",
    "name": "name",
    "designation": "status",
    "designation_status": "status",
    "designationstatus": "status",
    "status": "status",
    "resident_state": "resident_of_state",
    "residentofstate": "resident_of_state",
    "state": "resident_of_state",
    "resident": "resident_of_state",
    "resident_of_state": "resident_of_state",
}


def _remap_raw_field_keys(fields: dict, rule_key: str) -> dict:
    if rule_key != "gst":
        return fields
    out: dict = {}
    for key, payload in _flatten_gst_containers(fields).items():
        compact = compact_label(key)
        canonical = _gst_canonical_key(compact)
        target = canonical or key
        if target == "managing_directors":
            payload = _coerce_gst_directors_payload(payload)
        if target in out and not _gst_blank(_unwrap(payload)) and _gst_blank(_unwrap(out[target])):
            out[target] = payload
            continue
        if target in out and _gst_blank(_unwrap(payload)):
            continue
        if target == "address" and target in out:
            out[target] = _longer_gst_address(out[target], payload)
            continue
        out[target] = payload
    out, flat_directors = _gst_directors_from_flat(out)
    if flat_directors is not None:
        out["managing_directors"] = _coerce_gst_directors_payload(flat_directors)
    assembled = _assemble_gst_address(out, _flatten_gst_containers(fields))
    if assembled:
        out["address"] = _longer_gst_address(out.get("address"), assembled)
    return out


def _gst_canonical_key(compact: str) -> str | None:
    canonical = _GST_RAW_KEY_ALIASES.get(compact)
    if canonical:
        return canonical
    for alias, target in _GST_RAW_KEY_ALIASES.items():
        if compact == compact_label(alias):
            return target
    if "tradename" in compact:
        return "trade_name"
    if "legalname" in compact:
        return "legal_name"
    if "gstin" in compact or "gstidentification" in compact:
        return "gstin_number"
    if "additionalplace" in compact:
        return "additional_places_of_business_count"
    if _gst_directors_heading(compact):
        return "managing_directors"
    from app.services.gst_extraction_service import is_gst_principal_address, is_tan_label

    if is_tan_label(compact):
        return "tan"
    if is_gst_principal_address(compact):
        return "address"
    if compact in {"registrationnumber", "registrationno"}:
        return "registration_number"
    return None


def _flatten_gst_containers(fields: dict) -> dict:
    out: dict = {}
    for key, payload in fields.items():
        if compact_label(key) not in {"certificatepanel", "certificate", "gstcertificate"}:
            out[key] = payload
            continue
        nested = _unwrap(payload)
        if not isinstance(nested, dict):
            out[key] = payload
            continue
        for sub_key, sub_value in nested.items():
            wrapped = sub_value if isinstance(sub_value, dict) and "value" in sub_value else {"value": sub_value}
            if sub_key not in out or (_gst_blank(_unwrap(out[sub_key])) and not _gst_blank(_unwrap(wrapped))):
                out[sub_key] = wrapped
    return out


def _gst_directors_heading(compact: str) -> bool:
    """'Details of Managing Directors', and the printed 'Managing / Whole-time Directors and Key Managerial Persons'."""
    if "managingdirector" in compact or "keymanagerial" in compact or "wholetimedirector" in compact:
        return True
    return "managing" in compact and "director" in compact


_FLAT_DIRECTOR_CELL_RE = re.compile(
    r"^(?:(?:md|director|managing_director)_?)?(?P<pre>\d+)?_?"
    r"(?P<cell>name|designation_status|designation|status|resident_of_state|resident_state|resident)_?(?P<post>\d+)?$"
)


def _gst_directors_from_flat(fields: dict) -> tuple[dict, dict | None]:
    """Name / Designation-Status / Resident of State returned as flat keys, one set per person.

    Returns the remaining fields and a managing_directors payload (or None). The keys are only
    used when the model did not return a managing-directors table.
    """
    if "managing_directors" in fields:
        return fields, None
    groups: dict[int, dict[str, Any]] = {}
    used: list[str] = []
    for key, payload in fields.items():
        slug = re.sub(r"[^a-z0-9]+", "_", str(key).lower()).strip("_")
        match = _FLAT_DIRECTOR_CELL_RE.match(slug)
        if not match or _gst_blank(_unwrap(payload)):
            continue
        index = int(match.group("pre") or match.group("post") or 0)
        groups.setdefault(index, {})[match.group("cell")] = _unwrap(payload)
        used.append(key)
    people = [
        groups[index]
        for index in sorted(groups)
        if groups[index].get("name") and _gst_director_name_ok(groups[index].get("name"))
    ]
    if not people:
        return fields, None
    rows = []
    for person in people:
        status = person.get("designation_status") or person.get("designation") or person.get("status")
        resident = person.get("resident_of_state") or person.get("resident_state") or person.get("resident")
        row = {"name": person["name"]}
        if status:
            row["status"] = status
        if resident:
            row["resident_of_state"] = resident
        rows.append(row)
    remaining = {key: payload for key, payload in fields.items() if key not in used}
    return remaining, {"value": rows}


def _coerce_gst_directors_payload(payload: Any) -> Any:
    raw = _unwrap(payload)
    if isinstance(raw, str) and raw.strip():
        names = [part.strip() for part in re.split(r"[\n;]+", raw) if part.strip() and _gst_director_name_ok(part.strip())]
        raw = [{"name": name} for name in names]
    if isinstance(raw, dict):
        lists = {key: _unwrap(cell) for key, cell in raw.items() if isinstance(_unwrap(cell), list)}
        if len(lists) >= 2 and not any(isinstance(item, dict) for cells in lists.values() for item in cells):
            width = max(len(cells) for cells in lists.values())
            raw = [{key: cells[pos] for key, cells in lists.items() if pos < len(cells)} for pos in range(width)]
        else:
            raw = [raw]
    if not isinstance(raw, list):
        return payload
    rows = []
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        row = {}
        for key, value in entry.items():
            canonical = _GST_DIRECTOR_CELL_ALIASES.get(compact_label(key), key)
            row[canonical] = _deep_unwrap(value)
        normalized = _normalize_gst_director_row(row)
        if normalized:
            rows.append(normalized)
    return {"value": rows} if rows else payload


_GST_BLANK_TEXT = frozenset({"-", "--", "—", "–", "n/a", "n.a", "n.a.", "null", "none"})

_INDIAN_STATES_GST = frozenset(
    {
        "andhra pradesh",
        "arunachal pradesh",
        "assam",
        "bihar",
        "chhattisgarh",
        "goa",
        "gujarat",
        "haryana",
        "himachal pradesh",
        "jharkhand",
        "karnataka",
        "kerala",
        "ladakh",
        "madhya pradesh",
        "maharashtra",
        "manipur",
        "meghalaya",
        "mizoram",
        "nagaland",
        "odisha",
        "orissa",
        "punjab",
        "rajasthan",
        "sikkim",
        "tamil nadu",
        "telangana",
        "tripura",
        "uttar pradesh",
        "uttarakhand",
        "west bengal",
        "delhi",
        "jammu and kashmir",
        "puducherry",
        "chandigarh",
    }
)


def _gst_director_name_ok(name: Any) -> bool:
    text = stringify(name)
    if not text:
        return False
    cleaned = re.sub(r"\s+", " ", text).strip(" ,.;:-")
    if len(cleaned) < 3:
        return False
    lower = cleaned.lower()
    if lower in _INDIAN_STATES_GST:
        return False
    words = lower.split()
    if words and all(word in _INDIAN_STATES_GST for word in words):
        return False
    latin = re.findall(r"[A-Za-z]{2,}", cleaned)
    return bool(latin) and any(len(word) >= 3 for word in latin)


def _gst_blank_text(text: str | None) -> bool:
    if text is None:
        return True
    stripped = text.strip().lower()
    if not stripped:
        return True
    return stripped in _GST_BLANK_TEXT


def _gst_blank(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return _gst_blank_text(value)
    if isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        return False
    if isinstance(value, dict):
        if "value" in value and set(value.keys()) <= {
            "value",
            "bbox_norm",
            "label",
            "original_value",
            "confidence",
        }:
            return _gst_blank(value.get("value"))
        return all(_gst_blank(cell) for cell in value.values()) if value else True
    if isinstance(value, list):
        return len(value) == 0 or all(_gst_blank(item) for item in value)
    return _gst_blank_text(stringify(value))


def _normalize_gst_director_row(row: dict) -> dict:
    """Split fused GST name cells and emit canonical row labels (Name, Designation/Status, Resident of State)."""
    from app.services.aoa_extraction_service import _split_person_cell, split_fused_name

    if not isinstance(row, dict):
        return {}
    out = {key: _deep_unwrap(cell) for key, cell in row.items() if not _gst_blank(cell)}
    raw_name = ""
    for key in ("Name", "name", "director_name", "Director Name"):
        if out.get(key):
            raw_name = stringify(out.get(key)) or ""
            break
    if not raw_name.strip():
        for key, cell in out.items():
            compact = compact_label(str(key))
            if compact in {"name", "directorname", "directorsname", "fullname"}:
                raw_name = stringify(cell) or ""
                break
    head = raw_name.strip()
    if head:
        split_head, _tail = _split_person_cell(head)
        if split_head:
            head = split_head
        elif len(head.split()) > 6 or re.search(r"\b(?:d/o|s/o|w/o|r/o)\b", head, re.I):
            fused, _rest = split_fused_name(head)
            if fused:
                head = fused
        head = re.sub(r"\s+", " ", head).strip(" ,.;")
        if head and _gst_director_name_ok(head):
            out["Name"] = head
    for drop in ("name", "director_name", "Director Name", "status", "designation", "designation_status", "Status"):
        out.pop(drop, None)
    status = _deep_unwrap(row.get("Designation/Status") or row.get("designation_status") or row.get("status") or row.get("designation") or row.get("Status"))
    if not _gst_blank(status):
        out["Designation/Status"] = status
    resident = _deep_unwrap(
        row.get("Resident of State")
        or row.get("resident_of_state")
        or row.get("resident_state")
        or row.get("resident")
        or row.get("Resident of state")
    )
    if not _gst_blank(resident):
        out["Resident of State"] = resident
    if not out.get("Name"):
        return {}
    return out


def _split_gst_director_names(text: str) -> list[str]:
    """Several directors are sometimes returned in one name cell (newlines, semicolons, numbering)."""
    body = re.sub(r"\s+", " ", (stringify(text) or "").strip())
    if not body:
        return []
    chunks: list[str] = []
    for segment in re.split(r"[\n;]+", body):
        segment = segment.strip(" ,;")
        if not segment:
            continue
        numbered = [part.strip(" ,;") for part in re.split(r"\s*\d{1,2}[.)]\s+", segment) if part.strip(" ,;")]
        if len(numbered) >= 2:
            chunks.extend(numbered)
        else:
            and_parts = [part.strip(" ,;") for part in re.split(r"\s+(?:and|&)\s+", segment, flags=re.I) if part.strip(" ,;")]
            chunks.extend(and_parts if len(and_parts) >= 2 else [segment])
    names: list[str] = []
    seen: set[str] = set()
    for chunk in chunks:
        normalized = _normalize_gst_director_row({"name": chunk})
        candidate = stringify(normalized.get("Name") or chunk).strip()
        if not candidate or not _gst_director_name_ok(candidate):
            continue
        key = compact_label(candidate)
        if key in seen:
            continue
        seen.add(key)
        names.append(candidate)
    return names


def _expand_gst_director_row(row: dict) -> list[dict]:
    name = stringify(row.get("Name") or "").strip()
    if not name:
        return []
    names = _split_gst_director_names(name)
    if len(names) <= 1:
        return [row]
    shared = {key: cell for key, cell in row.items() if key != "Name"}
    return [{**shared, "Name": director} for director in names]


def _gst_director_rows(value: Any) -> list[dict]:
    if not isinstance(value, list):
        return []
    rows: list[dict] = []
    index_by_name: dict[str, int] = {}
    for entry in value:
        if not isinstance(entry, dict) or _gst_blank(entry):
            continue
        cleaned = _normalize_gst_director_row({key: cell for key, cell in entry.items() if not _gst_blank(cell)})
        for variant in _expand_gst_director_row(cleaned):
            if not variant.get("Name"):
                continue
            name = compact_label(stringify(variant.get("Name")) or "")
            if name and name in index_by_name:
                current = rows[index_by_name[name]]
                for key, cell in variant.items():
                    if key not in current or _gst_blank(current.get(key)):
                        current[key] = cell
                continue
            if name:
                index_by_name[name] = len(rows)
            rows.append(variant)
    return rows


def _clean_gst_page_fields(fields: dict) -> dict:
    out: dict = {}
    for label, value in fields.items():
        if label == "Details of Managing Directors":
            rows = _gst_director_rows(value)
            if rows:
                out[label] = rows
            continue
        if label == "Address":
            from app.services.gst_extraction_service import join_gst_address

            joined = join_gst_address(value)
            if not _gst_blank(joined):
                out[label] = joined
            continue
        if label == "TAN":
            from app.services.gst_extraction_service import normalize_tan

            tan = normalize_tan(value)
            if tan:
                out[label] = tan
            continue
        if _gst_blank(value):
            continue
        out[label] = _collapse_gst_scalar(label, value)
    return out


def _collapse_gst_scalar(label: str, value: Any) -> Any:
    if label == "Details of Managing Directors" or not isinstance(value, str) or "\n" not in value:
        return value
    parts = [part.strip() for part in value.split("\n") if part.strip() and not _gst_blank_text(part)]
    unique: list[str] = []
    for part in parts:
        if label == "Address":
            # Address lines are components. Only a repeated line, or one inside a composed line, is dropped.
            if part not in unique:
                unique.append(part)
            continue
        if any(part == kept or part in kept or kept in part for kept in unique):
            if any(kept in part and part != kept for kept in unique):
                unique = [part if kept in part else kept for kept in unique]
            continue
        unique.append(part)
    if not unique:
        return value
    if label in {"GSTIN Number", "Legal Name", "Trade Name", "Registration Number", "TAN"}:
        return unique[0]
    if label == "Address":
        return ", ".join(_complete_address_parts(unique))
    return unique[0] if len(unique) == 1 else "\n".join(unique)


def _complete_address_parts(parts: list[str]) -> list[str]:
    """Drop a fragment that is already inside a longer line. Keep every other component."""
    from app.services.gst_extraction_service import absorbed_fragment

    kept: list[str] = []
    for part in parts:
        if any(absorbed_fragment(part, other) for other in parts):
            continue
        if part not in kept:
            kept.append(part)
    return kept or parts


_GST_ADDRESS_HEADING_RE = re.compile(
    r"(?:address\s+of\s+(?:the\s+)?principal\s+place\s+of\s+business|principal\s+place\s+of\s+business)\s*[:\-]?\s*(?P<body>.+)",
    re.I | re.S,
)
_GST_ADDRESS_STOP_RE = re.compile(
    r"\b(?:legal\s+name|trade\s+name|constitution|gstin|goods\s+and\s+services\s+tax|additional\s+place|"
    r"date\s+of\s+|type\s+of\s+registration|period\s+of\s+validity|particulars\s+of)\b",
    re.I,
)
_GST_PIN_RE = re.compile(r"\b\d{6}\b")
_GST_PART_KEYS = ("building", "premises", "floor", "street", "road", "locality", "city", "district", "pincode")


def _gst_address_part(compact: str) -> bool:
    from app.services.gst_extraction_service import is_non_address_key

    if not compact or is_non_address_key(compact):
        return False
    if any(token in compact for token in ("additional", "email", "gstin", "director", "resident", "managing")):
        return False
    if compact in {"city", "state", "district", "pin", "pincode", "road", "street", "building"}:
        return True
    return any(compact == part or compact.endswith(part) or compact.startswith(part) for part in _GST_PART_KEYS)


def _gst_tan_or_contact_key(compact: str) -> bool:
    """Keys of GST fields that are not part of the address (TAN, PAN, phone, mobile, dates)."""
    from app.services.gst_extraction_service import is_tan_label

    return (
        is_tan_label(compact)
        or compact in {"pan", "panno", "pannumber", "mobile", "mobileno", "phone", "phoneno", "telephone", "contact"}
        or compact.startswith(("mobile", "phone", "contact", "dateof"))
    )


def _gst_address_in_text(text: str) -> str:
    match = _GST_ADDRESS_HEADING_RE.search(text or "")
    if not match:
        return ""
    body = match.group("body")
    stop = _GST_ADDRESS_STOP_RE.search(body)
    if stop:
        body = body[: stop.start()]
    body = re.sub(r"\s+", " ", body).strip(" ,;:-")
    if _GST_PIN_RE.search(body) or ("," in body and re.search(r"\d", body)):
        return body
    return ""


def _assemble_gst_address(mapped: dict, raw_fields: dict) -> str:
    """Principal-place address from its heading, from split lines, or from a value that still contains the heading."""
    from app.services.gst_extraction_service import is_gst_principal_address, join_gst_address

    parts: list[Any] = []
    if mapped.get("address") is not None:
        parts.append(mapped.get("address"))
    for key, payload in (raw_fields or {}).items():
        compact = compact_label(str(key))
        if "additional" in compact or "email" in compact or "gstin" in compact or _gst_tan_or_contact_key(compact):
            continue
        if is_gst_principal_address(compact) or _gst_address_part(compact):
            parts.append(payload)
            continue
        text = stringify(_unwrap(payload)) or ""
        found = _gst_address_in_text(text)
        if found:
            parts.append(found)
    joined = join_gst_address(*parts)
    if _GST_PIN_RE.search(joined or ""):
        return joined
    for key, payload in (raw_fields or {}).items():
        compact = compact_label(str(key))
        if any(token in compact for token in ("gstin", "additional", "email", "legal", "trade", "constitution", "registration", "director", "managing")):
            continue
        if _gst_tan_or_contact_key(compact):
            continue
        text = re.sub(r"\s+", " ", (stringify(_unwrap(payload)) or "")).strip()
        if len(text) < 20 or "," not in text or not _GST_PIN_RE.search(text):
            continue
        if re.fullmatch(r"[0-9A-Za-z]{15}", text.replace(" ", "")):
            continue
        parts.append(text)
    return join_gst_address(*parts)


def _longer_gst_address(existing: Any, incoming: Any) -> Any:
    current = stringify(_unwrap(existing)) or ""
    new = stringify(_unwrap(incoming)) or ""
    current = current.strip()
    new = new.strip()
    if not current:
        return incoming
    if not new or new == current or new in current:
        return existing
    if current in new or len(new) > len(current):
        return incoming
    return existing


def _merge_gst_field(merged: dict, label: str, value: Any) -> dict:
    """Keep the first successful GST value. Later pages must not repeat or erase it."""
    if label == "Details of Managing Directors":
        incoming = _gst_director_rows(value)
        if not incoming:
            return merged
        merged[label] = _gst_director_rows(_gst_director_rows(merged.get(label)) + incoming)
        return merged
    if _gst_blank(value):
        return merged
    value = _collapse_gst_scalar(label, value)
    if label not in merged or _gst_blank(merged.get(label)):
        merged[label] = value
        return merged
    if label == "Address":
        merged[label] = _prefer_longer_gst_text(merged[label], value)
    return merged


def _prefer_longer_gst_text(existing: Any, value: Any) -> Any:
    return _longer_gst_address(existing, value)


def _finalize_gst_fields(labeled: dict, rule_key: str) -> dict:
    if rule_key != "gst":
        return labeled
    out = dict(labeled)
    directors = _gst_director_rows(out.get("Details of Managing Directors"))
    if directors:
        out["Details of Managing Directors"] = directors
        status_parts = [
            str(row.get("Designation/Status") or row.get("Status")).strip()
            for row in directors
            if row.get("Designation/Status") or row.get("Status")
        ]
        if status_parts:
            out["Designation/Status"] = status_parts[0] if len(status_parts) == 1 else "; ".join(status_parts)
    else:
        out.pop("Details of Managing Directors", None)
    for label in (
        "Registration Number",
        "Legal Name",
        "Trade Name",
        "Constitution of Business",
        "Address",
        "GSTIN Number",
        "TAN",
        "Total Number of Additional places of business",
    ):
        if label not in out:
            continue
        if _gst_blank(out.get(label)):
            out.pop(label, None)
            continue
        out[label] = _collapse_gst_scalar(label, out[label])
    if _gst_blank(out.get("Address")):
        for alt in ("Principal Place Of Business", "Principal place of business"):
            if not _gst_blank(out.get(alt)):
                out["Address"] = out.pop(alt) if alt in out else out.get(alt)
                break
    from app.services.gst_extraction_service import join_gst_address

    joined = join_gst_address(out.get("Address"))
    if not _gst_blank(joined):
        out["Address"] = joined
    else:
        out.pop("Address", None)
    return out


def _is_empty(value: Any) -> bool:
    return value is None or value == "" or value == []


def _title_key(key: str) -> str:
    return key.replace("_", " ").strip().title() if "_" in key else key


def _filter_to_profile(fields: dict, spec: dict) -> dict:
    allowed = _allowed_labels(spec)
    if not allowed:
        return fields
    out: dict = {}
    for label, value in (fields or {}).items():
        if label in allowed:
            out[label] = value
            continue
        match = _match_allowed_label(label, allowed)
        if match:
            out[match] = value
    return out


def _allowed_labels(spec: dict) -> set[str]:
    labels = {item["label"] for item in spec.get("scalar_fields") or []}
    for group in spec.get("repeating_groups") or []:
        labels.add(group["label"])
    return labels


def _match_allowed_label(label: str, allowed: set[str]) -> str | None:
    compact = compact_label(label)
    best = None
    best_score = 0
    for candidate in allowed:
        score = fuzz.token_set_ratio(compact, compact_label(candidate))
        if score > best_score and score >= 88:
            best_score = score
            best = candidate
    return best


def reapply_business_profile_to_pages(document: dict, rule_key: str) -> dict:
    """Re-normalize after rule_key was inferred post page-1 OCR."""
    if rule_key not in load_business_field_specs():
        return document
    return apply_business_document_profile(document, rule_key)


def _br_director_names_from_rows(rows: Any) -> list[str]:
    names: list[str] = []
    seen: set[str] = set()
    if not isinstance(rows, list):
        return names
    for row in rows:
        if isinstance(row, dict):
            text = str(row.get("Name") or row.get("name") or "").strip()
        else:
            text = str(_unwrap(row) or "").strip()
        if not text:
            continue
        key = compact_label(text)
        if key in seen:
            continue
        seen.add(key)
        names.append(text)
    return names


def _merge_br_directors(labeled: dict, rule_key: str) -> dict:
    if rule_key != "br":
        return labeled
    out = dict(labeled)
    names: list[str] = []

    def absorb(payload: Any) -> None:
        if isinstance(payload, list):
            names.extend(_br_director_names_from_rows(payload))
        elif isinstance(payload, dict):
            names.extend(_br_director_names_from_rows([payload]))
        else:
            for part in re.split(r"[;\n]", stringify(payload) or ""):
                text = part.strip()
                if text:
                    names.append(text)

    if "Directors Name" in out:
        absorb(out.pop("Directors Name"))
    for key in (
        "directors_name",
        "directors_mentioned",
        "individuals",
        "Individual",
        "individual",
        "authorised_signatories",
        "authorized_signatories",
        "signatories",
    ):
        if key in out:
            absorb(out.pop(key))

    deduped: list[str] = []
    seen: set[str] = set()
    for name in names:
        token = compact_label(name)
        if token in seen:
            continue
        seen.add(token)
        deduped.append(name)
    if deduped:
        out["Directors Name"] = deduped[0] if len(deduped) == 1 else "; ".join(deduped)
    return out


def _merge_field(merged: dict, label: str, value: Any, *, rule_key: str | None = None) -> dict:
    if rule_key == "moa":
        return _merge_moa_field(merged, label, value)
    if label not in merged or merged[label] in (None, "", []):
        merged[label] = value
        return merged
    existing = merged[label]
    if isinstance(existing, list) and isinstance(value, list):
        merged[label] = existing + value
    elif isinstance(value, list):
        merged[label] = value
    elif rule_key == "gst" and label in _GST_CONCAT_LABELS:
        merged[label] = _concat_scalar_pages(existing, value)
    elif stringify(existing) != stringify(value):
        merged[label] = value
    return merged


_MOA_CONCAT_LABELS = frozenset(
    {
        "Objects pursued by company (1ST PAGE)",
        "Name (entity)",
    }
)

_GST_CONCAT_LABELS = frozenset(
    {
        "Address",
        "Legal Name",
        "Trade Name",
    }
)


def _concat_scalar_pages(existing: Any, value: Any) -> Any:
    a = (stringify(existing) or "").strip()
    b = (stringify(value) or "").strip()
    if not a:
        return value
    if not b or a == b:
        return existing
    if b in a:
        return existing
    if a in b:
        return value
    # The same text read again (spacing, line breaks or punctuation differ) is not a new record.
    ca, cb = compact_label(a), compact_label(b)
    if ca and cb:
        if cb in ca:
            return existing
        if ca in cb:
            return value
    return f"{a}\n{b}".strip()


_MOA_BLANK_TEXT = frozenset(
    {
        "-",
        "--",
        "—",
        "–",
        "n/a",
        "n.a",
        "n.a.",
        "na",
        "null",
        "none",
        "nil",
        "not available",
        "notapplicable",
    }
)


def _moa_blank_text(text: str | None) -> bool:
    if text is None:
        return True
    stripped = text.strip().lower()
    if not stripped:
        return True
    if stripped in _MOA_BLANK_TEXT:
        return True
    compact = "".join(ch for ch in stripped if ch.isalnum())
    return compact in {"na", "null", "none", "nil", "notavailable", "notapplicable"}


def _moa_blank(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return _moa_blank_text(value)
    if isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        return False
    if isinstance(value, dict):
        if "value" in value and set(value.keys()) <= {
            "value",
            "bbox_norm",
            "label",
            "original_value",
            "confidence",
        }:
            return _moa_blank(value.get("value"))
        return all(_moa_blank(cell) for cell in value.values()) if value else True
    if isinstance(value, list):
        return len(value) == 0 or all(_moa_blank(item) for item in value)
    return _moa_blank_text(stringify(value))


def _director_identity(row: dict) -> str:
    name = compact_label(stringify(row.get("Name")) or "")
    din = compact_label(stringify(row.get("DIN/ PAN/ Passport No.")) or "")
    if name:
        return f"name:{name}"
    return f"din:{din}"


def _useful_director_rows(value: Any) -> list[dict]:
    if not isinstance(value, list):
        return []
    rows: list[dict] = []
    index_by_ident: dict[str, int] = {}
    for entry in value:
        if not isinstance(entry, dict) or _moa_blank(entry):
            continue
        cleaned = {key: cell for key, cell in entry.items() if not _moa_blank(cell)}
        if not cleaned:
            continue
        ident = _director_identity(cleaned)
        if ident in index_by_ident:
            current = rows[index_by_ident[ident]]
            for key, cell in cleaned.items():
                if key not in current or _moa_blank(current.get(key)):
                    current[key] = cell
            continue
        index_by_ident[ident] = len(rows)
        rows.append(cleaned)
    return rows


def _union_director_rows(existing: list[dict], incoming: list[dict]) -> list[dict]:
    return _useful_director_rows(list(existing) + list(incoming))


def _clean_moa_page_fields(fields: dict) -> dict:
    out: dict = {}
    for label, value in fields.items():
        if label == "Director":
            rows = _useful_director_rows(_moa_subscriber_rows(value))
            if rows:
                out[label] = rows
            continue
        if _moa_blank(value):
            continue
        out[label] = value
    return out


def _moa_subscriber_rows(value: Any) -> Any:
    """Subscriber rows whose Name cell still holds the address are split into Name and Address.

    The MOA table prints name, address, description and occupation in one column, often with no
    D/o or S/o between the name and the address. Nothing is added; the printed text is cut in two.
    """
    if not isinstance(value, list):
        return value
    from app.services.aoa_extraction_service import normalize_subscriber_row

    return [normalize_subscriber_row(row) if isinstance(row, dict) else row for row in value]


def _merge_moa_field(merged: dict, label: str, value: Any) -> dict:
    """Keep MOA values already read on earlier pages. Blank later pages must not replace them."""
    if label == "Director":
        incoming = _useful_director_rows(_moa_subscriber_rows(value))
        if not incoming:
            return merged
        merged[label] = _union_director_rows(_useful_director_rows(merged.get(label)), incoming)
        return merged
    if _moa_blank(value):
        return merged
    if label not in merged or _moa_blank(merged.get(label)):
        merged[label] = value
        return merged
    if label in _MOA_CONCAT_LABELS:
        merged[label] = _concat_scalar_pages(merged[label], value)
    return merged


def _finalize_moa_fields(labeled: dict, rule_key: str) -> dict:
    if rule_key != "moa":
        return labeled
    out = dict(labeled)
    rows = _useful_director_rows(out.get("Director"))
    if rows:
        out["Director"] = rows
    else:
        out.pop("Director", None)
    dins: list[str] = []
    for row in rows:
        text = (stringify(row.get("DIN/ PAN/ Passport No.")) or "").strip()
        if text and not _moa_blank_text(text) and text not in dins:
            dins.append(text)
    if dins and _moa_blank(out.get("DIN/ PAN/ Passport No.")):
        out["DIN/ PAN/ Passport No."] = dins[0] if len(dins) == 1 else "\n".join(dins)
    for label in ("Name (entity)", "Objects pursued by company (1ST PAGE)"):
        if label in out and _moa_blank(out.get(label)):
            out.pop(label, None)
    return out


_COMPANY_WORDS_RE = re.compile(
    r"\b(?:private|pvt|limited|ltd|llp|llc|inc|incorporated|corporation|corp|company|co)\b\.?", re.I
)
_ENTITY_NAME_LABEL_RE = re.compile(
    r"^\s*(?:the\s+)?(?:"
    r"(?:articles|memorandum)\s+of\s+association\s+of\s*[:\-–]?\s*"
    r"|(?:name\s+of\s+(?:the\s+)?(?:company|entity)|company\s+name|entity\s+name|name)\s*(?:is|are|:|-|–)\s*"
    r")",
    re.I,
)


def _clean_entity_name(value: Any) -> str:
    """Company name as printed: no field label in front, one line, no quotes."""
    text = stringify(_unwrap(value)) or ""
    text = _ENTITY_NAME_LABEL_RE.sub("", text.strip())
    text = re.sub(r"\s+", " ", text).strip(" \"'“”‘’.,;:-")
    if not text or _moa_blank_text(text):
        return ""
    return text


def _is_company_like(text: str) -> bool:
    return bool(_COMPANY_WORDS_RE.search(text or ""))


def _finalize_entity_name(labeled: dict, rule_key: str) -> dict:
    """MOA/AOA company name: the labelled company field, never a director's name.

    A value equal to (or inside) a Subscriber/Director name is dropped. When several pages
    returned a name, the one that reads like a company wins.
    """
    if rule_key not in {"moa", "aoa"} or "Name (entity)" not in labeled:
        return labeled
    out = dict(labeled)
    raw = stringify(out.get("Name (entity)")) or ""
    directors: list[str] = []
    for row in out.get("Director") or []:
        if isinstance(row, dict):
            name = compact_label(stringify(row.get("Name")) or "")
            if name:
                directors.append(name)
    candidates: list[str] = []
    for part in raw.split("\n"):
        cleaned = _clean_entity_name(part)
        if not cleaned or cleaned in candidates:
            continue
        compact = compact_label(cleaned)
        is_director = any(compact == name or (name in compact and not _is_company_like(cleaned)) for name in directors)
        if is_director:
            continue
        candidates.append(cleaned)
    if not candidates:
        out.pop("Name (entity)", None)
        return out
    out["Name (entity)"] = next((item for item in candidates if _is_company_like(item)), candidates[0])
    return out


def _merge_moa_scalars(labeled: dict, rule_key: str) -> dict:
    if rule_key != "moa":
        return labeled
    objects_label = "Objects pursued by company (1ST PAGE)"
    val = labeled.get(objects_label)
    if isinstance(val, str) and "\n" in val:
        parts = [p.strip() for p in val.split("\n") if p.strip()]
        deduped: list[str] = []
        for part in parts:
            compact = compact_label(part)
            # A block already shown (anywhere earlier, not only just before) is not shown again.
            if compact and any(compact in compact_label(kept) for kept in deduped):
                continue
            # A fuller read of an earlier block replaces it.
            deduped = [kept for kept in deduped if compact_label(kept) not in compact] if compact else deduped
            deduped.append(part)
        labeled[objects_label] = "\n".join(deduped)
    return labeled
