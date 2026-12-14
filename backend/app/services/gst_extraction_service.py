"""GST-only helpers: one GST certificate is one document, and missing fields are judged once."""

from __future__ import annotations

import logging
import re
from typing import Any

from app.services.normalization_service import compact_label, stringify

logger = logging.getLogger(__name__)

_GST_CANONICAL_LABELS = {
    "registration_number": "Registration Number",
    "legal_name": "Legal Name",
    "trade_name": "Trade Name",
    "constitution_of_business": "Constitution of Business",
    "address": "Address",
    "gstin_number": "GSTIN Number",
    "tan": "TAN",
    "additional_places_of_business_count": "Total Number of Additional places of business",
    "managing_directors": "Details of Managing Directors",
}

_GST_BLANK_TEXT = frozenset({"-", "--", "—", "–", "n/a", "n.a", "n.a.", "null", "none"})

_MAX_TRAILING_WEDGE_PAGES = 2

_GST_TITLE_HINTS = (
    "gst",
    "goods and service",
    "goods & service",
    "registration certificate",
    "annexure",
    "additional place",
    "managing director",
    "principal place",
    "form gst",
)


def consolidate_gst_segments(segments: list[dict]) -> list[dict]:
    """
    One GST certificate must become one extraction document, otherwise the same fields repeat
    on several GST records and each record reports different fields as missing.

    - Merge GST segments that are only separated by unknown/Attachment pages.
    - Pull in the unknown page(s) right after the GST block (the last page often holds
      'Details of Managing Directors') when the page title looks like GST, or when the next
      segment is not MOA/AOA, so MOA wedges are never taken.

    Only touches GST segments and unknown wedges next to them. Other rule keys are unchanged.
    """
    if not segments or not any(s.get("rule_key") == "gst" for s in segments):
        return segments

    out: list[dict] = []
    index = 0
    total = len(segments)

    while index < total:
        segment = segments[index]
        if segment.get("rule_key") != "gst":
            out.append(segment)
            index += 1
            continue

        pages = list(segment.get("page_numbers") or [])
        merged = False
        cursor = index + 1

        while cursor < total:
            nxt = segments[cursor]
            nxt_key = nxt.get("rule_key")

            if nxt_key == "gst":
                if nxt.get("explicit_new_document"):
                    break
                pages.extend(nxt.get("page_numbers") or [])
                merged = True
                cursor += 1
                continue

            if nxt_key != "unknown":
                break

            wedge_end = cursor
            while wedge_end < total and segments[wedge_end].get("rule_key") == "unknown":
                wedge_end += 1

            if (
                wedge_end < total
                and segments[wedge_end].get("rule_key") == "gst"
                and not segments[wedge_end].get("explicit_new_document")
            ):
                for wedge in segments[cursor:wedge_end]:
                    pages.extend(wedge.get("page_numbers") or [])
                merged = True
                cursor = wedge_end
                continue

            wedge = nxt
            wedge_pages = list(wedge.get("page_numbers") or [])
            following_key = segments[wedge_end].get("rule_key") if wedge_end < total else None
            if wedge_pages and len(wedge_pages) <= _MAX_TRAILING_WEDGE_PAGES and _trailing_wedge_is_gst(
                wedge, following_key
            ):
                pages.extend(wedge_pages)
                merged = True
                cursor += 1
                logger.info("gst extract absorb trailing unknown pages=%s", wedge_pages)
            break

        if merged:
            out.append({**segment, "page_numbers": sorted(set(pages)), "gst_extract_pages_absorbed": True})
        else:
            out.append(segment)
        index = cursor

    return out


def canonical_gst_label(label: str) -> str | None:
    """Map a GST label or OCR key onto the matrix field name. Other documents are not handled."""
    compact = compact_label(label)
    if not compact:
        return None
    if compact in _GST_CANONICAL_LABELS:
        return _GST_CANONICAL_LABELS[compact]
    for key, display in _GST_CANONICAL_LABELS.items():
        if compact == compact_label(key) or compact == compact_label(display):
            return display
    if "gstin" in compact or "gstidentification" in compact:
        return "GSTIN Number"
    if is_tan_label(compact):
        return "TAN"
    if "tradename" in compact:
        return "Trade Name"
    if "legalname" in compact:
        return "Legal Name"
    if "constitution" in compact:
        return "Constitution of Business"
    if "additionalplace" in compact:
        return "Total Number of Additional places of business"
    if "managingdirector" in compact or "keymanagerial" in compact or "wholetimedirector" in compact or (
        "managing" in compact and "director" in compact
    ):
        return "Details of Managing Directors"
    if compact.startswith("registration") and "gstin" not in compact:
        return "Registration Number"
    if is_gst_principal_address(compact):
        return "Address"
    return None


