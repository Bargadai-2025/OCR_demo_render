"""Region-crop OCR for MOA/AOA/GST pages (field boxes like form templates)."""

from __future__ import annotations

import logging
from pathlib import Path

from app.services.business_field_region_service import list_field_regions
from app.services.document_service import crop_norm_bbox
from app.services.inference_service import inference_service
from app.services.normalization_service import stringify

logger = logging.getLogger(__name__)

_SUPPORTED_RULES = frozenset({"moa", "aoa", "gst"})

# Region field keys that read the company name (MOA page 1 name clause).
_ENTITY_NAME_REGION_KEYS = frozenset({"name", "company_name"})
_ENTITY_NAME_KEY = {"moa": "name", "aoa": "company_name"}
_ENTITY_NAME_ALIASES = frozenset(
    {"name", "companyname", "nameofcompany", "nameofthecompany", "nameofentity", "entityname", "nameentity"}
)


def _is_entity_name_key(key: str) -> bool:
    return "".join(ch for ch in str(key).lower() if ch.isalnum()) in _ENTITY_NAME_ALIASES


def _entity_name_payload(extracted_fields: dict):
    for key, payload in extracted_fields.items():
        if _is_entity_name_key(key) and not _field_empty(payload):
            return payload
    return None


def enhance_moa_aoa_page_with_regions(
    temp_dir: Path,
    image_path: Path,
    record: dict,
    rule_key: str,
    *,
    page_index_in_document: int,
    pages_in_document: int,
) -> dict:
    return enhance_business_page_with_regions(
        temp_dir,
        image_path,
        record,
        rule_key,
        page_index_in_document=page_index_in_document,
        pages_in_document=pages_in_document,
    )


def enhance_business_page_with_regions(
    temp_dir: Path,
    image_path: Path,
    record: dict,
    rule_key: str,
    *,
    page_index_in_document: int,
    pages_in_document: int,
) -> dict:
    if rule_key not in _SUPPORTED_RULES:
        return record

    regions = list_field_regions(
        rule_key,
        page_index_in_document=page_index_in_document,
        pages_in_document=pages_in_document,
    )
    if not regions:
        return record

    fields = dict(record.get("fields") or {})
    overlays: list[dict] = []

    for index, region in enumerate(regions):
        bbox = region.get("bbox_norm")
        field_key = region.get("field_key")
        label = region.get("label") or field_key
        if not bbox or not field_key:
            continue
        crop_path = temp_dir / f"{rule_key}-region-p{record.get('page')}-{index}.jpg"
        try:
            crop_norm_bbox(image_path, crop_path, bbox)
            extracted = inference_service.extract_image(
                crop_path,
                source_filename=None,
                prompt_suffix=_region_prompt(rule_key, field_key, label),
            )
            extracted_fields = extracted.get("fields") or {}
            if rule_key in {"moa", "aoa"}:
                if field_key in _ENTITY_NAME_REGION_KEYS:
                    # Only the labelled company-name read counts here. It is never a table row.
                    picked = _entity_name_payload(extracted_fields)
                    if picked is not None:
                        for alias in list(fields):
                            if _is_entity_name_key(alias):
                                fields.pop(alias, None)
                        fields[_ENTITY_NAME_KEY[rule_key]] = _attach_bbox(picked, bbox, label=label)
                    continue
                if field_key == "subscriber_details":
                    # The director table region must not overwrite the company name with a director's name.
                    extracted_fields = {k: v for k, v in extracted_fields.items() if k == field_key}
            for key, payload in extracted_fields.items():
                if (
                    rule_key == "gst"
                    and key == "address"
                    and field_key == "managing_directors"
                    and not _field_empty(fields.get("address"))
                ):
                    continue
                if key not in fields or _field_empty(fields.get(key)):
                    enriched = _attach_bbox(payload, bbox, label=label)
                    fields[key] = enriched
                elif rule_key == "gst" and key == "address":
                    enriched = _attach_bbox(payload, bbox, label=label)
                    if not _field_empty(enriched):
                        fields[key] = _longer_region_address(fields.get(key), enriched)
                elif rule_key == "aoa" and key == "subscriber_details":
                    from app.services.aoa_extraction_service import prefer_subscriber_payload

                    fields[key] = prefer_subscriber_payload(
                        fields.get(key), _attach_bbox(payload, bbox, label=label)
                    )
                elif key == field_key or field_key in {"certificate_panel", "subscriber_details", "managing_directors"}:
                    enriched = _attach_bbox(payload, bbox, label=label)
                    if not _field_empty(enriched):
                        fields[key] = enriched
        except Exception as exc:
            logger.warning(
                "business region extract failed rule=%s page=%s field=%s error=%s",
                rule_key,
                record.get("page"),
                field_key,
                exc,
            )

        overlays.append(
            {
                "field_key": field_key,
                "label": label,
                "bbox_norm": list(bbox),
            }
        )

    for key, payload in list(fields.items()):
        if isinstance(payload, dict) and "bbox_norm" not in payload:
            match = next((o for o in overlays if o["field_key"] == key), None)
            if match:
                fields[key] = _attach_bbox(payload, match["bbox_norm"], label=match.get("label"))

    record = dict(record)
    record["fields"] = fields
    record["field_overlays"] = overlays
    return record


