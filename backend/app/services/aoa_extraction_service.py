"""AOA-only director rows. Other document types are not handled here."""

from __future__ import annotations

import logging
import re
from typing import Any

from app.services.normalization_service import compact_label, stringify

logger = logging.getLogger(__name__)

_MAX_AOA_CONTINUATION_PAGES = 30
_OTHER_DOCUMENT_HINTS = (
    "gst",
    "memorandum",
    "certificate of incorporation",
    "ubo",
    "board resolution",
    "aadhaar",
    "aadhar",
    "passport",
    "driving licence",
    "driving license",
    "pan card",
)

_GROUP_COMPACTS = frozenset(
    {
        "subscriberdetails",
        "subscribers",
        "subscriber",
        "subscriberdetail",
        "directors",
        "director",
        "directordetails",
    }
)

_BLANK = frozenset({"-", "--", "—", "–", "n/a", "n.a", "n.a.", "null", "none"})

_NAME_KEYS = frozenset({"name", "directorname", "subscribername"})
_ADDRESS_KEYS = frozenset({"address", "directoraddress", "subscriberaddress"})
_ID_KEYS = frozenset(
    {
        "dinpanpassport",
        "dinpanpassportno",
        "dinpanpassportnumber",
        "din",
        "dinno",
        "dinnumber",
        "dinpan",
        "pan",
        "panno",
        "pannumber",
        "passport",
        "passportno",
        "passportnumber",
    }
)

_DIRECTOR_COLUMNS = frozenset({"Name", "Address", "DIN/ PAN/ Passport No."})

_ARTICLE_NAME = (
    "article ",
    "interpretation",
    "share capital",
    "hereinafter",
    "objects of",
    "clause ",
    "the company shall",
    "preliminary",
)


def remap_aoa_fields(fields: dict) -> dict:
    """Keep only director rows. Article text and other AOA keys are dropped.

    The model may return the director table as rows, columns, one text cell, or
    flat keys per cell (director_1_name, din_2, ...). All of them become rows.
    """
    rows: list[dict] = []
    indexed: dict[int, dict] = {}
    loose: dict[str, str] = {}
    loose_ids: list[str] = []
    company_name: Any = None
    for key, payload in (fields or {}).items():
        compact = compact_label(key)
        if compact in _COMPANY_NAME_KEYS:
            # The company's own name (title / "Name of the Company"). It is never a director row.
            if company_name is None and _cell_text(payload):
                company_name = payload
            continue
        if any(hint in compact for hint in _NON_DIRECTOR_KEY_HINTS):
            continue
        table_key = compact in _GROUP_COMPACTS or "subscriber" in compact
        table_rows = _rows_from_payload(payload)
        if table_rows and (table_key or _person_table(table_rows)):
            rows.extend(table_rows)
            continue
        text = _cell_text(payload)
        if not text:
            continue
        if table_key:
            entries = _rows_from_text(text)
            if _is_group_key(compact) or len(entries) > 1:
                rows.extend(entries)
                continue
        index, slot = _flat_slot(key)
        if slot is None:
            continue
        if index is not None:
            _put_cell(indexed.setdefault(index, {}), slot, text)
            continue
        if slot == "name_address":
            entries = _rows_from_text(text)
            if len(entries) > 1:
                rows.extend(entries)
                continue
            name, address = _split_person_cell(text)
            loose.setdefault("name", name)
            if address:
                loose.setdefault("address", address)
            continue
        if slot == "din_pan_passport":
            if text not in loose_ids:
                loose_ids.append(text)
            continue
        loose.setdefault(slot, text)
    rows.extend(indexed[index] for index in sorted(indexed))
    if loose.get("name"):
        if len(loose_ids) == 1:
            loose["din_pan_passport"] = loose_ids[0]
        rows.append({key: value for key, value in loose.items() if value})
        if len(loose_ids) > 1:
            rows.extend({"din_pan_passport": value} for value in loose_ids)
    elif loose_ids and not indexed:
        waiting = sum(1 for row in rows if row.get("name") and not row.get("din_pan_passport"))
        for value in loose_ids:
            found = _identifiers_in(value)
            if len(found) > 1 and len(found) == waiting:
                # One id column returned as one joined cell: one id per director, in the printed order.
                rows.extend({"din_pan_passport": item} for item in found)
            else:
                rows.append({"din_pan_passport": value})
    expanded: list[dict] = []
    for row in rows:
        expanded.extend(_expand_parallel(row))
    accepted = [row for row in (_accept_row(_unfuse_row(row)) for row in expanded) if row]
    cleaned = _repair_directors(_merge_rows(_pair_orphans(accepted)))
    result: dict[str, Any] = {}
    if cleaned:
        result["subscriber_details"] = {"value": cleaned}
    if company_name is not None:
        result["company_name"] = company_name if isinstance(company_name, dict) else {"value": company_name}
    return result


_COMPANY_NAME_KEYS = frozenset(
    {
        "companyname",
        "nameofcompany",
        "nameofthecompany",
        "entityname",
        "nameofentity",
        "nameoftheentity",
        "nameentity",
    }
)

_NON_DIRECTOR_KEY_HINTS = (
    "witness",
    "signedbeforeme",
    "beforeme",
    "notary",
    "company",
    "registeredoffice",
    "capital",
)

_ORDINALS = {
    "first": 1,
    "second": 2,
    "third": 3,
    "fourth": 4,
    "fifth": 5,
    "sixth": 6,
    "seventh": 7,
    "eighth": 8,
    "ninth": 9,
    "tenth": 10,
}

_ROW_NOISE_TOKENS = frozenset({"director", "directors", "subscriber", "subscribers", "of", "the", "no", "number"})

_PAN_RE = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")
_DIN_RE = re.compile(r"\b\d{8}\b")
_PASSPORT_RE = re.compile(r"\b[A-Z]\d{7}\b")
_ID_LABEL_RE = re.compile(
    r"\b(?:din|pan|passport)(?![a-z])(?:\s*(?:no\.?|number|#))?"
    r"(?:\s*[/,]\s*(?:din|pan|passport)(?![a-z])(?:\s*(?:no\.?|number))?)*\s*[:\-]?\s*",
    re.IGNORECASE,
)
_FIELD_LABEL_RE = re.compile(r"\b(?:name|address)\s*[:\-]\s*", re.IGNORECASE)
_RELATION_RE = re.compile(r"\b(?:s/o|d/o|w/o|c/o)\b", re.IGNORECASE)
_OCCUPATION_END_RE = re.compile(
    r"\boccupation\s*[:\-]?\s*(?:self[\s-]employed|business|service|professional|housewife|student|employed|others|[A-Za-z]+)",
    re.IGNORECASE,
)
_ENTRY_MARKER_RE = re.compile(r"(?:^|\n|\s)(?:\(?\d{1,2}[.)]|\(?[ivx]{1,4}\))\s+", re.IGNORECASE)


def _is_group_key(compact: str) -> bool:
    return compact in _GROUP_COMPACTS or "subscriber" in compact


