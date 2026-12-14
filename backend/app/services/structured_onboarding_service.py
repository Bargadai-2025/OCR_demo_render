"""Build entity / director / business JSON for Tab 3 (Cross Data Consistency view)."""

from __future__ import annotations

import re

from app.services.data_consistency_service import (
    audit_extracted_fields,
    classify_rule_document_type,
    expected_fields_for,
    load_consistency_matrix,
    matrix_title,
    run_data_consistency_checks,
)
from app.services.field_mapping_service import (
    map_extracted_fields,
    source_document_label,
    unpack_extracted_field,
)
from app.services.kyc_document_classifier import (
    KYC_KIND_AADHAAR,
    KYC_KIND_DRIVING_LICENCE,
    KYC_KIND_PAN,
    KYC_KIND_PASSPORT,
    classify_kyc_document,
)
from app.services.normalization_service import canonicalize_pan, compact_label

_IDENTITY_KINDS = frozenset(
    {
        KYC_KIND_AADHAAR,
        KYC_KIND_PAN,
        KYC_KIND_PASSPORT,
        KYC_KIND_DRIVING_LICENCE,
    }
)

_ENTITY_CANONICALS = frozenset(
    {
        "company_name",
        "firm_name",
        "cin",
        "gstin",
        "llpin",
        "registered_address",
        "address",
        "phone",
        "email",
        "date_of_birth",
        "pan",
        "aadhaar",
    }
)

_BUSINESS_TOKENS = (
    "incorporation",
    "certificate",
    "moa",
    "aoa",
    "gst",
    "partnership",
    "memorandum",
    "articles",
    "deed",
    "registration",
    "incorp",
    "resolution",
    "ubo",
    "cib",
    "debitcard",
)


def assemble_structured_onboarding(form_doc: dict, kyc_docs: list[dict]) -> dict:
    customer_type = _infer_customer_type(form_doc)
    from app.services.onboarding_form_sections import map_onboarding_form

    form_sections = map_onboarding_form(form_doc)
    form_fields = form_sections["entity"]

    business_documents: list[dict] = []
    identity_docs: list[dict] = []

    for index, doc in enumerate(kyc_docs):
        rule_key = classify_rule_document_type(doc)
        kinds = classify_kyc_document(doc.get("document_type"), doc.get("filename"), doc.get("fields"))
        if rule_key or (_is_business_document(doc) and not (kinds & _IDENTITY_KINDS)):
            if not rule_key:
                rule_key = _guess_rule_key(doc)
            business_documents.append(_business_document_snapshot(doc, index, rule_key))
        else:
            identity_docs.append(doc)

    _unify_gst_snapshot_missing(business_documents)
    _unify_coi_snapshot_missing(business_documents)
    _unify_aoa_snapshot_missing(business_documents)
    _unify_ubo_snapshot(business_documents)
    _unify_br_snapshot(business_documents)
    directors = _build_directors(form_doc, identity_docs)
    checks = run_data_consistency_checks(customer_type, form_fields, business_documents, directors)

    matrix = load_consistency_matrix()
    form_rule = "onboarding_form" if customer_type == "entity" else "individual"
    _, form_missing = audit_extracted_fields(form_fields, expected_fields_for(form_rule))

    return {
        "customer_type": customer_type,
        "consistency_matrix_version": matrix_title(form_rule),
        "onboarding_form": {
            "title": matrix.get(form_rule, {}).get("title") or "Onboarding Form",
            "expected_fields": expected_fields_for(form_rule),
            "missing_expected_fields": form_missing,
            "fields": form_fields,
        },
        "entity": {
            "fields": _entity_fields_from_form(form_doc),
            "business_documents": business_documents,
        },
        "directors": directors,
        "data_consistency_checks": checks,
    }


def _unify_gst_snapshot_missing(documents: list[dict]) -> None:
    """GST missing list is for the whole certificate, not each page record."""
    gst_documents = [document for document in documents if document.get("rule_document_type") == "gst"]
    if not gst_documents:
        return
    from app.services.gst_extraction_service import collect_gst_fields, gst_missing_labels

    expected = expected_fields_for("gst")
    found = collect_gst_fields(*(document.get("fields") or {} for document in gst_documents))
    missing = gst_missing_labels(found, expected)
    for document in gst_documents:
        document["missing_expected_fields"] = missing


def _unify_coi_snapshot_missing(documents: list[dict]) -> None:
    """COI missing list is for the whole certificate, not each page record."""
    coi_documents = [document for document in documents if document.get("rule_document_type") == "coi"]
    if not coi_documents:
        return
    from app.services.coi_extraction_service import coi_missing_labels, collect_coi_fields

    expected = expected_fields_for("coi")
    found = collect_coi_fields(*(document.get("fields") or {} for document in coi_documents))
    missing = coi_missing_labels(found, expected)
    for document in coi_documents:
        document["missing_expected_fields"] = missing


