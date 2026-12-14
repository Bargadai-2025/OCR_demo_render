"""Simpler, page-wise JSON for Tab 3 human validation."""

from __future__ import annotations

import re
from typing import Any

from app.prompts.business_document_prompt import business_rule_keys
from app.services.business_document_extraction_service import apply_business_document_profile
from rapidfuzz import fuzz

from app.services.data_consistency_service import expected_fields_for
from app.services.normalization_service import compact_label
from app.services.field_mapping_service import map_extracted_fields, unpack_extracted_field
from app.services.normalization_service import stringify
from app.services.person_name_service import prefer_roman_holder_name


def build_validation_view(
    form_doc: dict,
    kyc_docs: list[dict],
    structured: dict | None,
    packet_scan: dict | None,
) -> dict:
    sections: list[dict] = []

    form_pages = packet_scan.get("form_pages") if packet_scan else None
    sections.append(_form_section(form_doc, form_pages))

    for doc in _group_same_document(kyc_docs):
        rule_key = doc.get("rule_document_type") or doc.get("document_type")
        if rule_key in business_rule_keys() and not doc.get("business_fields"):
            doc = apply_business_document_profile(doc, rule_key)
        sections.append(_attachment_section(doc, rule_key))

    _apply_company_pan_holders(sections)
    _unify_gst_missing(sections)
    _unify_coi_missing(sections)
    _unify_aoa_missing(sections)
    _unify_ubo_missing(sections)
    _unify_br_missing(sections)

    checks = []
    for item in (structured or {}).get("data_consistency_checks") or []:
        checks.append(
            {
                "description": item.get("description"),
                "status": item.get("status"),
                "left": item.get("left_value"),
                "right": item.get("right_value"),
            }
        )

    return {
        "how_to_read": (
            "Each section is one document. Pages list what was read on that PDF page. "
            "Use missing_fields to see what the matrix expected but OCR did not capture."
        ),
        "customer_type": (structured or {}).get("customer_type"),
        "form_template": {
            "id": form_doc.get("form_template_id"),
            "title": form_doc.get("form_template_title"),
        },
        "documents": sections,
        "directors_summary": _directors_summary(structured),
        "consistency_checks": checks,
    }


def _group_same_document(docs: list[dict]) -> list[dict]:
    """One tab per certificate. Contiguous pages that resolved to the same type stay together.

    A later document the classifier marked as a new copy of that type is left as its own entry.
    """
    grouped: list[dict] = []
    for doc in docs:
        if grouped and _continues_same_document(grouped[-1], doc):
            grouped[-1] = _join_document_pages(grouped[-1], doc)
        else:
            grouped.append(doc)
    return grouped


_IDENTITY_RULE_KEYS = frozenset({"pan", "aadhaar", "aadhar", "passport", "driving_licence", "individual"})


def _continues_same_document(previous: dict, doc: dict) -> bool:
    if doc.get("explicit_new_document"):
        return False
    previous_type = previous.get("rule_document_type") or previous.get("document_type")
    doc_type = doc.get("rule_document_type") or doc.get("document_type")
    if not previous_type or previous_type in ("unknown", "other") or previous_type != doc_type:
        return False
    # Each PAN / Aadhaar card is its own record — never merge contiguous identity pages.
    if previous_type in _IDENTITY_RULE_KEYS or doc_type in _IDENTITY_RULE_KEYS:
        return False
    previous_pages = [page for page in (previous.get("packet_pages") or []) if isinstance(page, int)]
    doc_pages = [page for page in (doc.get("packet_pages") or []) if isinstance(page, int)]
    if not previous_pages or not doc_pages:
        return False
    return min(doc_pages) == max(previous_pages) + 1


def _blank(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str) and not value.strip():
        return True
    if isinstance(value, (list, dict)) and not value:
        return True
    return False