def _flat_slot(key: str) -> tuple[int | None, str | None]:
    """Split a flat cell key such as director_2_din or name1 into (row index, slot)."""
    tokens = [token for token in re.split(r"[^a-z0-9]+", str(key).lower()) if token]
    index: int | None = None
    rest: list[str] = []
    for token in tokens:
        match = re.fullmatch(r"([a-z]*?)(\d{1,2})([a-z]*)", token)
        if match and index is None:
            index = int(match.group(2))
            rest.extend(part for part in (match.group(1), match.group(3)) if part)
            continue
        if token in _ORDINALS and index is None:
            index = _ORDINALS[token]
            continue
        rest.append(token)
    compact = "".join(token for token in rest if token not in _ROW_NOISE_TOKENS)
    if index is None:
        full = compact_label(key)
        if "name" in full and "address" in full:
            return None, "name_address"
        return None, _loose_slot(full)
    return index, _flat_slot_from_compact(compact)


def _flat_slot_from_compact(compact: str) -> str | None:
    if not compact:
        return None
    if "name" in compact and "address" in compact:
        return "name_address"
    kind = _row_column_kind(compact)
    if kind == "id":
        return "din_pan_passport"
    return kind


def _put_cell(row: dict, slot: str, text: str) -> None:
    if slot == "name_address":
        name, address = _split_person_cell(text)
        row.setdefault("name", name)
        if address:
            row.setdefault("address", address)
        return
    if slot == "din_pan_passport" and row.get(slot):
        if text not in row[slot]:
            row[slot] = f"{row[slot]} / {text}"
        return
    row.setdefault(slot, text)


def _person_table(rows: list[dict]) -> bool:
    return any(row.get("name") and (row.get("address") or row.get("din_pan_passport")) for row in rows)


def _identifiers_in(text: str) -> list[str]:
    """PAN, passport, and DIN, in the order they are printed.

    An 8-digit DIN counts when the cell says DIN, is only that number, or also holds a PAN
    or passport. An 8-digit amount in an article sentence does not.
    """
    upper = text.upper()
    include_din = (
        bool(re.search(r"\bDIN\b", text, re.IGNORECASE))
        or re.fullmatch(r"[\s:./-]*\d{8}[\s.]*", text.strip()) is not None
        or _PAN_RE.search(upper) is not None
        or _PASSPORT_RE.search(upper) is not None
    )
    found: list[str] = []
    for match in re.finditer(r"\b(?:[A-Z]{5}\d{4}[A-Z]|[A-Z]\d{7}|\d{8})\b", upper):
        token = match.group(0)
        if token in found:
            continue
        if _DIN_RE.fullmatch(token) and not include_din:
            continue
        found.append(token)
    return found


def _split_entries(text: str) -> list[str]:
    text = text.replace("\r", "\n").strip()
    markers = list(_ENTRY_MARKER_RE.finditer(text))
    if len(markers) >= 2 or (markers and markers[0].start() == 0 and len(markers) == 1 and _identifiers_in(text)):
        entries = []
        for position, marker in enumerate(markers):
            end = markers[position + 1].start() if position + 1 < len(markers) else len(text)
            entries.append(text[marker.end():end])
        return [entry.strip(" ,;\n") for entry in entries if entry.strip(" ,;\n")]
    lines = [line.strip() for line in text.split("\n") if line.strip()]
    if len(lines) >= 2 and all(_identifiers_in(line) for line in lines):
        return lines
    # Several directors in one cell: each one ends with its own "Occupation: ..." clause.
    cuts = [match.end() for match in _OCCUPATION_END_RE.finditer(text)]
    if len(cuts) >= 2:
        entries: list[str] = []
        start = 0
        for end in cuts:
            entry = text[start:end].strip(" ,;\n")
            start = end
            if entry:
                entries.append(entry)
        tail = text[start:].strip(" ,;\n")
        if tail and _RELATION_RE.search(tail):
            entries.append(tail)
        elif tail and entries:
            entries[-1] = f"{entries[-1]} {tail}"
        if len(entries) >= 2 and all(_RELATION_RE.search(entry) for entry in entries):
            return entries
    # One director per line, each naming "D/o", "S/o" or "W/o".
    if len(lines) >= 2 and all(_RELATION_RE.search(line) for line in lines):
        return lines
    return [text]


def _row_from_entry(entry: str) -> dict:
    identifiers = _identifiers_in(entry)
    remainder = entry
    for identifier in identifiers:
        remainder = remainder.replace(identifier, " ")
    remainder = _ID_LABEL_RE.sub(" ", remainder)
    labelled = _FIELD_LABEL_RE.split(remainder)
    if len(labelled) > 1:
        remainder = "\n".join(part.strip(" ,;\n") for part in labelled if part.strip(" ,;\n"))
    remainder = re.sub(r"[ \t]+", " ", remainder).strip(" ,;\n")
    remainder = re.sub(r"\s*,\s*(?:,\s*)+", ", ", remainder).strip(" ,;")
    name, address = _split_person_cell(remainder) if remainder else ("", "")
    row: dict[str, str] = {}
    if name:
        row["name"] = name.strip(" ,;")
    if address:
        row["address"] = address.strip(" ,;")
    if identifiers:
        row["din_pan_passport"] = identifiers[0] if len(identifiers) == 1 else " / ".join(identifiers)
    return row


def _rows_from_text(text: str) -> list[dict]:
    entries = _split_entries(text)
    if len(entries) > 1:
        return [row for row in (_row_from_entry(entry) for entry in entries) if row]
    return _rows_from_block(text)


def _rows_from_block(text: str) -> list[dict]:
    """One director per block of lines: the name, then that person's address, then that person's id."""
    lines = [line.strip(" ,;") for line in text.replace("\r", "\n").split("\n") if line.strip(" ,;")]
    if len(lines) <= 1:
        row = _row_from_entry(text)
        return [row] if row else []
    people: list[dict] = []
    current: dict[str, Any] = {"name": "", "address": [], "ids": []}

    def flush() -> None:
        if not current["name"] and not current["ids"]:
            return
        row: dict[str, str] = {}
        if current["name"]:
            row["name"] = current["name"]
        address = " ".join(part for part in current["address"] if part).strip(" ,;")
        if address:
            row["address"] = address
        if current["ids"]:
            row["din_pan_passport"] = current["ids"][0] if len(current["ids"]) == 1 else " / ".join(current["ids"])
        if row:
            people.append(row)

    for line in lines:
        identifiers = _identifiers_in(line)
        remainder = line
        for identifier in identifiers:
            remainder = re.sub(re.escape(identifier), " ", remainder, flags=re.IGNORECASE)
        remainder = _ID_LABEL_RE.sub(" ", remainder)
        remainder = re.sub(r"\s+", " ", remainder).strip(" ,;")
        if re.match(
            r"^(?:s/o|d/o|w/o|c/o|r/o|son of|daughter of|wife of|resident of)\b",
            remainder,
            re.IGNORECASE,
        ):
            current["address"].append(remainder)
            continue
        starts_person = (
            bool(remainder)
            and _plausible_person_name(remainder)
            and not _addressish(remainder)
            and "r/o" not in remainder.lower()
            and bool(current["name"])
            and bool(current["ids"] or current["address"])
        )
        if starts_person:
            flush()
            current = {"name": "", "address": [], "ids": []}
        if identifiers:
            for identifier in identifiers:
                if identifier not in current["ids"]:
                    current["ids"].append(identifier)
        if not remainder:
            continue
        if not current["name"] and _plausible_person_name(remainder) and not _addressish(remainder):
            current["name"] = remainder
            continue
        current["address"].append(remainder)
    flush()
    return people


