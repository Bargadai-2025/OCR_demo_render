"""Map onboarding-form pages 1–6 onto one entity and every director on those pages.

Uses fields the form extraction already returned. Does not read other documents
and does not invent values. Directors are discovered from the page, not from a
fixed count. Each person's name, PAN and address stay on that person only.
"""

from __future__ import annotations

import re

from app.services.field_mapping_service import unpack_extracted_field
from app.services.normalization_service import canonicalize_pan, compact_label, stringify

FORM_PAGE_MIN = 1
FORM_PAGE_MAX = 6

# Entity block, extracted once from pages 1–6.
ENTITY_LABELS = (
    "Name",
    "Date of Incorporation",
    "CIN",
    "PAN Number",
    "Mailing Address",
    "Registered Address",
    "Constitution of Business",
    "Industry Type",
    "Nature of Business",
    "Phone Number",
    "Email ID",
    "Cheque Number",
    "Account Number/Name",
    "Mode of Operation",
    "Undertaking (If <5 Crs)",
)

# Labels the individual column asks for from the people named on the form.
INDIVIDUAL_LABELS = (
    "Name",
    "Designation",
    "DOB",
    "Address",
    "Phone Number",
    "PAN Number",
    "Email",
)

_EXCLUDED_PERSON_FIELDS = frozenset(
    {
        "Aadhaar Number",
        "Father / Spouse / Guardian Name",
    }
)

_BLANK = frozenset({"", "-", "--", "—", "–", "n/a", "na", "null", "none", "nil", "notavailable", "notapplicable"})

# Template field ids and OCR labels that belong to the entity, not a signatory.
_ENTITY_KEYS = {
    "entityname": "Name",
    "nameofentity": "Name",
    "nameoftheentity": "Name",
    "companyname": "Name",
    "nameofthecompany": "Name",
    "nameofthefirm": "Name",
    "cinllpin": "CIN",
    "cinllpinno": "CIN",
    "cinno": "CIN",
    "cin": "CIN",
    "llpin": "CIN",
    "entitypan": "PAN Number",
    "panofentity": "PAN Number",
    "entitypannumber": "PAN Number",
    "mailingaddress": "Mailing Address",
    "mailingaddressofentity": "Mailing Address",
    "registeredaddress": "Registered Address",
    "registeredofficeaddress": "Registered Address",
    "registeredofficeaddressofentity": "Registered Address",
    "constitution": "Constitution of Business",
    "constitutionofbusiness": "Constitution of Business",
    "industrytype": "Industry Type",
    "natureofbusiness": "Nature of Business",
    "entitymobile": "Phone Number",
    "entitymobilenumber": "Phone Number",
    "entityphone": "Phone Number",
    "entityphonenumber": "Phone Number",
    "contactmobile": "Phone Number",
    "contactphone": "Phone Number",
    "entityemail": "Email ID",
    "entityemailid": "Email ID",
    "contactemail": "Email ID",
    "contactemailid": "Email ID",
    "chequeno": "Cheque Number",
    "chequenumber": "Cheque Number",
    "modeofoperation": "Mode of Operation",
    "dateofincorporation": "Date of Incorporation",
    "incorporationdate": "Date of Incorporation",
    "gstin": "GSTIN Number",
    "gstinnumber": "GSTIN Number",
    "undertaking": "Undertaking (If <5 Crs)",
    "undertakingif5crs": "Undertaking (If <5 Crs)",
    "accountnumber": "Account Number/Name",
    "accountname": "Account Number/Name",
    "accountnumbername": "Account Number/Name",
    "accountnoname": "Account Number/Name",
    "accountnoandname": "Account Number/Name",
}

# Printed checkbox lists. A value that contains several of these was not a selection.
_CONSTITUTION_OPTIONS = (
    "proprietorship",
    "partnership",
    "pvtltd",
    "publicltd",
    "llp",
    "opc",
    "huf",
    "trust",
    "societ",
    "bank",
    "selfhelp",
    "unincorporated",
)
_INDUSTRY_OPTIONS = (
    "automobile",
    "petrolpump",
    "contractor",
    "consultancy",
    "education",
    "nbfc",
    "jewellery",
    "broking",
    "restaurant",
    "transportation",
    "itsoftware",
    "construction",
    "textile",
    "pharmaceutical",
    "realestate",
)
_NATURE_OPTIONS = ("manufacturing", "serviceprovider", "stockbroker", "realestate", "trading", "jewellery")
_ADDRESS_BITS = ("addressline1", "addressline2", "addressline3", "landmark", "district", "city", "state", "country", "pincode", "pin", "tel", "telephone")

