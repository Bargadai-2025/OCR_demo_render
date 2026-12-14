"""Build a reusable form template JSON from a blank PDF (labels + normalized bbox)."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

import pymupdf

from app.services.normalization_service import compact_label

W_DEFAULT = 595.28
H_DEFAULT = 841.89

_NOISE_LABELS = (
    "all field marked",
    "have been filled correctly",
    "for bank",
    "page ",
    "form 121",
    "form 97",
    "v1/",
)

_SIGNATORY_FIELD_DEFS = [
    {"field_id": "title", "label": "Title", "aliases": ["title", "1. title"], "canonical": "title", "required": True},
    {"field_id": "first_name", "label": "First Name", "aliases": ["first name", "firstname"], "canonical": "first_name", "required": True},
    {"field_id": "middle_name", "label": "Middle Name", "aliases": ["middle name"], "canonical": "middle_name", "required": False},
    {"field_id": "last_name", "label": "Last Name", "aliases": ["last name", "lastname"], "canonical": "last_name", "required": True},
    {"field_id": "designation", "label": "Designation", "aliases": ["designation"], "canonical": "designation", "required": True},
    {"field_id": "pan", "label": "PAN No.", "aliases": ["pan no", "pan number", "pan"], "canonical": "pan", "required": False},
    {"field_id": "date_of_birth", "label": "Date of Birth", "aliases": ["date of birth", "dob"], "canonical": "date_of_birth", "required": True},
    {"field_id": "gender", "label": "Gender", "aliases": ["gender"], "canonical": "gender", "required": False},
    {"field_id": "mobile", "label": "Mobile", "aliases": ["mobile", "mobile number"], "canonical": "phone", "required": True},
    {"field_id": "email", "label": "Email ID", "aliases": ["email id", "email"], "canonical": "email", "required": False},
    {"field_id": "current_address", "label": "Current/ Communication Address", "aliases": ["current address", "communication address"], "canonical": "address", "required": True},
    {"field_id": "permanent_address", "label": "Permanent Address", "aliases": ["permanent address"], "canonical": "permanent_address", "required": False},
    {"field_id": "father_or_spouse_name", "label": "Father / Spouse / Guardian Name", "aliases": ["father", "spouse", "guardian name", "father name"], "canonical": "father_name", "required": False},
    {"field_id": "nationality", "label": "Nationality", "aliases": ["nationality"], "canonical": "nationality", "required": False},
    {"field_id": "ovd_no", "label": "OVD No.", "aliases": ["ovd no", "aadhaar", "uid"], "canonical": "aadhaar", "required": False},
]

_PAGE1_CURATED = [
    {"field_id": "branch_name_code", "label": "Branch Name & Code", "aliases": ["branch name", "branch code"], "canonical": "branch_name", "required": True, "section": "account_opening"},
    {"field_id": "type_of_account", "label": "Type of Account", "aliases": ["type of account", "savings", "current"], "canonical": "account_type", "required": True, "section": "account_opening"},
    {"field_id": "product_scheme", "label": "Product/Scheme Name & Code", "aliases": ["product", "scheme name"], "canonical": "product_scheme", "required": True, "section": "account_opening"},
    {"field_id": "ckyc_no", "label": "CKYC No.", "aliases": ["ckyc no", "ckyc number"], "canonical": "ckyc", "required": False, "section": "account_opening"},
    {"field_id": "account_opening_date", "label": "Date", "aliases": ["date"], "canonical": "account_opening_date", "required": True, "section": "account_opening"},
    {"field_id": "entity_name", "label": "NAME OF ENTITY", "aliases": ["name of entity", "entity name", "company name"], "canonical": "company_name", "required": True, "section": "entity"},
    {"field_id": "entity_pan", "label": "PAN No.", "aliases": ["pan no", "pan number"], "canonical": "pan", "required": True, "section": "entity"},
    {"field_id": "cin_llpin", "label": "CIN/LLPIN No.", "aliases": ["cin", "llpin", "cin/llpin"], "canonical": "cin", "required": True, "section": "entity"},
    {"field_id": "registration_no", "label": "Registration", "aliases": ["registration", "registration number"], "canonical": "registration_number", "required": False, "section": "entity"},
    {"field_id": "constitution", "label": "Constitution", "aliases": ["constitution", "1) constitution", "proprietorship", "partnership", "pvt ltd"], "canonical": "constitution", "required": True, "section": "entity"},
    {"field_id": "industry_type", "label": "Industry Type", "aliases": ["industry type", "2) industry type"], "canonical": "industry_type", "required": True, "section": "entity"},
    {"field_id": "mailing_address", "label": "MAILING ADDRESS OF ENTITY", "aliases": ["mailing address"], "canonical": "address", "required": True, "section": "addresses"},
    {"field_id": "registered_address", "label": "REGISTERED OFFICE ADDRESS OF ENTITY", "aliases": ["registered address", "registered office"], "canonical": "registered_address", "required": True, "section": "addresses"},
    {"field_id": "nature_of_business", "label": "Nature of Business", "aliases": ["nature of business", "3) nature of business"], "canonical": "nature_of_business", "required": True, "section": "business"},
    {"field_id": "export_import", "label": "Whether involved in Export / Import", "aliases": ["export", "import"], "canonical": "export_import", "required": True, "section": "business"},
    {"field_id": "source_of_funds", "label": "Source of funds", "aliases": ["source of funds", "6) source of funds"], "canonical": "source_of_funds", "required": True, "section": "business"},
    {"field_id": "entity_mobile", "label": "Mobile Number", "aliases": ["mobile number", "mobile"], "canonical": "phone", "required": True, "section": "contact"},
    {"field_id": "entity_email", "label": "Email", "aliases": ["email id", "email"], "canonical": "email", "required": False, "section": "contact"},
    {"field_id": "cheque_book_required", "label": "Cheque Book Required", "aliases": ["cheque book"], "canonical": "cheque_book_required", "required": False, "section": "contact"},
    {"field_id": "debit_card", "label": "Debit Card", "aliases": ["debit card"], "canonical": "debit_card", "required": False, "section": "contact"},
]

_PAGE2_CURATED = [
    {"field_id": "initial_funding_amount", "label": "Amount", "aliases": ["amount", "initial funding"], "canonical": "funding_amount", "required": False, "section": "initial_funding"},
    {"field_id": "mode_of_payment", "label": "Mode of Payment", "aliases": ["mode of payment", "cheque", "cash", "neft", "rtgs"], "canonical": "payment_mode", "required": False, "section": "initial_funding"},
    {"field_id": "cheque_no", "label": "Cheque No.", "aliases": ["cheque no"], "canonical": "cheque_number", "required": False, "section": "initial_funding"},
    {"field_id": "bank_name", "label": "Bank Name", "aliases": ["bank name"], "canonical": "bank_name", "required": False, "section": "initial_funding"},
    {"field_id": "fd_amount", "label": "Deposit Amount", "aliases": ["deposit amount", "term deposit"], "canonical": "fd_amount", "required": False, "section": "term_deposit"},
    {"field_id": "fd_period", "label": "Period", "aliases": ["period", "months", "days"], "canonical": "fd_period", "required": False, "section": "term_deposit"},
    {"field_id": "mode_of_operation", "label": "Mode of Operation", "aliases": ["mode of operation", "operating instruction"], "canonical": "mode_of_operation", "required": False, "section": "operations"},
]


def build_template_from_blank_pdf(pdf_path: str | Path, *, template_id: str | None = None) -> dict:
    path = Path(pdf_path)
    doc = pymupdf.open(path)
    page_w = doc[0].rect.width if doc.page_count else W_DEFAULT
    page_h = doc[0].rect.height if doc.page_count else H_DEFAULT

    title = _detect_title(doc)
    fingerprint = _fingerprint(doc, title)
    tid = template_id or _template_id_from_title(title)

    pages = []
    for curated, page_num in ((_PAGE1_CURATED, 1), (_PAGE2_CURATED, 2)):
        located = _locate_fields_on_page(doc, page_num - 1, curated, page_w, page_h)
        pages.append(
            {
                "page": page_num,
                "role": "form",
                "sections": _group_by_section(located),
                "fields": located,
            }
        )

    signatory_pages = []
    for signatory_index, page_num in ((1, 3), (2, 4)):
        block = _signatory_block(signatory_index, page_num, doc, page_w, page_h)
        signatory_pages.append(block)
        pages.append({"page": page_num, "role": "signatory", "signatory_index": signatory_index, "fields": block["fields"]})

    return {
        "template_id": tid,
        "title": title,
        "version": 1,
        "source_blank_pdf": path.name,
        "page_count": doc.page_count,
        "fingerprint": fingerprint,
        "pages": pages,
        "signatory_field_definitions": _SIGNATORY_FIELD_DEFS,
        "signatory_blocks": signatory_pages,
        "content_pages": {"terms_start_page": 5},
    }


def _detect_title(doc) -> str:
    text = doc[0].get_text() if doc.page_count else ""
    for line in text.splitlines():
        line = line.strip()
        if "NON-INDIVIDUAL" in line.upper() or "ACCOUNT OPENING FORM" in line.upper():
            return line
    return "Account Opening Form"


def _fingerprint(doc, title: str) -> dict:
    blob = ""
    for i in range(min(2, doc.page_count)):
        blob += doc[i].get_text()
    phrases = []
    for phrase in (
        "FOR RESIDENT NON-INDIVIDUALS",
        "ACCOUNT OPENING FORM",
        "NAME OF ENTITY",
        "V1/23AONI2608",
        "REGISTERED OFFICE ADDRESS OF ENTITY",
    ):
        if phrase.lower() in blob.lower():
            phrases.append(phrase)
    digest = hashlib.sha256(blob.encode("utf-8", errors="ignore")).hexdigest()[:16]
    return {"phrases": phrases, "layout_hash": digest, "title": title}


def _template_id_from_title(title: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", title.lower()).strip("_")[:48]
    return slug or "form_template_v1"


def _locate_fields_on_page(doc, page_index: int, curated: list[dict], page_w: float, page_h: float) -> list[dict]:
    if page_index >= doc.page_count:
        return [dict(item, page=page_index + 1) for item in curated]
    page = doc[page_index]
    label_positions: dict[str, list[float]] = {}
    for block in page.get_text("dict").get("blocks", []):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            text = "".join(span.get("text", "") for span in line.get("spans", [])).strip()
            if not text or _is_noise_label(text):
                continue
            compact = compact_label(text.replace("*", ""))
            if len(compact) < 3:
                continue
            label_positions[compact] = line["bbox"]

    located: list[dict] = []
    for item in curated:
        entry = {**item, "page": page_index + 1}
        bbox = _find_label_bbox(item, label_positions)
        if bbox:
            entry["label_bbox_norm"] = _norm_bbox(bbox, page_w, page_h)
            entry["value_region_norm"] = _value_region_right(
                bbox, page_w, page_h, field_id=entry.get("field_id")
            )
        located.append(entry)
    return located


def _signatory_block(signatory_index: int, page_num: int, doc, page_w: float, page_h: float) -> dict:
    fields = []
    for item in _SIGNATORY_FIELD_DEFS:
        entry = {
            **item,
            "page": page_num,
            "signatory_index": signatory_index,
            "section": f"signatory_{signatory_index}",
        }
        fields.append(entry)
    if page_num - 1 < doc.page_count:
        label_positions = {}
        page = doc[page_num - 1]
        for block in page.get_text("dict").get("blocks", []):
            if block.get("type") != 0:
                continue
            for line in block.get("lines", []):
                text = "".join(span.get("text", "") for span in line.get("spans", [])).strip()
                if not text or _is_noise_label(text):
                    continue
                label_positions[compact_label(text.replace("*", ""))] = line["bbox"]
        for entry in fields:
            bbox = _find_label_bbox(entry, label_positions)
            if bbox:
                entry["label_bbox_norm"] = _norm_bbox(bbox, page_w, page_h)
                entry["value_region_norm"] = _value_region_right(
                    bbox, page_w, page_h, field_id=entry.get("field_id")
                )
    return {"signatory_index": signatory_index, "page": page_num, "fields": fields}


def _find_label_bbox(item: dict, label_positions: dict[str, list[float]]) -> list[float] | None:
    targets = [compact_label(item["label"])] + [compact_label(alias) for alias in item.get("aliases", [])]
    for target in targets:
        if target in label_positions:
            return label_positions[target]
    for key, bbox in label_positions.items():
        for target in targets:
            if target in key or key in target:
                return bbox
    return None


def _norm_bbox(bbox, page_w: float, page_h: float) -> list[float]:
    return [round(bbox[0] / page_w, 4), round(bbox[1] / page_h, 4), round(bbox[2] / page_w, 4), round(bbox[3] / page_h, 4)]


def _value_region_right(bbox, page_w: float, page_h: float, field_id: str | None = None) -> list[float]:
    """Default: short band to the right of the label. Block fields get a taller fill area."""
    x0, y0, x1, y1 = bbox
    width = x1 - x0
    # Multi-line address / name blocks need more than a one-line stub.
    block_expand = {
        "mailing_address": 0.095,
        "registered_address": 0.095,
        "current_address": 0.11,
        "permanent_address": 0.11,
        "entity_name": 0.04,
        "entity_email": 0.02,
        "email": 0.02,
    }
    expand = block_expand.get(field_id or "", 0.0)
    right = min(x1 + max(width * 3, 80), page_w * 0.95)
    if field_id in {"mailing_address", "registered_address", "current_address", "permanent_address", "entity_email", "email"}:
        right = page_w * 0.95
    return [
        round(min(x1 + 4, page_w * 0.92) / page_w, 4),
        round(max(y0 - 2, 0) / page_h, 4),
        round(right / page_w, 4),
        round(min(y1 + 14 + expand * page_h, page_h) / page_h, 4),
    ]


def _group_by_section(fields: list[dict]) -> list[dict]:
    sections: dict[str, list[str]] = {}
    for field in fields:
        section = field.get("section") or "general"
        sections.setdefault(section, []).append(field["field_id"])
    return [{"section_id": key, "field_ids": value} for key, value in sections.items()]


def _is_noise_label(text: str) -> bool:
    lower = text.lower()
    return any(token in lower for token in _NOISE_LABELS)


def signatory_fields_for_index(template: dict, signatory_index: int) -> list[dict]:
    for block in template.get("signatory_blocks") or []:
        if block.get("signatory_index") == signatory_index:
            return list(block.get("fields") or [])
    return list(template.get("signatory_field_definitions") or [])