def _join_document_pages(base: dict, extra: dict) -> dict:
    """Append already-read pages. Does not re-map fields."""
    joined = dict(base)
    seen = list(base.get("packet_pages") or [])
    for page in extra.get("packet_pages") or []:
        if page not in seen:
            seen.append(page)
    joined["packet_pages"] = seen
    joined["pages"] = list(base.get("pages") or []) + list(extra.get("pages") or [])
    if base.get("business_pages") or extra.get("business_pages"):
        joined["business_pages"] = list(base.get("business_pages") or []) + list(extra.get("business_pages") or [])
    business_fields = dict(base.get("business_fields") or {})
    for key, value in (extra.get("business_fields") or {}).items():
        if _blank(business_fields.get(key)) and not _blank(value):
            business_fields[key] = value
    if business_fields:
        joined["business_fields"] = business_fields
    fields = dict(base.get("fields") or {})
    for key, value in (extra.get("fields") or {}).items():
        if key not in fields:
            fields[key] = value
    joined["fields"] = fields
    joined["page_count"] = len(seen) or len(joined["pages"])
    return joined


def _unify_gst_missing(sections: list[dict]) -> None:
    """One missing list for every GST section, using values from any GST page."""
    gst_sections = [section for section in sections if section.get("type") == "gst"]
    if not gst_sections:
        return
    from app.services.data_consistency_service import expected_fields_for
    from app.services.gst_extraction_service import (
        collect_gst_fields,
        fill_blank_gst_fields,
        gst_missing_labels,
        pages_field_maps,
    )

    expected: list[str] = []
    sources: list[dict] = []
    for section in gst_sections:
        sources.append(section.get("all_fields") or {})
        sources.extend(pages_field_maps(section.get("pages")))
        for label in section.get("expected_fields") or []:
            if label not in expected:
                expected.append(label)
    if not expected:
        expected = expected_fields_for("gst")
    found = collect_gst_fields(*sources)
    missing = gst_missing_labels(found, expected)
    for section in gst_sections:
        section["missing_fields"] = missing
        section["all_fields"] = fill_blank_gst_fields(section.get("all_fields") or {}, found)


def _unify_coi_missing(sections: list[dict]) -> None:
    """One missing list for every COI section, using values from any COI page."""
    coi_sections = [section for section in sections if section.get("type") == "coi"]
    if not coi_sections:
        return
    from app.services.coi_extraction_service import (
        coi_missing_labels,
        collect_coi_fields,
        fill_blank_coi_fields,
        pages_field_maps,
    )
    from app.services.data_consistency_service import expected_fields_for

    expected: list[str] = []
    sources: list[dict] = []
    for section in coi_sections:
        sources.append(section.get("all_fields") or {})
        sources.extend(pages_field_maps(section.get("pages")))
        for label in section.get("expected_fields") or []:
            if label not in expected:
                expected.append(label)
    if not expected:
        expected = expected_fields_for("coi")
    found = collect_coi_fields(*sources)
    missing = coi_missing_labels(found, expected)
    for section in coi_sections:
        section["missing_fields"] = missing
        section["all_fields"] = fill_blank_coi_fields(section.get("all_fields") or {}, found)


def _unify_aoa_missing(sections: list[dict]) -> None:
    """AOA director fields found on any page are not listed as missing on the others."""
    aoa_sections = [section for section in sections if section.get("type") == "aoa"]
    if not aoa_sections:
        return
    from app.services.aoa_extraction_service import aoa_blank, aoa_missing_labels, director_rows, promote_aoa_columns
    from app.services.data_consistency_service import expected_fields_for

    rows: list[dict] = []
    expected: list[str] = []
    for section in aoa_sections:
        rows.extend(director_rows((section.get("all_fields") or {}).get("Director")))
        for page in section.get("pages") or []:
            rows.extend(director_rows((page.get("fields") or {}).get("Director")))
        for label in section.get("expected_fields") or []:
            if label not in expected:
                expected.append(label)
    if not expected:
        expected = expected_fields_for("aoa")
    labeled = promote_aoa_columns({"Director": rows})
    missing = aoa_missing_labels(labeled, expected)
    for section in aoa_sections:
        section["missing_fields"] = missing
        fields = dict(section.get("all_fields") or {})
        for label, value in labeled.items():
            if aoa_blank(fields.get(label)):
                fields[label] = value
        section["all_fields"] = fields