# A printed item number, e.g. "1) Constitution" or "2) Industry Type".
_ENUMERATOR_PREFIX = re.compile(r"^\d{1,2}(?=[a-z])")
_TICK_WORDS = frozenset({"y", "yes", "true", "x", "tick", "ticked", "checked", "1", "v", "✓", "✔", "√", "☑"})
_UNTICKED_WORDS = frozenset({"n", "no", "false", "0", "unchecked", "-"})
_ADDRESS_RANK = {"line1": 1, "line2": 2, "line3": 3, "landmark": 4, "district": 5, "city": 6, "state": 7, "country": 8, "pin": 9}
_LOOSE_ADDRESS = {
    "addressline1": "line1",
    "address1": "line1",
    "line1": "line1",
    "addressline2": "line2",
    "address2": "line2",
    "line2": "line2",
    "addressline3": "line3",
    "address3": "line3",
    "line3": "line3",
    "landmark": "landmark",
    "district": "district",
    "city": "city",
    "state": "state",
    "country": "country",
    "pincode": "pin",
    "pin": "pin",
    "postalcode": "pin",
    "zipcode": "pin",
}
# Printed Constitution boxes. A box can come back as its own key.
_CONSTITUTION_TICK_KEYS = {
    "proprietorship": "Proprietorship",
    "partnership": "Partnership",
    "pvtltd": "Pvt. Ltd. Co.",
    "pvtltdco": "Pvt. Ltd. Co.",
    "pvtltdcompany": "Pvt. Ltd. Co.",
    "privatelimited": "Pvt. Ltd. Co.",
    "publicltd": "Public Ltd. Co.",
    "publicltdco": "Public Ltd. Co.",
    "publiclimited": "Public Ltd. Co.",
    "llp": "LLP",
    "opc": "OPC",
    "huf": "HUF",
    "trust": "Trust",
    "society": "Society",
    "societies": "Societies",
    "bank": "Bank",
    "selfhelpgroup": "Self - Help Group",
    "unincorporatedassociation": "Unincorporated Association",
    "associationaopincluded": "Association",
    "clubs": "Clubs",
    "governmentbody": "Government Body",
    "foreignbody": "Foreign Body",
    "universityinstitute": "University/Institute",
    "others": "Others",
}
_CHANNEL_NOISE = ("mobilebanking", "internetbanking", "smsalert", "emailstatement", "chequebook", "debitcard")
_PERSON_PAGE_KEYS = frozenset(
    {
        "firstname",
        "lastname",
        "title",
        "designation",
        "dateofbirth",
        "dob",
        "ovdno",
        "aadhaar",
        "aadhaarnumber",
        "pan",
        "panno",
        "pannumber",
        "currentaddress",
        "currentcommunicationaddress",
        "name",
        "middlename",
        "communicationaddress",
        "permanentaddress",
    }
)


def _label_key(compact: str) -> str:
    """Drop a printed item number so '1constitution' is read as 'constitution'."""
    return _ENUMERATOR_PREFIX.sub("", compact)


def _flag(value) -> str:
    text = str(value or "").strip().strip(".").lower()
    if text in _UNTICKED_WORDS or text == "":
        return "no"
    if text in _TICK_WORDS:
        return "yes"
    return "text"


def _cin_label(compact: str) -> bool:
    if "llpin" in compact or "corporateidentity" in compact or "corporateidentification" in compact:
        return True
    if compact in {"cin", "cinno", "cinnumber"}:
        return True
    return compact.startswith("cin") and not compact.startswith("cinema")


def _email_label(compact: str) -> bool:
    if any(noise in compact for noise in _CHANNEL_NOISE):
        return False
    return "email" in compact or compact.endswith("mailid")


def _phone_label(compact: str) -> bool:
    if any(noise in compact for noise in _CHANNEL_NOISE):
        return False
    if "telephone" in compact or compact in {"tel", "mobile", "mobilenumber", "phone", "phonenumber", "entitymobile"}:
        return True
    return compact.endswith("mobilenumber") or compact.endswith("phonenumber")


def _section_of(compact: str) -> str | None:
    if "contactdetail" in compact or "channelregistration" in compact or compact in {"entitymobile", "entityemail"}:
        return "contact"
    if "registered" in compact:
        return "registered"
    if "mailing" in compact:
        return "mailing"
    if "constitution" in compact or "industrytype" in compact or "natureofbusiness" in compact:
        return "business"
    return None


def _loose_address_piece(compact: str) -> str | None:
    if any(word in compact for word in ("father", "spouse", "guardian", "email", "mobile", "phone", "tel")):
        return None
    if compact in _LOOSE_ADDRESS:
        return _LOOSE_ADDRESS[compact]
    for token, piece in (
        ("addressline1", "line1"),
        ("addressline2", "line2"),
        ("addressline3", "line3"),
        ("pincode", "pin"),
        ("landmark", "landmark"),
        ("district", "district"),
    ):
        if compact.endswith(token):
            return piece
    return None


_EMAIL_IN_TEXT = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_CONTACT_SEGMENT = re.compile(
    r"(?i)\b(?:e-?\s?mail(?:\s*(?:id|address))?|mobile(?:\s*(?:no\.?|number))?|phone(?:\s*(?:no\.?|number))?"
    r"|tel(?:ephone)?(?:\s*(?:no\.?|number))?)\b\s*[:\-]?\s*"
    r"(?:[\w.+-]+@[\w-]+(?:\.[\w-]+)+|\+?\d[\d\s().-]{6,}\d)?"
)


def _address_without_contacts(value: str) -> tuple[str, list[str]]:
    """An address holds address lines only. An email or phone that rode along is split off.

    Returns the cleaned address and the emails that were found in it, so the email can be kept
    on its own field instead of being lost or shown as part of the address.
    """
    text = value or ""
    emails = _EMAIL_IN_TEXT.findall(text)
    cleaned = _CONTACT_SEGMENT.sub(" ", text)
    cleaned = _EMAIL_IN_TEXT.sub(" ", cleaned)
    cleaned = re.sub(r"[ \t]+", " ", cleaned)
    cleaned = re.sub(r"(?:\s*,\s*){2,}", ", ", cleaned)
    cleaned = re.sub(r"^[\s,;:()\-]+|[\s,;:(\-]+$", "", cleaned)
    return cleaned.strip(), emails


def _add_part(bucket: list[tuple[int, str]], rank: int, value: str) -> None:
    text, _emails = _address_without_contacts(value or "")
    text = text.strip(" ,")
    if not text or _flag(text) != "text":
        return
    if any(existing.lower() == text.lower() for _rank, existing in bucket):
        return
    bucket.append((rank, text))


