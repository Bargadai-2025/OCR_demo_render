"""Vision-based page classification for packet splitting.

Document-specific aliases and title recovery are contributed by registered
document modules (MOA, AOA, GST, COI, BR, UBO, onboarding form, PAN, Aadhaar, …).
This module keeps shared catalog membership and segment assembly.
"""

from __future__ import annotations

import logging
from typing import Callable

from app.services.inference_service import inference_service
from app.services.packet_segmentation_service import (
    build_packet_scan,
    build_standard_document_checklist,
    segment_labels_for_group,
)

logger = logging.getLogger(__name__)

_CATALOG_TYPES = frozenset(
    {
        "gst",
        "coi",
        "moa",
        "aoa",
        "ubo_ca",
        "br",
        "debit_card_application",
        "cib",
        "aadhaar",
        "pan",
        "passport",
        "driving_licence",
    }
)

# Shared aliases only — per-module aliases merge via the registry.
# driving_licence has no dedicated classify module yet.
_SHARED_ALIASES = {
    "driving_license": "driving_licence",
}


def _registry():
    from app.documents.registry import get_registry

    return get_registry()


def normalize_rule_key(raw: str | None) -> str:
    key = (raw or "other").strip().lower().replace(" ", "_").replace("-", "_")
    aliases = {**_SHARED_ALIASES, **_registry().classification_aliases()}
    if key in aliases:
        return aliases[key]
    module_hit = _registry().classify_from_normalized_key(key)
    if module_hit:
        return module_hit
    return key


def _rule_key_from_title_blob(title: str | None) -> str | None:
    """Recover a rule_key from a visible page title.

    Module title recovery is delegated via the registry.
    """
    blob = (title or "").strip().lower()
    if not blob:
        return None
    return _registry().classify_from_title(title)


def _rule_key_from_title(rule_key: str, title: str | None) -> str:
    """Recover module types from title even when the model returns gst/other/continuation."""
    from_title = _rule_key_from_title_blob(title)
    if from_title in ("moa", "aoa", "gst", "coi", "br", "ubo_ca", "onboarding_form", "pan", "aadhaar"):
        return from_title
    if rule_key in _CATALOG_TYPES:
        return rule_key
    module_hit = _registry().classify_from_title(title)
    if module_hit:
        return module_hit
    return rule_key


def build_segments_from_classifications(
    form_pages: list[int],
    page_results: list[dict],
) -> list[dict]:
    form_set = set(form_pages)
    segments: list[dict] = []
    current: dict | None = None
    attachments = [item for item in page_results if item.get("page") not in form_set]

    for item in attachments:
        page = item["page"]

        rule_key = normalize_rule_key(item.get("rule_key"))
        rule_key = _rule_key_from_title(rule_key, item.get("title"))
        new_start = bool(item.get("is_new_document_start", True))

        if rule_key in ("continuation", "other"):
            # Stay with the open document only when this page is marked as its continuation.
            # A page marked as a new document keeps its own segment, so a UBO, BR, or
            # subscriber page is not filed under whichever certificate happened to be open.
            continues = rule_key == "continuation" or not new_start
            if current and continues:
                current["page_numbers"].append(page)
            elif rule_key == "other":
                if current:
                    segments.append(current)
                current = _new_segment("unknown", page, item, new_start=False)
            continue

        if rule_key not in _CATALOG_TYPES:
            rule_key = "unknown"

        if current is None:
            current = _new_segment(rule_key, page, item, new_start=True)
            continue

        # Pages of one certificate stay together. A later page that the classifier marks
        # as a new copy of that type, and that carries its own heading, is another document.
        if rule_key == current["rule_key"] and not _another_copy(item, new_start, current):
            current["page_numbers"].append(page)
        else:
            segments.append(current)
            current = _new_segment(rule_key, page, item, new_start=True)

    if current:
        segments.append(current)
    return segments


def _another_copy(item: dict, new_start: bool, current: dict) -> bool:
    """A second certificate of the same type, not the next page of the one already open.

    The same heading printed again on the next page is still one certificate. A different
    heading, marked as a new document, is a separate certificate.
    """
    if not new_start:
        return False
    title = str(item.get("title") or "").strip().lower()
    if not title:
        return False
    if any(word in title for word in ("continued", "continuation", "contd", "annexure", "page ")):
        return False
    open_title = str(current.get("label") or "").strip().lower()
    if open_title and (title in open_title or open_title in title):
        return False
    return True


def _new_segment(rule_key: str, page: int, item: dict, new_start: bool = True) -> dict:
    category = "identity" if rule_key in {"aadhaar", "pan", "passport", "driving_licence"} else "business"
    return {
        "rule_key": rule_key,
        "category": category if rule_key != "unknown" else "other",
        "label": item.get("title")
        or segment_labels_for_group({"rule_key": rule_key, "category": category}),
        "page_numbers": [page],
        "detected_by": "vision",
        "explicit_new_document": bool(new_start) and rule_key not in ("unknown", "other", "continuation"),
    }


def vision_classify_attachment_pages(
    by_page_image: dict[int, dict],
    form_pages: list[int],
    page_count: int,
    on_progress: Callable | None,
) -> tuple[list[dict], dict]:
    form_set = set(form_pages)
    page_results: list[dict] = []

    checklist = build_standard_document_checklist(form_pages, [])
    _emit_inventory(on_progress, checklist, form_pages, [], "classify")

    for page_number in range(1, page_count + 1):
        if page_number in form_set:
            continue
        image = by_page_image.get(page_number)
        if not image:
            continue
        try:
            parsed = inference_service.classify_packet_page(image["path"])
        except Exception as exc:
            logger.warning("page classify failed page=%s error=%s", page_number, exc)
            parsed = {"document_type": "other", "is_new_document_start": True, "title_on_page": None}

        rule_key = normalize_rule_key(parsed.get("document_type"))
        title_on_page = parsed.get("title_on_page")
        rule_key = _rule_key_from_title(rule_key, title_on_page)
        page_results.append(
            {
                "page": page_number,
                "rule_key": rule_key,
                "is_new_document_start": bool(parsed.get("is_new_document_start", True)),
                "title": title_on_page,
            }
        )

        if rule_key in _CATALOG_TYPES and on_progress:
            on_progress(
                {
                    "event": "scan_detect",
                    "key": rule_key,
                    "page": page_number,
                    "label": segment_labels_for_group({"rule_key": rule_key, "category": "business"}),
                    "is_new_start": parsed.get("is_new_document_start", True),
                }
            )

        provisional = build_segments_from_classifications(form_pages, page_results)
        checklist = build_standard_document_checklist(form_pages, provisional)
        _emit_inventory(on_progress, checklist, form_pages, provisional, "classify")

    segments = build_segments_from_classifications(form_pages, page_results)
    if not segments:
        remaining = [p for p in range(1, page_count + 1) if p not in form_set]
        if remaining:
            segments = [
                {
                    "rule_key": "unknown",
                    "category": "other",
                    "label": "Attachment",
                    "page_numbers": remaining,
                    "detected_by": "vision",
                }
            ]

    packet_scan = build_packet_scan(form_pages, segments, page_count)
    _emit_inventory(on_progress, packet_scan["checklist"], form_pages, segments, "classify")
    return segments, packet_scan


def _emit_inventory(on_progress, checklist, form_pages, segments, phase: str) -> None:
    if not on_progress:
        return
    on_progress(
        {
            "event": "packet_inventory",
            "checklist": checklist,
            "form_pages": form_pages,
            "segments": segments,
            "phase": phase,
        }
    )