def _unify_aoa_snapshot_missing(documents: list[dict]) -> None:
    aoa_documents = [document for document in documents if document.get("rule_document_type") == "aoa"]
    if not aoa_documents:
        return
    from app.services.aoa_extraction_service import aoa_missing_labels, director_rows, promote_aoa_columns

    rows: list[dict] = []
    for document in aoa_documents:
        rows.extend(director_rows((document.get("fields") or {}).get("Director")))
    missing = aoa_missing_labels(promote_aoa_columns({"Director": rows}), expected_fields_for("aoa"))
    for document in aoa_documents:
        document["missing_expected_fields"] = missing


def _unify_ubo_snapshot(documents: list[dict]) -> None:
    """A UBO / CA disclosure split into several documents is validated as one."""
    ubo_documents = [document for document in documents if document.get("rule_document_type") == "ubo_ca"]
    if len(ubo_documents) < 2:
        return
    from app.services.ubo_extraction_service import unify_ubo_fields, with_unified_ubo

    labeled, missing = unify_ubo_fields(
        [document.get("fields") or {} for document in ubo_documents], expected_fields_for("ubo_ca")
    )
    for document in ubo_documents:
        document["fields"] = with_unified_ubo(document.get("fields") or {}, labeled)
        document["missing_expected_fields"] = missing


def _unify_br_snapshot(documents: list[dict]) -> None:
    """A board resolution split into several documents is validated as one."""
    br_documents = [document for document in documents if document.get("rule_document_type") == "br"]
    if len(br_documents) < 2:
        return
    from app.services.br_extraction_service import unify_br_fields, with_unified_br

    labeled, missing = unify_br_fields(
        [document.get("fields") or {} for document in br_documents], expected_fields_for("br")
    )
    for document in br_documents:
        document["fields"] = with_unified_br(document.get("fields") or {}, labeled)
        document["missing_expected_fields"] = missing


def _guess_rule_key(doc: dict) -> str:
    blob = compact_label(f"{doc.get('document_type') or ''} {doc.get('filename') or ''}")
    for token, key in (
        ("gst", "gst"),
        ("moa", "moa"),
        ("aoa", "aoa"),
        ("coi", "coi"),
        ("incorp", "coi"),
        ("resolution", "br"),
        ("cib", "cib"),
        ("debitcard", "debit_card_application"),
        ("ubo", "ubo_ca"),
    ):
        if token in blob:
            return key
    return "unknown"


def _infer_customer_type(form_doc: dict) -> str:
    profile = _document_profile([form_doc])
    if any(key in profile for key in ("company_name", "firm_name", "cin", "gstin", "llpin")):
        return "entity"
    for page in form_doc.get("pages") or []:
        page_type = page.get("document_type") or form_doc.get("document_type")
        for item in map_extracted_fields(page.get("fields") or {}, page_type):
            label = compact_label(item["original_field_name"])
            if "director" in label or "partner" in label:
                return "entity"
    return "individual"


def _entity_fields_from_form(form_doc: dict) -> dict:
    exported: dict = {}
    for page in form_doc.get("pages") or []:
        page_type = page.get("document_type") or form_doc.get("document_type")
        for item in map_extracted_fields(page.get("fields") or {}, page_type):
            if item["canonical"] not in _ENTITY_CANONICALS:
                continue
            exported[item["original_field_name"]] = item.get("original_value")
    merged = form_doc.get("fields") or {}
    for raw_key, raw_value in merged.items():
        record = unpack_extracted_field(raw_key, raw_value)
        if record.get("canonical") in _ENTITY_CANONICALS and raw_key not in exported:
            exported[raw_key] = record.get("original_value")
    return exported


def _is_business_document(doc: dict) -> bool:
    kinds = classify_kyc_document(
        doc.get("document_type"),
        doc.get("filename"),
        doc.get("fields"),
    )
    if kinds & _IDENTITY_KINDS:
        return False
    blob = compact_label(doc.get("document_type") or "") + compact_label(doc.get("filename") or "")
    return any(token in blob for token in _BUSINESS_TOKENS)


