import re

_MONTHS = {
    "jan": 1,
    "january": 1,
    "feb": 2,
    "february": 2,
    "mar": 3,
    "march": 3,
    "apr": 4,
    "april": 4,
    "may": 5,
    "jun": 6,
    "june": 6,
    "jul": 7,
    "july": 7,
    "aug": 8,
    "august": 8,
    "sep": 9,
    "sept": 9,
    "september": 9,
    "oct": 10,
    "october": 10,
    "nov": 11,
    "november": 11,
    "dec": 12,
    "december": 12,
}

# Whole-token expansions only. Ambiguous English words are intentionally absent.
_STATE_TOKENS = {
    "mh": "maharashtra",
    "dl": "delhi",
    "up": "uttar pradesh",
    "uk": "uttarakhand",
    "mp": "madhya pradesh",
    "wb": "west bengal",
    "tn": "tamil nadu",
    "ka": "karnataka",
    "gj": "gujarat",
    "rj": "rajasthan",
    "pb": "punjab",
    "hr": "haryana",
    "br": "bihar",
    "ap": "andhra pradesh",
    "ts": "telangana",
    "kl": "kerala",
    "ga": "goa",
    "hp": "himachal pradesh",
    "ct": "chhattisgarh",
    "cg": "chhattisgarh",
    "jh": "jharkhand",
    "jk": "jammu and kashmir",
}

_STREET_TOKENS = {
    "rd": "road",
    "st": "street",
    "dist": "district",
}

_PAN_RE = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")
_IFSC_RE = re.compile(r"^[A-Z]{4}0[A-Z0-9]{6}$")
_AADHAAR_MASK_RE = re.compile(r"^[0-9X*]{12}$")


def stringify(value) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        text = value.strip()
        return text or None
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    if isinstance(value, list):
        parts = [stringify(item) for item in value]
        return " ".join(part for part in parts if part) or None
    if isinstance(value, dict):
        if "value" in value:
            return stringify(value.get("value"))
        parts = [stringify(item) for item in value.values()]
        return ", ".join(part for part in parts if part) or None
    text = str(value).strip()
    return text or None


def compact_label(label: str) -> str:
    return re.sub(r"[^a-z0-9]", "", label.casefold())


