"""Detect KYC document kind from model type, filename, and extracted field labels."""

from app.services.field_mapping_service import field_raw_value, identifier_label_disqualified
from app.services.normalization_service import compact_label, parse_date, stringify, valid_pan_value

KYC_KIND_AADHAAR = "aadhaar"
KYC_KIND_PAN = "pan"
KYC_KIND_PASSPORT = "passport"
KYC_KIND_DRIVING_LICENCE = "driving_licence"


def classify_kyc_document(
    document_type: str | None,
    filename: str | None = None,
    fields: dict | None = None,
) -> frozenset[str]:
    """Return document kinds for recovery/fallback (not form documents)."""
    kinds: set[str] = set()
    blob = _blob(document_type, filename)
    kinds |= _kinds_from_blob(blob)
    kinds |= _kinds_from_fields(fields or {}, document_type)
    return frozenset(kinds)


def expected_pan_aadhaar_targets(
    document_type: str | None,
    filename: str | None = None,
    fields: dict | None = None,
) -> frozenset[str]:
    targets: set[str] = set()
    kinds = classify_kyc_document(document_type, filename, fields)
    if KYC_KIND_AADHAAR in kinds:
        targets.add("aadhaar")
    if KYC_KIND_PAN in kinds:
        targets.add("pan")
    return frozenset(targets)


def _kinds_from_blob(blob: str) -> set[str]:
    kinds: set[str] = set()
    if "aadhaar" in blob or "uidai" in blob:
        kinds.add(KYC_KIND_AADHAAR)
    if any(token in blob for token in ("pan", "permanentaccount", "incometax", "taxdepartment")):
        kinds.add(KYC_KIND_PAN)
    if "passport" in blob:
        kinds.add(KYC_KIND_PASSPORT)
    if any(token in blob for token in ("drivinglicence", "drivinglicense", "transportdepartment", "rto")):
        kinds.add(KYC_KIND_DRIVING_LICENCE)
    return kinds


def _kinds_from_fields(fields: dict, document_type: str | None) -> set[str]:
    kinds: set[str] = set()
    label_blob = ""
    for key in fields:
        compact = compact_label(key)
        label_blob += compact
        if any(token in compact for token in ("aadhaar", "uidai")) or compact in {"uid", "uidnumber"}:
            kinds.add(KYC_KIND_AADHAAR)
        if compact == "aadhaarvid" or (identifier_label_disqualified(key) and "vid" in compact):
            kinds.add(KYC_KIND_AADHAAR)
        if any(token in compact for token in ("pan", "permanentaccount")):
            kinds.add(KYC_KIND_PAN)
        if "passport" in compact:
            kinds.add(KYC_KIND_PASSPORT)
        if any(token in compact for token in ("drivinglicence", "drivinglicense", "dlnumber")):
            kinds.add(KYC_KIND_DRIVING_LICENCE)

    dt = compact_label(document_type or "")
    if "govtofindia" in dt or "governmentofindia" in dt or "identitycard" in dt:
        if _looks_like_aadhaar_card(label_blob, fields):
            kinds.add(KYC_KIND_AADHAAR)

    for key, raw in fields.items():
        text = stringify(field_raw_value(raw))
        if text and valid_pan_value(text) and "pan" in compact_label(key):
            kinds.add(KYC_KIND_PAN)

    return kinds


def _looks_like_aadhaar_card(label_blob: str, fields: dict) -> bool:
    if any(token in label_blob for token in ("gender", "dob", "dateofbirth", "yearofbirth")):
        return True
    for key, raw in fields.items():
        text = stringify(field_raw_value(raw))
        if not text:
            continue
        compact = compact_label(key)
        if "name" in compact and "father" not in compact and "mother" not in compact:
            return True
        if parse_date(text) and ("birth" in compact or "dob" in compact):
            return True
    return False


def _blob(document_type: str | None, filename: str | None) -> str:
    return compact_label(f"{document_type or ''} {filename or ''}")