def _part_texts(bucket: list[tuple[int, str]]) -> list[str]:
    return [text for _rank, text in sorted(bucket, key=lambda item: item[0])]


def _constitution_option(compact: str) -> str:
    return _CONSTITUTION_TICK_KEYS.get(compact, "")


def _constitution_from_ticks(fields: dict) -> str:
    """The one ticked Constitution box, when each printed box comes back as its own key."""
    ticked: list[str] = []
    for key, raw in (fields or {}).items():
        labels = [str(key)]
        if isinstance(raw, dict) and raw.get("original_label"):
            labels.append(str(raw["original_label"]))
        printed = ""
        for label in labels:
            printed = _constitution_option(_label_key(compact_label(label)))
            if printed:
                break
        if not printed:
            continue
        value = raw.get("value") if isinstance(raw, dict) else raw
        marker = _flag(stringify(value))
        if marker == "no":
            continue
        chosen = stringify(value) if marker == "text" and printed == "Others" else printed
        if chosen and chosen not in ticked:
            ticked.append(chosen)
    return ticked[0] if len(ticked) == 1 else ""


def _option_dump(value: str, options: tuple[str, ...]) -> bool:
    compact = compact_label(value)
    return len([option for option in options if option in compact]) > 2

_PERSON_KEYS = {
    "designation": "Designation",
    "dateofbirth": "DOB",
    "dob": "DOB",
    "currentaddress": "Address",
    "currentcommunicationaddress": "Address",
    "communicationaddress": "Address",
}

_NAME_PARTS = {
    "title": "title",
    "firstname": "first",
    "middlename": "middle",
    "lastname": "last",
}

_STRONG_PERSON = frozenset({"firstname", "lastname", "designation", "dateofbirth", "currentaddress", "currentcommunicationaddress"})
_STRONG_ENTITY = frozenset(
    {
        "entityname",
        "nameofentity",
        "cinllpin",
        "cin",
        "mailingaddress",
        "mailingaddressofentity",
        "registeredaddress",
        "registeredofficeaddressofentity",
        "constitution",
        "industrytype",
        "natureofbusiness",
    }
)

# Entity-page fields that must not be reused as a person's name, date or address.
_READABLE = {
    "accountopeningdate": "Account opening date",
    "branchnamecode": "Branch Name & Code",
    "typeofaccount": "Type of Account",
    "productscheme": "Product/Scheme Name & Code",
    "ckycno": "CKYC No.",
    "registrationno": "Registration",
    "exportimport": "Whether involved in Export / Import",
    "sourceoffunds": "Source of funds",
    "chequebookrequired": "Cheque Book Required",
    "debitcard": "Debit Card",
    "initialfundingamount": "Amount",
    "modeofpayment": "Mode of Payment",
    "bankname": "Bank Name",
    "fdamount": "Deposit Amount",
    "fdperiod": "Period",
    "gender": "Gender",
    "nationality": "Nationality",
}

_NOT_A_PERSON = frozenset(
    {
        "accountopeningdate",
        "branchnamecode",
        "typeofaccount",
        "productscheme",
        "ckycno",
        "registrationno",
        "exportimport",
        "sourceoffunds",
        "chequebookrequired",
        "debitcard",
        "initialfundingamount",
        "modeofpayment",
        "bankname",
        "fdamount",
        "fdperiod",
        "amount",
        "period",
    }
)


def map_onboarding_form(form_doc: dict | None, page_numbers: list[int] | None = None) -> dict:
    allowed = {page for page in (page_numbers or []) if isinstance(page, int)}
    pages_out: list[dict] = []
    entity: dict[str, str] = {}
    address_parts = {"mailing": [], "registered": []}
    people: list[dict[str, str]] = []

    for page in _form_pages(form_doc, allowed):
        items = _page_items(page)
        role = _page_role(page, items)
        if role == "skip":
            pages_out.append({"page": page.get("page"), "fields": {}})
            continue
        page_entity, extras, flats, parts = _collect(page, role)
        if role == "entity":
            _apply_addresses(page_entity, parts)
            for label, value in page_entity.items():
                _keep(entity, label, value)
            for side in ("mailing", "registered"):
                for piece in parts.get(side) or []:
                    if piece not in address_parts[side]:
                        address_parts[side].append(piece)
            flats = []
        elif flats:
            for flat in flats:
                _finalize_individual(flat, entity)
                _scrub_entity_address(flat, entity)
            people.extend(flats)
        pages_out.append({"page": page.get("page"), "fields": _display(page_entity, extras, flats, role)})

    _apply_addresses(entity, address_parts)
    _promote_entity_pan(form_doc, entity)
    if not entity.get("Registered Address") and entity.get("Mailing Address"):
        entity["Registered Address"] = entity["Mailing Address"]
    _keep_selected_choice(entity, "Constitution of Business", _CONSTITUTION_OPTIONS)
    _keep_selected_choice(entity, "Industry Type", _INDUSTRY_OPTIONS)
    _keep_selected_choice(entity, "Nature of Business", _NATURE_OPTIONS)
    # One personal-details page is one director. Pages are not merged, so one director cannot take another's values.
    individuals = [person for person in (_groups(flat) for flat in people if _person_present(flat)) if person]
    for person in individuals:
        _scrub_grouped_person(person, entity)
    missing = [label for label in ENTITY_LABELS if label not in entity]
    return {
        "entity": entity,
        "individuals": individuals,
        "missing_entity": missing,
        "pages": pages_out,
    }