def _unify_ubo_missing(sections: list[dict]) -> None:
    """When a UBO / CA disclosure was split into several sections, they are one document."""
    ubo_sections = [section for section in sections if section.get("type") == "ubo_ca"]
    if len(ubo_sections) < 2:
        return
    from app.services.data_consistency_service import expected_fields_for
    from app.services.ubo_extraction_service import unify_ubo_fields, with_unified_ubo

    expected: list[str] = []
    sources: list[dict] = []
    for section in ubo_sections:
        sources.append(section.get("all_fields") or {})
        sources.extend(page.get("fields") or {} for page in section.get("pages") or [])
        for label in section.get("expected_fields") or []:
            if label not in expected:
                expected.append(label)
    if not expected:
        expected = expected_fields_for("ubo_ca")
    labeled, missing = unify_ubo_fields(sources, expected)
    for section in ubo_sections:
        section["missing_fields"] = missing
        section["all_fields"] = with_unified_ubo(section.get("all_fields") or {}, labeled)


def _unify_br_missing(sections: list[dict]) -> None:
    """BR sections that were split stay one resolution: one pairing, one missing list."""
    br_sections = [section for section in sections if section.get("type") == "br"]
    if len(br_sections) < 2:
        return
    from app.services.br_extraction_service import unify_br_fields, with_unified_br
    from app.services.data_consistency_service import expected_fields_for

    sources: list[dict] = []
    for section in br_sections:
        sources.append(section.get("all_fields") or {})
        sources.extend(page.get("fields") or {} for page in section.get("pages") or [])
    labeled, missing = unify_br_fields(sources, expected_fields_for("br"))
    for section in br_sections:
        section["missing_fields"] = missing
        section["all_fields"] = with_unified_br(section.get("all_fields") or {}, labeled)


def _form_section(form_doc: dict, form_pages: list[int] | None) -> dict:
    from app.services.onboarding_form_sections import map_onboarding_form

    mapped = map_onboarding_form(form_doc, form_pages)
    pdf_pages = form_pages or [page.get("page") for page in form_doc.get("pages") or []]
    pdf_pages = [page for page in pdf_pages if not isinstance(page, int) or 1 <= page <= 6]
    return {
        "document": "Onboarding form",
        "type": "onboarding_form",
        "pdf_pages": pdf_pages,
        "pages": mapped["pages"],
        "all_fields": mapped["entity"],
        "entity_fields": mapped["entity"],
        "individuals": mapped["individuals"],
        "missing_fields": mapped["missing_entity"],
    }


def _scalar_key(value: Any) -> str:
    return compact_label(stringify(value) or "") if isinstance(value, (str, int, float)) else ""


def _dedupe_page_entries(pages: list[dict]) -> list[dict]:
    """One record per page, and a value read again on a later page is kept once.

    The first page keeps the value and lists every page it was printed on in field_pages, so the
    page references are not lost. The stored document is not changed.
    """
    merged: list[dict] = []
    by_number: dict[int, dict] = {}
    for entry in pages or []:
        if not isinstance(entry, dict):
            merged.append(entry)
            continue
        number = entry.get("page")
        existing = by_number.get(number) if isinstance(number, int) else None
        if existing is None:
            copy = dict(entry)
            copy["fields"] = dict(entry.get("fields") or {})
            merged.append(copy)
            if isinstance(number, int):
                by_number[number] = copy
            continue
        for label, value in (entry.get("fields") or {}).items():
            if _blank(existing["fields"].get(label)) and not _blank(value):
                existing["fields"][label] = value

    first_page: dict[tuple[str, str], dict] = {}
    for entry in merged:
        if not isinstance(entry, dict):
            continue
        number = entry.get("page")
        kept: dict[str, Any] = {}
        for label, value in entry["fields"].items():
            if isinstance(value, list):
                rows = []
                for row in value:
                    name = _scalar_key(row.get("Name")) if isinstance(row, dict) else ""
                    owner = first_page.get((label, f"row:{name}")) if name else None
                    if owner is not None and owner is not entry:
                        pages_of = owner.setdefault("field_pages", {}).setdefault(label, [owner.get("page")])
                        if number not in pages_of:
                            pages_of.append(number)
                        continue
                    if name:
                        first_page[(label, f"row:{name}")] = entry
                    rows.append(row)
                if rows:
                    kept[label] = rows
                continue
            key = _scalar_key(value)
            owner = first_page.get((label, key)) if key else None
            if owner is not None and owner is not entry:
                pages_of = owner.setdefault("field_pages", {}).setdefault(label, [owner.get("page")])
                if number not in pages_of:
                    pages_of.append(number)
                continue
            if key:
                first_page[(label, key)] = entry
            kept[label] = value
        entry["fields"] = kept
    return merged


