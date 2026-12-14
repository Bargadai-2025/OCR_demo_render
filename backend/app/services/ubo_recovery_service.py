"""UBO / CA only: ask the model again for values it skipped for a named individual.

After every page of a UBO / CA document has been read, any individual whose PAN, DOB, address or
stake is still blank is looked up once more, page by page, by name. The answer only fills a blank
for an individual already found in the document; it never adds a person and never overwrites.
"""

from __future__ import annotations

import logging
from typing import Any

from app.services.ubo_extraction_service import (
    ADDRESS,
    DOB,
    GROUP,
    NAME,
    PAN,
    STAKE,
    UboAccumulator,
    _canonical_pan,
    _find_person,
    _pan_from_pan_cell,
    remap_ubo_fields,
    ubo_rows,
)

logger = logging.getLogger(__name__)

_WANTED = (PAN, DOB, ADDRESS, STAKE)
_ROW_KEYS = {PAN: "pan_number", DOB: "dob", ADDRESS: "address", STAKE: "stake_held"}
_MAX_LOOKUPS = 8


def _document_rows(records: list[dict]) -> UboAccumulator:
    accumulator = UboAccumulator()
    for record in records:
        remapped = remap_ubo_fields(record.get("fields") or {})
        accumulator.add_page({GROUP: remapped.get("ubo_disclosure")})
    return accumulator


def _gaps(accumulator: UboAccumulator) -> list[tuple[str, list[str]]]:
    """[(person name, [labels still blank])] for individuals that have a name."""
    out = []
    for row in accumulator.rows:
        name = (row.get(NAME) or "").strip()
        blank = [label for label in _WANTED if not row.get(label)]
        if name and blank:
            out.append((name, blank))
    return out


def lookup_prompt(gaps: list[tuple[str, list[str]]]) -> str:
    people = "\n".join(f'- "{name}": {", ".join(blank)}' for name, blank in gaps)
    return f"""
TARGETED LOOKUP (UBO / CA certificate). Read this page and answer only for the individuals below.
For each person, find the value printed for THAT exact person (same row of a table, the same
paragraph, or a list that names them) for the listed fields only:
{people}
Rules:
- Match by the person's name. Never copy a value that belongs to another person.
- PAN Number is 10 characters: 5 letters, 4 digits, 1 letter.
- Use an empty string for anything this page does not give for that person. Do not guess.
- Do not add people who are not listed.
JSON: {{ "document_type": "ubo_ca_certificate", "fields": {{ "ubo_disclosure_lookup": {{ "value": [ {{"name": "...", "pan_number": "...", "dob": "...", "address": "...", "stake_held": "..."}} ] }} }} }}
""".strip()


def _clean_answer(rows: list[dict], known: UboAccumulator) -> list[dict]:
    """Keep only values for individuals already in the document; never a PAN used by someone else."""
    accepted: list[dict] = []
    taken_pans = {(row.get(PAN) or "").upper() for row in known.rows if row.get(PAN)}
    for answer in rows:
        if not answer.get(NAME):
            continue
        # Match on the name (and DOB) only, so a PAN copied from another person cannot pick the wrong row.
        index = _find_person(known.rows, {label: value for label, value in answer.items() if label != PAN})
        if index is None:
            continue
        person = known.rows[index]
        fill: dict[str, str] = {}
        for label in _WANTED:
            value = answer.get(label)
            if not value or person.get(label):
                continue
            if label == PAN:
                pan = _pan_from_pan_cell(value) or _canonical_pan(value)
                if not pan or pan in taken_pans:
                    continue
                value = pan
            fill[label] = value
        if fill:
            if PAN in fill:
                taken_pans.add(fill[PAN])
            known.rows[index] = {**person, **fill}
            accepted.append({NAME: person[NAME], **fill})
    return accepted


def recover_missing_ubo_fields(records: list[dict], images: list[dict], extract_image: Any) -> list[dict]:
    """Return `records` with recovered values added as an extra `ubo_disclosure_recovery` group.

    `extract_image(path, prompt_suffix=...)` is the model call; `images` are the pages' images in
    the same order as `records`.
    """
    known = _document_rows(records)
    gaps = _gaps(known)
    if not gaps:
        return records

    out = [dict(record) for record in records]
    lookups = 0
    for position, image in enumerate(images[: len(out)]):
        gaps = _gaps(known)
        if not gaps or lookups >= _MAX_LOOKUPS:
            break
        lookups += 1
        try:
            extracted = extract_image(image["path"], source_filename=None, prompt_suffix=lookup_prompt(gaps))
        except Exception as exc:  # recovery is best effort; the first reading stands
            logger.warning("ubo lookup failed page=%s error=%s", image.get("page"), exc)
            continue
        answer_fields = remap_ubo_fields((extracted or {}).get("fields") or {})
        answer = ubo_rows(answer_fields.get("ubo_disclosure"))
        accepted = _clean_answer(answer, known)
        if not accepted:
            continue
        fields = dict(out[position].get("fields") or {})
        fields["ubo_disclosure_recovery"] = {
            "value": [
                {
                    "name": row[NAME],
                    **{_ROW_KEYS[label]: value for label, value in row.items() if label in _ROW_KEYS},
                }
                for row in accepted
            ]
        }
        out[position]["fields"] = fields
        logger.info("ubo lookup page=%s recovered=%s", image.get("page"), [sorted(set(row) - {NAME}) for row in accepted])
    return out