def _collect(page: dict, kind: str) -> tuple[dict[str, str], dict[str, str], list[dict[str, str]], dict[str, list[str]]]:
    buckets: dict[int, dict[str, str]] = {}
    parts: dict[int, dict[str, str]] = {}
    permanent: dict[int, str] = {}
    current_bits: dict[int, list[str]] = {}
    entity: dict[str, str] = {}
    extras: dict[str, str] = {}
    address_parts: dict[str, list[tuple[int, str]]] = {"mailing": [], "registered": []}
    emails: list[tuple[str, str]] = []
    phones: list[tuple[str, str]] = []
    one_person = kind == "person"
    section = "open"
    address_section = "mailing"
    saw_mailing_line = False
    if kind == "entity":
        picked = _constitution_from_ticks(page.get("fields") or {})
        if picked and not _option_dump(picked, _CONSTITUTION_OPTIONS):
            _keep(entity, "Constitution of Business", picked)

    def keep_full_address(side: str, value: str) -> None:
        """Whole-address field. Email/phone text inside it is split off, never kept as address."""
        cleaned, found = _address_without_contacts(value)
        for email in found:
            emails.append((side, email))
        if cleaned:
            _keep(entity, "Mailing Address" if side == "mailing" else "Registered Address", cleaned)

    def absorb(slot: int | None, key: str, value: str, person_page: bool) -> None:
        compact = _label_key(compact_label(key))
        if one_person:
            slot = None
        if person_page and (
            _entity_address_component(compact)
            or ("mailing" in compact and "entity" in compact)
            or ("registered" in compact and ("office" in compact or "entity" in compact))
            or compact in {"mailingaddress", "mailingaddressofentity", "registeredaddress", "registeredofficeaddressofentity"}
        ):
            return
        component = _entity_address_component(compact)
        if component and kind == "entity":
            side, piece = component
            if piece == "full":
                keep_full_address(side, value)
            elif piece == "email":
                emails.append((side, value))
            elif piece:
                _add_part(address_parts[side], _ADDRESS_RANK.get(piece, 50), value)
            return
        bit = _person_address_bit(compact) if person_page else None
        if bit == "current":
            current_bits.setdefault(1, [])
            if value not in current_bits[1]:
                current_bits[1].append(value)
            return
        if bit == "permanent":
            permanent[1] = _compose_address(permanent.get(1, ""), [value])
            return
        if compact in _NOT_A_PERSON or compact in {"date"}:
            if slot is None:
                extras[key] = value
            return
        target = _route(compact, "person" if person_page else kind)
        if target is None:
            if slot is None:
                extras[key] = value
            return
        side, label = target
        if side == "entity":
            if kind == "entity":
                if label == "Constitution of Business" and (_flag(value) != "text" or _option_dump(value, _CONSTITUTION_OPTIONS)):
                    return
                if label == "Email ID" and not _looks_like_email(value):
                    return
                if label == "Phone Number" and not _looks_like_phone(value):
                    return
                if label == "PAN Number":
                    _keep_pan(entity, label, value)
                else:
                    _keep(entity, label, value)
            return
        person_slot = 1 if one_person else (slot or 1)
        if side == "part":
            parts.setdefault(person_slot, {})[label] = value
        elif side == "permanent":
            permanent[person_slot] = value
        elif label == "PAN Number":
            _keep_pan(buckets.setdefault(person_slot, {}), label, value)
        else:
            _keep(buckets.setdefault(person_slot, {}), label, value)

    for key, value in _page_items(page):
        raw_compact = _label_key(compact_label(key))
        slot, base = (None, key) if one_person else _person_slot(raw_compact)
        use_key = base if slot is not None else key
        compact = _label_key(compact_label(use_key))
        found = _section_of(compact)
        if found:
            section = found
            if found in {"mailing", "registered"}:
                address_section = found
        if kind == "entity" and (_constitution_option(compact) or "constitution" in compact):
            if "constitution" in compact and _flag(value) == "text" and not _option_dump(value, _CONSTITUTION_OPTIONS):
                _keep(entity, "Constitution of Business", value)
            continue
        if kind == "entity" and _cin_label(compact):
            if any(ch.isdigit() for ch in value):
                _keep(entity, "CIN", value)
            continue
        if kind == "entity" and ("sameasmailing" in compact or compact in {"sameasabove"}):
            if _flag(value) != "no":
                # Marker only — _apply_addresses copies the real mailing address into both fields.
                entity["Registered Address"] = "Same as mailing address"
            continue
        contact_section = "contact" if compact in {"entitymobile", "entityemail", "entityemailid", "entityphone", "entityphonenumber", "entitymobilenumber"} or "contactdetail" in compact or "channelregistration" in compact else section
        if "mailing" in compact:
            contact_section = "mailing"
        if kind == "entity" and _email_label(compact):
            if _looks_like_email(value):
                emails.append((contact_section, value))
            continue
        if kind == "entity" and _phone_label(compact):
            if _looks_like_phone(value):
                phones.append(("mailing" if compact in {"tel", "telephone"} and contact_section == "open" else contact_section, value))
            continue
        piece = None if kind != "entity" else _loose_address_piece(compact)
        component = _entity_address_component(compact) if kind == "entity" else None
        if component and component[1] == "email":
            emails.append((component[0], value))
            continue
        if component and component[1] == "full":
            keep_full_address(component[0], value)
            address_section = component[0]
            continue
        if component and component[1] not in {"full", "email"}:
            piece = component[1]
            address_section = component[0]
        if piece:
            side = address_section if address_section in {"mailing", "registered"} else "mailing"
            if piece == "line1" and side == "mailing" and (saw_mailing_line or entity.get("Mailing Address")):
                side = "registered"
                address_section = "registered"
            elif piece == "line1" and side == "mailing":
                saw_mailing_line = True
            _add_part(address_parts[side], _ADDRESS_RANK.get(piece, 50), value)
            continue
        absorb(slot, use_key, value, one_person)

    if kind == "entity":
        _assign_entity_contacts(entity, emails, phones)

    flats: list[dict[str, str]] = []
    for slot in sorted(set(buckets) | set(parts) | set(permanent) | set(current_bits)):
        person = dict(buckets.get(slot) or {})
        joined = _join_name(parts.get(slot) or {})
        if joined:
            current = person.get("Name") or ""
            if not current or len(joined) > len(current):
                person["Name"] = joined
        if current_bits.get(slot):
            person["Address"] = _compose_address(person.get("Address", ""), current_bits[slot])
        if permanent.get(slot) and not person.get("Address"):
            person["Address"] = permanent[slot]
        elif permanent.get(slot):
            person["Permanent Address"] = permanent[slot]
        if _person_present(person):
            flats.append(person)
    if one_person and len(flats) > 1:
        flats = _merge_linked_people(flats)
    if one_person:
        listed = []
        for entry in _listed_people(page):
            _ignored_entity, _ignored_extras, found, _ignored_parts = _collect({"fields": entry}, "person")
            listed.extend(found)
        flats = _attach_same_director(flats, listed)
    ordered = {side: _part_texts(address_parts[side]) for side in ("mailing", "registered")}
    return entity, extras, flats, ordered