def _region_prompt(rule_key: str, field_key: str, label: str) -> str:
    if rule_key == "gst" and field_key == "certificate_panel":
        return """
REGION OCR (GST REG-06 certificate): read labeled rows in this crop only.
Goods and Services Tax Identification Number (GSTIN) = 15-character GSTIN value.
The business address may be labelled Address, Address of Principal Place of Business, Principal Place of Business, or an equivalent heading. address is one string. Join every printed line of that address with a comma: building, street, city, district, state and PIN code. Do not return only the city or the first line. Do not use an additional place of business.
Extract scalar keys exactly:
registration_number, legal_name, trade_name, constitution_of_business, address, gstin_number, tan, additional_places_of_business_count
tan = Tax Deduction and Collection Account Number (four letters, five digits, one letter). It is not the PAN and not the GSTIN.
address holds only address lines. Never put email, phone, GSTIN, PAN, TAN or dates in it.
Use null for labels not visible in this crop.
JSON: { "document_type": "gst_registration_certificate", "fields": { "registration_number": {"value": "..."}, ... } }
""".strip()
    if rule_key == "gst" and field_key == "managing_directors":
        return """
REGION OCR (GST): table "Details of Managing Directors".
Each row: name, status (the Designation/Status column), resident_of_state — plain strings. Skip empty rows.
JSON: { "document_type": "gst", "fields": { "managing_directors": { "value": [ {"name": "...", "status": "...", "resident_of_state": "..."} ] } } }
""".strip()
    if rule_key == "gst":
        return f"""
REGION OCR (GST): cropped area for "{label}" (field key {field_key}).
Read ONLY text in this crop. GSTIN = Goods and Services Tax Identification Number (15 chars).
JSON: {{ "document_type": "gst", "fields": {{ "{field_key}": {{ "value": "..." }} }} }}
""".strip()

    if rule_key == "aoa" and field_key == "subscriber_details":
        return """
REGION OCR (AOA): find the Subscriber Details table on this page. One JSON object per numbered row.
The name column is one cell, even when it wraps: DIRECTOR NAME, then D/o or S/o or W/o, then the father's or husband's name, then R/o, then the full address, then Occupation.
name = only the director's own name, the words before D/o, S/o, or W/o. Copy every word of that name. Do not stop at the father's name and do not return the father's name as name.
address = from D/o, S/o, or W/o through the end of the residence, including the father's name and the street after R/o. Do not drop the D/o or S/o line.
din_pan_passport = the one value in this row's DIN/PAN/Passport column. It is a separate column on the same row. An 8-digit number is a DIN. A 10-character value such as five letters, four digits, one letter is a PAN. Do not leave this empty when that column has a number. Do not put all rows' numbers into one cell.
Ignore Occupation, Place, DSC, Dated, description, shares, signature, and the Signed Before Me table.
subscriber_details.value MUST be a JSON array of these objects.
If this crop has no Subscriber Details table, return an empty array.
JSON: { "document_type": "aoa", "fields": { "subscriber_details": { "value": [ {"name": "...", "address": "...", "din_pan_passport": "..."} ] } } }
""".strip()

    if rule_key == "moa" and field_key == "subscriber_details":
        return """
REGION OCR (MOA): this crop may be a full Subscriber Details page. Find that table even when it fills the page.
One JSON object per numbered row. The name column is one cell, even when it wraps: DIRECTOR NAME, then D/o or S/o or W/o, then the father's or husband's name, then R/o, then the full address.
name = only the director's own name, the words before D/o, S/o, or W/o. Do not return the father's name as name.
address = from D/o, S/o, or W/o through the residence, including the father's name and the street after R/o.
din_pan_passport = the one value in this row's DIN/PAN/Passport column. An 8-digit number is a DIN. Do not leave it empty when that column has a number. Do not put every row's number into one cell.
If this crop has no Subscriber Details table, return an empty subscriber_details array. Do not invent directors from objects text.
Ignore Occupation, Place, DSC, Dated, and the Signed Before Me table.
JSON: { "document_type": "moa", "fields": { "subscriber_details": { "value": [ {"name": "...", "address": "...", "din_pan_passport": "..."} ] } } }
""".strip()

    doc = "MOA (Memorandum of Association)" if rule_key == "moa" else "AOA (Articles of Association)"
    if field_key in _ENTITY_NAME_REGION_KEYS:
        return f"""
REGION OCR ({doc}): read the COMPANY NAME only.
It is the value of the labelled field "Name of the Company" (or the name clause "The name of the company is ...", or the title "... of <COMPANY NAME>"). It usually ends with PRIVATE LIMITED, PVT. LTD., LIMITED or LLP.
Do NOT return a subscriber, director, witness, signatory or father's name, and do not read any Subscriber Details table. If the company name is not visible in this crop, return null.
JSON: {{ "document_type": "{rule_key}", "fields": {{ "name": {{ "value": "..." }} }} }}
""".strip()
    if field_key == "subscriber_details":
        return f"""
REGION OCR ({doc}): table area "{label}".
Extract ONLY the subscriber_details array — Name, Address, DIN/PAN/Passport per row.
Ignore 'Signed Before Me' and witness blocks.
JSON: {{ "document_type": "{rule_key}", "fields": {{ "subscriber_details": {{ "value": [ {{...}} ] }} }} }}
""".strip()
    return f"""
REGION OCR ({doc}): cropped area for "{label}" (field key {field_key}).
Read ONLY text in this crop. Return null if empty.
JSON: {{ "document_type": "{rule_key}", "fields": {{ "{field_key}": {{ "value": "..." }} }} }}
""".strip()


def _longer_region_address(existing, incoming):
    """GST only: a later certificate read must not replace a fuller principal-place address."""
    def _text(payload) -> str:
        raw = payload.get("value") if isinstance(payload, dict) and "value" in payload else payload
        text = stringify(raw) or ""
        return text.strip()

    if len(_text(incoming)) > len(_text(existing)):
        return incoming
    return existing


def _field_empty(value) -> bool:
    raw = value.get("value") if isinstance(value, dict) and "value" in value else value
    text = stringify(raw)
    return text is None or (isinstance(text, str) and not text.strip())


def _attach_bbox(payload, bbox_norm: list, *, label: str | None = None) -> dict:
    if isinstance(payload, dict):
        out = dict(payload)
        out["bbox_norm"] = list(bbox_norm)
        if label and "label" not in out:
            out["label"] = label
        return out
    return {"value": payload, "bbox_norm": list(bbox_norm), "label": label}
