"""UBO / CA certificate only.

Maps whatever table or column names the model returned onto one row per individual
(Name, Stake held in entity, Address, DOB, PAN Number), splits cells where several values
were printed together, keeps the entity's own address apart from individual addresses, and
matches the same person across pages by PAN or name. Other document types never come here.
"""

from __future__ import annotations

import re
from typing import Any

from rapidfuzz import fuzz

from app.services.normalization_service import compact_label, normalize_name, parse_date, stringify

NAME = "Name"
STAKE = "Stake held in entity"
ADDRESS = "Address"
DOB = "DOB"
PAN = "PAN Number"
GROUP = "UBO Disclosure"
ENTITY_ADDRESS = "Entity Address"

_ROW_KEY_TO_LABEL = {
    "name": NAME,
    "stake_held": STAKE,
    "address": ADDRESS,
    "dob": DOB,
    "pan_number": PAN,
}
_LABELS = (NAME, STAKE, ADDRESS, DOB, PAN)
_PERSON_COLUMNS = (STAKE, ADDRESS, DOB, PAN)

_BLANK_TEXT = frozenset(
    {
        "-",
        "--",
        "—",
        "–",
        "n/a",
        "n.a",
        "n.a.",
        "na",
        "null",
        "none",
        "nil",
        "not available",
        "not applicable",
        "not provided",
        "notavailable",
        "notapplicable",
    }
)

_PERSON_WORDS = frozenset(
    {"bo", "ubo", "owner", "beneficial", "director", "individual", "shareholder", "stakeholder", "partner", "promoter"}
)
_ENTITY_WORDS = frozenset({"entity", "company", "firm", "organisation", "organization", "corporate"})

_GROUP_KEY_HINTS = (
    "ubo",
    "beneficial",
    "owner",
    "shareholder",
    "shareholding",
    "stakeholder",
    "significantcontrol",
    "individuals",
    "persons",
    "directors",
    "partners",
)
_ENTITY_NAME_KEYS = frozenset(
    {
        "entityname",
        "companyname",
        "nameofentity",
        "nameofcompany",
        "nameoftheentity",
        "nameofthecompany",
        "nameoftheorganisation",
        "nameoftheorganization",
    }
)
_NAME_ONLY_KEYS = frozenset(
    {"bo", "ubo", "owner", "director", "individual", "person", "shareholder", "partner", "beneficialowner"}
)
_STAKE_CUES = (
    "stake",
    "shareholding",
    "sharehold",
    "holding",
    "percent",
    "pct",
    "ownership",
    "equity",
    "beneficialinterest",
    "controlinterest",
    "votingright",
)

_PAN_CORE = r"(?<![A-Za-z0-9])[A-Za-z]{5}\d{4}[A-Za-z](?![A-Za-z0-9])"
_PAN_CUE = r"(?:(?:permanent\s+account\s+(?:number|no\.?)|p\.?\s?a\.?\s?n\.?)\s*(?:number|no\.?|card)?\s*[:\-–]*\s*)?"
_PAN_RE = re.compile(_PAN_CUE + "(" + _PAN_CORE + ")", re.I)
_PAN_FORMAT = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")
# A PAN read with spaces/hyphens between its three parts (only trusted inside a PAN cell).
_PAN_LOOSE_RE = re.compile(r"(?<![A-Za-z0-9])([A-Za-z]{5})[\s\-]?(\d{4})[\s\-]?([A-Za-z])(?![A-Za-z0-9])")
_TO_DIGIT = str.maketrans({"O": "0", "I": "1", "L": "1", "S": "5", "B": "8", "Z": "2", "G": "6"})
_TO_LETTER = str.maketrans({"0": "O", "1": "I", "5": "S", "8": "B", "2": "Z", "6": "G"})

_DATE = (
    r"(?:\d{1,2}[/\-.]\d{1,2}[/\-.]\d{4}"
    r"|\d{4}[/\-.]\d{1,2}[/\-.]\d{1,2}"
    r"|\d{1,2}(?:st|nd|rd|th)?[\s\-/]+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?[\s\-/,]+\d{4})"
)
_DOB_CUE = r"(?:d\.?\s?o\.?\s?b\.?|date\s+of\s+birth|birth\s*date|born(?:\s+on)?)\s*[:\-–]*\s*"
_DOB_CUED_RE = re.compile(_DOB_CUE + "(" + _DATE + ")", re.I)
_DATE_RE = re.compile(_DATE, re.I)

