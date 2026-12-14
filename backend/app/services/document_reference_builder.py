"""Build document reference profiles from filled sample PDFs (structure, not fixed coordinates)."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pymupdf

from app.services.business_field_region_service import _AOA_FIELD_REGIONS, _MOA_FIELD_REGIONS
from app.services.normalization_service import compact_label

_SUBSCRIBER_EXCLUDE = [
    "signed before me",
    "witness",
    "notary",
    "before me",
    "csin",
]

_MOA_DEFAULT_SECTIONS = [
    {
        "section_id": "name_clause",
        "title": "Name of the company",
        "anchors": [
            "the name of the company is",
            "name of the company",
            "1. name",
            "i. name",
            "clause 1",
        ],
        "fields": ["name"],
        "typical_pages": ["first"],
    },
    {
        "section_id": "objects_clause",
        "title": "Objects (matters for furtherance)",
        "anchors": [
            "objects",
            "main objects",
            "matters considered necessary",
            "furtherance of",
            "iii.",
            "3.",
        ],
        "fields": ["objects_pursued"],
        "typical_pages": ["first", "middle"],
    },
    {
        "section_id": "subscriber_table",
        "title": "Subscriber Details",
        "anchors": [
            "subscriber details",
            "particulars of subscribers",
            "name address",
            "d/f/h",
            "din/",
        ],
        "fields": ["subscriber_details"],
        "typical_pages": ["last"],
    },
]

_MOA_DEFAULT_FINGERPRINT = [
    "memorandum of association",
    "name of the company",
    "subscriber",
    "e-moa",
    "emoa",
]

_AOA_DEFAULT_SECTIONS = [
    {
        "section_id": "document_header",
        "title": "Articles of Association",
        "anchors": [
            "articles of association",
            "e-articles of association",
            "e-aoa",
            "e-aoa (e-articles of association)",
            "eaoa",
            "table a",
            "table f",
        ],
        "fields": [],
        "typical_pages": ["first"],
    },
    {
        "section_id": "subscriber_table",
        "title": "Subscriber Details",
        "anchors": [
            "subscriber details",
            "particulars of subscribers",
            "details of subscribers",
            "name",
            "address",
            "din/",
            "pan",
            "passport",
        ],
        "fields": ["subscriber_details"],
        "typical_pages": ["last"],
    },
]

_GST_DEFAULT_SECTIONS = [
    {
        "section_id": "certificate_header",
        "title": "GST registration certificate",
        "anchors": [
            "goods and service tax",
            "goods and services tax",
            "registration certificate",
            "form gst reg",
            "gst reg-06",
            "gstin",
        ],
        "fields": ["registration_number", "gstin_number", "legal_name"],
        "typical_pages": ["first"],
    },
    {
        "section_id": "business_identity",
        "title": "Legal / trade name and constitution",
        "anchors": [
            "legal name",
            "trade name",
            "constitution of business",
            "constitution",
            "principal place of business",
        ],
        "fields": ["legal_name", "trade_name", "constitution_of_business", "address"],
        "typical_pages": ["first", "middle"],
    },
    {
        "section_id": "managing_directors_table",
        "title": "Details of Managing Directors",
        "anchors": [
            "details of managing directors",
            "managing director",
            "resident of state",
        ],
        "fields": ["managing_directors"],
        "typical_pages": ["last"],
    },
]

_GST_DEFAULT_FINGERPRINT = [
    "goods and service tax",
    "goods and services tax",
    "registration certificate",
    "gstin",
    "gst reg",
    "form gst reg-06",
]

_AOA_DEFAULT_FINGERPRINT = [
    "articles of association",
    "e-articles of association",
    "e-aoa",
    "eaoa",
    "subscriber details",
    "subscriber",
]

_SUBSCRIBER_TABLE_BLOCK = {
    "header_patterns": [
        "subscriber details",
        "particulars of subscribers",
        "details of subscribers",
    ],
    "columns": ["name", "address", "din_pan_passport"],
    "exclude_sections": list(_SUBSCRIBER_EXCLUDE),
}


def build_reference_from_sample_pdf(
    pdf_path: str | Path,
    *,
    rule_key: str,
    reference_id: str | None = None,
) -> dict:
    """Analyse a filled sample once; output reusable structural profile (no OCR coordinates)."""
    path = Path(pdf_path)
    if rule_key == "moa":
        return _build_moa_reference(path, reference_id=reference_id)
    if rule_key == "aoa":
        return _build_aoa_reference(path, reference_id=reference_id)
    if rule_key == "gst":
        return _build_gst_reference(path, reference_id=reference_id)
    raise ValueError(f"Reference builder for rule_key={rule_key!r} is not implemented yet.")


def _build_moa_reference(path: Path, *, reference_id: str | None) -> dict:
    doc = pymupdf.open(path)
    try:
        page_count = doc.page_count
        combined = _combined_text(doc)
        content_kind = "digital" if len(combined.strip()) >= 80 else "scanned_filled"
        detected_anchors = _detect_anchors(combined, _MOA_DEFAULT_SECTIONS) if content_kind == "digital" else []
        fingerprint_phrases = _fingerprint_phrases(combined, _MOA_DEFAULT_FINGERPRINT)
        rid = reference_id or "moa_reference_v1"
        title = _title_for_rule("moa", combined)

        return {
            "reference_id": rid,
            "rule_key": "moa",
            "version": 1,
            "title": title,
            "source_sample_pdf": path.name,
            "sample_page_count": page_count,
            "content_kind": content_kind,
            "fingerprint": {"phrases": fingerprint_phrases, "min_phrase_hits": 2},
            "sections": _sections_with_detection(_MOA_DEFAULT_SECTIONS, detected_anchors, content_kind),
            "subscriber_table": dict(_SUBSCRIBER_TABLE_BLOCK),
            "field_regions": dict(_MOA_FIELD_REGIONS),
            "page_roles": _moa_page_roles(),
            "prompt_addenda": _moa_prompt_addenda(content_kind, page_count),
            "sample_text_excerpt": combined[:1200] if content_kind == "digital" else None,
        }
    finally:
        doc.close()


def _build_gst_reference(path: Path, *, reference_id: str | None) -> dict:
    doc = pymupdf.open(path)
    try:
        page_count = doc.page_count
        combined = _combined_text(doc)
        content_kind = "digital" if len(combined.strip()) >= 80 else "scanned_filled"
        detected_anchors = _detect_anchors(combined, _GST_DEFAULT_SECTIONS) if content_kind == "digital" else []
        fingerprint_phrases = _fingerprint_phrases(combined, _GST_DEFAULT_FINGERPRINT)
        rid = reference_id or "gst_reference_v1"
        title = _title_for_rule("gst", combined)

        return {
            "reference_id": rid,
            "rule_key": "gst",
            "version": 1,
            "title": title,
            "source_sample_pdf": path.name,
            "sample_page_count": page_count,
            "content_kind": content_kind,
            "fingerprint": {"phrases": fingerprint_phrases, "min_phrase_hits": 2},
            "sections": _sections_with_detection(_GST_DEFAULT_SECTIONS, detected_anchors, content_kind),
            "subscriber_table": {},
            "page_roles": _gst_page_roles(),
            "prompt_addenda": _gst_prompt_addenda(content_kind),
            "sample_text_excerpt": combined[:1200] if content_kind == "digital" else None,
        }
    finally:
        doc.close()


def _build_aoa_reference(path: Path, *, reference_id: str | None) -> dict:
    doc = pymupdf.open(path)
    try:
        page_count = doc.page_count
        combined = _combined_text(doc)
        content_kind = "digital" if len(combined.strip()) >= 80 else "scanned_filled"
        detected_anchors = _detect_anchors(combined, _AOA_DEFAULT_SECTIONS) if content_kind == "digital" else []
        fingerprint_phrases = _fingerprint_phrases(combined, _AOA_DEFAULT_FINGERPRINT)
        rid = reference_id or "aoa_reference_v1"
        title = _title_for_rule("aoa", combined)

        return {
            "reference_id": rid,
            "rule_key": "aoa",
            "version": 1,
            "title": title,
            "source_sample_pdf": path.name,
            "sample_page_count": page_count,
            "content_kind": content_kind,
            "fingerprint": {"phrases": fingerprint_phrases, "min_phrase_hits": 2},
            "sections": _sections_with_detection(_AOA_DEFAULT_SECTIONS, detected_anchors, content_kind),
            "subscriber_table": dict(_SUBSCRIBER_TABLE_BLOCK),
            "field_regions": dict(_AOA_FIELD_REGIONS),
            "page_roles": _aoa_page_roles(),
            "prompt_addenda": _aoa_prompt_addenda(content_kind),
            "sample_text_excerpt": combined[:1200] if content_kind == "digital" else None,
        }
    finally:
        doc.close()


def _moa_page_roles() -> dict:
    return {
        "multi_page": {
            "first": {
                "scalar_fields": ["name", "objects_pursued"],
                "repeating_groups": [],
                "focus": "Entity legal name in the name clause; main objects on page 1 when present.",
            },
            "middle": {
                "scalar_fields": ["objects_pursued"],
                "repeating_groups": [],
                "focus": "Continuation of objects clause only — do not read subscriber/witness blocks.",
            },
            "last": {
                "scalar_fields": [],
                "repeating_groups": ["subscriber_details"],
                "focus": "Subscriber Details table rows only; ignore Signed Before Me / witness.",
            },
        },
        "single_page": {
            "scalar_fields": ["name", "objects_pursued"],
            "repeating_groups": ["subscriber_details"],
            "focus": "Name clause, objects, and subscriber table if all appear on one page.",
        },
    }


def _aoa_page_roles() -> dict:
    return {
        "multi_page": {
            "first": {
                "scalar_fields": [],
                "repeating_groups": ["subscriber_details"],
                "focus": (
                    "Any AOA page, including the first, may include Subscriber Details. "
                    "Extract director Name, Address, and DIN/ PAN/ Passport when that table is visible. Ignore Signed Before Me."
                ),
            },
            "middle": {
                "scalar_fields": [],
                "repeating_groups": ["subscriber_details"],
                "focus": (
                    "Continuation pages are part of the AOA. Extract Subscriber Details "
                    "(Name, Address, DIN/ PAN/ Passport) when that table is visible. Ignore Signed Before Me."
                ),
            },
            "last": {
                "scalar_fields": [],
                "repeating_groups": ["subscriber_details"],
                "focus": (
                    "Extract the Subscriber Details table on this AOA page — "
                    "Name, Address, DIN/ PAN/ Passport per row (mapped to Director). "
                    "Ignore Signed Before Me / witness / notary."
                ),
            },
        },
        "single_page": {
            "scalar_fields": [],
            "repeating_groups": ["subscriber_details"],
            "focus": (
                "If this single page shows Subscriber Details, extract rows; otherwise empty fields. "
                "Ignore Signed Before Me."
            ),
        },
    }


def _combined_text(doc: pymupdf.Document) -> str:
    parts = []
    for i in range(doc.page_count):
        parts.append(_page_text(doc, i))
    return "\n".join(parts).lower()


def _page_text(doc: pymupdf.Document, index: int) -> str:
    try:
        return doc[index].get_text() or ""
    except Exception:
        return ""


def _detect_anchors(blob_lower: str, sections: list[dict]) -> list[dict]:
    hits = []
    for section in sections:
        for anchor in section.get("anchors") or []:
            if anchor.lower() in blob_lower:
                hits.append({"section_id": section["section_id"], "anchor": anchor})
    return hits


def _fingerprint_phrases(blob_lower: str, defaults: list[str]) -> list[str]:
    found = [p for p in defaults if p.lower() in blob_lower]
    if len(found) >= 2:
        return sorted(set(found + defaults[:3]))
    return list(defaults)


def _sections_with_detection(
    defaults: list[dict],
    detected: list[dict],
    content_kind: str,
) -> list[dict]:
    detected_ids = {d["section_id"] for d in detected}
    out = []
    for section in defaults:
        item = dict(section)
        item["observed_in_sample"] = (
            section["section_id"] in detected_ids if content_kind == "digital" else None
        )
        out.append(item)
    return out


def _gst_page_roles() -> dict:
    scalars = [
        "registration_number",
        "legal_name",
        "trade_name",
        "constitution_of_business",
        "address",
        "gstin_number",
        "additional_places_of_business_count",
    ]
    return {
        "multi_page": {
            "first": {
                "scalar_fields": scalars,
                "repeating_groups": ["managing_directors"],
                "focus": "Certificate header: Registration Number, Legal Name, Trade Name, Constitution, Address, GSTIN.",
            },
            "middle": {
                "scalar_fields": scalars,
                "repeating_groups": [],
                "focus": "Continue any missing scalar fields; principal place / additional places if shown.",
            },
            "last": {
                "scalar_fields": ["additional_places_of_business_count"],
                "repeating_groups": ["managing_directors"],
                "focus": "Details of Managing Directors table: Name, Status, Resident of State — one array object per row.",
            },
        },
        "single_page": {
            "scalar_fields": scalars,
            "repeating_groups": ["managing_directors"],
            "focus": "All GST certificate fields on one page when visible.",
        },
    }


def _title_for_rule(rule_key: str, blob_lower: str) -> str:
    if rule_key == "gst":
        return "GST registration certificate"
    if rule_key == "moa":
        if "memorandum of association" in blob_lower:
            return "MOA (Memorandum of Association)"
        return "MOA (Memorandum of Association)"
    if rule_key == "aoa":
        if "articles of association" in blob_lower:
            return "AOA (Articles of Association)"
        return "AOA (Articles of Association)"
    return rule_key.upper()


def _moa_prompt_addenda(content_kind: str, page_count: int) -> list[str]:
    lines = [
        "This MOA follows typical MCA / e-MOA structure: name clause, objects clause, capital clauses, then subscriber table.",
        "Company Name is the incorporated entity name from the name clause (often ends with PRIVATE LIMITED or LIMITED).",
        "Objects pursued: copy the substantive objects text (main objects / matter necessary for furtherance), not clause numbers alone.",
        "Subscriber rows: each person who signed as initial subscriber; split Address on its own column when the table has separate columns.",
        "DIN/ PAN/ Passport: use the value in the subscriber row (DIN, PAN, or passport as printed).",
    ]
    if content_kind == "scanned_filled":
        lines.append(
            "Sample reference was a scan without embedded text — rely on layout and headings visible on the image, not exact wording."
        )
    if page_count == 2:
        lines.append(
            "Common 2-page MOA: page 1 = name + objects; page 2 = subscriber details table at the bottom."
        )
    return lines


def _gst_prompt_addenda(content_kind: str) -> list[str]:
    lines = [
        "Indian GST REG-06 / registration certificate layout: read labeled rows, not fixed positions.",
        "Registration Number: value beside 'Registration Number' label (may match GSTIN on some certificates — extract both if shown).",
        "Legal Name, Trade Name, Constitution of Business, Address (principal place of business) are separate labeled rows.",
        "GSTIN Number: 15-character GSTIN in the GSTIN field.",
        "managing_directors: table titled 'Details of Managing Directors' — each row Name (plain string), Status, Resident of State (plain strings, not nested objects).",
        "Return managing_directors as: \"managing_directors\": { \"value\": [ {\"name\": \"...\", \"status\": \"...\", \"resident_of_state\": \"...\"} ] }.",
    ]
    if content_kind == "scanned_filled":
        lines.append(
            "Sample was a scan — read visible printed labels on the certificate image across all pages of this GST segment."
        )
    return lines


def _aoa_prompt_addenda(content_kind: str) -> list[str]:
    lines = [
        "AOA identifies by a clear header: Articles of Association, e-AOA, e-AOA (e-Articles of Association), or eAOA.",
        "Director Name, Address, and DIN/ PAN/ Passport may appear on any AOA page, including continuation pages.",
        "Each Subscriber Details row → Name, Address, DIN/ PAN/ Passport No. (output group key subscriber_details, label Director).",
        "Do NOT extract article text, description, occupation, shares, or names from the Signed Before Me block.",
        "Do not skip a page because of its position. If Subscriber Details is not visible, return empty fields.",
    ]
    if content_kind == "scanned_filled":
        lines.append(
            "Sample reference was a scan without embedded text — use visible headings (especially 'Subscriber Details') and table columns, not exact template layout."
        )
    return lines


def reference_id_from_path(pdf_path: Path, rule_key: str) -> str:
    stem = compact_label(pdf_path.stem) or rule_key
    digest = hashlib.sha256(stem.encode()).hexdigest()[:6]
    return f"{rule_key}_reference_{digest}"
