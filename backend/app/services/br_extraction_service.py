"""Board Resolution only.

Three things come from the resolution: the entity (company) name, the registered-office address
from the introductory meeting paragraph, and the individuals and directors from the authorised
signatories section, told apart by designation. Bank names, operating instructions and the
company name are never treated as a person. Other document types never come here.
"""

from __future__ import annotations

import re
from typing import Any, Iterator

from rapidfuzz import fuzz

from app.services.normalization_service import compact_label, normalize_name, stringify

NAME = "Name"
ADDRESS = "Address"
DIRECTORS = "Directors Name"
ENTITY = "Entity Name"

_BLANK = frozenset(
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
    }
)
_COMPANY_RE = re.compile(
    r"\b(private\s+limited|pvt\.?\s*ltd\.?|limited\s+liability(?:\s+partnership)?|\bllp\b)\b|\bltd\.?\s*$|\blimited\s*$",
    re.I,
)
# An entity name: a run of capitalised words ending in a company suffix.
_ENTITY_RE = re.compile(
    r"(?:[A-Z][\w&'.\-]*\s+){0,6}[A-Z][\w&'.\-]*\s+"
    r"(?i:Private\s+Limited|Pvt\.?\s*Limited|Pvt\.?\s*Ltd\.?|Limited|LLP|Ltd\.?)(?![A-Za-z])"
)
# A bank name ("HDFC Bank", "Bank of India", "Bank Ltd"). "Bank Street" or "Plot 5 Bank Road" is an address.
_BANK_NAME_RE = re.compile(
    r"\bbank\s+of\s+[a-z]"
    r"|\b[a-z]+\s+bank\b(?!\s+(?:street|road|colony|nagar|marg|lane|chowk|complex|area|layout|society|park))"
    r"|\bbank\s+(?:ltd|limited)\b",
    re.I,
)
_INSTRUCTION_RE = re.compile(
    r"^(?:singly|jointly|severally|either\s+or\s+survivor|survivor|any\s+(?:one|two|three)|"
    r"jointly\s+or\s+severally|either\s+singly\s+or\s+jointly|mode\s+of\s+operation|"
    r"as\s+per\s+(?:the\s+)?board(?:\s+resolution)?)\b",
    re.I,
)
_OFFICE_STOP_RE = re.compile(
    r"\b(?:resolved(?:\s+that)?|authoris|authoriz|it\s+was|certified|mode\s+of\s+operation)\b",
    re.I,
)
# The address runs through the PIN and the state. A later resolution sentence is not part of it.
# "Plot No. 5" and "Opp. Gate" are not the end of the address.
_ADDRESS_END_RE = re.compile(
    r"\.\s+(?=(?:Resolved|RESOLVED|It\s+was|Certified|Further|Accordingly|Mode\s+of|Authori[sz]ed|"
    r"The\s+(?:Company|following|Board|said))\b)",
    re.I,
)
_PIN_RE = re.compile(r"\b\d{6}\b")
_ADDRESS_PART_KEYS = frozenset(
    {"city", "state", "district", "pin", "pincode", "street", "road", "locality", "building", "premises"}
)
_ROLE = (
    r"whole[\s-]*time\s+director|managing\s+director|additional\s+director|independent\s+director|"
    r"director|authorised\s+signatory|authorized\s+signatory|signatory"
)
_ROLE_TAIL_RE = re.compile(rf"[\s,(\-–]*\b(?P<role>{_ROLE})\b\s*\)?\s*$", re.I)
_PAIR_RE = re.compile(
    rf"(?:(?:mr|mrs|ms|miss|shri|smt|sri|dr)\.?\s+)?(?P<name>[A-Za-z][A-Za-z.']+(?:\s+[A-Za-z][A-Za-z.']+){{0,4}})"
    rf"\s*[,(\-–]\s*(?P<role>{_ROLE})\b",
    re.I,
)
_ENTITY_NAME_KEYS = frozenset(
    {
        "entityname",
        "companyname",
        "corporatename",
        "firmname",
        "nameofentity",
        "nameofcompany",
        "nameoftheentity",
        "nameofthecompany",
        "nameoftheorganisation",
        "nameoftheorganization",
    }
)