def _expand_parallel(row: dict) -> list[dict]:
    """One cell that holds several directors becomes one row per director, in the same order.

    Names, addresses, and identification numbers are paired by position. One value is
    never copied onto every director.
    """
    raw_name = str(row.get("name") or "")
    names = _people_in_cell(raw_name)
    identifiers = _identifiers_in(str(row.get("din_pan_passport") or ""))
    addresses = _address_lines(row.get("address") or "")
    if len(names) == 1 and names[0] != raw_name.strip(" ,;"):
        row = dict(row)
        row["name"] = names[0]
    count = len(names)
    if count < 2 or (identifiers and len(identifiers) != count):
        return [row]
    if addresses and len(addresses) != count:
        addresses = []
    rows = []
    for index in range(count):
        item: dict[str, str] = {"name": names[index]}
        if addresses:
            item["address"] = addresses[index]
        if identifiers:
            item["din_pan_passport"] = identifiers[index]
        rows.append(item)
    return rows


def _people_in_cell(text: str) -> list[str]:
    lines = [part.strip(" ,;") for part in re.split(r"[\n;]+", str(text)) if part.strip(" ,;")]
    if len(lines) < 2:
        return lines
    return [
        line
        for line in lines
        if _plausible_person_name(line) and not _addressish(line) and not re.match(r"^(?:s/o|d/o|w/o|c/o)\b", line, re.I)
    ]


def _address_lines(text: str) -> list[str]:
    return [part.strip(" ,;") for part in re.split(r"[\n;]+", str(text)) if part.strip(" ,;")]


def _pair_orphans(rows: list[dict]) -> list[dict]:
    """Give identification numbers that lost their row back to the directors who have none.

    Pairing happens only when the two lists are the same length, in the order they were read,
    and an id already belonging to someone is never reused.
    """
    named = [row for row in rows if row.get("name")]
    id_orphans = [row for row in rows if not row.get("name") and row.get("din_pan_passport")]
    needing = [row for row in named if not row.get("din_pan_passport")]
    used: set[int] = set()
    if needing and len(needing) == len(id_orphans):
        owned = {row.get("din_pan_passport") for row in named if row.get("din_pan_passport")}
        for row, orphan in zip(needing, id_orphans):
            ident = orphan.get("din_pan_passport")
            if not ident or ident in owned:
                continue
            row["din_pan_passport"] = ident
            if not row.get("address") and orphan.get("address"):
                row["address"] = orphan["address"]
            owned.add(ident)
            used.add(id(orphan))
    address_orphans = [
        row
        for row in rows
        if not row.get("name") and row.get("address") and not row.get("din_pan_passport") and id(row) not in used
    ]
    needing_address = [row for row in named if not row.get("address")]
    if needing_address and len(needing_address) == len(address_orphans):
        for row, orphan in zip(needing_address, address_orphans):
            row["address"] = orphan["address"]
            used.add(id(orphan))
    if not used:
        return rows
    return [row for row in rows if id(row) not in used]


def _merge_rows(rows: list[dict]) -> list[dict]:
    """One row per director: same name, or a nameless row with a shared identifier."""
    merged: list[dict] = []
    for row in rows:
        target = _matching_row(merged, row)
        if target is None:
            merged.append(dict(row))
            continue
        for key, value in row.items():
            if value and not target.get(key):
                target[key] = value
    return merged


def _matching_row(rows: list[dict], row: dict) -> dict | None:
    name = compact_label(row.get("name") or "")
    ids = _id_keys(row.get("din_pan_passport"))
    for current in rows:
        current_name = compact_label(current.get("name") or "")
        if name and current_name:
            if name == current_name:
                return current
            continue
        if ids and ids & _id_keys(current.get("din_pan_passport")):
            return current
    return None


def _id_keys(value: Any) -> set[str]:
    text = stringify(value) or ""
    found = {item.upper() for item in _identifiers_in(text.upper())}
    if not found and text.strip():
        found.add(compact_label(_ID_LABEL_RE.sub("", text)))
    return {item for item in found if item}


def _rewrite_director_payload(payload: Any) -> dict:
    raw = _unwrap(payload)
    if isinstance(raw, dict):
        raw = [raw]
    if not isinstance(raw, list):
        return payload if isinstance(payload, dict) else {"value": payload}
    rows = []
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        row = _normalize_director_row(entry)
        if row:
            rows.append(row)
    return {"value": rows}


def _rows_from_payload(payload: Any) -> list[dict]:
    raw = _unwrap(payload)
    if isinstance(raw, dict):
        raw = _columns_to_rows(raw) or _keyed_rows(raw) or [raw]
    if not isinstance(raw, list):
        return []
    rows = []
    for entry in raw:
        entry = _unwrap(entry)
        if isinstance(entry, str):
            rows.extend(_rows_from_text(entry))
            continue
        if not isinstance(entry, dict):
            continue
        row = _normalize_director_row(entry)
        if row:
            rows.append(row)
    return rows


def _columns_to_rows(table: dict) -> list[dict]:
    """{"name": [a, b], "address": [x, y]} -> [{"name": a, "address": x}, ...]."""
    columns = {key: _unwrap(value) for key, value in table.items()}
    lists = {key: value for key, value in columns.items() if isinstance(value, list)}
    if len(lists) < 2 or any(isinstance(item, dict) for value in lists.values() for item in value):
        return []
    size = max(len(value) for value in lists.values())
    return [
        {key: value[position] for key, value in lists.items() if position < len(value)}
        for position in range(size)
    ]


def _keyed_rows(table: dict) -> list[dict]:
    """{"1": {...}, "director_2": {...}} -> the row dicts in order."""
    values = [_unwrap(value) for value in table.values()]
    if len(values) < 1 or not all(isinstance(value, dict) for value in values):
        return []
    return values


def _loose_slot(compact: str) -> str | None:
    if "name" in compact and "address" in compact:
        return None
    if compact in _NAME_KEYS:
        return "name"
    if compact in _ADDRESS_KEYS:
        return "address"
    if compact in _ID_KEYS or "passport" in compact or compact.endswith("din"):
        return "din_pan_passport"
    return None


def _cell_text(payload: Any) -> str:
    text = stringify(_unwrap(payload)) or ""
    text = text.strip()
    if not text or text.lower() in _BLANK:
        return ""
    return text


_OCCUPATION_WORDS = frozenset(
    {"business", "service", "professional", "housewife", "student", "employed", "others", "self employed"}
)