_STAKE_CUE_TEXT = r"(?:(?:stake(?:\s+held)?(?:\s+in\s+(?:the\s+)?entity)?|share\s*holding|holding|ownership|equity)\s*[:\-–]*\s*)?"
_PCT_RE = re.compile(_STAKE_CUE_TEXT + r"(\d{1,3}(?:\.\d+)?\s*%)", re.I)
_PCT_ONLY_RE = re.compile(r"^\s*\d{1,3}(?:\.\d+)?\s*%\s*$")

_OCCUPATION_TAIL = frozenset(
    {"business", "service", "professional", "housewife", "student", "employed", "others", "self employed"}
)


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------


def _unwrap(value: Any) -> Any:
    """Strip model/enrichment wrappers such as {value, raw_value, semantic_field, canonical_field}."""
    current = value
    for _ in range(8):
        if isinstance(current, dict) and "value" in current:
            current = current.get("value")
            continue
        break
    return current


def _cell_text(value: Any) -> str:
    text = (stringify(_unwrap(value)) or "").strip()
    if not text or text.lower() in _BLANK_TEXT:
        return ""
    return text


def ubo_blank(value: Any) -> bool:
    return not _cell_text(value)


def _tidy(text: str) -> str:
    text = re.sub(r"[\(\[]\s*[,;:|/\-–\s]*[\)\]]", " ", text)
    text = re.sub(r"(?:\s*[,;|]\s*){2,}", ", ", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    return text.strip(" \t\r\n,;:|/-–—")


def _canonical_pan(text: str) -> str | None:
    compact = re.sub(r"[^A-Za-z0-9]", "", text).upper()
    return compact if _PAN_FORMAT.fullmatch(compact) else None


def _pan_from_pan_cell(text: str) -> str | None:
    """A PAN printed in a PAN column: tolerate spacing, lowercase and look-alike characters."""
    match = _PAN_RE.search(text)
    if match:
        pan = _canonical_pan(match.group(1))
        if pan:
            return pan
    loose = _PAN_LOOSE_RE.search(text)
    if loose:
        return _canonical_pan("".join(loose.groups()))
    compact = re.sub(r"[^A-Za-z0-9]", "", text).upper()
    if len(compact) == 10:
        # OCR look-alikes: letters in the digit block (O/0, I/1 ...) and digits in the letter blocks.
        repaired = compact[:5].translate(_TO_LETTER) + compact[5:9].translate(_TO_DIGIT) + compact[9:].translate(_TO_LETTER)
        if _PAN_FORMAT.fullmatch(repaired):
            return repaired
    return None


def _tokens(key: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", str(key).casefold()))


def _person_qualified(key: str) -> bool:
    compact = compact_label(key)
    if _tokens(key) & _PERSON_WORDS:
        return True
    return compact.startswith(("bo", "ubo", "owner", "beneficial", "director"))


def _is_person_group_key(compact: str) -> bool:
    return any(hint in compact for hint in _GROUP_KEY_HINTS)


# ---------------------------------------------------------------------------
# column meaning (works for any heading wording)
# ---------------------------------------------------------------------------


def _column_kind(key: str) -> str | None:
    """name | name_address | stake | address | dob | pan | entity_address | skip | None."""
    compact = compact_label(key)
    tokens = _tokens(key)
    if not compact:
        return None
    if "email" in compact or "mail" in tokens or "phone" in compact or "mobile" in compact:
        return None
    if ("numberof" in compact or "noof" in compact) and "share" in compact and not any(
        cue in compact for cue in ("percent", "pct")
    ):
        return None  # a share count is not an ownership percentage
    if "name" in compact and "address" in compact:
        return "name_address"
    if any(cue in compact for cue in _STAKE_CUES):
        return "stake"

    kind: str | None = None
    if "address" in compact or "residen" in compact:
        kind = "address"
    elif ("birth" in compact and "place" not in compact) or "dob" in tokens or compact.startswith("dob") or compact.endswith("dob"):
        kind = "dob"
    elif (
        "pan" in tokens
        or "permanentaccount" in compact
        or compact in {"pan", "panno", "pannumber", "panid", "pancard"}
        or (compact.endswith("pan") and len(compact) > 3)
        or compact.startswith(("panno", "pannumber"))
    ):
        kind = "pan"
    elif "name" in compact or compact in _NAME_ONLY_KEYS:
        kind = "name"
    if kind is None:
        return None

    entity_scoped = bool(tokens & _ENTITY_WORDS) or "registeredoffice" in compact or "principalplace" in compact
    if entity_scoped and not (tokens & _PERSON_WORDS or compact.startswith(("bo", "ubo", "owner", "beneficial", "director"))):
        return "entity_address" if kind == "address" else "skip"
    return kind


# ---------------------------------------------------------------------------
# splitting values that were printed together
# ---------------------------------------------------------------------------


def _split_name_address(text: str) -> tuple[str, str]:
    parts = [part.strip() for part in text.replace("\r", "\n").split("\n") if part.strip()]
    if parts and parts[-1].lower() in _OCCUPATION_TAIL:
        parts = parts[:-1]
    if len(parts) >= 2:
        return parts[0], " ".join(parts[1:])
    if "," in text:
        head, tail = text.split(",", 1)
        if 0 < len(head.strip()) <= 60:
            return head.strip(), tail.strip()
    return text.strip(), ""


def _take_fragments(host_kind: str | None, text: str, found: dict[str, str]) -> str:
    """Pull a PAN, a cued DOB, and a percentage out of text that belongs to another field."""
    if host_kind != "pan":
        match = _PAN_RE.search(text)
        if match:
            pan = _canonical_pan(match.group(1))
            if pan:
                found.setdefault("pan_number", pan)
                text = f"{text[: match.start()]} {text[match.end():]}"
    if host_kind != "dob":
        match = _DOB_CUED_RE.search(text)
        if match:
            found.setdefault("dob", match.group(1).strip())
            text = f"{text[: match.start()]} {text[match.end():]}"
    if host_kind != "stake":
        match = _PCT_RE.search(text)
        if match:
            found.setdefault("stake_held", re.sub(r"\s+", "", match.group(1)))
            text = f"{text[: match.start()]} {text[match.end():]}"
    return _tidy(text)


def _normalize_row(entry: dict) -> tuple[dict, str]:
    """One model row -> ({name, stake_held, address, dob, pan_number}, entity_address)."""
    slots: dict[str, str] = {}
    found: dict[str, str] = {}
    entity_address = ""
    unclassified: list[str] = []

    for key, value in entry.items():
        text = _cell_text(value)
        if not text:
            continue
        kind = _column_kind(str(key))
        if kind == "skip":
            continue
        if kind == "entity_address":
            entity_address = entity_address or _take_fragments("address", text, {})
            continue
        if kind is None:
            unclassified.append(text)
            _take_fragments(None, text, found)
            continue
        if kind == "name_address":
            text = _take_fragments("name", text, found)
            name, address = _split_name_address(text)
            if name:
                slots.setdefault("name", name)
            if address:
                slots.setdefault("address", address)
            continue
        if kind == "pan":
            pan = _pan_from_pan_cell(text)
            cleaned = _take_fragments("pan", text, found)
            if pan:
                slots.setdefault("pan_number", pan)
            elif cleaned:
                slots.setdefault("pan_number", cleaned)
            continue
        if kind == "dob":
            cleaned = _take_fragments("dob", text, found)
            date = _DATE_RE.search(cleaned)
            if date:
                slots.setdefault("dob", date.group(0).strip())
            elif cleaned:
                slots.setdefault("dob", cleaned)
            continue
        if kind == "stake":
            cleaned = _take_fragments("stake", text, found)
            if cleaned and re.search(r"\d", cleaned):
                slots.setdefault("stake_held", cleaned)
            continue
        cleaned = _take_fragments(kind, text, found)
        if cleaned:
            slots.setdefault("name" if kind == "name" else "address", cleaned)

    for slot, value in found.items():
        slots.setdefault(slot, value)
    if "stake_held" not in slots:
        for text in unclassified:
            if _PCT_ONLY_RE.match(text):
                slots["stake_held"] = re.sub(r"\s+", "", text)
                break
    return {key: value for key, value in slots.items() if value}, entity_address


def _columns_to_rows(table: dict) -> list[dict]:
    """A table returned column by column ({name: [a, b], pan: [x, y]}) -> one dict per individual."""
    columns: dict[str, list] = {}
    for key, value in table.items():
        cells = _unwrap(value)
        if isinstance(cells, list) and cells and not any(isinstance(_unwrap(cell), (dict, list)) for cell in cells):
            columns[str(key)] = cells
    if not columns or max(len(cells) for cells in columns.values()) < 2:
        return []
    if len(columns) < 2 and _column_kind(next(iter(columns))) != "name":
        return []  # one list cell (e.g. address lines) is not a column of people
    count = max(len(cells) for cells in columns.values())
    return [
        {key: cells[position] for key, cells in columns.items() if position < len(cells)}
        for position in range(count)
    ]


def _rows_from_payload(raw: Any) -> tuple[list[dict], str]:
    raw = _unwrap(raw)
    if isinstance(raw, dict):
        raw = _columns_to_rows(raw) or [raw]
    rows: list[dict] = []
    entity_address = ""
    if not isinstance(raw, list):
        return rows, entity_address
    for entry in raw:
        entry = _unwrap(entry)
        if isinstance(entry, str):
            text = _cell_text(entry)
            if text:
                rows.append({"name": text})
            continue
        if not isinstance(entry, dict):
            continue
        row, address = _normalize_row(entry)
        entity_address = entity_address or address
        if row:
            rows.append(row)
    return rows, entity_address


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
# Words in a flat key that describe a field, not a person.
_FLAT_KEY_STOP = frozenset(
    {
        "name", "address", "pan", "number", "no", "nos", "num", "dob", "date", "of", "the", "birth", "stake",
        "held", "holding", "hold", "in", "percent", "percentage", "pct", "share", "shares", "shareholding",
        "ownership", "equity", "residential", "residence", "permanent", "current", "correspondence",
        "registered", "office", "principal", "place", "business", "account", "card", "id", "details", "detail",
        "info", "information", "and", "for", "tax", "as", "per", "certificate", "line", "city", "state", "pin",
        "pincode", "country", "st", "nd", "rd", "th", "sr", "sl", "full", "legal", "signatory", "authorised",
        "authorized", "auditor", "chartered", "accountant", "ca", "disclosure", "bo", "ubo", "owner",
        "beneficial", "director", "individual", "shareholder", "stakeholder", "partner", "promoter", "entity",
        "company", "firm", "organisation", "organization", "corporate",
    }
)


def _flat_owner(key: str) -> tuple[int | None, str]:
    """(index, name hint) carried by a flat key such as `ubo_2_pan` or `Manjula Bhattacharjee PAN`."""
    parts = re.findall(r"[a-z]+|\d+", str(key).casefold())
    index: int | None = None
    for part in parts:
        if part.isdigit() and len(part) <= 2:
            index = int(part)
            break
        if part in _ORDINALS:
            index = _ORDINALS[part]
            break
    hint = [part for part in parts if part.isalpha() and len(part) >= 2 and part not in _FLAT_KEY_STOP and part not in _ORDINALS]
    return index, (" ".join(hint) if len(hint) >= 2 else "")


def _person_row_signal(row: dict) -> bool:
    return any(row.get(slot) for slot in ("pan_number", "dob", "stake_held"))


def remap_ubo_fields(fields: dict) -> dict:
    """Return model fields with one `ubo_disclosure` group, plus `name` and `entity_address` scalars.

    Individuals are recognised from the shape of the output, not from table or key names:
    named groups, any list of row objects carrying a PAN/DOB/stake, column-wise tables, and flat
    keys numbered per person (`ubo_2_pan`) or carrying the person's name in the key.
    """
    out: dict = {}
    rows: list[dict] = []
    entity_address = ""
    tables: list[tuple[str, Any, Any]] = []
    flat: list[tuple[str, Any, tuple]] = []

    for key, payload in (fields or {}).items():
        compact = compact_label(key)
        raw = _unwrap(payload)
        if _is_person_group_key(compact) and isinstance(raw, (list, dict)):
            group_rows, address = _rows_from_payload(raw)
            rows.extend(group_rows)
            entity_address = entity_address or address
            continue
        if compact == "name":
            out["name"] = payload
            continue
        if compact in _ENTITY_NAME_KEYS:
            out.setdefault("name", payload)
            continue
        kind = _column_kind(str(key))
        if kind == "entity_address" or compact in {"address", "registeredoffice", "registeredofficeaddress"}:
            entity_address = entity_address or _cell_text(raw)
            continue
        if isinstance(raw, list) and any(isinstance(_unwrap(item), dict) for item in raw):
            tables.append((key, payload, raw))
            continue
        if kind not in (None, "skip"):
            index, hint = _flat_owner(key)
            if index is not None:
                flat.append((key, payload, ("i", index)))
                continue
            if hint and kind != "name":
                flat.append((key, payload, ("n", normalize_name(hint), hint)))
                continue
            if _person_qualified(key):
                flat.append((key, payload, ("p", 0)))
                continue
        out[key] = payload

    # A list of row objects under any key counts as individuals when a row carries a PAN, DOB or stake.
    for key, payload, raw in tables:
        table_rows, address = _rows_from_payload(raw)
        if any(_person_row_signal(row) for row in table_rows):
            rows.extend(table_rows)
            entity_address = entity_address or address
        else:
            out[key] = payload

    buckets: dict[tuple, dict[str, Any]] = {}
    for key, payload, bucket in flat:
        buckets.setdefault(bucket, {})[key] = payload
    for bucket, cells in buckets.items():
        row, address = _normalize_row(cells)
        if bucket[0] == "n" and row and not row.get("name"):
            row["name"] = bucket[2].title()
        accepted = bool(row) if bucket[0] == "p" else bool(row) and (_person_row_signal(row) or bool(row.get("name")))
        if bucket[0] == "n":
            accepted = bool(row) and _person_row_signal(row)
        if accepted:
            entity_address = entity_address or address
            rows.append(row)
        else:
            out.update(cells)

    if entity_address:
        out["entity_address"] = {"value": entity_address}
    if rows:
        out["ubo_disclosure"] = {"value": rows}
    return out


# ---------------------------------------------------------------------------
# matching the same individual and merging rows
# ---------------------------------------------------------------------------


def _label_row(row: dict) -> dict:
    out = {}
    for key, cell in (row or {}).items():
        label = _ROW_KEY_TO_LABEL.get(key, key)
        if label not in _LABELS:
            continue
        text = _cell_text(cell)
        if text:
            out[label] = text
    return out


def ubo_rows(value: Any) -> list[dict]:
    """Labeled, de-duplicated individuals from a `UBO Disclosure` value."""
    raw = _unwrap(value)
    if isinstance(raw, dict):
        raw = [raw]
    if not isinstance(raw, list):
        return []
    rows: list[dict] = []
    for entry in raw:
        entry = _unwrap(entry)
        if not isinstance(entry, dict):
            continue
        row = _label_row(entry)
        if not row:
            continue
        index = _find_person(rows, row)
        if index is None:
            rows.append(row)
        else:
            rows[index] = _merge_pair(rows[index], row)
    return rows


def _name_key(row: dict) -> str:
    return normalize_name(row.get(NAME) or "")


def _pan_key(row: dict) -> str:
    return re.sub(r"[^A-Za-z0-9]", "", row.get(PAN) or "").upper()


def _dob_conflict(a: dict, b: dict) -> bool:
    da, db = a.get(DOB), b.get(DOB)
    if not da or not db:
        return False
    pa, pb = parse_date(da), parse_date(db)
    return bool(pa and pb and pa != pb)


def _names_compatible(a: str, b: str) -> bool:
    """Same person written differently: initials, a dropped middle or surname (`Manjula B.`)."""
    short, long_ = sorted((a.split(), b.split()), key=len)
    if not short:
        return False
    pool = list(long_)
    full_hits = 0
    for token in short:
        hit = next(
            (
                other
                for other in pool
                if other == token
                or (len(token) == 1 and other.startswith(token))
                or (len(other) == 1 and token.startswith(other))
            ),
            None,
        )
        if hit is None:
            return False
        pool.remove(hit)
        if len(token) > 1 and hit == token:
            full_hits += 1
    return full_hits >= 1


def _find_person(rows: list[dict], candidate: dict) -> int | None:
    """Index of the individual this row describes, or None when it is someone new.

    A PAN is decisive; otherwise names must agree (spelling variants and initials allowed) and
    nothing else may contradict (different PAN, different DOB). An ambiguous looser match is
    never made, so one person's values are not given to another.
    """
    pan = _pan_key(candidate)
    name = _name_key(candidate)
    if pan:
        for index, row in enumerate(rows):
            if _pan_key(row) == pan:
                return index

    def blocked(row: dict) -> bool:
        row_pan = _pan_key(row)
        return bool(pan and row_pan and pan != row_pan) or _dob_conflict(row, candidate)

    if name:
        for index, row in enumerate(rows):
            row_name = _name_key(row)
            if row_name and not blocked(row) and (name == row_name or fuzz.token_sort_ratio(name, row_name) >= 92):
                return index
        loose = [
            index
            for index, row in enumerate(rows)
            if _name_key(row) and not blocked(row) and _names_compatible(name, _name_key(row))
        ]
        if len(loose) == 1:
            return loose[0]
        if loose:
            return None
    cand_dob = parse_date(candidate.get(DOB) or "") if candidate.get(DOB) else None
    if cand_dob:
        same_dob = [
            index
            for index, row in enumerate(rows)
            if row.get(DOB)
            and parse_date(row[DOB]) == cand_dob
            and not blocked(row)
            and (not name or not _name_key(row))
        ]
        if len(same_dob) == 1:
            return same_dob[0]
    return None


def _merge_pair(current: dict, incoming: dict) -> dict:
    out = dict(current)
    for label, value in incoming.items():
        existing = out.get(label)
        if not existing:
            out[label] = value
        elif label == ADDRESS and existing != value and existing.lower() in value.lower():
            out[label] = value  # a fuller wording of the same address
    return out


def person_label(row: dict, index: int) -> str:
    return (row.get(NAME) or "").strip() or f"Individual {index + 1}"


class UboAccumulator:
    """Builds one document-level view from every UBO / CA page, with no repeated or mixed people."""

    def __init__(self) -> None:
        self.rows: list[dict] = []
        self.name = ""
        self.entity_address = ""

    def add_page(self, page_labeled: dict) -> dict:
        view: dict[str, Any] = {}
        name = _cell_text(page_labeled.get(NAME))
        if name and not self.name:
            self.name = name
            view[NAME] = name
        address = _cell_text(page_labeled.get(ENTITY_ADDRESS))
        if address and not self.entity_address:
            self.entity_address = address
            view[ENTITY_ADDRESS] = address

        shown: list[dict] = []
        for row in ubo_rows(page_labeled.get(GROUP)):
            index = _find_person(self.rows, row)
            if index is None:
                self.rows.append(dict(row))
                shown.append(dict(row))
                continue
            current = self.rows[index]
            fresh = {label: value for label, value in row.items() if not current.get(label)}
            self.rows[index] = _merge_pair(current, row)
            if fresh:
                shown.append({**({NAME: current[NAME]} if current.get(NAME) and NAME not in fresh else {}), **fresh})
        if shown:
            view[GROUP] = shown
        return view

    def document_fields(self) -> dict:
        out: dict[str, Any] = {}
        if self.name:
            out[NAME] = self.name
        if self.entity_address:
            out[ENTITY_ADDRESS] = self.entity_address
        if self.rows:
            out[GROUP] = [dict(row) for row in self.rows]
        return promote_ubo_columns(out)


def promote_ubo_columns(labeled: dict) -> dict:
    """Expose Stake / Address / DOB / PAN as top-level fields (for the grid), each tied to its person."""
    out = dict(labeled)
    rows = ubo_rows(out.get(GROUP))
    if rows:
        out[GROUP] = rows
    else:
        out.pop(GROUP, None)
    for label in _PERSON_COLUMNS:
        entries = [(index, row[label]) for index, row in enumerate(rows) if row.get(label)]
        if not entries:
            out.pop(label, None)
            continue
        if len(rows) == 1:
            out[label] = entries[0][1]
        else:
            out[label] = "; ".join(f"{person_label(rows[index], index)} — {value}" for index, value in entries)
    return out


def ubo_missing_labels(labeled: dict, expected: list[str]) -> list[str]:
    """A field is missing only when the document does not give it. Per-person gaps name the person."""
    rows = ubo_rows((labeled or {}).get(GROUP))
    missing: list[str] = []
    for label in expected:
        if label == NAME:
            if not (_cell_text((labeled or {}).get(NAME)) or any(row.get(NAME) for row in rows)):
                missing.append(label)
        elif label == GROUP:
            if not rows:
                missing.append(label)
        elif label in _PERSON_COLUMNS:
            if not rows:
                missing.append(label)
                continue
            lacking = [person_label(row, index) for index, row in enumerate(rows) if not row.get(label)]
            if len(lacking) == len(rows):
                missing.append(label)
            else:
                missing.extend(f"{label} ({who})" for who in lacking)
        elif not _cell_text((labeled or {}).get(label)):
            missing.append(label)
    return missing


# ---------------------------------------------------------------------------
# one UBO / CA document, however many sections or pages the packet was split into
# ---------------------------------------------------------------------------

_MANAGED_LABELS = frozenset({NAME, ENTITY_ADDRESS, GROUP, *_PERSON_COLUMNS})


def unify_ubo_fields(field_maps: list[dict], expected: list[str]) -> tuple[dict, list[str]]:
    """Merge every UBO / CA section or page into one individual list and one missing list."""
    accumulator = UboAccumulator()
    for fields in field_maps:
        accumulator.add_page(fields or {})
    labeled = accumulator.document_fields()
    return labeled, ubo_missing_labels(labeled, expected)


def with_unified_ubo(fields: dict, labeled: dict) -> dict:
    """`fields` with the UBO-managed labels replaced by the document-level view."""
    out = {key: value for key, value in (fields or {}).items() if key not in _MANAGED_LABELS}
    out.update(labeled)
    return out


_UBO_HINTS = (
    "ubo",
    "beneficial",
    "shareholding",
    "stake",
    "significant control",
    "annexure",
    "chartered accountant",
    "declaration",
)
_OTHER_DOC_HINTS = (
    "gst",
    "memorandum",
    "articles of association",
    "certificate of incorporation",
    "board resolution",
    "aadhaar",
    "aadhar",
    "passport",
    "driving licence",
    "driving license",
    "pan card",
)
_MAX_UBO_CONTINUATION_PAGES = 6


def _follows(anchor: list[int], extra: list[int]) -> bool:
    return bool(anchor and extra and min(extra) == max(anchor) + 1)


def _label_of(segment: dict) -> str:
    return str(segment.get("label") or "").lower()


def consolidate_ubo_segments(segments: list[dict]) -> list[dict]:
    """Join the pages of one UBO / CA document that classification split apart.

    Adjacent UBO segments, and UBO segments separated only by unknown pages, are one document.
    Unknown pages right after a UBO block are absorbed only when their title reads like part of a
    UBO / CA disclosure. Segments of any other document type are never touched.
    """
    if not segments or not any(segment.get("rule_key") == "ubo_ca" for segment in segments):
        return segments

    out: list[dict] = []
    total = len(segments)
    index = 0
    while index < total:
        segment = segments[index]
        if segment.get("rule_key") != "ubo_ca":
            out.append(segment)
            index += 1
            continue

        pages = list(segment.get("page_numbers") or [])
        merged = False
        cursor = index + 1
        while cursor < total:
            nxt = segments[cursor]
            key = nxt.get("rule_key")
            if key == "ubo_ca":
                if nxt.get("explicit_new_document") or not _follows(pages, nxt.get("page_numbers") or []):
                    break
                pages.extend(nxt.get("page_numbers") or [])
                merged = True
                cursor += 1
                continue
            if key != "unknown":
                break
            wedge_end = cursor
            while wedge_end < total and segments[wedge_end].get("rule_key") == "unknown":
                wedge_end += 1
            wedge = segments[cursor:wedge_end]
            wedge_pages = [page for item in wedge for page in item.get("page_numbers") or []]
            labels = " ".join(_label_of(item) for item in wedge)
            if not wedge_pages or not _follows(pages, wedge_pages) or any(hint in labels for hint in _OTHER_DOC_HINTS):
                break
            between_ubo = (
                wedge_end < total
                and segments[wedge_end].get("rule_key") == "ubo_ca"
                and not segments[wedge_end].get("explicit_new_document")
            )
            reads_like_ubo = any(hint in labels for hint in _UBO_HINTS)
            if between_ubo or (reads_like_ubo and len(wedge_pages) <= _MAX_UBO_CONTINUATION_PAGES):
                pages.extend(wedge_pages)
                merged = True
                cursor = wedge_end
                continue
            break

        out.append({**segment, "page_numbers": sorted(set(pages)), "ubo_extract_pages_absorbed": True} if merged else segment)
        index = cursor
    return out