def _unwrap(value: Any) -> Any:
    current = value
    for _ in range(8):
        if isinstance(current, dict) and "value" in current:
            current = current.get("value")
            continue
        break
    return current


def _text(value: Any) -> str:
    raw = _unwrap(value)
    if isinstance(raw, list):
        parts = [_text(item) for item in raw]
        raw = ", ".join(part for part in parts if part)
    text = (stringify(raw) or "").strip()
    if not text or text.lower() in _BLANK:
        return ""
    return re.sub(r"\s+", " ", text).strip(" ,;:-")


def _strings(value: Any) -> Iterator[str]:
    raw = _unwrap(value)
    if isinstance(raw, dict):
        for item in raw.values():
            yield from _strings(item)
    elif isinstance(raw, list):
        for item in raw:
            yield from _strings(item)
    elif isinstance(raw, str):
        yield raw


def _is_company(text: str) -> bool:
    return bool(text and _COMPANY_RE.search(text))


def _is_bank_name(text: str) -> bool:
    return bool(text and _BANK_NAME_RE.search(text))


def _is_instruction(text: str) -> bool:
    return bool(text and _INSTRUCTION_RE.match(text.strip()))


def _clean_entity(text: str) -> str:
    text = re.sub(r"^(?:the|m/s\.?)\s+", "", _text(text), flags=re.I).strip(" ,;:-")
    if not text or _is_bank_name(text) or _is_instruction(text) or len(text.split()) > 10:
        return ""
    return text


def _entity_in_text(text: str) -> str:
    """The first company name in a sentence that is not a bank."""
    for match in _ENTITY_RE.finditer(_text(text)):
        candidate = _clean_entity(match.group(0))
        if candidate:
            return candidate
    return ""


def _first_entity(value: Any) -> str:
    for text in _strings(value):
        found = _entity_in_text(text)
        if found:
            return found
    return ""


def _clean_name(text: str) -> str:
    text = _text(text)
    text = re.sub(r"^\d{1,3}[.)]\s*", "", text)
    text = re.sub(r"^(?:for|sd\s*/?\s*-?|through)\s+", "", text, flags=re.I)
    previous_title = None
    while text and text != previous_title:
        previous_title = text
        text = re.sub(r"^(?:and|or|the|of)\s+", "", text, flags=re.I)
        text = re.sub(r"^(?:mr|mrs|ms|miss|shri|smt|sri|dr)\.?\s+", "", text, flags=re.I)
    previous = None
    while text and text != previous:
        previous = text
        text = _ROLE_TAIL_RE.sub("", text).strip(" ,;:-()")
    text = re.split(r"\b(?:s/o|d/o|w/o|c/o|son\s+of|daughter\s+of|wife\s+of)\b", text, maxsplit=1, flags=re.I)[0]
    text = text.strip(" ,;:-()")
    if not text or _is_company(text) or _is_bank_name(text) or _is_instruction(text):
        return ""
    if "boardofdirector" in compact_label(text):
        return ""
    if len(text.split()) > 8:
        return ""
    if compact_label(text) in {"director", "directors", "signatory", "board", "resolution", "company"}:
        return ""
    return text


def _trim_address(text: str) -> str:
    """Keep the whole address; stop only where the next sentence of the resolution begins."""
    text = re.sub(r"^(?:the\s+)?following\s+address\s*[:,]?\s*", "", text, flags=re.I)
    text = re.sub(r"^(?:of\s+.{0,160}?\s+)?(?:situated|located)\s+at\s+", "", text, count=1, flags=re.I)
    text = _OFFICE_STOP_RE.split(text, maxsplit=1)[0]
    match = _ADDRESS_END_RE.search(text)
    if match:
        text = text[: match.start()]
    return text.strip(" ,;:-.")


def _looks_like_address(text: str) -> bool:
    return bool(text and (_PIN_RE.search(text) or ("," in text and re.search(r"\d", text))))


