"""Load and apply document reference profiles (filled samples → structural extraction hints)."""

from __future__ import annotations

import json
import logging
from functools import lru_cache
from pathlib import Path

logger = logging.getLogger(__name__)

_REFERENCE_DIR = Path(__file__).resolve().parent.parent / "data" / "document_references"
# Samples may live next to form templates during ingestion
_SAMPLE_DIRS = (
    _REFERENCE_DIR,
    Path(__file__).resolve().parent.parent / "data" / "form_templates",
)


@lru_cache(maxsize=16)
def _load_reference_file(path_str: str) -> dict:
    with Path(path_str).open(encoding="utf-8") as handle:
        return json.load(handle)


def list_references() -> list[dict]:
    items: list[dict] = []
    seen: set[str] = set()
    for base in _REFERENCE_DIR,:
        if not base.is_dir():
            continue
        for path in sorted(base.glob("*_reference_*.json")):
            try:
                data = _load_reference_file(str(path))
            except (OSError, json.JSONDecodeError):
                continue
            rid = data.get("reference_id")
            if rid in seen:
                continue
            seen.add(rid)
            items.append(
                {
                    "reference_id": rid,
                    "rule_key": data.get("rule_key"),
                    "title": data.get("title"),
                    "source_sample_pdf": data.get("source_sample_pdf"),
                    "sample_page_count": data.get("sample_page_count"),
                    "content_kind": data.get("content_kind"),
                }
            )
    return items


def get_reference(reference_id: str) -> dict | None:
    path = _REFERENCE_DIR / f"{reference_id}.json"
    if path.is_file():
        return _load_reference_file(str(path))
    if _REFERENCE_DIR.is_dir():
        for candidate in _REFERENCE_DIR.glob("*.json"):
            data = _load_reference_file(str(candidate))
            if data.get("reference_id") == reference_id:
                return data
    return None


def get_reference_for_rule(rule_key: str) -> dict | None:
    if not _REFERENCE_DIR.is_dir():
        return None
    matches: list[dict] = []
    for path in _REFERENCE_DIR.glob("*.json"):
        try:
            data = _load_reference_file(str(path))
        except (OSError, json.JSONDecodeError):
            continue
        if data.get("rule_key") == rule_key:
            matches.append(data)
    if not matches:
        return None
    return sorted(matches, key=lambda d: d.get("version") or 0)[-1]


def save_reference(reference: dict) -> Path:
    _REFERENCE_DIR.mkdir(parents=True, exist_ok=True)
    reference_id = reference.get("reference_id") or "document_reference"
    path = _REFERENCE_DIR / f"{reference_id}.json"
    path.write_text(json.dumps(reference, indent=2), encoding="utf-8")
    _load_reference_file.cache_clear()
    logger.info("document reference saved reference_id=%s path=%s", reference_id, path)
    return path


def score_fingerprint(reference: dict, text_blob_lower: str) -> int:
    fingerprint = reference.get("fingerprint") or {}
    score = 0
    for phrase in fingerprint.get("phrases") or []:
        if phrase.lower() in text_blob_lower:
            score += 1
    return score


def page_role_key(
    reference: dict,
    *,
    page_index_in_document: int,
    pages_in_document: int,
) -> str:
    if pages_in_document <= 1:
        return "single_page"
    if page_index_in_document == 1:
        return "first"
    if page_index_in_document >= pages_in_document:
        return "last"
    return "middle"


def reference_extraction_appendix(
    rule_key: str,
    *,
    page_index_in_document: int = 1,
    pages_in_document: int = 1,
) -> str | None:
    reference = get_reference_for_rule(rule_key)
    if not reference:
        return None

    role = page_role_key(
        reference,
        page_index_in_document=page_index_in_document,
        pages_in_document=pages_in_document,
    )
    page_roles = reference.get("page_roles") or {}
    role_cfg = page_roles.get("multi_page", {}).get(role) if role != "single_page" else page_roles.get("single_page")
    if not role_cfg and role != "single_page":
        role_cfg = page_roles.get("single_page")

    lines = [
        "",
        f"DOCUMENT REFERENCE ({reference.get('reference_id')}): {reference.get('title')}",
        "Use document structure and section headings — not fixed positions. Wording may differ by company.",
    ]

    if rule_key == "aoa":
        lines.append(
            "- Every AOA page, including continuation pages: extract director Name, Address, and DIN/ PAN/ Passport No. wherever the Subscriber Details table is visible."
        )
        lines.append("- Do not skip this page because of its position. Ignore description, occupation, shares, signature, and Signed Before Me.")

    for note in reference.get("prompt_addenda") or []:
        lines.append(f"- {note}")

    if role_cfg and role_cfg.get("focus"):
        lines.append(f"- This page ({role}): {role_cfg['focus']}")

    sub = reference.get("subscriber_table") or {}
    if rule_key == "gst" and role in {"last", "single_page", "first"}:
        lines.append("- GST certificate: extract all labeled scalar rows visible on this page.")
        if role == "last":
            lines.append("  • Priority on last page: Details of Managing Directors table.")
    subscriber_roles = {"last", "single_page"}
    if rule_key == "moa":
        subscriber_roles = {"first", "middle", "last", "single_page"}
    elif rule_key == "aoa":
        subscriber_roles = {"first", "middle", "last", "single_page"}
    if role in subscriber_roles and sub:
        lines.append("- Subscriber table hints:")
        for pat in sub.get("header_patterns") or []:
            lines.append(f"  • Look for heading like \"{pat}\".")
        for ex in sub.get("exclude_sections") or []:
            lines.append(f"  • Ignore blocks titled \"{ex}\".")

    sections = reference.get("sections") or []
    relevant = [s for s in sections if _role_matches_section(role, s)]
    if relevant:
        lines.append("- Sections expected on this page type:")
        for sec in relevant:
            anchor_hint = ", ".join((sec.get("anchors") or [])[:4])
            lines.append(f"  • {sec.get('title')}: cues include {anchor_hint}.")

    return "\n".join(lines)


def _role_matches_section(role: str, section: dict) -> bool:
    pages = section.get("typical_pages") or []
    if role == "single_page":
        return True
    mapping = {"first": "first", "middle": "middle", "last": "last"}
    key = mapping.get(role, role)
    return key in pages or (role == "first" and "first" in pages)