def _person_slot(compact: str) -> tuple[int | None, str]:
    """Split director 2 / first_name_2 style keys. Unnumbered keys stay on the page's own person."""
    prefixed = re.match(r"^(?:director|signatory|partner|individual|person)(\d+)(.+)$", compact)
    if prefixed and _personal_base(prefixed.group(2)):
        return int(prefixed.group(1)), prefixed.group(2)
    trailing = re.match(r"^(.+?)(\d+)$", compact)
    if trailing and int(trailing.group(2)) >= 2 and _personal_base(trailing.group(1)):
        return int(trailing.group(2)), trailing.group(1)
    return None, compact


def _personal_base(compact: str) -> bool:
    if compact in _NAME_PARTS or compact in _PERSON_KEYS:
        return True
    if compact in {"pan", "panno", "pannumber", "email", "emailid", "mobile", "mobilenumber", "phone", "phonenumber", "address", "name"}:
        return True
    return _person_from_role_label(compact) is not None


def _listed_people(page: dict) -> list[dict]:
    raw = page.get("individuals")
    if isinstance(raw, dict):
        raw = list(raw.values())
    if not isinstance(raw, list):
        return []
    people = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        fields = item.get("fields")
        people.append(fields if isinstance(fields, dict) else item)
    return people


def _display(entity_page: dict[str, str], extras: dict[str, str], flats: list[dict[str, str]], kind: str) -> dict:
    shown: dict = {}
    if kind != "person":
        for label in ENTITY_LABELS:
            if entity_page.get(label):
                shown[label] = entity_page[label]
        if entity_page.get("Mailing Address Email ID"):
            shown["Mailing Address Email ID"] = entity_page["Mailing Address Email ID"]
    grouped = [item for item in (_groups(person) for person in flats) if item]
    if len(grouped) == 1 and kind == "person":
        shown.update(grouped[0])
    elif grouped:
        shown["Directors"] = grouped
    for label, value in extras.items():
        readable = _READABLE.get(compact_label(label), label)
        if readable not in shown:
            shown[readable] = value
    return shown


def _groups(flat: dict[str, str]) -> dict:
    """Form details and PAN for one person. OVD/Aadhaar and father or guardian lines are omitted."""
    form_labels = ("Name", "Designation", "DOB", "Address", "Phone Number", "PAN Number", "Email")
    extra_labels = ("Gender", "Nationality", "Permanent Address")
    form: dict = {}
    for label in form_labels:
        value = flat.get(label)
        if value and label not in _EXCLUDED_PERSON_FIELDS:
            form[label] = value
    for label in extra_labels:
        if flat.get(label):
            form[label] = flat[label]
    grouped: dict = {}
    if flat.get("PAN Number"):
        pan = {label: flat[label] for label in ("PAN Number", "Name", "DOB") if flat.get(label)}
        if pan:
            grouped["PAN"] = pan
    if form:
        grouped["Form Details"] = form
    return grouped


def _form_pages(form_doc: dict | None, allowed: set[int]) -> list[dict]:
    pages = []
    for page in (form_doc or {}).get("pages") or []:
        number = page.get("page")
        if isinstance(number, int) and number < FORM_PAGE_MIN:
            continue
        if isinstance(number, int) and number > FORM_PAGE_MAX and number not in allowed:
            continue
        if allowed and isinstance(number, int) and number not in allowed:
            continue
        pages.append(page)
    return pages


def _page_role(page: dict, items: list[tuple[str, str]]) -> str:
    """Pages 1–2 are the entity. Each later page with personal details is one director."""
    number = page.get("page")
    if isinstance(number, int) and number <= 2:
        return "entity"
    if _listed_people(page):
        return "person"
    compacts = {_label_key(compact_label(key)) for key, _value in items}
    if compacts & _PERSON_PAGE_KEYS:
        return "person"
    if isinstance(number, int) and number >= 3 and items and not (compacts & _STRONG_ENTITY):
        return "person"
    return "skip"


def _page_items(page: dict) -> list[tuple[str, str]]:
    items = []
    for key, raw in (page.get("fields") or {}).items():
        record = unpack_extracted_field(key, raw)
        text = _clean(record.get("original_value"))
        if text:
            items.append((str(record.get("original_field_name") or key), text))
        if not isinstance(raw, dict):
            continue
        for sub, subval in raw.items():
            if sub in {
                "value",
                "semantic_field",
                "canonical_field",
                "template_field_id",
                "original_label",
                "confidence",
                "bbox",
                "page",
                "needs_review",
                "review_reason",
                "handwriting_recovered",
                "handwriting_method",
                "handwriting_readings",
                "handwriting_verified",
            }:
                continue
            subtext = _clean(subval)
            if subtext:
                items.append((f"{key} {sub}", subtext))
    return items