def _prefer_office(current: str, incoming: str) -> str:
    """Keep the registered office that still has the building, street, city and PIN."""
    current = (current or "").strip()
    incoming = (incoming or "").strip()
    if not incoming:
        return current
    if not current:
        return incoming
    if current.lower() in incoming.lower() and len(incoming) >= len(current):
        return incoming
    if incoming.lower() in current.lower():
        return current
    # A city/PIN fragment must not discard the building and street already read.
    pin = _PIN_RE.search(incoming)
    if pin and not _PIN_RE.search(current):
        if len(incoming) > len(current) and current.lower() in incoming.lower():
            return incoming
        if pin.group(0) not in current:
            return f"{current}, {pin.group(0)}"
        return current
    if pin and len(incoming) > len(current):
        return incoming
    return current


def _accept_office(address: str) -> str:
    address = _trim_address(address)
    if _is_company(address) and _PIN_RE.search(address):
        address = _trim_address(_ENTITY_RE.sub(" ", address))
    if not address or not _looks_like_address(address) or _is_bank_name(address) or _is_instruction(address) or _is_company(address):
        return ""
    return address


def _office_from_text(text: str) -> str:
    """Registered office inside a meeting paragraph. Empty when this text does not state one."""
    body = _text(text)
    found = re.search(r"(?:registered|regd\.?)\s+office\b", body, re.I)
    if not found:
        return ""
    tail = body[found.end() :]
    best = ""
    for pattern in (
        r"\b(?:situated|located)\s+at\s+(?P<address>.+)",
        r"\bat\s+(?P<address>.+)",
        r"\s*[:,\-–]\s*(?P<address>.+)",
    ):
        match = re.search(pattern, tail, re.I | re.S)
        if not match:
            continue
        address = _accept_office(match.group("address"))
        best = _prefer_office(best, address)
    return best


def _office_value(key: str, value: Any) -> str:
    text = _text(value)
    found = _office_from_text(text)
    if found:
        return found
    if _bucket(key) != "office":
        return ""
    text = re.sub(
        r"^(?:registered\s+office|regd\.?\s*office|corporate\s+office)(?:\s+of\s+the\s+company)?(?:\s+situated)?\s*(?:at|:)?\s*",
        "",
        text,
        flags=re.I,
    )
    text = _trim_address(text)
    if _is_company(text) and _PIN_RE.search(text):
        text = _trim_address(_ENTITY_RE.sub(" ", text))
    if not text or not _looks_like_address(text) or _is_bank_name(text) or _is_instruction(text) or _is_company(text):
        return ""
    return text


def _bucket(key: str) -> str:
    """office | narrative | director | signatory | designation | name | company | ignore | skip | other."""
    compact = compact_label(key)
    if not compact:
        return "skip"
    if any(token in compact for token in ("email", "phone", "mobile", "cin", "gstin", "pannumber", "din")):
        return "skip"
    if "date" in compact:
        return "skip"
    if "bank" in compact:
        return "skip"
    if any(token in compact for token in ("modeofoperation", "operatinginstruction", "operationinstruction", "mannerofoperation")):
        return "skip"
    if compact in _ENTITY_NAME_KEYS:
        return "company"
    if "residen" in compact or "correspondence" in compact:
        return "ignore"
    if "registeredoffice" in compact or "regdoffice" in compact or compact in {"address", "officeaddress"}:
        return "office"
    if "placeofmeeting" in compact or compact in {"venue", "meetingplace"}:
        return "office"
    if any(token in compact for token in ("meeting", "introductory", "preamble", "recital", "certified")):
        return "narrative"
    if "designation" in compact or compact in {"role", "capacity"}:
        return "designation"
    if "director" in compact and "signatory" not in compact and "authoris" not in compact and "authoriz" not in compact:
        return "director"
    if any(token in compact for token in ("signatory", "authoris", "authoriz", "operator", "individual")):
        return "signatory"
    if "name" in compact:
        return "name"
    return "other"