def _business_document_snapshot(doc: dict, index: int, rule_key: str) -> dict:
    fields = _export_fields(doc, rule_key)
    if rule_key == "ubo_ca":
        from app.services.ubo_extraction_service import ubo_missing_labels

        missing = ubo_missing_labels(fields, expected_fields_for(rule_key))
    elif rule_key == "br":
        from app.services.br_extraction_service import br_missing_labels, people_from_labeled

        individuals, directors, address, entity = people_from_labeled(fields)
        missing = br_missing_labels(individuals, directors, expected_fields_for(rule_key), address, entity)
    else:
        _, missing = audit_extracted_fields(fields, expected_fields_for(rule_key))
    return {
        "document_id": f"business-{index + 1}",
        "rule_document_type": rule_key,
        "title": matrix_title(rule_key),
        "document_type": doc.get("document_type"),
        "filename": doc.get("filename"),
        "page_numbers": [page.get("page") for page in doc.get("pages") or [] if page.get("page")],
        "expected_fields": expected_fields_for(rule_key),
        "missing_expected_fields": missing,
        "fields": fields,
    }


def _export_fields(doc: dict, rule_key: str | None = None) -> dict:
    if rule_key == "aoa" and "business_fields" in doc:
        return dict(doc.get("business_fields") or {})
    if doc.get("business_fields"):
        return dict(doc["business_fields"])
    merged: dict = {}
    for page in doc.get("pages") or []:
        page_type = page.get("document_type") or doc.get("document_type")
        for item in map_extracted_fields(page.get("fields") or {}, page_type):
            merged[item["original_field_name"]] = item.get("original_value")
    for key, raw in (doc.get("fields") or {}).items():
        if key in merged:
            continue
        record = unpack_extracted_field(key, raw)
        merged[key] = record.get("original_value")
    return merged


def _identity_slot_label(doc: dict) -> str | None:
    kinds = classify_kyc_document(doc.get("document_type"), doc.get("filename"), doc.get("fields"))
    label = source_document_label(doc)
    if KYC_KIND_AADHAAR in kinds or label == "aadhaar":
        return "aadhaar"
    if KYC_KIND_PAN in kinds or label == "pan":
        return "pan"
    if KYC_KIND_PASSPORT in kinds or label == "passport":
        return "passport"
    if KYC_KIND_DRIVING_LICENCE in kinds or "driving" in label:
        return "driving_licence"
    return label if label not in ("kyc", "") else "other"


def _holder_key(doc: dict, fallback_index: int) -> str:
    profile = _document_profile([doc])
    name_slot = profile.get("account_holder_name")
    if name_slot and name_slot.get("normalized"):
        return f"name:{name_slot['normalized'][0]}"
    pan_slot = profile.get("pan")
    if pan_slot and pan_slot.get("values"):
        pan = canonicalize_pan(pan_slot["values"][0])
        if pan:
            return f"pan:{pan}"
    return f"unassigned:{fallback_index}"


_ENTITY_PAN_LETTERS = frozenset("CFTHBLJAG")
_COMPANY_NAME_RE = re.compile(r"\b(pvt|private|ltd|limited|llp|llc|inc|corp|corporation|company)\b", re.IGNORECASE)


def _is_company_identity(doc: dict) -> bool:
    """A PAN card issued to the company (or another entity) is not a person's identity document."""
    if _identity_slot_label(doc) != "pan":
        return False
    profile = _document_profile([doc])
    pan_slot = profile.get("pan")
    for value in (pan_slot or {}).get("values") or []:
        pan = canonicalize_pan(value)
        if pan and pan[3] in _ENTITY_PAN_LETTERS:
            return True
    name_slot = profile.get("account_holder_name")
    names = (name_slot or {}).get("values") or []
    return any(_COMPANY_NAME_RE.search(str(name)) for name in names)


def _build_directors(form_doc: dict, identity_docs: list[dict]) -> list[dict]:
    # Company PAN cards are kept out of the people list; they are not a director's document.
    identity_docs = [doc for doc in identity_docs if not _is_company_identity(doc)]
    form_by_index = _director_fields_from_form(form_doc)
    buckets: dict[str, list[dict]] = {}
    keys_in_order: list[str] = []

    for index, doc in enumerate(identity_docs):
        key = _holder_key(doc, index)
        if key not in buckets:
            buckets[key] = []
            keys_in_order.append(key)
        buckets[key].append(doc)

    directors: list[dict] = []
    used_form_indexes: set[int] = set()
    for director_index, holder_key in enumerate(keys_in_order, start=1):
        docs = buckets[holder_key]
        identity_documents: dict = {}
        for doc in docs:
            slot = _identity_slot_label(doc) or "other"
            if slot in identity_documents:
                slot = f"{slot}_{len(identity_documents) + 1}"
            fields = _export_fields(doc)
            _, missing = audit_extracted_fields(fields, expected_fields_for("individual"))
            identity_documents[slot] = {
                "document_id": f"D{director_index}-{slot}",
                "document_type": doc.get("document_type"),
                "filename": doc.get("filename"),
                "page_numbers": [p.get("page") for p in doc.get("pages") or [] if p.get("page")],
                "expected_fields": expected_fields_for("individual"),
                "missing_expected_fields": missing,
                "fields": fields,
            }

        form_fields = _take_form_fields(form_by_index, holder_key, used_form_indexes)

        directors.append(
            {
                "director_id": f"D{director_index}",
                "label": f"Director {director_index}",
                "form_fields": form_fields,
                "identity_documents": identity_documents,
            }
        )

    # Form directors who were not the same person as a KYC document stay their own records.
    next_index = len(directors) + 1
    for idx in sorted(form_by_index):
        if idx in used_form_indexes:
            continue
        directors.append(
            {
                "director_id": f"D{next_index}",
                "label": f"Director {next_index}",
                "form_fields": form_by_index[idx],
                "identity_documents": {},
            }
        )
        next_index += 1

    if not directors:
        directors.append(
            {
                "director_id": "D1",
                "label": "Director 1",
                "form_fields": _primary_applicant_form_fields(form_doc),
                "identity_documents": {},
            }
        )

    return directors


