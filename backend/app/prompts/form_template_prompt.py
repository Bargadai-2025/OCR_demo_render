"""Template-guided extraction prompt additions."""


def _onboarding_form(template: dict) -> bool:
    blob = f"{template.get('template_id') or ''} {template.get('title') or ''}".lower()
    compact = "".join(ch for ch in blob if ch.isalnum())
    return "nonindividual" in compact or "accountopening" in compact


def build_template_extraction_prompt(template: dict, page_number: int, fields: list[dict]) -> str:
    title = template.get("title") or "Known form"
    lines = [
        "",
        "KNOWN FORM TEMPLATE (pre-analysed blank layout):",
        f"Template: {title}",
        f"Page: {page_number}",
        "Extract ONLY filled customer values for these fields. Use the exact field_id as the JSON key when possible.",
        "For checkboxes/ticks, return the selected option text or Y/N.",
        "Do not copy unfilled labels or instructions.",
        "Fields on this page:",
    ]
    onboarding = _onboarding_form(template)
    for field in fields:
        req = "required" if field.get("required") else "optional"
        aliases = ", ".join(field.get("aliases") or [])
        label = field.get("label") or field.get("field_id")
        lines.append(f'- field_id="{field["field_id"]}" label="{label}" ({req}) aliases: {aliases}')
    person_fields = any(field.get("field_id") in {"first_name", "designation", "date_of_birth"} for field in fields)
    if onboarding and page_number <= 2:
        lines.extend(_entity_page_instructions(page_number))
        lines.extend(_handwriting_rules())
    elif onboarding and person_fields:
        lines.extend(_one_director_instructions())
        lines.extend(_handwriting_rules())
    elif onboarding:
        lines.append(
            "This page is part of the account opening form but it is not the entity section and not a Personal Details page. "
            "Return empty fields. Do not invent a director from terms, declarations, or the branch official's signature."
        )
    lines.append(
        'Return JSON: { "document_type": "...", "fields": { "field_id": { "value": "...", "semantic_field": "..." } } }'
    )
    return "\n".join(lines)


def _handwriting_rules() -> list[str]:
    return [
        "HANDWRITING: Prefer handwritten ink over printed labels, examples, or watermarks.",
        "Text fields (PAN, mobile, phone, email, name, address, CIN): never return Yes, No, Y, N, tick, or a checkbox option. "
        "If the box is blank or only a tick was misread, return null.",
        "Email must look like an address with @. Phone/mobile must be digits. PAN must look like AAAAA9999A.",
        "Empty or unreadable handwriting → null. Do not invent values from nearby printed text.",
    ]


def _entity_page_instructions(page_number: int) -> list[str]:
    lines = [
        "This page belongs to the entity. Do not put a director's name, PAN, Aadhaar, or personal address here.",
        "Checkboxes: return only the ticked option, not the printed list of choices.",
        "Constitution of Business is the single ticked box. The heading may read only 'Constitution' or '1) Constitution'. Return field constitution with that option's text (Proprietorship, Partnership, Pvt. Ltd. Co., Public Ltd. Co., LLP, OPC, HUF, Trust, Society, Bank, or Others with the written text). Do not return the unticked list.",
        "cin_llpin is the CIN/LLPIN No. printed beside PAN. Return the filled number even when the label says CIN/LLPIN Number.",
        "Industry Type and Nature of Business are each the single ticked option. Their headings may be numbered, such as '2) Industry Type'.",
        "mailing_address is the complete MAILING ADDRESS OF ENTITY: Address Line 1, Address Line 2, Address Line 3, Landmark, District, State, Country and PIN Code, in that order. Do not stop after the first line and do not put the email address inside it.",
        "The E-Mail Id printed inside the mailing-address block is mailing_address_email. It is not the contact email.",
        "entity_mobile and entity_email are only the Mobile Number and E-Mail Id under CONTACT DETAILS & CHANNEL REGISTRATION. Do not use the mobile or email printed inside the mailing or registered address blocks.",
        "If 'Same as mailing address' is ticked, set registered_address to Same as mailing address and do not copy the mailing lines into it. If it is not ticked, registered_address is the complete REGISTERED OFFICE ADDRESS block, every line through the PIN Code.",
    ]
    if page_number == 2:
        lines.append(
            "Mode of Operation is the ticked operating instruction (Singly, Jointly, Severally, Karta, As per Board Resolution, or As per Partnership Letter)."
        )
        lines.append(
            "Initial funding: cheque_no is the cheque number, and the account field is Account No. and Name. Do not use the bank's name as the account name."
        )
        lines.append(
            "Credit facilities: return the filled undertaking or facility only when it is actually completed."
        )
    return lines


def _one_director_instructions() -> list[str]:
    return [
        "This page is one signatory under the PERSONAL DETAILS heading. Signatory 1 is the first such page, Signatory 2 the next, and so on.",
        "Return only that one person's filled values from this page: the complete name (title, first, middle and last), designation, date of birth, PAN, OVD or Aadhaar number, current address (every line, landmark, district, state, country, PIN), mobile and email.",
        "Designation: return only what is written for this signatory. If it is blank, return null. Do not copy a designation, PAN, date of birth, address, phone or email from another signatory or from the entity page.",
        "If permanent address is ticked as the same as the current address, do not invent a second address.",
        "Do not return another person on this page, and do not reuse another signatory's values.",
        "If the page has no Personal Details heading, return empty fields.",
    ]