def _designation_kind(text: str) -> str:
    """director | individual | '' . Operating instructions are not a designation."""
    if not text or _is_instruction(text):
        return ""
    compact = compact_label(text)
    if "director" in compact or compact in {"dir", "dirs", "wtd", "md"}:
        return "director"
    if any(token in compact for token in ("signatory", "authoris", "authoriz", "partner", "proprietor", "karta", "manager")):
        return "individual"
    return ""


def _row_entries(value: Any) -> list[Any]:
    raw = _unwrap(value)
    if isinstance(raw, dict):
        columns = {}
        for key, cell in raw.items():
            cells = _unwrap(cell)
            if isinstance(cells, list) and cells and not any(isinstance(_unwrap(item), (dict, list)) for item in cells):
                columns[str(key)] = cells
        if len(columns) >= 2 and max(len(cells) for cells in columns.values()) >= 1:
            width = max(len(cells) for cells in columns.values())
            return [
                {key: cells[position] for key, cells in columns.items() if position < len(cells)}
                for position in range(width)
            ]
        return [raw]
    if isinstance(raw, list):
        return list(raw)
    return []


def _is_serial_key(key: str) -> bool:
    compact = compact_label(key)
    return compact in {"srno", "sno", "slno", "serialno", "serialnumber", "no"} or compact.startswith("srno")


def _row_name_and_designation(entry: dict) -> tuple[str, str]:
    """The Name cell and the Designation cell of one table row. A serial number is not a name."""
    name = ""
    fallback = ""
    designation = ""
    for key, value in entry.items():
        if _is_serial_key(str(key)):
            continue
        kind = _bucket(str(key))
        if kind in {"skip", "ignore", "company", "office"}:
            continue
        key_compact = compact_label(str(key))
        if kind == "designation" or any(token in key_compact for token in ("designation", "status", "capacity")):
            designation = designation or _text(value)
            continue
        cell = _text(value)
        if not cell or re.fullmatch(r"\d{1,3}", cell):
            continue
        # A cell that says "Director" or "Managing Director" is the designation,
        # even when the column header itself is "Director".
        if kind != "name" and _designation_kind(cell):
            designation = designation or cell
            continue
        if kind in {"name", "signatory", "director"} and not name:
            name = cell
        elif kind == "other" and not fallback:
            fallback = cell
    chosen = name or fallback
    if chosen:
        chosen = _split_br_person_name(chosen) or chosen
    return chosen, designation


def _column_cells(value: Any) -> list[str] | None:
    """One column: a list, or a string the model joined with newlines or semicolons."""
    raw = _unwrap(value)
    if isinstance(raw, list):
        if not raw or any(isinstance(_unwrap(item), (dict, list)) for item in raw):
            return None
        cells = [_text(item) for item in raw if _text(item)]
        return cells or None
    if not isinstance(raw, str):
        return None
    lines = [line.strip(" \t|") for line in raw.replace("\r", "\n").split("\n") if line.strip()]
    if len(lines) >= 2:
        return [_text(line) for line in lines if _text(line)]
    parts = [part.strip() for part in re.split(r"\s*;\s*", raw) if part.strip()]
    if len(parts) >= 2:
        return [_text(part) for part in parts if _text(part)]
    return None


def _parallel_signatory_rows(fields: dict) -> tuple[list[tuple[str, str]], set[str]]:
    """Zip a Name column and a Designation column returned as two lists or two joined strings."""
    names: list[str] | None = None
    designations: list[str] | None = None
    name_key = ""
    designation_key = ""
    for key, payload in (fields or {}).items():
        cells = _column_cells(payload)
        if not cells:
            continue
        bucket = _bucket(str(key))
        if bucket == "designation" and designations is None:
            designations = cells
            designation_key = str(key)
        elif bucket in {"name", "signatory", "director"} and names is None:
            names = cells
            name_key = str(key)
    if not names:
        return [], set()
    used = {key for key in (name_key, designation_key) if key}
    if not designations:
        return [(name, "") for name in names], used
    if len(names) != len(designations):
        return [], set()
    return list(zip(names, designations)), used