def _take_form_fields(form_by_index: dict[int, dict], holder_key: str, used: set[int]) -> dict:
    """Attach only the form person whose PAN or name is this holder. Never another director's details."""
    pan = holder_key.split(":", 1)[1] if holder_key.startswith("pan:") else ""
    name = holder_key.split(":", 1)[1] if holder_key.startswith("name:") else ""
    pan = compact_label(pan)
    name = compact_label(name)
    for idx, fields in form_by_index.items():
        if idx in used:
            continue
        from app.services.normalization_service import canonicalize_pan

        form_pan = compact_label(canonicalize_pan(fields.get("PAN Number") or "") or "")
        holder_pan = compact_label(canonicalize_pan(pan) or pan)
        form_name = compact_label(fields.get("Name") or "")
        same_pan = bool(holder_pan and form_pan and holder_pan == form_pan)
        same_name = bool(name and form_name and _close_name(name, form_name))
        if same_pan or (not form_pan and same_name) or (not holder_pan and same_name):
            used.add(idx)
            return fields
    return {}


def _close_name(left: str, right: str) -> bool:
    if not left or not right:
        return False
    if left == right:
        return True
    longer, shorter = (left, right) if len(left) >= len(right) else (right, left)
    return longer.endswith(shorter) and 0 < len(longer) - len(shorter) <= 4


def _director_fields_from_form(form_doc: dict) -> dict[int, dict]:
    """People named on form pages 1–6, under the individual labels. KYC documents are not read."""
    from app.services.onboarding_form_sections import map_onboarding_form

    people = map_onboarding_form(form_doc)["individuals"]
    if people:
        return {index: _flat_form_person(person) for index, person in enumerate(people, start=1)}

    by_index: dict[int, dict] = {}
    for page in form_doc.get("pages") or []:
        page_type = page.get("document_type") or form_doc.get("document_type")
        for item in map_extracted_fields(page.get("fields") or {}, page_type):
            index = _director_index_from_label(item["original_field_name"])
            if index is None:
                continue
            bucket = by_index.setdefault(index, {})
            bucket[item["original_field_name"]] = item.get("original_value")
    return by_index


def _flat_form_person(person: dict) -> dict:
    if not any(isinstance(person.get(group), dict) for group in ("Form Details", "PAN")):
        return {key: value for key, value in person.items() if isinstance(value, str) and value}
    flat: dict = {}
    drop = {"Aadhaar Number", "Father / Spouse / Guardian Name"}
    for group in ("Form Details", "PAN"):
        block = person.get(group)
        if not isinstance(block, dict):
            continue
        for key, value in block.items():
            if value and key not in flat and key not in drop:
                flat[key] = value
    return flat


def _director_index_from_label(label: str) -> int | None:
    compact = compact_label(label)
    if "director" not in compact and "partner" not in compact and "signatory" not in compact:
        return None
    match = re.search(r"(?:director|partner|signatory).*?(\d+)", compact)
    if match:
        return int(match.group(1))
    if compact.startswith("director") or compact.startswith("partner"):
        return 1
    return None


def _primary_applicant_form_fields(form_doc: dict) -> dict:
    profile_keys = (
        "account_holder_name",
        "pan",
        "aadhaar",
        "date_of_birth",
        "din",
        "phone",
        "email",
        "address",
    )
    exported: dict = {}
    for page in form_doc.get("pages") or []:
        page_type = page.get("document_type") or form_doc.get("document_type")
        for item in map_extracted_fields(page.get("fields") or {}, page_type):
            if item["canonical"] not in profile_keys and "director" not in compact_label(
                item["original_field_name"]
            ):
                continue
            exported[item["original_field_name"]] = item.get("original_value")
    return exported


def _document_profile(documents: list[dict]) -> dict:
    from app.services.verification_service import _profile

    return _profile(documents)