_PERSON_SPLIT_RE = re.compile(
    r"\s+(?=(?:s/o|d/o|w/o|c/o|r/o|son of|daughter of|wife of|resident of)\b)",
    re.IGNORECASE,
)
_FATHER_RE = re.compile(
    r"\b(?:s/o|d/o|w/o|son of|daughter of|wife of)\s+(.+?)(?=\s+(?:r/o|resident of)\b|[.;]|$)",
    re.IGNORECASE,
)
_OCCUPATION_RE = re.compile(r"\boccupation\s*[:\-]?\s*[A-Za-z]+(?:\s+[A-Za-z]+)?", re.IGNORECASE)


def _strip_occupation(text: str) -> str:
    return re.sub(r"\s+", " ", _OCCUPATION_RE.sub(" ", text)).strip(" ,.;")


def _split_person_cell(text: str) -> tuple[str, str]:
    """Director name, then father's name and the whole residence together.

    S/o, D/o, W/o and R/o stay in the address. They are not a new director, and the
    street after R/o is not split off from the lines that follow it.
    """
    lines = [line.strip(" ,;") for line in text.replace("\r", "\n").split("\n") if line.strip(" ,;")]
    # Multiline subscriber cells: first line is the name, the rest is residence/occupation.
    if (
        len(lines) >= 2
        and _plausible_person_name(lines[0])
        and not _PERSON_SPLIT_RE.search(lines[0])
        and (_addressish(" ".join(lines[1:])) or any(ch.isdigit() for ch in "".join(lines[1:])))
    ):
        rest = lines[1:]
        # Trailing one-word occupation line (Business / Service) is not part of the address.
        if (
            len(rest) >= 2
            and len(rest[-1].split()) <= 2
            and not any(ch.isdigit() for ch in rest[-1])
            and not _addressish(rest[-1])
        ):
            rest = rest[:-1]
        return _strip_occupation(lines[0]), _strip_occupation(" ".join(rest))
    flat = _strip_occupation(text.replace("\r", " ").replace("\n", " "))
    if not flat:
        return "", ""
    if re.match(r"^(?:s/o|d/o|w/o|c/o|r/o|son of|daughter of|wife of|resident of)\b", flat, re.IGNORECASE):
        return "", flat
    match = _PERSON_SPLIT_RE.search(flat)
    if match and match.start() > 0:
        return flat[: match.start()].strip(" ,;"), flat[match.start() :].strip(" ,;")
    if "," in flat:
        head, tail = flat.split(",", 1)
        if head.strip() and _addressish(tail) and not _PERSON_SPLIT_RE.search(head):
            return head.strip(" ,;"), _strip_occupation(tail)
    return flat, ""


_CAPS_WORD_RE = re.compile(r"^[A-Z][A-Z.'\-]*$")


def split_fused_name(text: str) -> tuple[str, str]:
    """Name and address printed in one cell with no D/o, S/o or W/o between them.

    The director's name is the leading run of capital-letter words; the address begins at the
    first word that is mixed-case, has a digit or comma, or is an address word. Nothing is
    added or rewritten, the printed text is only cut in two. When the cut is not clear the text
    is returned whole.
    """
    flat = re.sub(r"\s+", " ", str(text or "")).strip(" ,;")
    run: list[str] = []
    for token in flat.split(" "):
        if token.endswith(",") or not _CAPS_WORD_RE.match(token) or _ADDRESSISH_RE.search(token):
            break
        run.append(token)
    rest = flat[len(" ".join(run)) :].strip(" ,;")
    if 2 <= len(run) <= 6 and rest and (_addressish(rest) or "," in rest):
        return " ".join(run), rest
    return flat, ""


def _unfuse_row(row: dict) -> dict:
    """A director row whose name cell still holds the address is split into name and address."""
    name = str(row.get("name") or "").strip()
    if not name:
        return row
    marker = _PERSON_SPLIT_RE.search(name)
    too_long = len(name) > 80 or len(name.split()) > 12
    has_marker = bool(marker and marker.start() > 0)
    if not (has_marker or too_long or (re.search(r"\d", name) and len(name.split()) > 4)):
        return row
    if has_marker:
        head, tail = _split_person_cell(name)
    else:
        head, tail = split_fused_name(name)
    if not head or not tail:
        return row
    updated = dict(row)
    updated["name"] = head
    existing = str(row.get("address") or "").strip()
    updated["address"] = tail if not existing or existing in tail else (existing if tail in existing else f"{tail} {existing}")
    return updated


def normalize_subscriber_row(row: dict) -> dict:
    """A MOA subscriber row (Name / Address / DIN labels) with name and address told apart."""
    lowered = {
        "name": row.get("Name"),
        "address": row.get("Address"),
        "din_pan_passport": row.get("DIN/ PAN/ Passport No."),
    }
    fixed = _unfuse_row({key: value for key, value in lowered.items() if value})
    if fixed is None:
        return row
    out = dict(row)
    if fixed.get("name"):
        out["Name"] = fixed["name"]
    if fixed.get("address"):
        out["Address"] = _strip_occupation(str(fixed["address"]))
    return out


def _father_names(address: str) -> list[str]:
    return [re.sub(r"\s+", " ", match.group(1)).strip(" ,.") for match in _FATHER_RE.finditer(address or "")]


def _repair_directors(rows: list[dict]) -> list[dict]:
    """One row per director: full name, father's name inside the address, one id.

    A father's name or a residence fragment is not its own director. A cell that lists
    one id per director is given out in that order. A leftover id with no director is dropped.
    Do not concatenate a clean Name + Address back into the name field.
    """
    composed: list[dict] = []
    for row in rows:
        raw_name = str(row.get("name") or "").strip()
        raw_address = str(row.get("address") or "").strip()
        if raw_name and _PERSON_SPLIT_RE.search(raw_name):
            name, from_name = _split_person_cell(raw_name)
            address = " ".join(part for part in (from_name, raw_address) if part).strip()
        elif raw_name and not raw_address:
            name, address = _split_person_cell(raw_name)
        else:
            name = _strip_occupation(raw_name) if raw_name else ""
            address = _strip_occupation(raw_address) if raw_address else ""
        item: dict[str, str] = {}
        if name:
            item["name"] = name
        if address:
            item["address"] = address
        if row.get("din_pan_passport"):
            item["din_pan_passport"] = str(row.get("din_pan_passport"))
        else:
            combined = " ".join(part for part in (raw_name, raw_address) if part)
            found = _identifiers_in(combined)
            if len(found) == 1:
                item["din_pan_passport"] = found[0]
        if item.get("name") or item.get("din_pan_passport"):
            composed.append(item)

    fathers = {compact_label(father) for row in composed for father in _father_names(row.get("address") or "")}
    fathers.discard("")
    kept: list[dict] = []
    for row in composed:
        name = compact_label(row.get("name") or "")
        if name and name in fathers and any(compact_label(other.get("name") or "") not in ("", name) for other in composed):
            continue
        kept.append(row)

    fuller: list[dict] = []
    for row in kept:
        name = str(row.get("name") or "")
        host = next(
            (
                earlier
                for earlier in fuller
                if _name_fragment(name, str(earlier.get("name") or "")) or _name_fragment(str(earlier.get("name") or ""), name)
            ),
            None,
        )
        if host is None:
            fuller.append(row)
            continue
        if len(name.split()) > len(str(host.get("name") or "").split()):
            host["name"] = name
        if len(str(row.get("address") or "")) > len(str(host.get("address") or "")):
            host["address"] = row.get("address") or ""
        if not host.get("din_pan_passport") and row.get("din_pan_passport"):
            host["din_pan_passport"] = row["din_pan_passport"]
    return _assign_director_ids([row for row in fuller if row.get("name")])