def _split_people(text: str) -> list[str]:
    body = _text(text)
    if not body or _PAIR_RE.search(body):
        return []
    if re.search(r"\d", body):
        numbered = [part.strip() for part in re.split(r"\s*\d{1,2}[.)]\s*", body) if part.strip()]
        cleaned = [_clean_name(part) for part in numbered]
        cleaned = [part for part in cleaned if part]
        if len(cleaned) >= 2:
            return cleaned
        return [body]
    parts = [part.strip() for part in re.split(r"\s*(?:,|;|&|/|\band\b)\s*", body) if part.strip()]
    cleaned = [_clean_name(part) for part in parts]
    if len(cleaned) >= 2 and all(cleaned):
        return cleaned
    one = _clean_name(body)
    return [one] if one else []


def _find_in(rows: list, name: str, *, labeled: bool) -> int | None:
    key = normalize_name(name)
    if not key:
        return None
    hits = []
    for index, row in enumerate(rows):
        current = row.get(NAME) if labeled else row
        other = normalize_name(current or "")
        if other and (other == key or fuzz.token_sort_ratio(key, other) >= 92):
            hits.append(index)
    return hits[0] if len(hits) == 1 else None


def _add_director(directors: list[str], name: str) -> None:
    name = _clean_name(name)
    if name and _find_in(directors, name, labeled=False) is None:
        directors.append(name)


def _add_individual(rows: list[dict], name: str) -> None:
    name = _clean_name(name)
    if name and _find_in(rows, name, labeled=True) is None:
        rows.append({NAME: name})


def _place(name: str, designation: str, default: str, individuals: list[dict], directors: list[str]) -> None:
    person = _clean_name(name)
    if not person or "board" in compact_label(person):
        return
    kind = _designation_kind(designation) or default
    if not kind:
        inline = _ROLE_TAIL_RE.search(_text(name))
        kind = _designation_kind(inline.group("role")) if inline else ""
    if kind == "director":
        _add_director(directors, person)
    elif kind == "individual":
        _add_individual(individuals, person)


def _absorb_prose(text: str, individuals: list[dict], directors: list[str]) -> None:
    for match in _PAIR_RE.finditer(_text(text)):
        _place(match.group("name"), match.group("role"), "", individuals, directors)


def _is_people_header(line: str) -> bool:
    compact = compact_label(line)
    if compact in {"name", "designation", "namedesignation", "srno", "sno", "slno"}:
        return True
    return "name" in compact and "designation" in compact and len(line.split()) <= 8


def _place_people_block(value: Any, bucket: str, individuals: list[dict], directors: list[str]) -> None:
    """Every row of a signatory table, including when the model returned it as one string."""
    default = "director" if bucket == "director" else "individual" if bucket in {"signatory", "name"} else ""
    raw = _unwrap(value)
    if isinstance(raw, list):
        lines = []
        for item in raw:
            item = _unwrap(item)
            if isinstance(item, list):
                # A table row returned as its cells: name | designation | ...
                item = " | ".join(cell for cell in (_text(entry) for entry in item) if cell)
            if isinstance(item, str) and item.strip():
                lines.append(item.strip())
        text = "\n".join(lines)
    else:
        text = stringify(raw) or ""
    lines = [line.strip() for line in text.replace("\r", "\n").split("\n") if line.strip()]
    if len(lines) <= 1 and "|" not in text:
        body = _text(text)
        if _PAIR_RE.search(body):
            _absorb_prose(body, individuals, directors)
            return
        if default:
            for person in _split_people(body):
                _place(person, "", default, individuals, directors)
        return
    for line in lines:
        if _is_people_header(line):
            continue
        if "|" in line:
            cells = [cell.strip() for cell in line.split("|") if cell.strip() and not re.fullmatch(r"\d{1,3}", cell.strip())]
            if len(cells) >= 2:
                _place(cells[0], cells[1], default, individuals, directors)
                continue
        if _PAIR_RE.search(line):
            _absorb_prose(line, individuals, directors)
            continue
        role = _ROLE_TAIL_RE.search(line)
        if role and line[: role.start()].strip(" ,;|-"):
            _place(line[: role.start()], role.group("role"), default, individuals, directors)
            continue
        if default:
            _place(line, "", default, individuals, directors)


