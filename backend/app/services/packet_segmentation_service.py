"""Split onboarding PDF: fixed form pages, then attachment documents by header text."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import pymupdf

from app.config import settings
from app.services.data_consistency_service import matrix_title
from app.services.form_template_service import match_template_from_pdf_bytes
from app.services.normalization_service import compact_label
from app.services.packet_service import KYC_SCAN_LABELS

_CATALOG_PATH = Path(__file__).resolve().parent.parent / "data" / "packet_document_catalog.json"


@lru_cache(maxsize=1)
def _load_catalog() -> dict:
    with _CATALOG_PATH.open(encoding="utf-8") as handle:
        return json.load(handle)


def pdf_page_texts(data: bytes) -> list[str]:
    doc = pymupdf.open(stream=data, filetype="pdf")
    try:
        return [doc[i].get_text() or "" for i in range(doc.page_count)]
    finally:
        doc.close()


def form_page_numbers(data: bytes, page_count: int, page_texts: list[str] | None = None) -> list[int]:
    """Leading onboarding form pages (template match → fixed count, else heuristic)."""
    template = match_template_from_pdf_bytes(data)
    if template:
        count = min(settings.onboarding_form_pages, page_count)
        numbers = list(range(1, count + 1))
    else:
        texts = page_texts if page_texts is not None else pdf_page_texts(data)
        numbers = []
        for page_number, text in enumerate(texts, start=1):
            rule_key, _category = classify_page_header(text, page_number)
            if rule_key in {item["rule_key"] for group in _load_catalog().values() for item in group}:
                break
            if page_number > 1 and _looks_like_kyc_identity(text) and not _is_onboarding_signatory_page(text):
                break
            numbers.append(page_number)
            if page_number >= settings.onboarding_form_pages:
                break
    return _with_extra_signatory_pages(data, page_count, numbers, page_texts) or [1]


def _is_onboarding_signatory_page(text: str) -> bool:
    """A Personal Details sheet for the next signatory, not a KYC card."""
    compact = compact_label(text)
    return "personaldetails" in compact and "signatory" in compact


def _with_extra_signatory_pages(
    data: bytes,
    page_count: int,
    numbers: list[int],
    page_texts: list[str] | None,
) -> list[int]:
    if not numbers or numbers[-1] >= page_count:
        return numbers
    texts = page_texts if page_texts is not None else pdf_page_texts(data)
    extended = list(numbers)
    for page_number in range(numbers[-1] + 1, page_count + 1):
        text = texts[page_number - 1] if page_number - 1 < len(texts) else ""
        if not _is_onboarding_signatory_page(text):
            break
        extended.append(page_number)
    return extended


def classify_page_header(text: str, page_number: int) -> tuple[str | None, str | None]:
    """Return (rule_key, category) when the page looks like the start of a known attachment."""
    blob = compact_label(text[:2000])
    if not blob:
        return None, None
    best_score = 0
    best_key = None
    best_category = None
    for category, items in _load_catalog().items():
        for item in items:
            for pattern in item.get("header_patterns") or []:
                needle = compact_label(pattern)
                if not needle:
                    continue
                if needle in blob:
                    score = len(needle) + (80 if category == "business" else 40)
                    if score > best_score:
                        best_score = score
                        best_key = item["rule_key"]
                        best_category = category
    if best_score < 8:
        return None, None
    return best_key, best_category


def _looks_like_kyc_identity(text: str) -> bool:
    rule_key, category = classify_page_header(text, 0)
    return category == "identity" and rule_key is not None


def segment_packet_attachments(
    page_texts: list[str],
    form_pages: list[int],
) -> list[dict]:
    """Group pages after the form into attachment segments using header detection."""
    form_set = set(form_pages)
    segments: list[dict] = []
    current: dict | None = None

    for page_number, text in enumerate(page_texts, start=1):
        if page_number in form_set:
            continue
        rule_key, category = classify_page_header(text, page_number)
        if rule_key is None and current is not None:
            current["page_numbers"].append(page_number)
            continue
        if rule_key is None:
            rule_key = "unknown"
            category = "other"

        if current and current["rule_key"] == rule_key:
            current["page_numbers"].append(page_number)
            continue

        if current:
            segments.append(current)
        current = {
            "rule_key": rule_key,
            "category": category or "other",
            "label": _segment_label(rule_key, category),
            "page_numbers": [page_number],
            "detected_by": "header",
        }

    if current:
        segments.append(current)
    return segments


def _segment_label(rule_key: str, category: str | None) -> str:
    if rule_key == "unknown":
        return "Attachment"
    if category == "identity":
        return KYC_SCAN_LABELS.get(rule_key, rule_key.replace("_", " ").title())
    title = matrix_title(rule_key)
    if title and title != rule_key:
        return title
    for group in _load_catalog().values():
        for item in group:
            if item["rule_key"] == rule_key:
                return item["label"]
    return rule_key.replace("_", " ").title()


def build_packet_scan(form_pages: list[int], segments: list[dict], page_count: int) -> dict:
    """Checklist for UI: standard document names with found / not found."""
    checklist = build_standard_document_checklist(form_pages, segments)
    return {
        "page_count": page_count,
        "form_pages": form_pages,
        "segments": segments,
        "checklist": checklist,
    }


def build_standard_document_checklist(
    form_pages: list[int],
    segments: list[dict],
    extracted: dict[str, dict] | None = None,
) -> list[dict]:
    """
    Onboarding form + every standard attachment type (GST, COI, …, PAN) with found flag.
    extracted: optional rule_key -> {extracted, page_numbers} after OCR.
    """
    found_pages: dict[str, list[int]] = {}
    for segment in segments:
        rule_key = segment.get("rule_key") or "unknown"
        if rule_key == "unknown":
            continue
        found_pages.setdefault(rule_key, []).extend(segment.get("page_numbers") or [])

    if extracted:
        for rule_key, meta in extracted.items():
            if rule_key in ("onboarding_form", "unknown"):
                continue
            found_pages[rule_key] = list(meta.get("page_numbers") or [])

    checklist: list[dict] = []
    row = _form_checklist_row(form_pages)
    row["found"] = bool(form_pages)
    if extracted and extracted.get("onboarding_form", {}).get("extracted"):
        row["extracted"] = True
    checklist.append(row)

    for group_name in ("business", "identity"):
        for item in _load_catalog().get(group_name) or []:
            rule_key = item["rule_key"]
            pages = sorted(set(found_pages.get(rule_key, [])))
            found = bool(pages)
            entry = {
                "key": rule_key,
                "label": item["label"],
                "category": group_name,
                "found": found,
                "page_numbers": pages,
            }
            if extracted and extracted.get(rule_key, {}).get("extracted"):
                entry["extracted"] = True
            checklist.append(entry)

    for segment in segments:
        if segment.get("rule_key") != "unknown":
            continue
        pages = segment.get("page_numbers") or []
        key = f"unidentified-{pages[0] if pages else 0}"
        checklist.append(
            {
                "key": key,
                "label": f"Section (pages {', '.join(str(p) for p in pages[:6])}) — type unclear",
                "category": "other",
                "found": True,
                "page_numbers": pages,
            }
        )
    return checklist


def _form_checklist_row(form_pages: list[int]) -> dict:
    return {
        "key": "onboarding_form",
        "label": f"Onboarding form ({len(form_pages)} page{'s' if len(form_pages) != 1 else ''})",
        "category": "form",
        "found": bool(form_pages),
        "page_numbers": form_pages,
    }


def refresh_packet_scan_after_extract(packet_scan: dict, form_doc: dict, kyc_docs: list[dict]) -> dict:
    """Rebuild checklist: standard names, found from headers + OCR, extracted when OCR ran."""
    from app.services.attachment_rule_service import display_label_for_rule, resolve_attachment_rule_key

    packet_scan = dict(packet_scan)
    form_pages = packet_scan.get("form_pages") or [
        page.get("page") for page in form_doc.get("pages") or [] if page.get("page")
    ]
    segments = list(packet_scan.get("segments") or [])
    extracted_meta: dict[str, dict] = {
        "onboarding_form": {"extracted": True, "page_numbers": form_pages},
    }

    for index, doc in enumerate(kyc_docs):
        rule_key = resolve_attachment_rule_key(doc, doc.get("rule_document_type"))
        pages = doc.get("packet_pages") or [p.get("page") for p in doc.get("pages") or [] if p.get("page")]
        label = display_label_for_rule(rule_key) if rule_key != "unknown" else (doc.get("packet_label") or "Unidentified")
        doc["rule_document_type"] = rule_key
        doc["packet_label"] = label
        extracted_meta[rule_key] = {"extracted": True, "page_numbers": pages}
        segments.append(
            {
                "rule_key": rule_key,
                "label": label,
                "page_numbers": pages,
                "category": "identity" if rule_key in KYC_SCAN_LABELS else "business",
            }
        )

        if rule_key == "unknown":
            for item in packet_scan.get("checklist") or []:
                if item.get("key", "").startswith("unidentified-"):
                    item["extracted"] = True

    # merge header-detected segments with OCR-resolved keys
    merged_segments = _merge_segment_keys(packet_scan.get("segments") or [], segments)
    packet_scan["segments"] = merged_segments
    packet_scan["checklist"] = build_standard_document_checklist(
        form_pages,
        merged_segments,
        extracted=extracted_meta,
    )
    return packet_scan


def _merge_segment_keys(before: list[dict], after: list[dict]) -> list[dict]:
    if not after:
        return before
    by_pages: dict[tuple, dict] = {}
    for segment in before + after:
        key = tuple(sorted(segment.get("page_numbers") or []))
        if not key:
            continue
        if key not in by_pages or segment.get("rule_key") not in ("unknown", None):
            by_pages[key] = segment
    return list(by_pages.values())


def annotate_template_match(packet_scan: dict, data: bytes) -> dict:
    packet_scan = dict(packet_scan)
    packet_scan["form_template_matched"] = match_template_from_pdf_bytes(data) is not None
    return packet_scan


def segment_labels_for_group(segment: dict) -> str:
    return segment.get("label") or _segment_label(segment.get("rule_key") or "unknown", segment.get("category"))