def _name_fragment(short: str, long: str) -> bool:
    """True when short is the trailing part of long, so it is the same director chopped apart."""
    compact_short = compact_label(short)
    compact_long = compact_label(long)
    if not compact_short or not compact_long or compact_short == compact_long or len(compact_short) < 4:
        return False
    return compact_long.endswith(compact_short) and len(long.split()) > len(short.split())


def _assign_director_ids(rows: list[dict]) -> list[dict]:
    """Give each director the id printed in the same position. Do not repeat a shared list.

    One person may carry both a DIN and a PAN in the same cell — keep those joined.
    Only treat a multi-id cell as a parallel list when it has one id per named director.
    """
    named = [row for row in rows if row.get("name")]
    pooled: list[str] = []
    loose: list[str] = []
    for row in rows:
        identifiers = _identifiers_in(str(row.get("din_pan_passport") or ""))
        if not row.get("name"):
            for identifier in identifiers:
                if identifier not in loose:
                    loose.append(identifier)
            continue
        if not identifiers:
            row.pop("din_pan_passport", None)
            continue
        if len(identifiers) == 1:
            row["din_pan_passport"] = identifiers[0]
            continue
        # Parallel list: one identifier per director, same order as names.
        if len(identifiers) == len(named) and len(named) > 1 and not pooled:
            pooled = identifiers
            row.pop("din_pan_passport", None)
            continue
        # Same person: DIN + PAN / passport printed together.
        row["din_pan_passport"] = " / ".join(identifiers)
    if pooled and all(not row.get("din_pan_passport") for row in named):
        for row, identifier in zip(named, pooled):
            row["din_pan_passport"] = identifier
        return named
    needing = [row for row in named if not row.get("din_pan_passport")]
    if loose and len(loose) == len(needing):
        for row, identifier in zip(needing, loose):
            row["din_pan_passport"] = identifier
    return named


def subscriber_quality(payload: Any) -> tuple[int, int, int]:
    """More identification numbers, then fuller director names, then more directors."""
    if not payload:
        return (0, 0, 0)
    mapped = remap_aoa_fields({"subscriber_details": payload})
    block = mapped.get("subscriber_details")
    raw = _unwrap(block.get("value") if isinstance(block, dict) else block)
    if not isinstance(raw, list):
        return (0, 0, 0)
    named = [row for row in raw if isinstance(row, dict) and row.get("name")]
    identified = sum(1 for row in named if row.get("din_pan_passport"))
    words = sum(len(str(row.get("name") or "").split()) for row in named)
    return (identified, words, len(named))


def prefer_subscriber_payload(current: Any, incoming: Any) -> Any:
    """Keep the AOA read that has the director names and their own DIN/PAN/Passport values."""
    if subscriber_quality(incoming) > subscriber_quality(current):
        return incoming
    return current if current is not None else incoming


_DURATION_NAME_RE = re.compile(
    r"^(?:(?:within|after|before|during|for|of|every|once|in|at|least|not|less|than|more|a|an|the|period)\s+)*"
    r"(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty|thirty|forty|sixty|ninety|\d{1,3})"
    r"\s+(?:day|days|week|weeks|month|months|year|years)\b[\w\s]*$",
    re.IGNORECASE,
)
_DATE_NAME_RE = re.compile(
    r"^(?:\d{1,2}[./-]\d{1,2}[./-]\d{2,4}|\d{1,2}(?:st|nd|rd|th)?\s+"
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|"
    r"oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s+\d{2,4})$",
    re.IGNORECASE,
)
_NAME_STOP = frozenset(
    {
        "the", "of", "and", "or", "a", "an", "within", "after", "before", "during", "every",
        "once", "least", "not", "less", "than", "more", "period", "day", "days", "week",
        "weeks", "month", "months", "year", "years", "one", "two", "three", "four", "five",
        "six", "seven", "eight", "nine", "ten", "board", "company", "directors", "director",
        "article", "notice", "meeting", "shall", "from", "date", "within", "meet", "in",
        "at", "by", "be", "is", "are", "to", "for", "on", "once", "every",
    }
)
_ADDRESSISH_RE = re.compile(
    r"\d|\b(?:road|street|nagar|marg|lane|plot|floor|pin|pincode|district|state|colony|sector|flat|village|po|post)\b",
    re.IGNORECASE,
)


def _plausible_person_name(name: str) -> bool:
    """A director name. Durations ('two months'), dates, and article wording are not names."""
    cleaned = re.sub(r"\s+", " ", name).strip(" ,.;:-")
    if not cleaned or _DURATION_NAME_RE.match(cleaned) or _DATE_NAME_RE.match(cleaned):
        return False
    lowered = cleaned.lower()
    if any(token in lowered for token in _ARTICLE_NAME):
        return False
    words = re.findall(r"[A-Za-z]{2,}", cleaned)
    significant = [word for word in words if word.lower() not in _NAME_STOP]
    return any(len(word) >= 3 for word in significant)


def _addressish(text: str) -> bool:
    return _ADDRESSISH_RE.search(text) is not None


def _strong_id(value: str) -> bool:
    text = (value or "").strip()
    if not text:
        return False
    upper = text.upper()
    if _PAN_RE.search(upper) or _PASSPORT_RE.search(upper):
        return True
    digits = re.sub(r"\D", "", text)
    return _DIN_RE.fullmatch(digits) is not None


def _accept_row(row: dict) -> dict | None:
    kept = {key: value for key, value in row.items() if value}
    name = (kept.get("name") or "").strip()
    identifier = (kept.get("din_pan_passport") or "").strip()
    if name and not _plausible_person_name(name):
        if not (_strong_id(identifier) and _addressish(kept.get("address") or "")):
            return None
        kept.pop("name", None)
        name = ""
    if not name and not _strong_id(identifier):
        return None
    if name and (len(name) > 80 or len(name.split()) > 12):
        return None
    return kept or None


def _keep_director(row: dict) -> bool:
    return _accept_row(row) is not None


def _row_column_kind(compact: str) -> str | None:
    """Classify a cell label inside a director row (full_name, residential_address, din_number, ...)."""
    if compact in _NAME_KEYS:
        return "name"
    if compact in _ADDRESS_KEYS:
        return "address"
    if compact in _ID_KEYS:
        return "id"
    if "address" in compact:
        return "address"
    if "passport" in compact or compact.startswith(("din", "pan")) or compact.endswith(("din", "pan")):
        return "id"
    if "name" in compact:
        return "name"
    return None