def _attachment_section(doc: dict, rule_key: str | None) -> dict:
    title = doc.get("packet_label") or doc.get("filename") or rule_key or "Attachment"
    if rule_key == "aoa":
        pages_out = _dedupe_page_entries(doc.get("business_pages") or [])
        all_fields = doc.get("business_fields") or {}
        missing = doc.get("missing_expected_fields") or []
        expected = doc.get("expected_fields") or []
    elif doc.get("business_pages"):
        pages_out = _dedupe_page_entries(doc["business_pages"])
        all_fields = doc.get("business_fields") or {}
        missing = doc.get("missing_expected_fields") or []
        expected = doc.get("expected_fields") or []
    elif rule_key in {"aadhaar", "pan", "passport", "driving_licence", "individual"}:
        pages_out = [
            {
                "page": page.get("page"),
                "fields": _identity_page_fields(page, rule_key),
            }
            for page in doc.get("pages") or []
        ]
        all_fields = _identity_record_fields(doc, rule_key)
        if rule_key == "pan":
            all_fields = _relabel_company_pan_date(all_fields)
            for page in pages_out:
                page["fields"] = _relabel_company_pan_date(page.get("fields") or {})
        # Keep page fields aligned with the document-level record (no cross-page bleed).
        for page in pages_out:
            page_fields = dict(page.get("fields") or {})
            for label, value in all_fields.items():
                if _blank(page_fields.get(label)) and not _blank(value):
                    page_fields[label] = value
            page["fields"] = page_fields
        expected = expected_fields_for("individual")
        display_labels = _identity_display_labels(rule_key, _pan_holder_kind(all_fields) if rule_key == "pan" else None)
        missing = [label for label in display_labels if _blank(all_fields.get(label))]
        title = _identity_section_title(rule_key, all_fields, title)
    else:
        pages_out = [
            {
                "page": page.get("page"),
                "fields": _filter_kyc_page_fields(page, rule_key),
            }
            for page in doc.get("pages") or []
        ]
        all_fields = {}
        for page in pages_out:
            all_fields.update(page.get("fields") or {})
        expected = []
        missing = []

    return {
        "document": title,
        "type": rule_key or doc.get("document_type"),
        "pdf_pages": doc.get("packet_pages") or [p.get("page") for p in doc.get("pages") or []],
        "pages": pages_out,
        "all_fields": all_fields,
        "expected_fields": expected,
        "missing_fields": missing,
        "holder_name": (all_fields or {}).get("Name") if rule_key in {"aadhaar", "pan"} else None,
        "holder_kind": _pan_holder_kind(all_fields) if rule_key == "pan" else None,
    }


def _directors_summary(structured: dict | None) -> list[dict]:
    if not structured:
        return []
    rows = []
    for director in structured.get("directors") or []:
        identity = {}
        for slot, meta in (director.get("identity_documents") or {}).items():
            identity[slot] = {
                "filename": meta.get("filename"),
                "pages": meta.get("page_numbers"),
                "fields": meta.get("fields") or {},
                "missing_fields": meta.get("missing_expected_fields") or [],
            }
        rows.append(
            {
                "director": director.get("label"),
                "form_details": director.get("form_fields") or {},
                "kyc_documents": identity,
            }
        )
    return rows