_TAN_LABELS = frozenset(
    {
        "tan",
        "tanno",
        "tannumber",
        "tanof",
        "tandetails",
        "taxdeductionaccountnumber",
        "taxdeductionandcollectionaccountnumber",
        "taxdeductioncollectionaccountnumber",
    }
)

_TAN_RE = re.compile(r"[A-Z]{4}\d{5}[A-Z]")
_PAN_RE = re.compile(r"[A-Z]{5}\d{4}[A-Z]")
_GSTIN_RE = re.compile(r"\d{2}[A-Z]{5}\d{4}[A-Z][0-9A-Z]Z[0-9A-Z]")
_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_PHONE_RE = re.compile(r"(?:\+?\d[\d\s().-]{7,}\d)")

# Words in a key that mark it as another field or an internal extraction key, never address text.
_NON_ADDRESS_KEY_WORDS = frozenset(
    {
        "email", "mail", "emailid", "phone", "mobile", "telephone", "contact", "gstin", "gst",
        "pan", "tan", "date", "legal", "trade", "constitution", "registration", "additional",
        "director", "managing", "resident", "designation", "status", "type", "page", "source",
        "confidence", "bbox", "bboxnorm", "norm", "label", "semantic", "canonical", "raw",
        "original", "value", "field", "key", "section", "document",
    }
)


def is_non_address_key(key: Any) -> bool:
    """Internal extraction keys and keys of other GST fields are not address components."""
    text = str(key or "")
    words = [word for word in re.split(r"[^a-z0-9]+", re.sub(r"([a-z])([A-Z])", r"\1 \2", text).lower()) if word]
    if not words:
        return True
    return any(
        word in _NON_ADDRESS_KEY_WORDS or word.startswith(("email", "mobile", "phone", "gstin")) for word in words
    )


def is_tan_label(compact: str) -> bool:
    """TAN heading only. 'pan', 'tanker' or any other word that merely contains 'tan' is not it."""
    return compact in _TAN_LABELS or (compact.startswith("tan") and compact.endswith("number") and len(compact) <= 12)


def normalize_tan(value: Any) -> str:
    """The TAN printed on the certificate. A PAN or GSTIN placed here by mistake is rejected."""
    text = (stringify(_plain_gst_value(value)) or "").upper()
    text = re.sub(r"(?i)\b(?:tan|tax\s+deduction[\w\s]*number)\b\s*[:\-.]?", " ", text)
    compact = re.sub(r"[^A-Z0-9]", "", text)
    match = _TAN_RE.search(compact)
    if match and not _PAN_RE.fullmatch(compact) and not _GSTIN_RE.fullmatch(compact):
        return match.group(0)
    return ""


def is_non_address_text(text: str) -> bool:
    """An address piece that is really an email, phone, GSTIN, PAN or TAN value."""
    plain = (text or "").strip()
    if not plain:
        return True
    squeezed = re.sub(r"[\s-]", "", plain).upper()
    if _EMAIL_RE.fullmatch(plain) or _GSTIN_RE.fullmatch(squeezed) or _PAN_RE.fullmatch(squeezed) or _TAN_RE.fullmatch(squeezed):
        return True
    if _PHONE_RE.fullmatch(plain) and len(re.sub(r"\D", "", plain)) <= 13:
        return True
    return False