def _normalize_director_row(entry: dict) -> dict:
    name = ""
    address = ""
    identifiers: list[str] = []
    for key, value in entry.items():
        text = _cell_text(value)
        if not text:
            continue
        compact = compact_label(key)
        if "name" in compact and "address" in compact:
            split_name, split_address = _split_person_cell(text)
            name = name or split_name
            address = address or split_address
            continue
        if any(word in compact for word in ("occupation", "shares", "signature", "serial", "sno", "place")):
            continue
        if "description" in compact and "name" not in compact:
            continue
        kind = _row_column_kind(compact)
        if kind == "name":
            name = name or text
        elif kind == "address":
            address = address or text
        elif kind == "id":
            if text not in identifiers:
                identifiers.append(text)
    row = {}
    if name:
        row["name"] = name
    if address:
        row["address"] = address
    if identifiers:
        row["din_pan_passport"] = identifiers[0] if len(identifiers) == 1 else " / ".join(identifiers)
    return row


def aoa_blank(value: Any) -> bool:
    if value is None or value == "" or value == [] or value == {}:
        return True
    if isinstance(value, str):
        return not value.strip() or value.strip().lower() in _BLANK
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return False
    if isinstance(value, dict):
        if "value" in value:
            return aoa_blank(value.get("value"))
        return all(aoa_blank(item) for item in value.values()) if value else True
    if isinstance(value, list):
        return all(aoa_blank(item) for item in value)
    text = stringify(value)
    return text is None or text.strip().lower() in _BLANK


def _unwrap(value: Any) -> Any:
    """Strip model/enrichment wrappers such as {value, raw_value, semantic_field, canonical_field}."""
    current = value
    for _ in range(8):
        if isinstance(current, dict) and "value" in current:
            current = current.get("value")
            continue
        break
    return current


def director_rows(value: Any) -> list[dict]:
    raw = _unwrap(value)
    if isinstance(raw, dict):
        raw = [raw]
    if not isinstance(raw, list):
        return []
    rows: list[dict] = []
    index_by_name: dict[str, int] = {}
    for entry in raw:
        if not isinstance(entry, dict) or aoa_blank(entry):
            continue
        cleaned = {}
        for key, cell in entry.items():
            if aoa_blank(cell):
                continue
            label = _display_column(key)
            if label not in _DIRECTOR_COLUMNS:
                continue
            cleaned[label] = _unwrap(cell)
        if not cleaned:
            continue
        name_text = stringify(cleaned.get("Name")) or ""
        if name_text and not _plausible_person_name(name_text):
            identifier = stringify(cleaned.get("DIN/ PAN/ Passport No.")) or ""
            if not (_strong_id(identifier) and _addressish(stringify(cleaned.get("Address")) or "")):
                continue
            cleaned.pop("Name", None)
        name = compact_label(stringify(cleaned.get("Name")) or "")
        if name and name in index_by_name:
            current = rows[index_by_name[name]]
            for key, cell in cleaned.items():
                if key not in current or aoa_blank(current.get(key)):
                    current[key] = cell
            continue
        if name:
            index_by_name[name] = len(rows)
        rows.append(cleaned)
    repaired = _repair_directors(
        [
            {
                "name": stringify(row.get("Name")) or "",
                "address": stringify(row.get("Address")) or "",
                "din_pan_passport": stringify(row.get("DIN/ PAN/ Passport No.")) or "",
            }
            for row in rows
        ]
    )
    displayed = []
    for row in repaired:
        item = {"Name": row["name"]}
        if row.get("address"):
            item["Address"] = row["address"]
        if row.get("din_pan_passport"):
            item["DIN/ PAN/ Passport No."] = row["din_pan_passport"]
        displayed.append(item)
    return displayed


def _display_column(key: str) -> str:
    compact = compact_label(key)
    if compact in _NAME_KEYS or compact == "name":
        return "Name"
    if compact in _ADDRESS_KEYS or compact == "address":
        return "Address"
    if compact in {"dinpanpassportno", "dinpanpassport"} or compact in _ID_KEYS:
        return "DIN/ PAN/ Passport No."
    if key in {"Name", "Address", "DIN/ PAN/ Passport No."}:
        return key
    return key


def merge_director_rows(existing: Any, incoming: Any) -> list[dict]:
    return director_rows(director_rows(existing) + director_rows(incoming))


def new_director_rows(seen_names: set[str], rows: list[dict]) -> list[dict]:
    fresh = []
    for row in rows:
        name = compact_label(stringify(row.get("Name")) or "")
        if name and name in seen_names:
            continue
        fresh.append(row)
        if name:
            seen_names.add(name)
    return fresh


def promote_aoa_columns(labeled: dict) -> dict:
    out = dict(labeled)
    rows = director_rows(out.get("Director"))
    if rows:
        out["Director"] = rows
    else:
        out.pop("Director", None)
    columns = {
        "Name": [],
        "Address": [],
        "DIN/ PAN/ Passport No.": [],
    }
    for row in rows:
        for label in columns:
            text = (stringify(row.get(label)) or "").strip()
            if text and text not in columns[label]:
                columns[label].append(text)
    for label, values in columns.items():
        if values and aoa_blank(out.get(label)):
            out[label] = values[0] if len(values) == 1 else "\n".join(values)
    return out


def consolidate_aoa_segments(segments: list[dict]) -> list[dict]:
    """Join every page that belongs to one AOA, including continuation pages split off as unknown.

    Unknown pages after an AOA block are continuation pages of that AOA until the next
    recognised document. GST, MOA, COI, and other known rule keys are left as they are
    (PageOwnershipGuard + protected-key checks).
    """
    if not segments or not any(segment.get("rule_key") == "aoa" for segment in segments):
        return segments

    from app.documents.ownership import PageOwnershipGuard, filter_claimable_pages

    guard = PageOwnershipGuard.from_segments(segments)
    out: list[dict] = []
    index = 0
    total = len(segments)
    while index < total:
        segment = segments[index]
        if segment.get("rule_key") != "aoa":
            out.append(segment)
            index += 1
            continue

        pages = list(segment.get("page_numbers") or [])
        merged = False
        cursor = index + 1
        while cursor < total:
            nxt = segments[cursor]
            nxt_key = nxt.get("rule_key")
            if nxt_key == "aoa":
                if nxt.get("explicit_new_document") or not _pages_follow(pages, nxt.get("page_numbers") or []):
                    break
                nxt_pages = list(nxt.get("page_numbers") or [])
                claimable = filter_claimable_pages(
                    nxt_pages, claimant="aoa", source_key="aoa", guard=guard
                )
                if len(claimable) != len([p for p in nxt_pages if isinstance(p, int)]):
                    break
                pages.extend(nxt_pages)
                guard.assign(nxt_pages, "aoa")
                merged = True
                cursor += 1
                continue
            if not _is_aoa_continuation(nxt):
                break

            wedge_end = cursor
            while wedge_end < total and _is_aoa_continuation(segments[wedge_end]):
                wedge_end += 1
            following_key = segments[wedge_end].get("rule_key") if wedge_end < total else None
            wedge_pages: list[int] = []
            wedge_source = nxt.get("rule_key")
            for wedge in segments[cursor:wedge_end]:
                wedge_pages.extend(wedge.get("page_numbers") or [])
            following = segments[wedge_end] if wedge_end < total else None
            claimable = filter_claimable_pages(
                wedge_pages, claimant="aoa", source_key=wedge_source, guard=guard
            )
            if len(claimable) != len([p for p in wedge_pages if isinstance(p, int)]):
                break
            if (
                following_key == "aoa"
                and following
                and not following.get("explicit_new_document")
                and _pages_follow(pages, wedge_pages)
                and not _looks_like_other_document(segments[cursor])
            ):
                pages.extend(wedge_pages)
                guard.assign(wedge_pages, "aoa")
                merged = True
                cursor = wedge_end
                continue
            if (
                following_key != "aoa"
                and wedge_pages
                and len(wedge_pages) <= _MAX_AOA_CONTINUATION_PAGES
                and _pages_follow(pages, wedge_pages)
                and not _looks_like_other_document(segments[cursor])
            ):
                pages.extend(wedge_pages)
                guard.assign(wedge_pages, "aoa")
                merged = True
                cursor = wedge_end
                logger.info("aoa extract absorb continuation pages=%s", wedge_pages)
            break

        if merged:
            out.append({**segment, "page_numbers": sorted(set(pages)), "aoa_extract_pages_absorbed": True})
        else:
            out.append(segment)
        index = cursor
    return out