def _flat_page_fields(page: dict) -> dict[str, Any]:
    out: dict[str, Any] = {}
    page_type = page.get("document_type")
    for item in map_extracted_fields(page.get("fields") or {}, page_type):
        out[item["original_field_name"]] = _plain(item.get("original_value"))
    return out


def _filter_kyc_page_fields(page: dict, rule_key: str | None) -> dict[str, Any]:
    if rule_key in {"aadhaar", "pan", "passport", "driving_licence", "individual"}:
        return _identity_page_fields(page, rule_key)
    return _flat_page_fields(page)


_NAME_CANONICAL_KEYS = frozenset({"account_holder_name", "applicant_full_name"})

_IDENTITY_CANONICAL_LABELS = {
    "account_holder_name": "Name",
    "applicant_full_name": "Name",
    "pan": "PAN Number",
    "aadhaar": "Aadhaar Number",
    "date_of_birth": "DOB",
    "address": "Address",
    "permanent_address": "Address",
}


def _identity_display_labels(rule_key: str | None, holder_kind: str | None = None) -> list[str]:
    if rule_key == "pan":
        if holder_kind == "company":
            return ["Name", "PAN Number", "Date of Incorporation"]
        return ["Name", "PAN Number", "DOB"]
    if rule_key in {"aadhaar", "aadhar"}:
        return ["Name", "Aadhaar Number", "DOB", "Address"]
    return ["Name", "PAN Number", "Aadhaar Number", "DOB", "Address"]


def _identity_fields_from_mapped(fields: dict | None, document_type: str | None) -> dict[str, Any]:
    """Map OCR labels onto stable viewer fields without mixing unrelated keys."""
    out: dict[str, Any] = {}
    seen_values: list[Any] = []
    name_candidates: list[tuple[str, str]] = []
    for item in map_extracted_fields(fields or {}, document_type):
        value = _plain(item.get("original_value"))
        if _blank(value):
            continue
        seen_values.append(value)
        canonical = str(item.get("canonical") or item.get("canonical_field") or "")
        origin = str(item.get("original_field_name") or "Name")
        if canonical in _NAME_CANONICAL_KEYS:
            name_candidates.append((origin, str(value)))
            continue
        label = _IDENTITY_CANONICAL_LABELS.get(canonical)
        # A date printed as "Date of Incorporation / Formation" is never a birth date, whatever
        # semantic name the model attached to it.
        if _incorporation_date_label(item.get("original_field_name")):
            label = "Date of Incorporation"
        if not label:
            continue
        if label == "Name":
            name_candidates.append((origin, str(value)))
            continue
        if _blank(out.get(label)):
            out[label] = value
    if str(document_type or "").lower() == "pan" and _blank(out.get("PAN Number")):
        # The card prints the number under its title with no label of its own, so the model may
        # name that key anything. A value that is exactly a PAN is the card's PAN.
        for value in seen_values:
            candidate = re.sub(r"[^A-Za-z0-9]", "", str(value or "")).upper()
            if _PAN_VALUE_RE.match(candidate):
                out["PAN Number"] = candidate
                break
    # Aliases expected by matrix / older UI paths.
    if not _blank(out.get("PAN Number")):
        out.setdefault("PAN", out["PAN Number"])
    if not _blank(out.get("Aadhaar Number")):
        out.setdefault("Aadhaar", out["Aadhaar Number"])
    if not _blank(out.get("DOB")):
        out.setdefault("Date of Birth", out["DOB"])
    if name_candidates:
        roman, _raw_hindi = prefer_roman_holder_name(name_candidates)
        if roman:
            out["Name"] = roman
    return out


_PAN_VALUE_RE = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")


def _incorporation_date_label(original: Any) -> bool:
    compact = compact_label(str(original or ""))
    return "incorporation" in compact or "formation" in compact