def _page_kind(items: list[tuple[str, str]]) -> str:
    compacts = {compact_label(key) for key, _value in items}
    person = bool(compacts & _STRONG_PERSON) or any(_is_person_label(compact) for compact in compacts)
    entity = bool(compacts & _STRONG_ENTITY)
    if person and not entity:
        return "person"
    return "entity"


def _route(compact: str, kind: str) -> tuple[str, str] | None:
    if compact in _NAME_PARTS:
        return ("part", _NAME_PARTS[compact])
    if compact in {"fathername", "fatherspousename", "fatherorspouseguardianname", "spousename", "guardianname"}:
        return None
    if compact in {"ovdno", "aadhaar", "aadhaarnumber", "aadhaarno"}:
        return None
    if compact in {"gender", "nationality"} and kind == "person":
        return ("person", _READABLE[compact])
    if "incorporation" in compact and "date" in compact:
        return ("entity", "Date of Incorporation")
    if "constitution" in compact:
        return ("entity", "Constitution of Business")
    if _cin_label(compact):
        return ("entity", "CIN")
    if "industrytype" in compact:
        return ("entity", "Industry Type")
    if "natureofbusiness" in compact:
        return ("entity", "Nature of Business")
    if "gstin" in compact or "goodsandservicestax" in compact:
        return ("entity", "GSTIN Number")
    if "undertaking" in compact or compact in {"creditfacilities", "creditfacility"}:
        return ("entity", "Undertaking (If <5 Crs)")
    if compact in {"accountnumber", "accountname", "accountnumbername"} or compact.startswith("accountnumber"):
        return ("entity", "Account Number/Name")
    if "corporateidentity" in compact or "corporateidentification" in compact:
        return ("entity", "CIN")
    if compact in _ENTITY_KEYS:
        return ("entity", _ENTITY_KEYS[compact])
    if compact == "permanentaddress":
        return ("permanent", "Address")
    if kind == "person" and ("dateofbirth" in compact or compact == "dob" or (compact.endswith("dob") and "incorporation" not in compact)):
        return ("person", "DOB")
    if kind == "person" and (compact in {"pan", "panno", "pannumber"} or "permanentaccountnumber" in compact):
        return ("person", "PAN Number")
    if compact in _PERSON_KEYS:
        return ("person", _PERSON_KEYS[compact])
    if compact in {"email", "emailid", "entityemail", "entityemailid", "contactemail", "contactemailid"}:
        return ("person", "Email") if kind == "person" else ("entity", "Email ID")
    if compact in {
        "mobile",
        "mobilenumber",
        "phonenumber",
        "phone",
        "entitymobile",
        "entitymobilenumber",
        "entityphone",
        "entityphonenumber",
        "contactmobile",
        "contactphone",
        "telephone",
        "tel",
    }:
        return ("person", "Phone Number") if kind == "person" else ("entity", "Phone Number")
    # Entity-page PAN (never steal director/signatory PAN from person pages).
    if kind == "entity" and (
        compact in {"pan", "panno", "pannumber", "entitypan", "panofentity", "permanentaccountnumber"}
        or ("pan" in compact and "partner" not in compact and "director" not in compact and "signatory" not in compact)
    ):
        return ("entity", "PAN Number")
    if compact in {"address"} and kind == "person":
        return ("person", "Address")
    if compact == "name":
        return ("person", "Name") if kind == "person" else ("entity", "Name")
    person_label = _person_from_role_label(compact)
    if person_label:
        return ("person", person_label)
    return None


def _is_person_label(compact: str) -> bool:
    if compact in _STRONG_PERSON or compact in _NAME_PARTS:
        return True
    return _person_from_role_label(compact) is not None


def _person_from_role_label(compact: str) -> str | None:
    """Director / signatory / partner labels printed on the form itself."""
    if not any(role in compact for role in ("director", "signatory", "partner")):
        return None
    if "father" in compact or "spouse" in compact or "guardian" in compact:
        return None
    if "name" in compact:
        return "Name"
    if "designation" in compact:
        return "Designation"
    if "aadhaar" in compact:
        return None
    if "pan" in compact:
        return "PAN Number"
    if "birth" in compact or compact.endswith("dob"):
        return "DOB"
    if "address" in compact:
        return "Address"
    if "phone" in compact or "mobile" in compact:
        return "Phone Number"
    if "email" in compact:
        return "Email"
    return None


def _join_name(parts: dict[str, str]) -> str:
    if not parts.get("first") and not parts.get("last") and not parts.get("middle"):
        return ""
    ordered = [parts.get("title"), parts.get("first"), parts.get("middle"), parts.get("last")]
    words = []
    for part in ordered:
        if not part:
            continue
        if part.casefold() in {word.casefold() for word in words}:
            continue
        words.append(part)
    return " ".join(words)


def _person_present(person: dict[str, str]) -> bool:
    return any(person.get(label) for label in INDIVIDUAL_LABELS)


def _same_name(left: str, right: str) -> bool:
    if not left or not right:
        return False
    if left == right:
        return True
    for title in ("mr", "mrs", "ms", "miss", "shri", "smt", "dr"):
        if left == title + right or right == title + left:
            return True
    return False


