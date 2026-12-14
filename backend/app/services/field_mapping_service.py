import re

from rapidfuzz import fuzz

from app.services.gender_field_service import resolve_gender_from_fields
from app.services.normalization_service import (
    compact_label,
    detect_value_kind,
    slug_label,
    canonicalize_pan,
    valid_identifier_value,
)

# Labels that mean the same logical field. This is not a document schema.
# Person-identity names on a form or KYC document collapse to account_holder_name.
_ALIASES = {
    "account_holder_name": {
        "account_holder_name",
        "account_title",
        "account_holders_name",
        "name",
        "customer_name",
        "applicant_name",
        "proprietor_name",
        "full_name",
        "name_of_customer",
        "name_of_applicant",
        "applicant_full_name",
        "name_as_per_pan",
        "name_as_per_aadhaar",
        "holder_name",
        "customer_full_name",
        "name_english",
        "name_in_english",
        "english_name",
        "name_hindi",
        "hindi_name",
        "name_in_hindi",
    },
    "father_name": {
        "father_name",
        "fathers_name",
        "father_s_name",
        "name_of_father",
        "father_guardian_name",
        "father_or_guardian_name",
    },
    "mother_name": {"mother_name", "mothers_name", "mother_s_name"},
    "nominee_name": {"nominee_name", "nominee"},
    "date_of_birth": {
        "date_of_birth",
        "dob",
        "d_o_b",
        "birth_date",
        "birthdate",
        "date_of_birth_of_applicant",
        "date_of_birth_hindi",
        "dob_hindi",
        "applicant_dob",
        "customer_dob",
        "janam_tithi",
        "janam_miti",
    },
    "pan": {"pan", "pan_number", "pan_no", "permanent_account_number"},
    "aadhaar": {"aadhaar", "aadhaar_number", "aadhaar_no", "uid", "uid_number"},
    "passport_number": {"passport", "passport_number", "passport_no"},
    "driving_licence_number": {
        "driving_licence",
        "driving_license",
        "dl_number",
        "driving_licence_number",
        "driving_license_number",
        "dl_no",
    },
    "phone": {"phone", "mobile", "mobile_number", "phone_number", "contact_number", "mobile_no"},
    "email": {"email", "email_id", "email_address"},
    "address": {"address", "residential_address", "current_address", "communication_address"},
    "permanent_address": {"permanent_address"},
    "ifsc": {"ifsc", "ifsc_code"},
    "account_number": {"account_number", "account_no", "bank_account_number"},
    "pin_code": {"pin", "pin_code", "pincode", "postal_code"},
    "gender": {"gender", "sex"},
    "branch_name": {"branch_name", "branch", "home_branch"},
    "bank_name": {"bank_name", "bank"},
    "firm_name": {"firm_name", "firm"},
    "company_name": {"company_name", "company"},
}

# LLM or older code may still emit these semantic names.
_SEMANTIC_NORMALIZE = {
    "name": "account_holder_name",
    "name_english": "account_holder_name",
    "customer_name": "account_holder_name",
    "applicant_name": "account_holder_name",
    "account_title": "account_holder_name",
    "proprietor_name": "account_holder_name",
    "full_name": "account_holder_name",
    "dob": "date_of_birth",
    "birth_date": "date_of_birth",
    "unknown": None,
}

# Form-reference customer fields. Missing on a KYC document → NOT_AVAILABLE.
# KYC-only extras (VID, issue date, instructions) are not compared.
CUSTOMER_FIELDS = frozenset(
    {
        "account_holder_name",
        "date_of_birth",
        "gender",
        "father_name",
        "mother_name",
        "pan",
        "aadhaar",
        "passport_number",
        "driving_licence_number",
        "phone",
        "email",
        "address",
        "permanent_address",
        "pin_code",
    }
)

# Applicant name components. These stay separate and are not compared on their own.
_NAME_PART_ALIASES = {
    "title": {"title", "salutation", "name_title", "applicant_title", "name_prefix"},
    "first": {"first_name", "given_name", "forename", "applicant_first_name"},
    "middle": {"middle_name", "applicant_middle_name"},
    "last": {"last_name", "surname", "family_name", "applicant_last_name"},
}
_NAME_PART_CANONICAL = {
    "title": "applicant_title",
    "first": "applicant_first_name",
    "middle": "applicant_middle_name",
    "last": "applicant_last_name",
}
NAME_PART_FIELDS = frozenset(_NAME_PART_CANONICAL.values())
_HONORIFICS = {
    "mr",
    "mrs",
    "ms",
    "miss",
    "dr",
    "shri",
    "smt",
    "sri",
    "kumari",
    "श्री",
    "श्रीमती",
}