def _relabel_company_pan_date(fields: dict[str, Any], company_name: str | None = None) -> dict[str, Any]:
    """A company PAN card carries a date of incorporation, not a date of birth.

    Individual PAN cards are left alone. The company decision is the same one the PAN tab
    already uses, so the two stay consistent.
    """
    if not fields or _pan_holder_kind(fields, company_name) != "company":
        return fields
    fixed = dict(fields)
    moved = None
    for label in ("DOB", "Date of Birth"):
        if label in fixed:
            value = fixed.pop(label)
            if moved is None and not _blank(value):
                moved = value
    if moved is not None and _blank(fixed.get("Date of Incorporation")):
        fixed["Date of Incorporation"] = moved
    return fixed


def _name_candidates_from_flat(flat: dict[str, Any]) -> list[tuple[str, str]]:
    candidates: list[tuple[str, str]] = []
    for key, value in (flat or {}).items():
        if _blank(value):
            continue
        ck = compact_label(str(key))
        if ck == "name" or "name" in ck:
            candidates.append((str(key), str(_plain(value))))
    return candidates


def _identity_page_fields(page: dict, rule_key: str | None) -> dict[str, Any]:
    mapped = _identity_fields_from_mapped(page.get("fields") or {}, page.get("document_type") or rule_key)
    if mapped:
        return mapped
    # Fallback: previous fuzzy matrix match when canonical mapping finds nothing.
    flat = _flat_page_fields(page)
    expected = expected_fields_for("individual")
    filtered: dict[str, Any] = {}
    for label in expected:
        if label == "Name":
            continue
        for key, value in flat.items():
            if compact_label(key) == compact_label(label) or fuzz.token_set_ratio(
                compact_label(key), compact_label(label)
            ) >= 88:
                filtered[label] = value
                break
    name_candidates = _name_candidates_from_flat(flat)
    if name_candidates:
        roman, _raw_hindi = prefer_roman_holder_name(name_candidates)
        if roman:
            filtered["Name"] = roman
    if not filtered.get("Name"):
        for key, value in flat.items():
            if compact_label(key) == compact_label("Name") or fuzz.token_set_ratio(
                compact_label(key), compact_label("Name")
            ) >= 88:
                filtered["Name"] = value
                break
    return filtered or ({k: v for k, v in list(flat.items())[:12]} if flat else {})


def _promote_kyc_holder_name(fields: dict[str, Any]) -> dict[str, Any]:
    """Ensure identity cards expose a readable Name for the checklist and consistency views."""
    if not fields or not _blank(fields.get("Name")):
        return fields
    out = dict(fields)
    for key, value in fields.items():
        if _blank(value):
            continue
        compact = compact_label(str(key))
        if compact in {
            "name",
            "fullname",
            "holdername",
            "accountholdername",
            "accountholdersname",
            "cardholdername",
            "nameasperpan",
            "nameasperaadhaar",
            "nameoncard",
        } or (compact.endswith("name") and "father" not in compact and "mother" not in compact and "entity" not in compact):
            text = stringify(_plain(value))
            if text:
                out["Name"] = text
                break
    return out


def _identity_record_fields(doc: dict, rule_key: str | None) -> dict[str, Any]:
    """One identity document → one person/company record (pages of the same card only)."""
    merged: dict[str, Any] = {}
    for page in doc.get("pages") or []:
        for label, value in _identity_page_fields(page, rule_key).items():
            if _blank(merged.get(label)) and not _blank(value):
                merged[label] = value
    top = _identity_fields_from_mapped(doc.get("fields") or {}, doc.get("document_type") or rule_key)
    for label, value in top.items():
        if _blank(merged.get(label)) and not _blank(value):
            merged[label] = value
    return _promote_kyc_holder_name(merged)


