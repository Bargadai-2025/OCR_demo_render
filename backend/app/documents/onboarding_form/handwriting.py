"""Onboarding-form handwriting helpers: dual-read verify, resolve, review flags.

Used only for onboarding form pages. Other document modules do not call this.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

from app.config import settings
from app.documents.onboarding_form.classify import ONBOARDING_RULE_KEY
from app.prompts.form_field_prompt import (
    build_form_char_cell_prompt,
    build_form_handwriting_field_prompt,
    build_form_resolve_prompt,
)
from app.services.document_service import crop_norm_bbox
from app.services.form_template_service import fields_for_page
from app.services.inference_service import (
    InferenceCallError,
    ModelNotReadyError,
    inference_service,
)
from app.services import trocr_service
from app.services.normalization_service import stringify
from app.utils.json_parser import ExtractionParseError

logger = logging.getLogger(__name__)

# Critical handwritten boxes. Dual-read verify always runs when regions exist.
_HANDWRITING_FIELDS: dict[str, str] = {
    "entity_pan": "pan",
    "pan": "pan",
    "entity_mobile": "phone",
    "mobile": "phone",
    "entity_email": "email",
    "email": "email",
    "mailing_address": "address",
    "registered_address": "address",
    "current_address": "address",
    "first_name": "name",
    "middle_name": "name",
    "last_name": "name",
    "entity_name": "name",
    "cin_llpin": "text",
    "date_of_incorporation": "date",
}

# Always dual-read these (even when first pass passes format checks).
_DUAL_READ_FIELDS = frozenset(_HANDWRITING_FIELDS) - {"middle_name"}

# Comb / character-box fields — prefer per-cell reads when template has cells.
_CHAR_CELL_KINDS = frozenset({"pan", "phone", "name", "text", "date"})
_CHAR_CELL_MIN_COUNT = {
    "pan": 8,
    "phone": 8,
    "date": 6,
    "text": 8,  # CIN / LLPIN
    "name": 10,
}
# Empty boxes are normal for long name grids (trailing / between words).
_CHAR_CELL_ALLOW_EMPTY = frozenset({"name"})
_NAME_CELL_CHARS = set("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789&.,-/")
_DATE_RE = re.compile(r"^\d{8}$")
_CIN_RE = re.compile(r"^[A-Z0-9]{8,21}$", re.I)

_TICK_WORDS = frozenset(
    {
        "yes",
        "no",
        "y",
        "n",
        "true",
        "false",
        "tick",
        "ticked",
        "checked",
        "selected",
        "✓",
        "✔",
        "☑",
    }
)

_YES_TICKS = frozenset({"yes", "y", "true", "tick", "ticked", "checked", "selected", "✓", "✔", "☑"})

_NAME_NOISE = (
    "nameofentity",
    "firstname",
    "middlename",
    "lastname",
    "accounttitle",
    "customername",
    "asabove",
    "sameasmailing",
    "pleasespecify",
)

_PAN_RE = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$", re.I)
_UNCERTAIN_MARKERS = ("?", "unclear", "illegible", "unreadable", "unknown", "n/a", "na")


def enhance_onboarding_form_pages(
    temp_dir: Path,
    pages: list[dict],
    page_results: list[dict],
    form_template: dict | None,
) -> None:
    """Dual-read critical handwriting fields; resolve disagreements; flag unclear ink."""
    if not form_template or not pages or not page_results:
        return
    by_page = {item["page"]: item for item in pages}
    max_fields = int(settings.form_handwriting_max_fields_per_page)
    for record in page_results:
        page_number = record.get("page")
        image = by_page.get(page_number)
        if not image:
            continue
        definitions = fields_for_page(form_template, page_number)
        targets = _reextract_targets(record.get("fields") or {}, definitions)
        if not targets:
            continue
        if max_fields > 0:
            targets = targets[:max_fields]
        updated = dict(record.get("fields") or {})
        changed = 0
        review_count = 0
        source = _crop_source(image)
        for defn in targets:
            field_id = defn["field_id"]
            kind = _HANDWRITING_FIELDS[field_id]
            reading_a = _field_text(updated.get(field_id))
            reading_b, method_b = _independent_crop_read(
                temp_dir, source, page_number, field_id, kind, defn
            )
            result = _reconcile_readings(
                temp_dir,
                source,
                page_number,
                field_id,
                kind,
                defn,
                reading_a,
                reading_b,
                method_b,
            )
            updated[field_id] = result
            changed += 1
            if result.get("needs_review"):
                review_count += 1
        if changed:
            record["fields"] = updated
            record.setdefault("document_type", ONBOARDING_RULE_KEY)
            logger.info(
                "form handwriting dual-read page=%s fields=%s needs_review=%s",
                page_number,
                changed,
                review_count,
            )


def _reextract_targets(fields: dict, definitions: list[dict]) -> list[dict]:
    """Critical dual-read fields plus optional/weak fields that look uncertain."""
    targets: list[dict] = []
    for defn in definitions:
        field_id = defn.get("field_id")
        if field_id not in _HANDWRITING_FIELDS:
            continue
        if not isinstance(defn.get("value_region_norm"), list) and not isinstance(
            defn.get("char_cells_norm"), list
        ):
            continue
        kind = _HANDWRITING_FIELDS[field_id]
        current = _field_text(fields.get(field_id))
        if kind == "address" and _is_same_as_marker(current):
            # A ticked "Same as mailing address" box is not handwriting: there is nothing to crop or verify.
            continue
        if field_id in _DUAL_READ_FIELDS:
            targets.append(defn)
            continue
        # middle_name: only when present but suspicious / invalid.
        if current and (
            not _value_ok_for_kind(current, kind) or _is_suspicious(current, kind)
        ):
            targets.append(defn)
    return targets


def weak_handwriting_fields(fields: dict, definitions: list[dict]) -> list[dict]:
    """Fields that fail format checks or look incomplete / suspicious."""
    weak: list[dict] = []
    for defn in definitions:
        field_id = defn.get("field_id")
        if field_id not in _HANDWRITING_FIELDS:
            continue
        if not isinstance(defn.get("value_region_norm"), list):
            continue
        kind = _HANDWRITING_FIELDS[field_id]
        current = _field_text(fields.get(field_id))
        if field_id == "middle_name" and not current:
            continue
        if (
            not _value_ok_for_kind(current, kind)
            or _is_suspicious(current, kind)
            or _is_incomplete(current, kind)
            or _has_uncertain_markers(current)
        ):
            weak.append(defn)
    return weak


def sanitize_form_text_fields(fields: dict) -> dict:
    """Drop Yes/No ticks that landed on handwriting text slots after template remap."""
    if not isinstance(fields, dict) or not fields:
        return fields
    updated = dict(fields)
    changed = False
    for field_id, kind in _HANDWRITING_FIELDS.items():
        if field_id not in updated:
            continue
        text = _field_text(updated[field_id])
        if text and not _value_ok_for_kind(text, kind) and _is_tick(text):
            if field_id == "registered_address" and text.strip().strip(".").lower() in _YES_TICKS:
                # The only box inside the registered-office block is "Same as mailing address".
                # A ticked answer there is that choice, so keep it instead of dropping the field.
                raw = updated[field_id]
                marker = dict(raw) if isinstance(raw, dict) else {}
                marker["value"] = "Same as mailing address"
                updated[field_id] = marker
            else:
                updated.pop(field_id, None)
            changed = True
    return updated if changed else fields


def _reconcile_readings(
    temp_dir: Path,
    source: Path,
    page_number: int,
    field_id: str,
    kind: str,
    defn: dict,
    reading_a: str | None,
    reading_b: str | None,
    method_b: str | None,
) -> dict:
    """Compare full-page vs crop; resolve on disagreement; never invent."""
    a_ok = _value_ok_for_kind(reading_a, kind) and not _is_suspicious(reading_a, kind)
    b_ok = _value_ok_for_kind(reading_b, kind) and not _is_suspicious(reading_b, kind)
    a_uncertain = _has_uncertain_markers(reading_a) or (
        reading_a is not None and _is_incomplete(reading_a, kind)
    )
    b_uncertain = _has_uncertain_markers(reading_b) or (
        reading_b is not None and _is_incomplete(reading_b, kind)
    )

    if _values_agree(reading_a, reading_b, kind) and a_ok and b_ok and not a_uncertain:
        return _merge_field_value(
            None,
            _prefer_crop_text(reading_a, reading_b),
            defn,
            method=method_b or "dual_agree",
            verified=True,
            readings=[reading_a, reading_b],
        )

    # Comb/char-cell assembly already validated per box + format — trust it when
    # the page pass is empty/invalid. Avoid a blurrier whole-band resolve override.
    if (
        method_b in ("char_cells", "trocr_char_cells")
        and b_ok
        and not b_uncertain
        and not a_ok
    ):
        return _merge_field_value(
            None,
            reading_b,
            defn,
            method=method_b or "char_cells",
            verified=True,
            readings=[reading_a, reading_b],
        )

    # Empty/invalid first pass + solid crop → still resolve once to confirm (dual crop).
    needs_resolve = (
        not _values_agree(reading_a, reading_b, kind)
        or a_uncertain
        or b_uncertain
        or (a_ok and not b_ok)
        or (b_ok and not a_ok)
        or _is_incomplete(reading_a, kind)
        or _is_incomplete(reading_b, kind)
        or _is_suspicious(reading_a, kind)
        or _is_suspicious(reading_b, kind)
    )

    reading_c = None
    method_c = None
    if needs_resolve:
        reading_c, method_c = _resolve_crop_read(
            temp_dir,
            source,
            page_number,
            field_id,
            kind,
            defn,
            reading_a,
            reading_b,
        )

    c_ok = _value_ok_for_kind(reading_c, kind) and not _is_suspicious(reading_c, kind)
    c_uncertain = _has_uncertain_markers(reading_c) or (
        reading_c is not None and _is_incomplete(reading_c, kind)
    )

    chosen, method, reason = _pick_verified(
        reading_a,
        reading_b,
        reading_c,
        a_ok=a_ok,
        b_ok=b_ok,
        c_ok=c_ok,
        a_uncertain=a_uncertain,
        b_uncertain=b_uncertain,
        c_uncertain=c_uncertain,
        method_b=method_b,
        method_c=method_c,
        kind=kind,
    )

    if chosen is None and _page_reading_stands(
        kind,
        reading_a,
        [(reading_b, b_ok, b_uncertain), (reading_c, c_ok, c_uncertain)],
        a_ok=a_ok,
        a_uncertain=a_uncertain,
    ):
        # The crop could not be read (blank, misaligned or partial), but nothing contradicts the
        # page reading and it already passes the format check. Keep it, marked as not crop-verified.
        return _merge_field_value(
            None,
            reading_a,
            defn,
            method="page_read",
            verified=False,
            needs_review=True,
            review_reason="crop_unverified",
            readings=[reading_a, reading_b, reading_c],
            keep_value=True,
        )

    if chosen is None or reason:
        return _merge_field_value(
            None,
            chosen,
            defn,
            method=method or "unresolved",
            verified=False,
            needs_review=True,
            review_reason=reason or "unclear_handwriting",
            readings=[reading_a, reading_b, reading_c],
        )

    return _merge_field_value(
        None,
        chosen,
        defn,
        method=method,
        verified=True,
        readings=[reading_a, reading_b, reading_c],
    )


def _page_reading_stands(
    kind: str,
    reading_a: str | None,
    others: list[tuple[str | None, bool, bool]],
    *,
    a_ok: bool,
    a_uncertain: bool,
) -> bool:
    """True when the full-page reading is valid and no other reading contradicts it.

    A crop that came back empty, partial or unreadable is not a dispute. A different reading that
    passes the same format check is, and then the field stays for manual review as before.
    """
    if not reading_a or not a_ok or a_uncertain:
        return False
    for reading, ok, uncertain in others:
        if reading and ok and not uncertain and not _values_agree(reading_a, reading, kind):
            return False
    return True


def _pick_verified(
    reading_a: str | None,
    reading_b: str | None,
    reading_c: str | None,
    *,
    a_ok: bool,
    b_ok: bool,
    c_ok: bool,
    a_uncertain: bool,
    b_uncertain: bool,
    c_uncertain: bool,
    method_b: str | None,
    method_c: str | None,
    kind: str,
) -> tuple[str | None, str | None, str | None]:
    """Return (value, method, review_reason). review_reason set ⇒ flag for manual review."""
    # Prefer agreements that include a crop reading.
    if c_ok and not c_uncertain:
        if b_ok and _values_agree(reading_b, reading_c, kind):
            return reading_c, method_c or "resolve_agree_crop", None
        if a_ok and _values_agree(reading_a, reading_c, kind):
            return reading_c, method_c or "resolve_agree_page", None
        # Resolve alone is clear and format-ok, but did not match either prior — still uncertain.
        if not _values_agree(reading_a, reading_c, kind) and not _values_agree(
            reading_b, reading_c, kind
        ):
            if b_ok and not b_uncertain and a_ok and not _values_agree(reading_a, reading_b, kind):
                return None, method_c, "handwriting_disagree"
            # Only resolve is usable → accept crop resolve (verified by careful pass).
            if not a_ok and not b_ok:
                return reading_c, method_c or "resolve_only", None

    if b_ok and a_ok and _values_agree(reading_a, reading_b, kind) and not a_uncertain:
        return _prefer_crop_text(reading_a, reading_b), method_b or "dual_agree", None

    # Prefer verified crop when page is empty/invalid and crop is solid after resolve miss.
    if b_ok and not b_uncertain and not a_ok and c_ok and _values_agree(reading_b, reading_c, kind):
        return reading_b, method_b or "crop_confirmed", None

    if b_ok and not b_uncertain and not a_ok and reading_c is None:
        # Single solid crop with no page value: still need resolve when dual-read required.
        # If resolve was attempted and returned nothing, flag review rather than guessing.
        return None, method_b, "unclear_handwriting"

    if c_ok and not c_uncertain and not a_ok and not b_ok:
        return reading_c, method_c or "resolve_only", None

    if a_ok and b_ok and not _values_agree(reading_a, reading_b, kind):
        return None, method_c or method_b, "handwriting_disagree"

    if a_uncertain or b_uncertain or c_uncertain:
        return None, method_c or method_b, "uncertain_characters"

    if _is_incomplete(reading_a, kind) or _is_incomplete(reading_b, kind) or _is_incomplete(
        reading_c, kind
    ):
        best = reading_c or reading_b or reading_a
        if best and _value_ok_for_kind(best, kind) and not _is_incomplete(best, kind):
            return best, method_c or method_b, None
        return None, method_c or method_b, "incomplete_address" if kind == "address" else "incomplete_value"

    if _is_suspicious(reading_a, kind) or _is_suspicious(reading_b, kind):
        return None, method_c or method_b, "suspicious_name" if kind == "name" else "suspicious_value"

    return None, method_c or method_b, "unclear_handwriting"


def _independent_crop_read(
    temp_dir: Path,
    source: Path,
    page_number: int,
    field_id: str,
    kind: str,
    defn: dict,
) -> tuple[str | None, str | None]:
    cells = defn.get("char_cells_norm")
    min_cells = _CHAR_CELL_MIN_COUNT.get(kind, 8)
    if (
        kind in _CHAR_CELL_KINDS
        and isinstance(cells, list)
        and len(cells) >= min_cells
    ):
        value, method = _read_char_cells(
            temp_dir, source, page_number, field_id, kind, cells
        )
        if value is not None:
            return value, method or "char_cells"
    region = defn.get("value_region_norm")
    if not isinstance(region, list) or len(region) != 4:
        return None, None
    value, method = _read_region_crop(
        temp_dir, source, page_number, field_id, kind, defn, region, suffix="b"
    )
    return value, method or "region_crop"


def _resolve_crop_read(
    temp_dir: Path,
    source: Path,
    page_number: int,
    field_id: str,
    kind: str,
    defn: dict,
    reading_a: str | None,
    reading_b: str | None,
) -> tuple[str | None, str | None]:
    region = defn.get("value_region_norm")
    if not isinstance(region, list) or len(region) != 4:
        return None, None
    crop_path = temp_dir / f"form-hw-{page_number}-{field_id}-resolve.jpg"
    try:
        crop_norm_bbox(
            source,
            crop_path,
            region,
            pad=0.01,
            expand_y=0.02 if kind == "address" else 0.01,
            enhance=True,
            upscale=2.5 if kind in {"pan", "phone", "email", "name", "text", "date"} else 2.0,
            min_long_side=560 if kind == "address" else 360,
        )
        prompt = build_form_resolve_prompt(
            field_id,
            defn.get("label") or field_id,
            kind,
            reading_a,
            reading_b,
        )
        payload = inference_service.extract_form_handwriting_field(crop_path, prompt)
        return _value_from_fallback(payload, field_id), "resolve_crop"
    except (InferenceCallError, ModelNotReadyError, ExtractionParseError, OSError, ValueError) as exc:
        logger.warning(
            "form resolve crop failed page=%s field=%s error=%s",
            page_number,
            field_id,
            exc,
        )
        return None, None


def _crop_source(image: dict) -> Path:
    source = image.get("source_path") or image.get("path")
    return Path(source)


def _read_region_crop(
    temp_dir: Path,
    source: Path,
    page_number: int,
    field_id: str,
    kind: str,
    defn: dict,
    region: list[float],
    *,
    suffix: str = "crop",
) -> tuple[str | None, str | None]:
    crop_path = temp_dir / f"form-hw-{page_number}-{field_id}-{suffix}.jpg"
    try:
        crop_norm_bbox(
            source,
            crop_path,
            region,
            pad=0.008,
            expand_y=0.015 if kind == "address" else 0.008,
            enhance=True,
            upscale=2.0 if kind in {"pan", "phone", "email", "name", "text", "date"} else 1.5,
            min_long_side=480 if kind == "address" else 320,
        )
    except (OSError, ValueError) as exc:
        logger.warning(
            "form handwriting crop failed page=%s field=%s error=%s",
            page_number,
            field_id,
            exc,
        )
        return None, None

    method: str | None = None
    if trocr_service.trocr_crop_active():
        trocr_value = trocr_service.read_crop(crop_path, kind)
        if trocr_value and _value_ok_for_kind(trocr_value, kind):
            logger.debug(
                "form handwriting trocr crop ok page=%s field=%s",
                page_number,
                field_id,
            )
            return trocr_value, "trocr_region_crop"
        if trocr_value and settings.handwriting_crop_engine == "trocr":
            return trocr_value, "trocr_region_crop"
        if not trocr_service.trocr_vlm_fallback():
            return trocr_value, "trocr_region_crop"

    if settings.handwriting_crop_engine == "trocr":
        return None, "trocr_region_crop"

    try:
        prompt = build_form_handwriting_field_prompt(
            field_id,
            defn.get("label") or field_id,
            kind,
        )
        fallback = inference_service.extract_form_handwriting_field(crop_path, prompt)
        method = "region_crop"
        return _value_from_fallback(fallback, field_id), method
    except (InferenceCallError, ModelNotReadyError, ExtractionParseError, OSError, ValueError) as exc:
        logger.warning(
            "form handwriting crop failed page=%s field=%s error=%s",
            page_number,
            field_id,
            exc,
        )
        return None, method


def _read_char_cells(
    temp_dir: Path,
    source: Path,
    page_number: int,
    field_id: str,
    kind: str,
    cells: list,
) -> tuple[str | None, str | None]:
    """Assemble a comb-box field one cell at a time (onboarding form only)."""
    chars: list[str] = []
    total = len(cells)
    allow_empty = kind in _CHAR_CELL_ALLOW_EMPTY
    trailing_empty = 0
    used_trocr = False
    used_vlm = False
    for index, cell in enumerate(cells):
        if not isinstance(cell, list) or len(cell) != 4:
            return None, None
        # Long name grids: stop after several empty trailing boxes once we have text.
        if allow_empty and trailing_empty >= 4 and any(chars):
            break
        crop_path = temp_dir / f"form-hw-{page_number}-{field_id}-c{index}.jpg"
        try:
            crop_norm_bbox(
                source,
                crop_path,
                cell,
                pad=0.0015,
                enhance=True,
                upscale=4.0,
                min_long_side=96,
            )
        except (OSError, ValueError) as exc:
            logger.warning(
                "form char cell crop failed page=%s field=%s idx=%s error=%s",
                page_number,
                field_id,
                index,
                exc,
            )
            return None, None

        ch, engine = _read_one_char_cell(crop_path, kind, index, total)
        if engine == "error":
            return None, None
        if engine == "trocr":
            used_trocr = True
        elif engine == "vlm":
            used_vlm = True

        if ch is None:
            if allow_empty:
                chars.append("")
                trailing_empty += 1
                continue
            return None, None
        if ch == "":
            chars.append("")
            trailing_empty += 1
            continue
        chars.append(ch)
        trailing_empty = 0

    text = _assemble_char_cells(chars, kind)
    method = "trocr_char_cells" if used_trocr and not used_vlm else "char_cells"
    if not text or not _value_ok_for_kind(text, kind):
        return None, method
    return text, method


def _read_one_char_cell(
    crop_path: Path,
    kind: str,
    index: int,
    total: int,
) -> tuple[str | None, str]:
    """Return (char, engine) where engine is trocr | vlm | none | error."""
    if trocr_service.trocr_crop_active():
        raw = trocr_service.read_crop(crop_path, kind)
        if raw:
            ch = _char_from_plain_text(raw, kind, index)
            if ch is not None:
                return ch, "trocr"
        if settings.handwriting_crop_engine == "trocr":
            return None, "trocr"
        if not trocr_service.trocr_vlm_fallback():
            return None, "none"

    if settings.handwriting_crop_engine == "trocr":
        return None, "none"

    try:
        prompt = build_form_char_cell_prompt(kind, index, total)
        payload = inference_service.extract_form_handwriting_field(crop_path, prompt)
        ch = _char_from_payload(payload, kind, index)
    except (InferenceCallError, ModelNotReadyError, ExtractionParseError, OSError, ValueError) as exc:
        logger.warning(
            "form char cell failed idx=%s error=%s",
            index,
            exc,
        )
        return None, "error"
    if ch is None:
        return None, "vlm"
    return ch, "vlm"


def _char_from_plain_text(text: str, kind: str, index: int) -> str | None:
    """Map a TrOCR string to one comb-cell character."""
    fake = {"fields": {"char": {"value": text}}}
    return _char_from_payload(fake, kind, index)


def _assemble_char_cells(chars: list[str], kind: str) -> str | None:
    if kind == "name":
        # Empty cell between words → space; collapse runs; strip ends.
        pieces: list[str] = []
        for ch in chars:
            pieces.append(ch if ch else " ")
        text = re.sub(r"\s+", " ", "".join(pieces)).strip()
        return text.upper() if text else None
    text = "".join(chars)
    if kind in {"pan", "text", "date"}:
        text = text.upper()
    return text or None


def _char_from_payload(payload: Any, kind: str, index: int) -> str | None:
    raw = _value_from_fallback(payload, "char")
    if not raw:
        return None
    text = re.sub(r"\s+", "", str(raw))
    if not text:
        return None
    if len(text) > 1 and any(marker in text.lower() for marker in _UNCERTAIN_MARKERS):
        return None
    ch = text[0]
    if kind == "pan":
        if index < 5 or index == 9:
            ch = ch.upper()
            return ch if ch.isalpha() and ch.isascii() else None
        return ch if ch.isdigit() else None
    if kind in {"phone", "date"}:
        return ch if ch.isdigit() else None
    if kind == "name":
        ch = ch.upper()
        return ch if ch in _NAME_CELL_CHARS else None
    # text / CIN: letter or digit
    ch = ch.upper()
    if ch.isalpha() and ch.isascii():
        return ch
    if ch.isdigit():
        return ch
    return None


def _field_text(raw: Any) -> str | None:
    if isinstance(raw, dict):
        return stringify(raw.get("value"))
    return stringify(raw)


def _is_same_as_marker(text: str | None) -> bool:
    compact = re.sub(r"[^a-z]", "", (text or "").lower())
    return compact in {"sameasmailingaddress", "sameasmailing", "sameasabove"}


def _is_tick(text: str | None) -> bool:
    if not text:
        return False
    return text.strip().strip(".").lower() in _TICK_WORDS


def _has_uncertain_markers(value: str | None) -> bool:
    if not value:
        return False
    lower = value.strip().lower()
    if "?" in value:
        return True
    return any(marker == lower or marker in lower.split() for marker in _UNCERTAIN_MARKERS)


def _is_suspicious(value: str | None, kind: str) -> bool:
    if not value:
        return False
    if _is_tick(value) or _has_uncertain_markers(value):
        return True
    compact = re.sub(r"[^a-z0-9]", "", value.lower())
    if kind == "name":
        if any(noise in compact for noise in _NAME_NOISE):
            return True
        if sum(ch.isdigit() for ch in value) >= 3:
            return True
        if len(value.strip()) < 2:
            return True
    if kind == "email" and _is_tick(value):
        return True
    if kind == "text" and compact in {"cin", "llpin", "cinllpin"}:
        return True
    return False


def _is_incomplete(value: str | None, kind: str) -> bool:
    if not value:
        return False
    text = value.strip()
    if kind == "address":
        # Multi-line entity/signatory addresses should be longer and usually include a PIN digit run.
        if len(text) < 12:
            return True
        digits = re.sub(r"\D", "", text)
        if len(digits) < 4:
            return True
    if kind == "text":  # CIN / LLPIN
        compact = re.sub(r"[^A-Za-z0-9]", "", text)
        if len(compact) < 8:
            return True
    if kind == "date":
        digits = re.sub(r"\D", "", text)
        if len(digits) not in {8}:
            return True
    if kind == "name" and len(text) < 2:
        return True
    return False


def _value_ok_for_kind(value: str | None, kind: str) -> bool:
    text = (value or "").strip()
    if not text or _is_tick(text) or _has_uncertain_markers(text):
        return False
    if kind == "pan":
        compact = re.sub(r"[^A-Za-z0-9]", "", text)
        return bool(_PAN_RE.match(compact))
    if kind == "phone":
        digits = re.sub(r"\D", "", text)
        return len(digits) >= 8
    if kind == "email":
        return "@" in text and "." in text.split("@")[-1]
    if kind == "address":
        return len(text) >= 8
    if kind == "name":
        return len(text) >= 2 and not text.isdigit()
    if kind == "text":
        compact = re.sub(r"[^A-Za-z0-9]", "", text)
        return bool(_CIN_RE.match(compact))
    if kind == "date":
        digits = re.sub(r"\D", "", text)
        return bool(_DATE_RE.match(digits))
    return len(text) >= 2


def _normalize_compare(value: str | None, kind: str) -> str:
    text = (value or "").strip()
    if kind == "pan":
        return re.sub(r"[^A-Za-z0-9]", "", text).upper()
    if kind == "phone":
        return re.sub(r"\D", "", text)
    if kind == "email":
        return text.lower().replace(" ", "")
    if kind == "text":
        return re.sub(r"[^A-Za-z0-9]", "", text).upper()
    if kind == "date":
        return re.sub(r"\D", "", text)
    return re.sub(r"\s+", " ", text).strip().lower()


def _values_agree(left: str | None, right: str | None, kind: str) -> bool:
    if not left or not right:
        return False
    return _normalize_compare(left, kind) == _normalize_compare(right, kind)


def _prefer_crop_text(page_value: str | None, crop_value: str | None) -> str:
    """When readings agree, prefer the crop wording."""
    return (crop_value or page_value or "").strip()


def _value_from_fallback(payload: Any, field_id: str) -> str | None:
    if not isinstance(payload, dict):
        return None
    fields = payload.get("fields")
    if not isinstance(fields, dict):
        return None
    if field_id in fields:
        return _field_text(fields[field_id])
    if len(fields) == 1:
        return _field_text(next(iter(fields.values())))
    return None


def _merge_field_value(
    existing: Any,
    value: str | None,
    defn: dict,
    *,
    method: str | None = None,
    verified: bool = False,
    needs_review: bool = False,
    review_reason: str | None = None,
    readings: list | None = None,
    keep_value: bool = False,
) -> dict:
    base = dict(existing) if isinstance(existing, dict) else {}
    # Never keep a disputed / unclear value — flag for manual review instead.
    if needs_review and not verified and not keep_value:
        base["value"] = None
    else:
        base["value"] = value
    base["template_field_id"] = defn.get("field_id")
    if defn.get("canonical"):
        base["canonical_field"] = defn.get("canonical")
    accepted = base.get("value")
    base["handwriting_recovered"] = bool(accepted) and not needs_review
    base["handwriting_verified"] = bool(verified) and bool(accepted) and not needs_review
    if method:
        base["handwriting_method"] = method
    if readings is not None:
        base["handwriting_readings"] = [str(item) for item in readings if item]
    if needs_review:
        base["needs_review"] = True
        base["review_reason"] = review_reason or "unclear_handwriting"
    else:
        base.pop("needs_review", None)
        base.pop("review_reason", None)
    return base