def slug_label(label: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", label.casefold()).strip("_")
    return slug or "field"


def parse_date(value: str) -> str | None:
    text = value.strip()
    iso = re.fullmatch(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", text)
    if iso:
        return _iso_date(int(iso.group(1)), int(iso.group(2)), int(iso.group(3)))

    numeric = re.fullmatch(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})", text)
    if numeric:
        return _iso_date(int(numeric.group(3)), int(numeric.group(2)), int(numeric.group(1)))

    named = re.fullmatch(r"(\d{1,2})[-/\s]+([A-Za-z]+)[-/\s,]+(\d{4})", text)
    if named:
        month = _MONTHS.get(named.group(2).casefold())
        if month:
            return _iso_date(int(named.group(3)), month, int(named.group(1)))
    return None


_NAME_TITLES = {
    "mr",
    "mrs",
    "ms",
    "miss",
    "dr",
    "shri",
    "smt",
    "sri",
    "kumari",
}


def normalize_name(value: str) -> str:
    text = value.casefold().replace(".", " ")
    text = re.sub(r"[^a-z\s]", " ", text)
    tokens = [token for token in text.split() if token not in _NAME_TITLES]
    return " ".join(tokens)


def normalize_address(value: str) -> str:
    text = value.casefold().replace("&", " and ")
    text = re.sub(r"[^a-z0-9\s]", " ", text)
    tokens: list[str] = []
    for token in text.split():
        expanded = _STATE_TOKENS.get(token, _STREET_TOKENS.get(token, token))
        tokens.extend(expanded.split())
    return " ".join(tokens)


def normalize_phone(value: str) -> str | None:
    digits = re.sub(r"\D", "", value)
    if digits.startswith("00"):
        digits = digits[2:]
    if len(digits) > 10 and digits.startswith("91"):
        digits = digits[-10:]
    if len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    return digits or None


def normalize_email(value: str) -> str:
    return re.sub(r"\s+", "", value.casefold())


_GENDER_ALIASES = {
    "m": "male",
    "male": "male",
    "पुरुष": "male",
    "f": "female",
    "female": "female",
    "महिला": "female",
    "स्त्री": "female",
    "o": "other",
    "other": "other",
    "others": "other",
    "अन्य": "other",
}


def normalize_gender(value: str) -> str | None:
    from app.services.gender_field_service import gender_value_is_ambiguous

    text = value.strip()
    if not text:
        return None
    if gender_value_is_ambiguous(text):
        return None
    compact_script = re.sub(r"\s+", "", text.casefold())
    if compact_script in _GENDER_ALIASES:
        return _GENDER_ALIASES[compact_script]
    compact = re.sub(r"[^a-z]", "", compact_script)
    if compact in _GENDER_ALIASES:
        return _GENDER_ALIASES[compact]
    return compact or None


def normalize_identifier(value: str) -> str | None:
    compact = re.sub(r"[^A-Za-z0-9]", "", value).upper()
    return compact or None


def normalize_aadhaar(value: str) -> str | None:
    compact = re.sub(r"[\s-]", "", value).upper()
    return compact or None


def normalize_generic(value: str) -> str:
    text = value.casefold()
    text = re.sub(r"[^a-z0-9\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def normalize_for_compare(field: str, value) -> str | None:
    text = stringify(value)
    if text is None:
        return None
    strategy = strategy_for(field)
    if strategy == "name":
        return normalize_name(text) or None
    if strategy == "date":
        return parse_date(text) or normalize_generic(text) or None
    if strategy == "phone":
        return normalize_phone(text)
    if field == "gender":
        return normalize_gender(text)
    if strategy == "email":
        return normalize_email(text) or None
    if strategy == "aadhaar":
        return normalize_aadhaar(text)
    if strategy == "address":
        return normalize_address(text) or None
    if strategy == "identifier":
        return normalize_identifier(text)
    return normalize_generic(text) or None


def strategy_for(field: str) -> str:
    if field in {
        "name",
        "account_holder_name",
        "applicant_full_name",
        "father_name",
        "mother_name",
        "nominee_name",
    }:
        return "name"
    if field == "date_of_birth":
        return "date"
    if field == "aadhaar":
        return "aadhaar"
    if field == "phone":
        return "phone"
    if field == "email":
        return "email"
    if field in {"address", "permanent_address"}:
        return "address"
    if field in {
        "pan",
        "passport_number",
        "driving_licence_number",
        "account_number",
        "ifsc",
        "pin_code",
        "gender",
    }:
        return "identifier"
    return "generic"


def detect_value_kind(value) -> str | None:
    text = stringify(value)
    if text is None:
        return None
    if "@" in text and re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", normalize_email(text)):
        return "email"
    identifier = normalize_identifier(text)
    if identifier and _PAN_RE.fullmatch(identifier):
        return "pan"
    if identifier and _IFSC_RE.fullmatch(identifier):
        return "ifsc"
    aadhaar = normalize_aadhaar(text)
    if aadhaar and _AADHAAR_MASK_RE.fullmatch(aadhaar) and sum(ch.isdigit() for ch in aadhaar) >= 4:
        if len(re.sub(r"\D", "", aadhaar)) == 12 or "X" in aadhaar or "*" in aadhaar:
            return "aadhaar"
    phone = normalize_phone(text)
    if phone and len(phone) == 10:
        return "phone"
    if parse_date(text):
        return "date"
    return None


def aadhaar_is_masked(value: str | None) -> bool:
    if not value:
        return False
    return any(ch in "X*" for ch in value)


def canonicalize_pan(value) -> str | None:
    """Uppercase compact PAN when the value already matches the 10-character format."""
    text = stringify(value)
    if not text:
        return None
    ident = normalize_identifier(text)
    if ident and _PAN_RE.fullmatch(ident):
        return ident
    return None


def valid_pan_value(value) -> bool:
    return canonicalize_pan(value) is not None


def valid_aadhaar_value(value) -> bool:
    text = stringify(value)
    if not text:
        return False
    compact = normalize_aadhaar(text)
    if not compact or not _AADHAAR_MASK_RE.fullmatch(compact):
        return False
    digit_count = sum(ch.isdigit() for ch in compact)
    if digit_count < 4:
        return False
    digits_only = re.sub(r"\D", "", compact)
    if len(digits_only) == 12 and digits_only.isdigit() and "X" not in compact and "*" not in compact:
        return True
    if len(compact) == 12 and ("X" in compact or "*" in compact):
        return True
    return False


def valid_identifier_value(field: str, value) -> bool:
    if field == "pan":
        return valid_pan_value(value)
    if field == "aadhaar":
        return valid_aadhaar_value(value)
    return True


def aadhaar_digit_string(value) -> str | None:
    text = stringify(value)
    if not text:
        return None
    digits = re.sub(r"\D", "", text)
    if len(digits) == 12 and digits.isdigit():
        return digits
    return None


def sixteen_digit_strings_in_fields(fields: dict | None) -> list[str]:
    from app.services.field_mapping_service import field_raw_value

    sequences: list[str] = []
    for raw in (fields or {}).values():
        text = stringify(field_raw_value(raw))
        if not text:
            continue
        digits = re.sub(r"\D", "", text)
        if len(digits) == 16 and digits.isdigit():
            sequences.append(digits)
    return sequences


def is_aadhaar_vid_twelve_digit_prefix(value, fields: dict | None) -> bool:
    digits = aadhaar_digit_string(value)
    if not digits:
        return False
    for sixteen in sixteen_digit_strings_in_fields(fields):
        if sixteen.startswith(digits):
            return True
    return False


def acceptable_kyc_aadhaar_value(value, fields: dict | None = None) -> bool:
    if not valid_aadhaar_value(value):
        return False
    if fields and is_aadhaar_vid_twelve_digit_prefix(value, fields):
        return False
    return True


def _iso_date(year: int, month: int, day: int) -> str | None:
    if year < 1900 or year > 2100:
        return None
    if month < 1 or month > 12 or day < 1 or day > 31:
        return None
    try:
        from datetime import date

        parsed = date(year, month, day)
    except ValueError:
        return None
    return parsed.isoformat()