DISPLAY_NAMES = {
    "account_holder_name": "Account Holder Name",
    "applicant_full_name": "Applicant Name",
    "date_of_birth": "Date of Birth",
    "gender": "Gender",
    "father_name": "Father's Name",
    "mother_name": "Mother's Name",
    "nominee_name": "Nominee Name",
    "pan": "PAN",
    "aadhaar": "Aadhaar",
    "passport_number": "Passport",
    "driving_licence_number": "Driving Licence",
    "phone": "Mobile",
    "email": "Email",
    "address": "Address",
    "permanent_address": "Permanent Address",
    "pin_code": "PIN Code",
    "account_number": "Account Number",
    "ifsc": "IFSC",
    "branch_name": "Branch Name",
    "bank_name": "Bank Name",
    "firm_name": "Firm Name",
    "company_name": "Company Name",
}

_NOISE_TOKENS = (
    "instruction",
    "disclaimer",
    "mandatory",
    "governmentofindia",
    "vid",
    "virtualid",
    "issuedate",
    "dateofissue",
    "enrol",
    "officeuse",
    "casenumber",
    "qrcode",
    "updatekyc",
    "how to fill",
    "boilerplate",
)

_DISQUALIFIED_ID_LABEL_TOKENS = (
    "vid",
    "virtualid",
    "enrol",
    "enrollment",
    "enrolment",
    "eid",
)

_KIND_TO_FIELD = {
    "pan": "pan",
    "aadhaar": "aadhaar",
    "ifsc": "ifsc",
    "email": "email",
    "phone": "phone",
}

_AMBIGUOUS_LABELS = {
    "id",
    "idnumber",
    "identitynumber",
    "documentnumber",
    "govtid",
    "identificationnumber",
    "governmentid",
}

# These tokens mean the field is not the account holder / customer.
_PERSON_QUALIFIERS = (
    "father",
    "mother",
    "spouse",
    "husband",
    "wife",
    "nominee",
    "guardian",
    "son",
    "daughter",
)
_ENTITY_QUALIFIERS = (
    "branch",
    "bank",
    "firm",
    "company",
    "organisation",
    "organization",
    "employer",
    "shop",
    "village",
    "city",
    "district",
)

_COMPACT_INDEX = {
    compact_label(alias): canonical
    for canonical, aliases in _ALIASES.items()
    for alias in aliases
}

KNOWN_FIELDS = frozenset(_ALIASES)

_RELATIVE_SEMANTIC_FIELDS = frozenset({"father_name", "mother_name", "nominee_name"})


def field_raw_value(raw) -> object:
    """Model output before KYC identifier validation; used for reconcile and diagnosis."""
    if isinstance(raw, dict):
        if "raw_value" in raw:
            return raw.get("raw_value")
        return raw.get("value")
    return raw


def unpack_extracted_field(source_field, raw) -> dict:
    """Keep the original label and value. Accept flat strings or {value, semantic_field}."""
    original_field_name = str(source_field)
    if isinstance(raw, dict) and ("value" in raw or "semantic_field" in raw or "canonical_field" in raw):
        return {
            "original_field_name": original_field_name,
            "original_value": raw.get("value"),
            "raw_value": field_raw_value(raw),
            "semantic_field": _clean_semantic(raw.get("semantic_field")),
            "model_canonical": _clean_semantic(raw.get("canonical_field")),
        }
    return {
        "original_field_name": original_field_name,
        "original_value": raw,
        "raw_value": raw,
        "semantic_field": None,
        "model_canonical": None,
    }


def enrich_extracted_fields(fields: dict | None, document_type: str | None = None) -> dict:
    """Return original labels with model semantic_field plus backend canonical_field."""
    fields = resolve_gender_from_fields(fields) or {}
    enriched = {}
    for key, raw in fields.items():
        record = unpack_extracted_field(key, raw)
        model_value = record.get("raw_value", record["original_value"])
        canonical, value = _finalize_identifier_field(
            record["original_field_name"],
            model_value,
            resolve_canonical(
                record["original_field_name"],
                model_value,
                semantic_field=record["semantic_field"] or record["model_canonical"],
                document_type=document_type,
            ),
            document_type=document_type,
        )
        enriched[record["original_field_name"]] = {
            "value": value,
            "raw_value": model_value,
            "semantic_field": record["semantic_field"] or "unknown",
            "canonical_field": canonical,
        }
    return enriched


def _model_value_for_mapping(record: dict, raw_value, document_type: str | None):
    if (
        isinstance(raw_value, dict)
        and "value" in raw_value
        and raw_value.get("value") is None
        and not _is_form_document(document_type)
    ):
        return None
    return record.get("raw_value", record["original_value"])