def _conflicts(record: dict[str, str], cand: dict[str, str]) -> bool:
    left_name = compact_label(record.get("Name") or "")
    right_name = compact_label(cand.get("Name") or "")
    if left_name and right_name and not _same_name(left_name, right_name):
        return True
    left_pan = compact_label(record.get("PAN Number") or "")
    right_pan = compact_label(cand.get("PAN Number") or "")
    return bool(left_pan and right_pan and left_pan != right_pan)


def _linked(record: dict[str, str], cand: dict[str, str]) -> bool:
    left_name = compact_label(record.get("Name") or "")
    right_name = compact_label(cand.get("Name") or "")
    if left_name and right_name and _same_name(left_name, right_name):
        return True
    left_pan = compact_label(record.get("PAN Number") or "")
    right_pan = compact_label(cand.get("PAN Number") or "")
    return bool(left_pan and right_pan and left_pan == right_pan)


def _fill_person(base: dict[str, str], extra: dict[str, str]) -> None:
    """Fill gaps on one director. A longer form of the same name replaces a shorter one."""
    for label, value in extra.items():
        if not value:
            continue
        if label == "Name":
            current = base.get("Name") or ""
            incoming = compact_label(value)
            if not current or (_same_name(compact_label(current), incoming) and len(value) > len(current)):
                base["Name"] = value
            continue
        _keep(base, label, value)


def _attach_same_director(records: list[dict[str, str]], listed: list[dict[str, str]]) -> list[dict[str, str]]:
    """Join a PAN or DOB that was extracted beside the director, without joining a different director."""
    people = [dict(person) for person in records if person]
    for cand in listed:
        if not cand:
            continue
        if not people:
            people.append(dict(cand))
            continue
        if len(people) == 1 and not _conflicts(people[0], cand):
            _fill_person(people[0], cand)
            continue
        matches = [person for person in people if _linked(person, cand)]
        if len(matches) == 1:
            _fill_person(matches[0], cand)
            continue
        if all(_conflicts(person, cand) for person in people):
            people.append(dict(cand))
    return [person for person in people if _person_present(person)]


def _looks_like_email(value: str) -> bool:
    """Reject checkbox Yes/No and channel ticks that are not an email address."""
    text = (value or "").strip()
    if not text or _flag(text) != "text":
        return False
    return "@" in text and "." in text.split("@")[-1]


def _looks_like_phone(value: str) -> bool:
    """Reject Yes/No ticks; keep values that look like a phone number."""
    text = (value or "").strip()
    if not text or _flag(text) != "text":
        return False
    digits = re.sub(r"\D", "", text)
    return len(digits) >= 8


def _assign_entity_contacts(entity: dict[str, str], emails: list[tuple[str, str]], phones: list[tuple[str, str]]) -> None:
    """Mailing-block email stays on the address. Contact-details phone and email are the entity's."""
    mailing_email = [value for section, value in emails if section == "mailing" and _looks_like_email(value)]
    contact_email = [value for section, value in emails if section == "contact" and _looks_like_email(value)]
    open_email = [
        value
        for section, value in emails
        if section not in {"mailing", "contact", "registered"} and _looks_like_email(value)
    ]
    # Drop a mistaken Yes/No that landed on Email ID earlier.
    if entity.get("Email ID") and not _looks_like_email(entity["Email ID"]):
        entity.pop("Email ID", None)
    registered_email = [value for section, value in emails if section == "registered" and _looks_like_email(value)]
    if registered_email:
        # Printed inside the registered-office block: kept on its own field, never inside the address.
        _keep(entity, "Registered Address Email ID", registered_email[0])
    if mailing_email:
        _keep(entity, "Mailing Address Email ID", mailing_email[0])
    if contact_email:
        _keep(entity, "Email ID", contact_email[0])
        if open_email and not mailing_email:
            _keep(entity, "Mailing Address Email ID", open_email[0])
    elif len(open_email) >= 2:
        _keep(entity, "Mailing Address Email ID", open_email[0])
        _keep(entity, "Email ID", open_email[-1])
    elif len(open_email) == 1 and not mailing_email:
        _keep(entity, "Email ID", open_email[0])

    contact_phone = [value for section, value in phones if section == "contact" and _looks_like_phone(value)]
    open_phone = [
        value
        for section, value in phones
        if section not in {"mailing", "contact", "registered"} and _looks_like_phone(value)
    ]
    if entity.get("Phone Number") and not _looks_like_phone(entity["Phone Number"]):
        entity.pop("Phone Number", None)
    if contact_phone:
        _keep(entity, "Phone Number", contact_phone[0])
    elif len(open_phone) >= 2:
        _keep(entity, "Phone Number", open_phone[-1])
    elif len(open_phone) == 1:
        _keep(entity, "Phone Number", open_phone[0])


def _merge_one(people: list[dict[str, str]]) -> dict[str, str]:
    merged: dict[str, str] = {}
    for person in people:
        for label, value in person.items():
            _keep(merged, label, value)
    return merged


def _merge_linked_people(people: list[dict[str, str]]) -> list[dict[str, str]]:
    """Merge only rows that belong to the same person. Different directors on one sheet stay separate."""
    pool = [dict(person) for person in people if person]
    merged: list[dict[str, str]] = []
    while pool:
        base = pool.pop(0)
        rest: list[dict[str, str]] = []
        for cand in pool:
            if _linked(base, cand):
                _fill_person(base, cand)
            else:
                rest.append(cand)
        pool = rest
        merged.append(base)
    return merged


def _scrub_grouped_person(person: dict, entity: dict[str, str]) -> None:
    for group in ("Form Details", "PAN"):
        block = person.get(group)
        if isinstance(block, dict):
            _scrub_entity_address(block, entity)
            for drop in _EXCLUDED_PERSON_FIELDS:
                block.pop(drop, None)