def strip_contact_details(text: str) -> str:
    """Remove 'Email: x@y.z', bare emails and labelled phone numbers from an address string."""
    cleaned = re.sub(
        r"(?i)\b(?:e-?\s?mail(?:\s*id)?|email\s*address|mobile(?:\s*no\.?|\s*number)?|phone(?:\s*no\.?|\s*number)?|tel(?:ephone)?(?:\s*no\.?)?)\s*[:\-]?\s*[\w.+@()\s-]*?(?=(?:,|;|\n|$))",
        " ",
        text or "",
    )
    cleaned = _EMAIL_RE.sub(" ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned)
    cleaned = re.sub(r"(?:\s*,\s*){2,}", ", ", cleaned)
    return cleaned.strip(" ,;:-")


def is_gst_principal_address(compact: str) -> bool:
    """A GST business-address heading, not an additional-place or email row."""
    if not compact or "additional" in compact or "email" in compact:
        return False
    if "address" in compact or "principalplace" in compact or "placeofbusiness" in compact:
        return True
    return compact in {"businessaddress", "principaladdress"}


def gst_value_blank(value: Any) -> bool:
    if value is None or value == "" or value == [] or value == {}:
        return True
    if isinstance(value, str):
        return value.strip().lower() in _GST_BLANK_TEXT or not value.strip()
    if isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        return False
    if isinstance(value, dict):
        if "value" in value and set(value) <= {
            "value",
            "bbox_norm",
            "label",
            "original_value",
            "confidence",
        }:
            return gst_value_blank(value.get("value"))
        return all(gst_value_blank(item) for item in value.values()) if value else True
    if isinstance(value, list):
        return all(gst_value_blank(item) for item in value)
    text = stringify(value)
    return text is None or text.strip().lower() in _GST_BLANK_TEXT


def _address_pieces(value: dict) -> list[str]:
    order = ("building", "premises", "floor", "street", "road", "locality", "city", "district", "state", "pin", "pincode")
    pieces: list[str] = []
    used: set[str] = set()
    # Only address components are used. Internal keys (bbox_norm, label, ...) and other GST
    # fields (email, GSTIN, PAN, TAN, dates) are never joined into the address.
    items = [(key, cell) for key, cell in value.items() if not is_non_address_key(key)]
    for hint in order:
        for key, cell in items:
            if str(key) in used:
                continue
            compact = compact_label(str(key))
            if hint in compact or compact == hint:
                text = stringify(_plain_gst_value(cell)) or ""
                if text.strip() and text.strip() not in pieces and not is_non_address_text(text):
                    pieces.append(text.strip())
                used.add(str(key))
    for key, cell in items:
        if str(key) in used:
            continue
        text = stringify(_plain_gst_value(cell)) or ""
        if text.strip() and text.strip() not in pieces and not is_non_address_text(text):
            pieces.append(text.strip())
    return pieces


def _plain_gst_value(value: Any) -> Any:
    current = value
    for _ in range(6):
        if isinstance(current, dict) and "value" in current and set(current) <= {
            "value",
            "bbox_norm",
            "label",
            "original_value",
            "confidence",
        }:
            current = current.get("value")
            continue
        break
    return current


def collect_gst_fields(*sources: dict | None) -> dict[str, Any]:
    """First non-blank value for each GST field, from the merged document and every page.

    The principal-place address keeps the fullest text, including parts the model split
    across lines or across building, street, city, district, state and PIN.
    """
    found: dict[str, Any] = {}
    for source in sources:
        if not isinstance(source, dict):
            continue
        for label, value in source.items():
            if gst_value_blank(value):
                continue
            canonical = canonical_gst_label(str(label))
            if not canonical:
                continue
            if canonical == "Address":
                plain = join_gst_address(value)
            elif canonical == "TAN":
                plain = normalize_tan(value)
            else:
                plain = _plain_gst_value(value)
            if gst_value_blank(plain):
                continue
            if canonical not in found or gst_value_blank(found.get(canonical)):
                found[canonical] = plain
                continue
            if canonical == "Address":
                found[canonical] = join_gst_address(found[canonical], plain)
    return found


def join_gst_address(*parts: Any) -> str:
    """One principal-place address. A fragment already inside a longer part is not repeated."""
    texts: list[str] = []
    for part in parts:
        plain = _plain_gst_value(part)
        if isinstance(plain, dict):
            texts.extend(_address_pieces(plain))
        elif isinstance(plain, list):
            for item in plain:
                texts.append(join_gst_address(item))
        else:
            text = strip_contact_details(stringify(plain) or "")
            if text.strip():
                texts.append(text.strip())
    kept: list[str] = []
    for text in texts:
        if not text or gst_value_blank(text) or is_non_address_text(text):
            continue
        if any(absorbed_fragment(text, other) for other in texts):
            continue
        if text.lower() not in {item.lower() for item in kept}:
            kept.append(text)
    return ", ".join(kept)


def absorbed_fragment(text: str, other: str) -> bool:
    """True when text is only a piece of a longer, already composed address line.

    A component of its own is kept even when its words appear inside another component:
    City 'Mumbai' is not absorbed by District 'Mumbai Suburban'. Only a composed line (one
    that already joins several components with commas) absorbs a shorter fragment.
    """
    return text != other and text in other and "," in other


def pages_field_maps(pages: list | None) -> list[dict]:
    maps = []
    for page in pages or []:
        fields = page.get("fields") if isinstance(page, dict) else None
        if isinstance(fields, dict):
            maps.append(fields)
    return maps


def gst_missing_labels(found: dict, expected: list[str]) -> list[str]:
    """Fields absent from the whole GST document. A value on any page is not missing."""
    missing = []
    for label in expected:
        canonical = canonical_gst_label(label) or label
        if gst_value_blank(found.get(canonical)) and gst_value_blank(found.get(label)):
            missing.append(label)
    return missing


def fill_blank_gst_fields(target: dict, found: dict) -> dict:
    """Copy a canonical GST value into target only when that field is still blank."""
    out = dict(target or {})
    for label, value in found.items():
        if gst_value_blank(out.get(label)):
            out[label] = value
    return out


def _trailing_wedge_is_gst(wedge: dict, following_key: str | None) -> bool:
    """Absorb a following page only when its own title is GST.

    An untitled page, including the MOA subscriber sheet, stays with its own document.
    """
    del following_key
    label = str(wedge.get("label") or "").lower()
    return any(hint in label for hint in _GST_TITLE_HINTS)