def map_extracted_fields(fields: dict | None, document_type: str | None = None) -> list[dict]:
    mapped = []
    for source_field, raw_value in (fields or {}).items():
        record = unpack_extracted_field(source_field, raw_value)
        model_value = _model_value_for_mapping(record, raw_value, document_type)
        canonical = resolve_canonical(
            record["original_field_name"],
            model_value,
            semantic_field=record["semantic_field"] or record["model_canonical"],
            document_type=document_type,
        )
        canonical, value = _finalize_identifier_field(
            record["original_field_name"],
            model_value,
            canonical,
            document_type=document_type,
        )
        mapped.append(
            {
                "canonical": canonical,
                "canonical_field": canonical,
                "source_field": record["original_field_name"],
                "original_field_name": record["original_field_name"],
                "original_value": value,
                "semantic_field": record["semantic_field"] or "unknown",
                "value": value,
            }
        )
    return mapped


def name_part_role(label: str, value=None) -> str | None:
    """Return title/first/middle/last for an applicant name component, never a relative or entity."""
    compact = compact_label(label)
    if any(qualifier in compact for qualifier in _PERSON_QUALIFIERS + _ENTITY_QUALIFIERS):
        return None
    for role, aliases in _NAME_PART_ALIASES.items():
        if compact not in {compact_label(alias) for alias in aliases}:
            continue
        if role == "title" and not _is_honorific(value):
            return None
        return role
    return None


def resolve_canonical(
    label: str,
    value=None,
    semantic_field: str | None = None,
    document_type: str | None = None,
) -> str:
    """Backend-owned canonical field. Label mapping wins over an incompatible LLM hint."""
    role = name_part_role(label, value)
    if role:
        return _NAME_PART_CANONICAL[role]
    from_label = canonical_for(label, value, document_type=document_type)
    from_semantic = _canonical_from_semantic(semantic_field)
    if (
        from_semantic in _RELATIVE_SEMANTIC_FIELDS
        and from_label == "account_holder_name"
        and from_semantic in KNOWN_FIELDS
    ):
        compact = compact_label(label)
        if compact == "name" or not _blocked_for(label, from_semantic):
            return from_semantic
    if from_label in KNOWN_FIELDS:
        if from_label in {"pan", "aadhaar"} and identifier_label_disqualified(label):
            return slug_label(label)
        return from_label

    if from_semantic and from_semantic in KNOWN_FIELDS and not _blocked_for(label, from_semantic):
        return from_semantic
    return from_label


def canonical_for(label: str, value=None, document_type: str | None = None) -> str:
    role = name_part_role(label, value)
    if role:
        return _NAME_PART_CANONICAL[role]
    compact = compact_label(label)
    exact = _COMPACT_INDEX.get(compact)
    if exact and not _blocked_for(label, exact):
        return exact

    if _is_dob_label(label, compact) and not _blocked_for(label, "date_of_birth"):
        return "date_of_birth"

    kind = detect_value_kind(_raw_compare_value(value))
    if compact in _AMBIGUOUS_LABELS and kind in _KIND_TO_FIELD:
        return _KIND_TO_FIELD[kind]
    if kind == "date" and _is_dob_label(label, compact) and not _blocked_for(label, "date_of_birth"):
        return "date_of_birth"
    if kind == "date" and not compact:
        return "date_of_birth"

    best_field = None
    best_score = 0
    for alias_compact, canonical in _COMPACT_INDEX.items():
        if not alias_compact or _blocked_for(label, canonical):
            continue
        score = fuzz.ratio(compact, alias_compact)
        if score > best_score:
            best_score = score
            best_field = canonical
    if best_field and best_score >= 92:
        return best_field
    return slug_label(label)


def display_name_for(field: str) -> str:
    if field in DISPLAY_NAMES:
        return DISPLAY_NAMES[field]
    return field.replace("_", " ").strip().title()


def is_noise_field(field: str) -> bool:
    compact = compact_label(field)
    return any(token in compact for token in _NOISE_TOKENS)


def comparable_fields(form_fields: set[str], kyc_fields: set[str]) -> list[str]:
    """Relevant fields for this pair. A customer field on either side stays visible."""
    selected = set()
    for field in form_fields | kyc_fields:
        if field in NAME_PART_FIELDS or is_noise_field(field):
            continue
        if field in CUSTOMER_FIELDS:
            selected.add(field)
        elif field in form_fields and field in kyc_fields:
            selected.add(field)
    return selected


def _is_honorific(value) -> bool:
    text = _raw_compare_value(value)
    if text is None:
        return False
    token = re.sub(r"[^a-z\u0900-\u097f]", "", str(text).strip().casefold())
    return token in _HONORIFICS