_ENTITY_PAN_LETTERS = frozenset("CFTHBLJAG")
_LEGAL_ENTITY_RE = re.compile(
    r"\b(?:PRIVATE\s+LIMITED|PVT\.?(?:\s+LTD\.?)?|LTD\.?|LIMITED|LLP|LLC|INC\.?|CORPORATION|CORP\.?|COMPANY|PARTNERSHIP\s+FIRM|"
    r"ENTERPRISES?|TRUST|FOUNDATION|SOCIETY|HUF)\b",
    re.I,
)
_NAME_NOISE = frozenset({"private", "pvt", "limited", "ltd", "llp", "llc", "inc", "the", "and", "co", "company", "of"})


def _name_core(value: Any) -> list[str]:
    text = re.sub(r"[^a-z0-9\s]", " ", str(value or "").lower())
    return [token for token in text.split() if token not in _NAME_NOISE]


def _same_company_name(left: Any, right: Any) -> bool:
    """The PAN holder name is the onboarding-form company: same words, ignoring Pvt/Private/Ltd/Limited."""
    a, b = _name_core(left), _name_core(right)
    if not a or not b:
        return False
    if sorted(a) == sorted(b):
        return True
    short, long = (a, b) if len(a) <= len(b) else (b, a)
    if len(short) >= 2 and all(token in long for token in short):
        return True
    return len(a) == len(b) == 1 and fuzz.ratio(a[0], b[0]) >= 90


def _pan_holder_kind(fields: dict | None, company_name: str | None = None) -> str:
    """Company PAN vs individual PAN, without mixing records.

    4th letter P is an individual and is never a company PAN. Otherwise the card is the
    company's when the holder name matches the onboarding-form company name, or when the
    4th letter or the name marks a legal entity (Private Limited, Limited, LLP, ...).
    """
    pan = str((fields or {}).get("PAN Number") or (fields or {}).get("PAN") or "").strip().upper()
    pan = re.sub(r"[^A-Z0-9]", "", pan)
    name = str((fields or {}).get("Name") or "").strip()
    fourth = pan[3] if len(pan) >= 4 else ""
    if fourth == "P":
        return "person"
    if company_name and name and _same_company_name(name, company_name):
        return "company"
    if fourth in _ENTITY_PAN_LETTERS:
        return "company"
    if name and _LEGAL_ENTITY_RE.search(name):
        return "company"
    return "person"


def _apply_company_pan_holders(sections: list[dict]) -> None:
    """Re-judge each PAN card against the company name read on the onboarding form."""
    form = next((section for section in sections if section.get("type") == "onboarding_form"), None)
    company = stringify((form or {}).get("entity_fields", {}).get("Name")) if form else None
    if not company:
        return
    for section in sections:
        if section.get("type") != "pan":
            continue
        kind = _pan_holder_kind(section.get("all_fields"), company)
        section["holder_kind"] = kind
        section["document"] = "PAN (Company)" if kind == "company" else "PAN"
        if kind == "company":
            section["all_fields"] = _relabel_company_pan_date(section.get("all_fields") or {}, company)
            for page in section.get("pages") or []:
                page["fields"] = _relabel_company_pan_date(page.get("fields") or {}, company)
            section["missing_fields"] = [
                label
                for label in _identity_display_labels("pan", "company")
                if _blank(section["all_fields"].get(label))
            ]


def _identity_section_title(rule_key: str | None, fields: dict, fallback: str) -> str:
    # Tab labels stay generic (no holder name). Company vs person is in holder_kind.
    if rule_key == "pan":
        return "PAN (Company)" if _pan_holder_kind(fields) == "company" else "PAN"
    if rule_key in {"aadhaar", "aadhar"}:
        return "Aadhaar"
    return fallback


def _flat_merged(doc: dict) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for page in doc.get("pages") or []:
        out.update(_flat_page_fields(page))
    for key, raw in (doc.get("fields") or {}).items():
        if key in out:
            continue
        record = unpack_extracted_field(key, raw)
        out[key] = _plain(record.get("original_value"))
    if doc.get("business_fields"):
        out.update(doc["business_fields"])
    return out


def _plain(value: Any) -> Any:
    if isinstance(value, dict) and "value" in value:
        return _plain(value["value"])
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if isinstance(value, list):
        return [_plain(v) for v in value]
    return stringify(value)