def _pages_follow(anchor: list[int], extra: list[int]) -> bool:
    if not anchor or not extra:
        return False
    return min(extra) == max(anchor) + 1


_COLUMN_HEADER_RE = re.compile(r"din[\s/,.-]*pan[\s/,.-]*passport[\w\s./#-]*", re.IGNORECASE)
_PROTECTED_RULES = frozenset(
    {
        "aoa",
        "gst",
        "coi",
        "moa",
        "ubo_ca",
        "br",
        "aadhaar",
        "pan",
        "passport",
        "driving_licence",
        "debit_card_application",
        "cib",
    }
)


def _is_aoa_continuation(segment: dict) -> bool:
    """A page split off the AOA and labelled Attachment, not another real document."""
    from app.documents.ownership import is_known_rule_key

    key = segment.get("rule_key")
    if key in _PROTECTED_RULES or (is_known_rule_key(key) and key != "aoa"):
        return False
    if key not in ("unknown", "other", "attachment", None, ""):
        label = str(segment.get("label") or "").strip().lower()
        if label not in ("attachment", "attachments", "unidentified"):
            return False
    return not _looks_like_other_document(segment)


def _looks_like_other_document(segment: dict) -> bool:
    label = _COLUMN_HEADER_RE.sub(" ", str(segment.get("label") or "").lower())
    return any(hint in label for hint in _OTHER_DOCUMENT_HINTS)


# The AOA runs until a later page's own header starts another document. A Subscriber Details
# sheet has no such header, but classification often calls it moa or pan. Those keys are not,
# by themselves, the end of the AOA. Reclaim sources: AOA_RECLAIM_SOURCES (single source of truth).
_NEXT_DOCUMENT_HEADERS = _OTHER_DOCUMENT_HINTS + ("e-moa", "e moa")


def _next_document_started(segment: dict) -> bool:
    """True when this segment's own title is the header of a document other than the AOA."""
    label = _COLUMN_HEADER_RE.sub(" ", str(segment.get("label") or "").lower())
    compact = re.sub(r"[\s\-]", "", label)
    if "emoa" in compact:
        return True
    return any(hint in label for hint in _NEXT_DOCUMENT_HEADERS)


def reclaim_subscriber_pages(segments: list[dict]) -> list[dict]:
    """Keep the AOA open until a page whose own header starts the next document.

    Pages after an AOA stay with it, including a Subscriber Details sheet the model called
    pan or passport (AOA_RECLAIM_SOURCES). Other known types are not reclaimed.
    Only that leading page is moved; the following pages of the same segment stay with their
    own document. No page numbers are assumed.
    """
    if not segments or not any(segment.get("rule_key") == "aoa" for segment in segments):
        return segments

    from app.documents.ownership import AOA_RECLAIM_SOURCES, PageOwnershipGuard, filter_claimable_pages

    guard = PageOwnershipGuard.from_segments(segments)
    logger.info(
        "aoa segment view: %s",
        [(s.get("rule_key"), s.get("label"), s.get("page_numbers")) for s in segments],
    )
    out: list[dict] = []
    for segment in segments:
        previous = out[-1] if out else None
        pages = sorted(segment.get("page_numbers") or [])
        source_key = segment.get("rule_key")
        claimable_lead = filter_claimable_pages(
            pages[:1], claimant="aoa", source_key=source_key, guard=guard
        )
        if (
            previous is not None
            and previous.get("rule_key") == "aoa"
            and source_key in AOA_RECLAIM_SOURCES
            and pages
            and claimable_lead
            and not _next_document_started(segment)
            and _pages_follow(previous.get("page_numbers") or [], pages[:1])
        ):
            from app.services.packet_segmentation_service import segment_labels_for_group

            out[-1] = {
                **previous,
                "page_numbers": sorted(set(previous.get("page_numbers") or []) | {pages[0]}),
                "aoa_subscriber_reclaimed": True,
            }
            guard.assign([pages[0]], "aoa")
            logger.info(
                "aoa reclaim subscriber page=%s from rule_key=%s label=%r",
                pages[0],
                segment.get("rule_key"),
                segment.get("label"),
            )
            rest = pages[1:]
            if rest:
                remainder = {key: value for key, value in segment.items() if key != "label"}
                remainder["page_numbers"] = rest
                remainder["label"] = segment_labels_for_group(
                    {"rule_key": segment.get("rule_key"), "category": segment.get("category")}
                )
                out.append(remainder)
            continue
        out.append(segment)
        guard.sync_from_segments(out)
    return out


_MOA_OBJECTS_LABEL = "Objects pursued by company (1ST PAGE)"


def _labeled_page_fields(doc: dict, page_number: int) -> dict:
    for page in doc.get("business_pages") or []:
        if page.get("page") == page_number:
            return page.get("fields") or {}
    return {}


def _subscriber_sheet(fields: dict) -> bool:
    """A subscriber table with no MOA objects clause. A real MOA page states the objects."""
    if not aoa_blank(fields.get(_MOA_OBJECTS_LABEL)):
        return False
    return bool(director_rows(fields.get("Director")))