def _is_dob_label(label: str, compact: str) -> bool:
    if any(token in compact for token in ("issue", "enrol", "valid", "expiry", "expire", "opening")):
        return False
    if "dob" in compact or "dateofbirth" in compact or "birthdate" in compact:
        return True
    if "birth" in compact and "date" in compact:
        return True
    if "janam" in compact:
        return True
    lowered = label.casefold()
    return "date of birth" in lowered or "date_of_birth" in lowered


def align_generic_fields(form_fields: dict, kyc_fields: dict) -> dict[str, str]:
    """Map a KYC generic field onto a form generic field when the labels match."""
    used = set()
    alignment = {}
    form_generics = [key for key in form_fields if key not in KNOWN_FIELDS]
    kyc_generics = [key for key in kyc_fields if key not in KNOWN_FIELDS]
    for kyc_key in kyc_generics:
        match = _best_generic(kyc_key, form_generics, used)
        if match:
            alignment[kyc_key] = match
            used.add(match)
    return alignment


def source_document_label(document: dict | None) -> str:
    document = document or {}
    dtype = slug_label(str(document.get("document_type") or ""))
    name = slug_label(str(document.get("filename") or ""))
    blob = f"{dtype} {name}"
    if "aadhaar" in blob or "uidai" in blob:
        return "aadhaar"
    if "passport" in blob:
        return "passport"
    if "voter" in blob:
        return "voter_id"
    if "driving" in blob or "licence" in blob or "license" in blob:
        return "driving_licence"
    if "pan" in blob or "permanent_account" in blob:
        return "pan"
    return dtype or name or "kyc"


def _raw_compare_value(value):
    if isinstance(value, dict) and "value" in value:
        return value.get("value")
    return value


def _clean_semantic(value) -> str | None:
    if value is None:
        return None
    text = slug_label(str(value))
    if not text or text == "unknown":
        return None
    return _SEMANTIC_NORMALIZE.get(text, text)


def _canonical_from_semantic(semantic_field: str | None) -> str | None:
    cleaned = _clean_semantic(semantic_field)
    if not cleaned:
        return None
    if cleaned in KNOWN_FIELDS:
        return cleaned
    mapped = _COMPACT_INDEX.get(compact_label(cleaned))
    if mapped:
        return mapped
    return None


def _best_generic(candidate: str, choices: list[str], used: set[str]) -> str | None:
    candidate_compact = compact_label(candidate)
    best = None
    best_score = 0
    for choice in choices:
        if choice in used:
            continue
        choice_compact = compact_label(choice)
        if candidate_compact == choice_compact:
            return choice
        score = fuzz.ratio(candidate_compact, choice_compact)
        if score > best_score:
            best_score = score
            best = choice
    if best and best_score >= 92:
        return best
    return None


def identifier_label_disqualified(label: str) -> bool:
    compact = compact_label(label)
    if any(token in compact for token in _DISQUALIFIED_ID_LABEL_TOKENS):
        return True
    if "virtual" in compact and "id" in compact:
        return True
    return False


def _is_form_document(document_type: str | None) -> bool:
    if not document_type:
        return False
    blob = compact_label(str(document_type))
    return any(token in blob for token in ("form", "registration", "application", "accountopening"))


def _finalize_identifier_field(
    label: str,
    value,
    canonical: str,
    document_type: str | None = None,
) -> tuple[str, object]:
    if canonical not in {"pan", "aadhaar"}:
        return canonical, value
    if identifier_label_disqualified(label):
        return slug_label(label), value
    if canonical == "pan":
        pan = canonicalize_pan(value)
        if pan:
            return canonical, pan
        if value is not None:
            return canonical, None
        return canonical, value
    if _is_form_document(document_type):
        return canonical, value
    if value is not None and not valid_identifier_value(canonical, value):
        return canonical, None
    return canonical, value


def _blocked_for(label: str, canonical: str) -> bool:
    compact = compact_label(label)
    if canonical in {"pan", "aadhaar"} and identifier_label_disqualified(label):
        return True
    if canonical == "date_of_birth" and any(
        token in compact for token in ("issue", "enrol", "valid", "expiry", "expire", "opening")
    ):
        return True
    if canonical == "account_holder_name":
        for qualifier in _PERSON_QUALIFIERS + _ENTITY_QUALIFIERS:
            if qualifier in compact:
                return True
        return False
    if canonical in {"father_name", "mother_name", "nominee_name"}:
        required = canonical.split("_", 1)[0]
        if not compact:
            return False
        return required not in compact
    if canonical in {"branch_name", "bank_name", "firm_name", "company_name"}:
        required = canonical.split("_", 1)[0]
        return required not in compact
    return False