def _key_index(key: str) -> int | None:
    numbers = [int(piece) for piece in re.findall(r"\d+", str(key)) if len(piece) <= 2]
    if len(numbers) == 1 and 0 < numbers[0] < 50:
        return numbers[0]
    return None


def _complete_office(fields: dict, office: str) -> str:
    """Append city, street or PIN when the model returned them beside a short office line."""
    extra: list[str] = []
    for key, payload in (fields or {}).items():
        compact = compact_label(str(key))
        if any(token in compact for token in ("residential", "correspondence", "home", "director", "signatory", "resident")):
            continue
        if compact not in _ADDRESS_PART_KEYS and not any(compact.endswith(part) for part in _ADDRESS_PART_KEYS):
            continue
        text = _text(payload)
        if not text or _is_company(text) or _is_bank_name(text) or (office and text.lower() in office.lower()):
            continue
        extra.append(text)
    if not extra:
        return office
    joined = ", ".join(extra)
    if not office:
        return joined if _looks_like_address(joined) else ""
    return _prefer_office(office, f"{office}, {joined}")


def _split_br_person_name(text: str) -> str:
    """Director signatory names: drop trailing role text and keep the leading personal name."""
    from app.services.aoa_extraction_service import _split_person_cell, split_fused_name

    body = _clean_name(_text(text))
    if not body:
        return ""
    split_head, _ = _split_person_cell(body)
    if split_head:
        body = split_head
    elif re.search(r"\b(?:d/o|s/o|w/o|r/o)\b", body, re.I):
        fused, _rest = split_fused_name(body)
        if fused:
            body = fused
    role = _ROLE_TAIL_RE.search(body)
    if role and role.start() > 0:
        body = body[: role.start()].strip(" ,;|")
    return _clean_name(body)


def parse_br_fields(fields: dict) -> dict:
    """One page -> entity name, individuals, directors, and the registered-office address."""
    individuals: list[dict] = []
    directors: list[str] = []
    office = ""
    entity = ""
    indexed: dict[int, dict[str, str]] = {}
    _people_keys = (
        "directors_mentioned",
        "individuals",
        "Individual",
        "directors_name",
        "Directors Name",
        "authorised_signatories",
        "authorized_signatories",
        "signatories",
    )
    for list_key in _people_keys:
        payload = _unwrap((fields or {}).get(list_key))
        if isinstance(payload, list):
            for entry in payload:
                if not isinstance(entry, dict):
                    name = _split_br_person_name(_text(entry))
                    if name:
                        _place(name, "", "director", individuals, directors)
                    continue
                person, designation = _row_name_and_designation(entry)
                person = _split_br_person_name(person) or person
                _place(person, designation, "director", individuals, directors)
        elif isinstance(payload, str) and payload.strip():
            for part in re.split(r"[;\n]", payload):
                name = _split_br_person_name(part)
                if name:
                    _place(name, "", "director", individuals, directors)
    parallel, paired_keys = _parallel_signatory_rows(fields)
    for person, designation in parallel:
        if _is_people_header(person) or _is_people_header(designation):
            continue
        default = "director" if not designation else ""
        _place(person, designation, default, individuals, directors)

    for key, payload in (fields or {}).items():
        if str(key) in paired_keys:
            continue
        bucket = _bucket(str(key))
        if bucket == "skip":
            continue
        if bucket in {"company", "ignore"}:
            if bucket == "company" and not entity:
                entity = _clean_entity(_text(payload))
            continue
        if not entity:
            entity = _first_entity(payload)
        raw = _unwrap(payload)
        if bucket == "office":
            office = _prefer_office(office, _office_value(str(key), raw))
            continue
        if bucket == "narrative":
            text = _text(raw)
            office = _prefer_office(office, _office_from_text(text))
            _absorb_prose(text, individuals, directors)
            continue

        index = _key_index(str(key))
        rows = (
            [_unwrap(entry) for entry in _row_entries(payload) if isinstance(_unwrap(entry), dict)]
            if isinstance(raw, (list, dict))
            else []
        )
        if rows and bucket in {"signatory", "director", "name", "other"}:
            default = "director" if bucket == "director" else "individual" if bucket == "signatory" else ""
            for row in rows:
                person, designation = _row_name_and_designation(row)
                if bucket == "other" and not designation and not _PAIR_RE.search(person):
                    office = _prefer_office(office, _office_from_text(person))
                    _absorb_prose(person, individuals, directors)
                    continue
                _place(person, designation, default, individuals, directors)
            continue

        if bucket == "designation" and index is not None:
            indexed.setdefault(index, {})["designation"] = _text(raw)
            continue
        if index is not None and bucket in {"name", "signatory", "director"} and not isinstance(raw, (list, dict)):
            slot = indexed.setdefault(index, {})
            slot["name"] = _text(raw)
            slot["default"] = "director" if bucket == "director" else "individual"
            continue

        if bucket in {"director", "signatory", "name"}:
            _place_people_block(raw, bucket, individuals, directors)
            office = _prefer_office(office, _office_from_text(stringify(raw) or ""))
            continue

        office = _prefer_office(office, _office_from_text(stringify(raw) or ""))
        if bucket == "other":
            _absorb_prose(stringify(raw) or "", individuals, directors)

    for slot in indexed.values():
        _place(slot.get("name") or "", slot.get("designation") or "", slot.get("default") or "individual", individuals, directors)

    office = _complete_office(fields, office)
    # Names that never received a separate director designation are still the
    # directors of this resolution. BR does not keep a second Name field.
    if not directors and individuals:
        for row in individuals:
            _add_director(directors, row.get(NAME) or "")
        individuals = []
    return {"individuals": individuals, "directors": directors, "address": office, "entity": entity}


