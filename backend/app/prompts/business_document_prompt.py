"""Targeted extraction prompts for business attachments (GST, COI, MOA, …)."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

_SPECS_PATH = Path(__file__).resolve().parent.parent / "data" / "business_document_fields.json"


@lru_cache(maxsize=1)
def load_business_field_specs() -> dict:
    with _SPECS_PATH.open(encoding="utf-8") as handle:
        return json.load(handle)


def business_rule_keys() -> frozenset[str]:
    return frozenset(load_business_field_specs().keys())


def build_business_extraction_prompt(
    rule_key: str,
    page_number: int,
    *,
    page_index_in_document: int = 1,
    pages_in_document: int = 1,
) -> str | None:
    spec = load_business_field_specs().get(rule_key)
    if not spec:
        return None
    title = spec.get("title") or rule_key
    is_first = page_index_in_document == 1
    is_last = page_index_in_document == pages_in_document

    lines = [
        "",
        f"BUSINESS DOCUMENT PROFILE: {title}",
        f"Packet page: {page_number} (page {page_index_in_document} of {pages_in_document} in this document)",
        "Extract ONLY the following customer/business values visible on this page.",
        "Use the JSON keys exactly as listed. Use null or omit keys not on this page.",
        "Do not extract boilerplate, instructions, or unfilled labels.",
        "Return ONLY the fields listed below. Do not add extra keys, tables, or full-page text.",
    ]

    for note in spec.get("extraction_notes") or []:
        lines.append(f"- {note}")

    lines.extend(
        _page_focus_lines(
            rule_key,
            is_first,
            is_last,
            pages_in_document,
            page_index_in_document=page_index_in_document,
        )
    )
    lines.append("")
    lines.append('Scalar fields (under fields as { "key": { "value": "..." } }):')

    scalar_keys = _scalar_keys_for_page(rule_key, is_first, is_last, page_index_in_document=page_index_in_document)
    for item in spec.get("scalar_fields") or []:
        if scalar_keys is not None and item["key"] not in scalar_keys:
            continue
        lines.append(f'- "{item["key"]}" — "{item["label"]}"')

    group_keys = _group_keys_for_page(
        rule_key,
        is_first,
        is_last,
        page_index_in_document=page_index_in_document,
        pages_in_document=pages_in_document,
    )
    for group in spec.get("repeating_groups") or []:
        if group_keys is not None and group["key"] not in group_keys:
            continue
        lines.append("")
        lines.append(f'Table/group "{group["key"]}" → output label "{group["label"]}":')
        lines.append(f'  "{group["key"]}": {{ "value": [ {{...}}, ... ] }}')
        for item in group.get("item_fields") or []:
            lines.append(f'  - "{item["key"]}": "{item["label"]}"')

    if group_keys == [] and scalar_keys == []:
        lines.append("")
        lines.append("No targeted fields on this page — return { \"document_type\": \"...\", \"fields\": {} }.")

    hint = spec.get("document_type_hint") or rule_key
    lines.extend(
        [
            "",
            f'Set document_type to "{hint}" when appropriate.',
            'Return JSON: { "document_type": "...", "fields": { ... } }',
        ]
    )
    return "\n".join(lines)


def _scalar_keys_for_page(
    rule_key: str,
    is_first: bool,
    is_last: bool,
    *,
    page_index_in_document: int = 1,
) -> list[str] | None:
    if rule_key in {"moa", "gst"}:
        return None
    if rule_key == "aoa":
        # The company name is printed on the title page (first pages) only.
        return ["company_name"] if page_index_in_document <= 2 else []
    return None


def _group_keys_for_page(
    rule_key: str,
    is_first: bool,
    is_last: bool,
    *,
    page_index_in_document: int = 1,
    pages_in_document: int = 1,
) -> list[str] | None:
    if rule_key in {"moa", "gst"}:
        return None
    if rule_key == "aoa":
        return ["subscriber_details"]
    return None


def _page_focus_lines(
    rule_key: str,
    is_first: bool,
    is_last: bool,
    pages_in_document: int,
    *,
    page_index_in_document: int = 1,
) -> list[str]:
    lines = ["", "Page focus:"]
    if rule_key == "moa":
        lines.append("- Extract entity Name, Objects pursued, and Subscriber Details whenever visible on THIS image.")
        lines.append(
            "- Entity Name (key name) is the company name: read the labelled 'Name of the Company' field on page 1 (or the name clause 'The name of the company is ...'). It is never a subscriber, director, witness or father's name. Do not put a Subscriber Details name in it."
        )
        lines.append("- A later MOA page may be only the Subscriber Details table. Read that whole table. Do not skip it because it is not the first page.")
        lines.append("- In that table, name is the director name before D/o, S/o, or W/o. address starts at that marker and includes the father's name and the residence after R/o. din_pan_passport is the DIN, PAN, or passport in that same row.")
        lines.append("- Ignore 'Signed Before Me' / witness / notary blocks for director rows.")
    elif rule_key == "aoa":
        if page_index_in_document <= 2:
            lines.append(
                "- company_name: the company named in the title ('Articles of Association of ... Private Limited') or the 'Name of the Company' field, when printed on THIS page. It is never a director or subscriber name. Use null when this page does not print it."
            )
        lines.append(
            "- This page is part of the AOA. Director Name, Address, and DIN/ PAN/ Passport No. may appear on any page, including continuation pages."
        )
        lines.append(
            "- Extract every Subscriber Details row visible on THIS page. Do not skip a page because of its position."
        )
        lines.append(
            "- In the name column the text runs: director name, then D/o or S/o or W/o, then the father's or husband's name, then R/o, then the full address. name is only the director name before D/o, S/o, or W/o. address starts at D/o, S/o, or W/o and includes the father's name and the whole residence. Do not use the father's name as the director name."
        )
        lines.append(
            "- din_pan_passport is the DIN, PAN, or passport in that same row's DIN/PAN/Passport column. One number for that director. Do not leave it out and do not put every number on one row."
        )
        lines.append(
            "- If this page has no director table, return empty fields. Ignore article clauses, definitions, share capital, description, occupation, shares, signature, and the Signed Before Me table."
        )
    elif rule_key == "coi":
        lines.append(
            "- Extract Name, Date of Incorporation (words or digits), PAN / Permanent Account Number, "
            "CIN, and TAN / Tax Deduction and Collection Account Number when printed on THIS page."
        )
        lines.append("- Do not skip a field because this is not the first page of the certificate.")
        lines.append("- PAN and TAN are different numbers. Use null when a label is not visible.")
    elif rule_key == "ubo_ca":
        lines.append(
            "- Find every individual (beneficial owner / UBO / director / shareholder) listed on THIS page, in any table or paragraph, whatever the table is called."
        )
        lines.append(
            "- One ubo_disclosure row per individual with separate keys: name, stake_held (ownership %), address, dob, pan_number."
        )
        lines.append(
            "- Identify columns by meaning, not by exact heading. Do not merge values into one cell; split name, PAN, DOB, percentage and address."
        )
        lines.append(
            "- Use each individual's OWN address, DOB, PAN and percentage. Never copy one person's value to another. Use null when not printed."
        )
        lines.append(
            "- The company/entity name goes in name and the company/entity address goes in entity_address only, never in an individual's row."
        )
    elif rule_key == "br":
        lines.append("- Read this page in full: the introductory paragraphs and any table.")
        lines.append(
            "- entity_name is the company name that passes the resolution (e.g. 'Board of Directors of ... Private Limited'), not a bank."
        )
        lines.append(
            "- address is the complete registered office from the introductory meeting paragraph, whether it is written 'situated at', 'located at', or 'Registered Office:'. Copy the building, street, city and PIN code. Do not stop at a comma, at 'No.', or after the city. It is not a person's home and not the bank."
        )
        lines.append(
            "- The authorised-signatories table has a Name column and a Designation column. Return every director as their own object in directors_mentioned. Match each name to the designation in that same row. Do not join every person into one line, do not return only the first person, and do not repeat those names in a separate Name field."
        )
        lines.append(
            "- Do not return the company name, the bank name, or operating instructions (singly, jointly, either or survivor) as a person."
        )
    elif rule_key == "gst":
        lines.append(
            "- Extract Registration Number, Legal Name, Trade Name, Constitution of Business, Address, "
            "GSTIN (Goods and Services Tax Identification Number) and TAN (Tax Deduction Account Number, key tan) whenever visible on THIS page."
        )
        lines.append(
            "- address is only the address lines. Do not append email, phone, GSTIN, PAN, TAN or dates to it. tan is its own value: four letters, five digits, one letter; it is not the PAN."
        )
        lines.append(
            "- The business address may be labelled Address, Address of Principal Place of Business, Principal Place of Business, or an equivalent heading. Put every printed line of that address into the address string: building, street, city, district, state and PIN code. Do not return only the first line or only the city. Do not use an additional place of business."
        )
        lines.append("- Managing Directors table: Name, Status/Designation, Resident of State — extract on any page where the table appears.")
        lines.append("- Do not skip fields because of page position; continuation pages may hold certificate rows or the directors table.")
    return lines