def return_leading_subscriber_pages(documents: list[dict]) -> list[dict]:
    """Optionally move a mis-attached subscriber sheet from a following MOA onto the AOA.

    Pages already owned by MOA (or any known type other than AOA reclaim sources) are not
    moved — PageOwnershipGuard blocks AOA from taking MOA-owned pages. PAN/passport reclaim
    remains the only cross-type transfer (handled in reclaim_subscriber_pages).
    """
    if not documents or not any((doc.get("rule_document_type") or "") == "aoa" for doc in documents):
        return documents

    from app.documents.ownership import PageOwnershipGuard, filter_claimable_pages

    guard = PageOwnershipGuard.from_documents(documents)
    order = sorted(range(len(documents)), key=lambda index: _first_page_of(documents[index]))
    for position, index in enumerate(order):
        aoa = documents[index]
        if aoa.get("rule_document_type") != "aoa":
            continue
        aoa_pages = list(aoa.get("packet_pages") or [])
        for later in order[position + 1 :]:
            moa = documents[later]
            if moa.get("rule_document_type") != "moa":
                break
            moa_numbers = sorted(page for page in (moa.get("packet_pages") or []) if isinstance(page, int))
            if not _pages_follow(aoa_pages, moa_numbers[:1]):
                break
            candidates: list[int] = []
            for number in moa_numbers:
                if not _subscriber_sheet(_labeled_page_fields(moa, number)):
                    break
                candidates.append(number)
            # Isolation: never take pages the guard still attributes to MOA.
            moved = filter_claimable_pages(
                candidates, claimant="aoa", source_key="moa", guard=guard
            )
            if not moved:
                if candidates:
                    logger.info(
                        "ownership guard blocked aoa taking moa subscriber pages=%s",
                        candidates,
                    )
                break
            moved_set = set(moved)
            aoa_raw = list(aoa.get("pages") or [])
            moa_raw = list(moa.get("pages") or [])
            aoa_raw.extend(page for page in moa_raw if page.get("page") in moved_set)
            moa_raw = [page for page in moa_raw if page.get("page") not in moved_set]
            aoa_raw.sort(key=lambda page: page.get("page") or 0)
            kept_numbers = [number for number in moa_numbers if number not in moved_set]
            aoa_updated = dict(aoa)
            aoa_updated["pages"] = aoa_raw
            aoa_updated["packet_pages"] = sorted(set(aoa_pages) | moved_set)
            aoa_updated["page_count"] = len(aoa_raw)
            from app.services.business_document_extraction_service import apply_business_document_profile

            documents[index] = apply_business_document_profile(aoa_updated, "aoa")
            guard.assign(moved, "aoa")
            if moa_raw:
                moa_updated = dict(moa)
                moa_updated["pages"] = moa_raw
                moa_updated["packet_pages"] = kept_numbers
                moa_updated["page_count"] = len(moa_raw)
                documents[later] = apply_business_document_profile(moa_updated, "moa")
            else:
                documents[later] = None
            logger.info("aoa took subscriber pages %s back from the following moa", moved)
            break
    return [doc for doc in documents if doc is not None]


def aoa_missing_labels(labeled: dict, expected: list[str]) -> list[str]:
    present = promote_aoa_columns(labeled)
    rows = director_rows(present.get("Director"))
    # DIN/PAN/Passport on any director row counts as present for the matrix label.
    id_values = [
        (stringify(row.get("DIN/ PAN/ Passport No.")) or "").strip()
        for row in rows
        if not aoa_blank(row.get("DIN/ PAN/ Passport No."))
    ]
    if id_values and aoa_blank(present.get("DIN/ PAN/ Passport No.")):
        present["DIN/ PAN/ Passport No."] = id_values[0] if len(id_values) == 1 else "\n".join(id_values)
    # Write promoted columns back so the viewer all_fields stay in sync.
    if isinstance(labeled, dict):
        labeled.clear()
        labeled.update(present)
    missing = []
    for label in expected:
        if aoa_blank(present.get(label)):
            missing.append(label)
    return missing


def associate_aoa_attachments(documents: list[dict]) -> list[dict]:
    """Move a following Attachment into the AOA it continues.

    Subscriber pages are often classified as their own Attachment, so the director
    names, addresses and DIN/PAN numbers on them never reach the AOA. A contiguous
    Attachment after an AOA is read as part of that AOA. Known document types
    (GST, MOA, COI, …) stay as they are via PageOwnershipGuard.
    """
    if not documents or not any((doc.get("rule_document_type") or "") == "aoa" for doc in documents):
        return documents

    from app.documents.ownership import PageOwnershipGuard, filter_claimable_pages

    guard = PageOwnershipGuard.from_documents(documents)
    order = sorted(range(len(documents)), key=lambda index: _first_page_of(documents[index]))
    consumed: set[int] = set()
    for position, index in enumerate(order):
        if index in consumed:
            continue
        doc = documents[index]
        if doc.get("rule_document_type") != "aoa":
            continue
        pages = list(doc.get("packet_pages") or [])
        extras: list[int] = []
        for later in order[position + 1 :]:
            if later in consumed:
                continue
            nxt = documents[later]
            nxt_pages = list(nxt.get("packet_pages") or [])
            source_key = nxt.get("rule_document_type") or nxt.get("document_type") or "unknown"
            claimable = filter_claimable_pages(
                nxt_pages, claimant="aoa", source_key=source_key, guard=guard
            )
            if (
                not nxt_pages
                or len(nxt_pages) > _MAX_AOA_CONTINUATION_PAGES
                or not _joins_parent_aoa(nxt)
                or not _pages_follow(pages, nxt_pages)
                or len(claimable) != len([p for p in nxt_pages if isinstance(p, int)])
            ):
                break
            extras.append(later)
            pages = sorted(set(pages + nxt_pages))
            guard.assign(nxt_pages, "aoa")
            consumed.add(later)
        if not extras:
            continue
        merged = list(doc.get("pages") or [])
        for later in extras:
            merged.extend(documents[later].get("pages") or [])
        merged.sort(key=lambda page: page.get("page") or 0)
        updated = dict(doc)
        updated["pages"] = merged
        updated["packet_pages"] = pages
        updated["page_count"] = len(merged)
        from app.services.business_document_extraction_service import apply_business_document_profile

        documents[index] = apply_business_document_profile(updated, "aoa")
        logger.info(
            "aoa associated attachment pages=%s",
            [page for later in extras for page in (documents[later].get("packet_pages") or [])],
        )
    return [doc for index, doc in enumerate(documents) if index not in consumed]


def _first_page_of(doc: dict) -> int:
    pages = [page for page in (doc.get("packet_pages") or []) if isinstance(page, int)]
    return min(pages) if pages else 10**9


def _joins_parent_aoa(doc: dict) -> bool:
    """An Attachment, a split AOA section, or a subscriber page. Not GST, MOA, COI, BR, or UBO."""
    key = (doc.get("rule_document_type") or doc.get("document_type") or "unknown").strip().lower()
    if key in {"gst", "moa", "coi", "br", "ubo_ca", "ubo", "aadhaar", "pan"}:
        return False
    if key == "aoa":
        return True
    if key not in ("unknown", "other", "attachment", ""):
        return False
    blob = " ".join(str(doc.get(field) or "") for field in ("packet_label", "filename", "document_type"))
    if _looks_like_other_document({"label": blob}):
        return False
    label = blob.lower()
    if "attachment" in label or "unidentified" in label or not label.strip():
        return True
    compact = compact_label(label)
    if any(hint in compact for hint in ("subscriber", "director", "articlesofassociation", "eaoa")):
        return True
    return _subscriber_fields(doc)


def _subscriber_fields(doc: dict) -> bool:
    parts: list[str] = []
    for page in doc.get("pages") or []:
        parts.extend(str(key) for key in (page.get("fields") or {}))
    compact = compact_label(" ".join(parts))
    return any(hint in compact for hint in ("subscriber", "director", "din", "occupation"))
