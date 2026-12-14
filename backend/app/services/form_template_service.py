"""Load, match, and apply pre-built form templates (blank PDF analysed once)."""

from __future__ import annotations

import json
import logging
from functools import lru_cache
from pathlib import Path
from typing import Any

import pymupdf
from rapidfuzz import fuzz

from app.prompts.form_template_prompt import build_template_extraction_prompt
from app.services.normalization_service import compact_label, stringify

logger = logging.getLogger(__name__)

_TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "data" / "form_templates"


@lru_cache(maxsize=16)
def _load_template_file(path_str: str) -> dict:
    with Path(path_str).open(encoding="utf-8") as handle:
        return json.load(handle)


def list_templates() -> list[dict]:
    items = []
    if not _TEMPLATE_DIR.is_dir():
        return items
    for path in sorted(_TEMPLATE_DIR.glob("*.json")):
        try:
            data = _load_template_file(str(path))
        except (OSError, json.JSONDecodeError):
            continue
        items.append(
            {
                "template_id": data.get("template_id"),
                "title": data.get("title"),
                "source_blank_pdf": data.get("source_blank_pdf"),
                "page_count": data.get("page_count"),
            }
        )
    return items


def get_template(template_id: str) -> dict | None:
    path = _TEMPLATE_DIR / f"{template_id}.json"
    if not path.is_file():
        for candidate in _TEMPLATE_DIR.glob("*.json"):
            data = _load_template_file(str(candidate))
            if data.get("template_id") == template_id:
                return data
        return None
    return _load_template_file(str(path))


def save_template(template: dict) -> Path:
    _TEMPLATE_DIR.mkdir(parents=True, exist_ok=True)
    template_id = template.get("template_id") or "form_template"
    path = _TEMPLATE_DIR / f"{template_id}.json"
    path.write_text(json.dumps(template, indent=2), encoding="utf-8")
    _load_template_file.cache_clear()
    logger.info("form template saved template_id=%s path=%s", template_id, path)
    return path


def match_template_from_pdf_bytes(data: bytes) -> dict | None:
    if not data.startswith(b"%PDF"):
        return None
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception:
        return None
    try:
        blob = ""
        for i in range(min(2, doc.page_count)):
            blob += doc[i].get_text()
        blob_lower = blob.lower()
        best: tuple[int, dict] | None = None
        for path in _TEMPLATE_DIR.glob("*.json"):
            template = _load_template_file(str(path))
            score = _fingerprint_score(template, blob_lower)
            if score < 2:
                continue
            if best is None or score > best[0]:
                best = (score, template)
        return best[1] if best else None
    finally:
        doc.close()


def _fingerprint_score(template: dict, blob_lower: str) -> int:
    score = 0
    fingerprint = template.get("fingerprint") or {}
    for phrase in fingerprint.get("phrases") or []:
        if phrase.lower() in blob_lower:
            score += 2
    title = (fingerprint.get("title") or template.get("title") or "").lower()
    if title and title in blob_lower:
        score += 3
    if "non-individual" in blob_lower and "entity" in blob_lower:
        score += 1
    return score


def fields_for_page(template: dict, page_number: int) -> list[dict]:
    for page in template.get("pages") or []:
        if page.get("page") == page_number:
            return list(page.get("fields") or [])
    for block in template.get("signatory_blocks") or []:
        if block.get("page") == page_number:
            return list(block.get("fields") or [])
    # Later pages of this form repeat the related-person layout. Reuse that field
    # list so a third or later person is still read. No person count is assumed.
    if _repeats_person_layout(template, page_number):
        blocks = template.get("signatory_blocks") or []
        if blocks:
            return list(blocks[0].get("fields") or [])
    return []


def _repeats_person_layout(template: dict, page_number: int) -> bool:
    """An extra Personal Details sheet after the printed form, not pages 5–6 (terms)."""
    if not isinstance(page_number, int):
        return False
    page_count = template.get("page_count") or 0
    if isinstance(page_count, int) and page_number <= page_count:
        return False
    blob = compact_label(f"{template.get('template_id') or ''} {template.get('title') or ''}")
    return "nonindividual" in blob or "accountopening" in blob


def attach_form_individuals(record: dict, extracted: dict) -> dict:
    """Keep a per-person list the form model returned. Other documents never call this."""
    raw = extracted.get("individuals")
    if isinstance(raw, dict):
        raw = list(raw.values())
    if not isinstance(raw, list):
        return record
    people = [item for item in raw if isinstance(item, dict) and item]
    if not people:
        return record
    updated = dict(record)
    updated["individuals"] = people
    return updated


def extraction_prompt_for_page(template: dict, page_number: int) -> str | None:
    fields = fields_for_page(template, page_number)
    if not fields:
        return None
    return build_template_extraction_prompt(template, page_number, fields)


def apply_template_to_page_fields(page: dict, template: dict) -> dict:
    page_number = page.get("page")
    if not page_number:
        return page
    definitions = fields_for_page(template, page_number)
    if not definitions:
        return page
    mapped, template_hits = _remap_fields(page.get("fields") or {}, definitions, page_number)
    # Drop Yes/No ticks that landed on handwriting text slots (form template path only).
    from app.documents.onboarding_form.handwriting import sanitize_form_text_fields

    mapped = sanitize_form_text_fields(mapped)
    page = dict(page)
    page["fields"] = mapped
    page["form_template_id"] = template.get("template_id")
    page["template_field_hits"] = template_hits
    return page


def _remap_fields(raw_fields: dict, definitions: list[dict], page_number: int) -> tuple[dict, list[dict]]:
    if not raw_fields:
        return raw_fields, []
    by_id = {item["field_id"]: item for item in definitions}
    used_ids: set[str] = set()
    remapped: dict = {}
    hits: list[dict] = []

    for key, value in raw_fields.items():
        field_id = _match_field_id(key, value, definitions, used_ids)
        if field_id:
            used_ids.add(field_id)
            defn = by_id[field_id]
            canonical_key = defn.get("field_id") or field_id
            remapped[canonical_key] = _attach_template_meta(value, defn, key)
            hits.append({"field_id": field_id, "source_label": key, "page": page_number})
        else:
            remapped[key] = value

    return remapped, hits


def _match_field_id(key: str, value: Any, definitions: list[dict], used: set[str]) -> str | None:
    key_compact = compact_label(str(key))
    best_id = None
    best_score = 0
    for item in definitions:
        if item["field_id"] in used:
            continue
        labels = [item["label"], *item.get("aliases", [])]
        for label in labels:
            score = fuzz.token_set_ratio(key_compact, compact_label(label))
            if score > best_score and score >= 85:
                best_score = score
                best_id = item["field_id"]
    if best_id:
        return best_id
    if isinstance(value, dict):
        semantic = value.get("semantic_field")
        if semantic:
            for item in definitions:
                if item["field_id"] in used:
                    continue
                if item.get("canonical") == semantic:
                    return item["field_id"]
    return None


def _attach_template_meta(value: Any, defn: dict, original_label: str) -> Any:
    if not isinstance(value, dict):
        return {
            "value": value,
            "template_field_id": defn.get("field_id"),
            "original_label": original_label,
            "canonical_field": defn.get("canonical"),
        }
    merged = dict(value)
    merged["template_field_id"] = defn.get("field_id")
    merged.setdefault("original_label", original_label)
    if defn.get("canonical"):
        merged.setdefault("canonical_field", defn["canonical"])
    return merged