def _scrub_entity_address(person: dict[str, str], entity: dict[str, str]) -> None:
    """Drop a personal address that is really the entity mailing or registered office."""
    addr = (person.get("Address") or "").strip()
    if not addr:
        return
    compact_addr = compact_label(addr)
    for label in ("Mailing Address", "Registered Address"):
        entity_addr = (entity.get(label) or "").strip()
        if not entity_addr or _is_same_as_mailing(entity_addr):
            continue
        compact_entity = compact_label(entity_addr)
        if compact_addr == compact_entity:
            person.pop("Address", None)
            return
        if len(compact_addr) > 24 and (compact_addr in compact_entity or compact_entity in compact_addr):
            person.pop("Address", None)
            return


def _entity_address_component(compact: str) -> tuple[str, str] | None:
    side = ""
    rest = compact
    if "registered" in compact:
        side = "registered"
        rest = compact.replace("registeredofficeaddressofentity", "").replace("registeredoffice", "").replace("registeredaddress", "").replace("registered", "")
    elif "mailing" in compact:
        side = "mailing"
        rest = compact.replace("mailingaddressofentity", "").replace("mailingaddress", "").replace("mailing", "")
    else:
        return None
    if "email" in rest:
        return side, "email"
    if rest in {"", "address", "addressofentity"}:
        return side, "full"
    piece = _loose_address_piece(rest)
    if piece:
        return side, piece
    return None


def _person_address_bit(compact: str) -> str | None:
    if "father" in compact or "spouse" in compact or "guardian" in compact:
        return None
    if "permanent" in compact and "address" in compact:
        return "permanent"
    if compact in _ADDRESS_BITS or any(compact.endswith(bit) for bit in ("addressline1", "addressline2", "addressline3", "landmark", "district", "pincode")):
        return "current"
    return None


def _compose_address(existing: str, pieces: list[str]) -> str:
    text = (existing or "").strip()
    for piece in pieces:
        piece = (piece or "").strip(" ,")
        if not piece or piece.lower() in text.lower():
            continue
        text = f"{text}, {piece}" if text else piece
    return text


def _apply_addresses(entity: dict[str, str], parts: dict[str, list[str]]) -> None:
    for label in ("Mailing Address", "Registered Address"):
        given = entity.get(label)
        if given and _flag(given) == "text":
            cleaned, _found = _address_without_contacts(given)
            if cleaned:
                entity[label] = cleaned
            else:
                entity.pop(label, None)
    mailing = _compose_address(entity.get("Mailing Address", ""), parts.get("mailing") or [])
    registered_given = entity.get("Registered Address", "")
    if _is_same_as_mailing(registered_given):
        # Ticked "same as mailing": show the mailing address in both fields.
        registered = mailing or "Same as mailing address"
    else:
        registered = _compose_address(
            "" if _flag(registered_given) != "text" else registered_given,
            parts.get("registered") or [],
        )
    if mailing:
        entity["Mailing Address"] = mailing
    if registered:
        entity["Registered Address"] = registered
    # If PAN was never kept (blank / wrong route), leave missing — contacts handled separately.


def _is_same_as_mailing(text: str) -> bool:
    compact = compact_label(text)
    if not compact:
        return False
    if "sameasmailing" in compact or "sameasabove" in compact:
        return True
    return compact in {"y", "yes", "same"}


def _keep_selected_choice(entity: dict[str, str], label: str, options: tuple[str, ...]) -> None:
    value = entity.get(label) or ""
    compact = compact_label(value)
    if not compact:
        return
    hits = [option for option in options if option in compact]
    if len(hits) > 2:
        entity.pop(label, None)


def _keep(target: dict[str, str], label: str, value: str) -> None:
    if not value or target.get(label):
        return
    target[label] = value


def _keep_pan(target: dict[str, str], label: str, value: str) -> None:
    pan = canonicalize_pan(value)
    if not pan:
        return
    existing = canonicalize_pan(target.get(label) or "")
    if existing:
        return
    target[label] = pan


def _finalize_individual(person: dict[str, str], entity: dict[str, str]) -> None:
    """Keep one person's name, PAN and address separate from the entity and from other people."""
    pan = canonicalize_pan(person.get("PAN Number") or "")
    if pan:
        person["PAN Number"] = pan
    entity_name = compact_label(entity.get("Name") or "")
    person_name = compact_label(person.get("Name") or "")
    if entity_name and person_name and entity_name == person_name:
        person.pop("Name", None)
    addr = (person.get("Address") or "").strip()
    permanent = (person.get("Permanent Address") or "").strip()
    if not addr and permanent:
        person["Address"] = permanent
    elif addr and not permanent:
        person["Permanent Address"] = addr
    for drop in _EXCLUDED_PERSON_FIELDS:
        person.pop(drop, None)


def _promote_entity_pan(form_doc: dict | None, entity: dict[str, str]) -> None:
    if canonicalize_pan(entity.get("PAN Number") or ""):
        return
    for page in (form_doc or {}).get("pages") or []:
        number = page.get("page")
        if not isinstance(number, int) or number > 2:
            continue
        for key, raw in (page.get("fields") or {}).items():
            compact = compact_label(str(key))
            if compact not in {
                "entitypan",
                "panofentity",
                "entitypannumber",
                "pan",
                "pannumber",
                "panno",
            } and "entity" not in compact:
                continue
            record = unpack_extracted_field(key, raw)
            pan = canonicalize_pan(_clean(record.get("original_value")))
            if pan:
                entity["PAN Number"] = pan
                return


def _clean(value) -> str:
    text = stringify(value)
    if not text:
        return ""
    if compact_label(text) in _BLANK:
        return ""
    return text