def promote_br(individuals: list[dict], directors: list[str], address: str = "", entity: str = "") -> dict:
    """Directors Name, address and entity. Name is not emitted; it repeated the directors."""
    if not directors and individuals:
        directors = [row[NAME] for row in individuals if row.get(NAME)]
    out: dict[str, str] = {}
    if entity:
        out[ENTITY] = entity
    if address:
        out[ADDRESS] = address
    if directors:
        out[DIRECTORS] = "; ".join(directors)
    return out


def br_missing_labels(
    individuals: list[dict],
    directors: list[str],
    expected: list[str],
    address: str = "",
    entity: str = "",
) -> list[str]:
    """Missing once for the whole resolution. Entity name is always checked."""
    missing = []
    for label in expected:
        if label == NAME:
            continue
        elif label == ADDRESS and not _text(address):
            missing.append(label)
        elif label == DIRECTORS and not directors:
            missing.append(label)
    if not _text(entity):
        missing.append(ENTITY)
    return missing


class BrAccumulator:
    """One board resolution across all of its pages. A repeated value adds nothing; a fuller one replaces."""

    def __init__(self) -> None:
        self.individuals: list[dict] = []
        self.directors: list[str] = []
        self.address = ""
        self.entity = ""

    def add_page(self, parsed: dict) -> dict:
        for row in parsed.get("individuals") or []:
            name = row.get(NAME) if isinstance(row, dict) else _clean_name(row)
            if name and _find_in(self.individuals, name, labeled=True) is None:
                cleaned = _clean_name(name)
                if cleaned and _find_in(self.directors, cleaned, labeled=False) is None:
                    self.individuals.append({NAME: cleaned})
        view: dict[str, str] = {}
        entity = _text(parsed.get("entity"))
        if entity and (not self.entity or (self.entity.lower() in entity.lower() and len(entity) > len(self.entity))):
            if entity != self.entity:
                view[ENTITY] = entity
            self.entity = entity

        incoming = _text(parsed.get("address"))
        chosen = _prefer_office(self.address, incoming)
        if chosen and chosen != self.address:
            view[ADDRESS] = chosen
            self.address = chosen

        fresh_directors = []
        for name in parsed.get("directors") or []:
            if _find_in(self.directors, name, labeled=False) is None:
                cleaned = _clean_name(name)
                if cleaned:
                    self.directors.append(cleaned)
                    fresh_directors.append(cleaned)
        if fresh_directors:
            view[DIRECTORS] = self.directors[0] if len(self.directors) == 1 else "; ".join(self.directors)
        return view

    def document_fields(self) -> dict:
        return promote_br(self.individuals, self.directors, self.address, self.entity)

    def missing(self, expected: list[str]) -> list[str]:
        return br_missing_labels(self.individuals, self.directors, expected, self.address, self.entity)


def _split_joined(value: Any) -> list[str]:
    text = _text(value)
    if not text:
        return []
    return [part.strip() for part in text.split(";") if part.strip()]


def people_from_labeled(fields: dict) -> tuple[list[dict], list[str], str, str]:
    """Names, directors, registered-office address and entity name from the promoted fields."""
    parsed = parse_br_fields(fields or {})
    return (
        parsed.get("individuals") or [],
        parsed.get("directors") or [],
        _text(parsed.get("address")),
        _text(parsed.get("entity")),
    )


def unify_br_fields(field_maps: list[dict], expected: list[str]) -> tuple[dict, list[str]]:
    """Several BR sections are one resolution."""
    accumulator = BrAccumulator()
    for fields in field_maps:
        individuals, directors, address, entity = people_from_labeled(fields or {})
        accumulator.add_page({"individuals": individuals, "directors": directors, "address": address, "entity": entity})
    return accumulator.document_fields(), accumulator.missing(expected)


def with_unified_br(fields: dict, labeled: dict) -> dict:
    out = {key: value for key, value in (fields or {}).items() if key not in {NAME, ADDRESS, DIRECTORS, ENTITY}}
    out.update(labeled)
    return out


_BR_HINTS = ("board resolution", "resolution", "certified true", "authorised", "authorized", "signatory")
_OTHER_DOC_HINTS = (
    "gst",
    "memorandum",
    "articles of association",
    "certificate of incorporation",
    "ubo",
    "beneficial",
    "aadhaar",
    "aadhar",
    "passport",
    "driving licence",
    "driving license",
    "pan card",
)
_MAX_BR_CONTINUATION_PAGES = 4


def _follows(anchor: list[int], extra: list[int]) -> bool:
    return bool(anchor and extra and min(extra) == max(anchor) + 1)


def consolidate_br_segments(segments: list[dict]) -> list[dict]:
    """Join BR pages that classification split, including a continuation page between them.

    Pages of any other document stay where they are. A following unknown page is joined only
    when its title reads like part of the resolution.
    """
    if not segments or not any(segment.get("rule_key") == "br" for segment in segments):
        return segments
    out: list[dict] = []
    total = len(segments)
    index = 0
    while index < total:
        segment = segments[index]
        if segment.get("rule_key") != "br":
            out.append(segment)
            index += 1
            continue
        pages = list(segment.get("page_numbers") or [])
        merged = False
        cursor = index + 1
        while cursor < total:
            nxt = segments[cursor]
            key = nxt.get("rule_key")
            if key == "br":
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
            labels = " ".join(str(item.get("label") or "").lower() for item in wedge)
            if not wedge_pages or not _follows(pages, wedge_pages) or any(hint in labels for hint in _OTHER_DOC_HINTS):
                break
            between = (
                wedge_end < total
                and segments[wedge_end].get("rule_key") == "br"
                and not segments[wedge_end].get("explicit_new_document")
            )
            reads_like_br = any(hint in labels for hint in _BR_HINTS)
            if between or (reads_like_br and len(wedge_pages) <= _MAX_BR_CONTINUATION_PAGES):
                pages.extend(wedge_pages)
                merged = True
                cursor = wedge_end
                continue
            break
        out.append({**segment, "page_numbers": sorted(set(pages))} if merged else segment)
        index = cursor
    return out
