"""Cross-data consistency checks from Cross Data Consistancy.xlsx matrix."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from rapidfuzz import fuzz

from app.services.matching_service import score_values
from app.services.normalization_service import compact_label, stringify

_MATRIX_PATH = Path(__file__).resolve().parent.parent / "data" / "data_consistency_matrix.json"

_RULE_DOC_PATTERNS: dict[str, tuple[str, ...]] = {
    "gst": ("gst", "gstin", "goodsandservice"),
    "coi": ("coi", "certificateofincorporation", "incorporation", "certincorp"),
    "moa": ("moa", "memorandum", "memorandumofassociation"),
    "aoa": ("aoa", "articlesofassociation", "articles"),
    "ubo_ca": ("ubo", "beneficial", "charteredaccountant", "cacertificate"),
    "br": ("boardresolution", "resolution", "br"),
    "debit_card_application": ("debitcard", "debit", "cardapplication"),
    "cib": ("cib", "corporateinternet", "internetbanking"),
}

_CROSS_ENTITY_RULES: tuple[tuple[str, str, str, str], ...] = (
    ("entity.cin", "CIN", "onboarding_form", "coi"),
    ("entity.company_name", "Name", "onboarding_form", "coi"),
    ("entity.date_of_incorporation", "Date of Incorporation", "onboarding_form", "coi"),
    ("entity.gstin", "GSTIN Number", "onboarding_form", "gst"),
    ("entity.legal_name", "Legal Name", "onboarding_form", "gst"),
)

_DIRECTOR_CROSS_RULES: tuple[tuple[str, str], ...] = (
    ("director.name", "Name"),
    ("director.pan", "PAN Number"),
    ("director.dob", "DOB"),
    ("director.aadhaar", "Aadhaar Number"),
)


@lru_cache(maxsize=1)
def load_consistency_matrix() -> dict:
    with _MATRIX_PATH.open(encoding="utf-8") as handle:
        return json.load(handle)


def classify_rule_document_type(document: dict) -> str | None:
    blob = compact_label(f"{document.get('document_type') or ''} {document.get('filename') or ''}")
    for rule_key, tokens in _RULE_DOC_PATTERNS.items():
        if any(token in blob for token in tokens):
            return rule_key
    return None


def expected_fields_for(rule_key: str) -> list[str]:
    matrix = load_consistency_matrix()
    block = matrix.get(rule_key) or {}
    return list(block.get("expected_fields") or [])


def audit_extracted_fields(fields: dict, expected: list[str]) -> tuple[list[str], list[str]]:
    """Return (present_expected, missing_expected) using label fuzzy match."""
    if not expected:
        return [], []
    present_labels = []
    for label, value in (fields or {}).items():
        if _has_value(value):
            present_labels.append(label)
    present_expected: list[str] = []
    missing: list[str] = []
    present_compact = {compact_label(label): label for label in present_labels}
    for expected_label in expected:
        target = compact_label(expected_label)
        if target in present_compact and _has_value(fields.get(present_compact[target])):
            present_expected.append(expected_label)
            continue
        matched = False
        for compact, original in present_compact.items():
            if fuzz.token_set_ratio(target, compact) >= 88:
                if _has_value(fields.get(original)):
                    present_expected.append(expected_label)
                    matched = True
                    break
        if not matched:
            missing.append(expected_label)
    return present_expected, missing


def run_data_consistency_checks(
    customer_type: str,
    form_fields: dict,
    business_documents: list[dict],
    directors: list[dict],
) -> list[dict]:
    checks: list[dict] = []

    checks.extend(_form_matrix_checks(form_fields, customer_type))

    gst_documents = [document for document in business_documents if document.get("rule_document_type") == "gst"]
    coi_documents = [document for document in business_documents if document.get("rule_document_type") == "coi"]
    aoa_documents = [document for document in business_documents if document.get("rule_document_type") == "aoa"]
    ubo_documents = [document for document in business_documents if document.get("rule_document_type") == "ubo_ca"]
    br_documents = [document for document in business_documents if document.get("rule_document_type") == "br"]
    for document in business_documents:
        if document.get("rule_document_type") in {"gst", "coi", "aoa"}:
            continue
        rule_key = document.get("rule_document_type") or "unknown"
        expected = expected_fields_for(rule_key) if rule_key != "unknown" else []
        if rule_key == "ubo_ca":
            if document is not ubo_documents[0]:
                continue  # one UBO / CA disclosure is validated once, whatever its section count
            from app.services.ubo_extraction_service import unify_ubo_fields

            _, missing = unify_ubo_fields([doc.get("fields") or {} for doc in ubo_documents], expected)
            present = [label for label in expected if label not in missing]
        elif rule_key == "br":
            if document is not br_documents[0]:
                continue
            from app.services.br_extraction_service import unify_br_fields

            _, missing = unify_br_fields([doc.get("fields") or {} for doc in br_documents], expected)
            present = [label for label in expected if label not in missing]
        else:
            present, missing = audit_extracted_fields(document.get("fields") or {}, expected)
        if missing:
            checks.append(
                {
                    "description": f"Missing expected fields on {document.get('title') or rule_key}",
                    "status": "MISSING_FIELD",
                    "document_id": document.get("document_id"),
                    "missing_fields": missing,
                    "present_fields": present,
                }
            )
    if gst_documents:
        from app.services.gst_extraction_service import collect_gst_fields, gst_missing_labels

        expected = expected_fields_for("gst")
        found = collect_gst_fields(*(document.get("fields") or {} for document in gst_documents))
        missing = gst_missing_labels(found, expected)
        if missing:
            checks.append(
                {
                    "description": "Missing expected fields on GST",
                    "status": "MISSING_FIELD",
                    "document_id": gst_documents[0].get("document_id"),
                    "missing_fields": missing,
                    "present_fields": [label for label in expected if label not in missing],
                }
            )
    if coi_documents:
        from app.services.coi_extraction_service import coi_missing_labels, collect_coi_fields

        expected = expected_fields_for("coi")
        found = collect_coi_fields(*(document.get("fields") or {} for document in coi_documents))
        missing = coi_missing_labels(found, expected)
        if missing:
            checks.append(
                {
                    "description": "Missing expected fields on COI",
                    "status": "MISSING_FIELD",
                    "document_id": coi_documents[0].get("document_id"),
                    "missing_fields": missing,
                    "present_fields": [label for label in expected if label not in missing],
                }
            )
    if aoa_documents:
        from app.services.aoa_extraction_service import aoa_missing_labels, director_rows, promote_aoa_columns

        rows: list[dict] = []
        for document in aoa_documents:
            rows.extend(director_rows((document.get("fields") or {}).get("Director")))
        expected = expected_fields_for("aoa")
        missing = aoa_missing_labels(promote_aoa_columns({"Director": rows}), expected)
        if missing:
            checks.append(
                {
                    "description": "Missing expected fields on AOA",
                    "status": "MISSING_FIELD",
                    "document_id": aoa_documents[0].get("document_id"),
                    "missing_fields": missing,
                    "present_fields": [label for label in expected if label not in missing],
                }
            )

    for director in directors:
        checks.extend(_director_checks(director, customer_type))

    if customer_type == "entity":
        checks.extend(_cross_entity_checks(form_fields, business_documents))

    return checks


def _form_matrix_checks(form_fields: dict, customer_type: str) -> list[dict]:
    rule_key = "onboarding_form" if customer_type == "entity" else "individual"
    expected = expected_fields_for(rule_key)
    present, missing = audit_extracted_fields(form_fields, expected)
    if not missing:
        return []
    return [
        {
            "description": f"Missing expected fields on {rule_key.replace('_', ' ')}",
            "status": "MISSING_FIELD",
            "missing_fields": missing,
            "present_fields": present,
        }
    ]


def _director_checks(director: dict, customer_type: str) -> list[dict]:
    checks: list[dict] = []
    rule_key = "individual"
    expected = expected_fields_for(rule_key)

    for slot, document in (director.get("identity_documents") or {}).items():
        fields = document.get("fields") or {}
        present, missing = audit_extracted_fields(fields, expected)
        if missing:
            checks.append(
                {
                    "description": f"Missing KYC fields for {director.get('label')} ({slot})",
                    "status": "MISSING_FIELD",
                    "director_id": director.get("director_id"),
                    "document_slot": slot,
                    "missing_fields": missing,
                    "present_fields": present,
                }
            )

        form_fields = director.get("form_fields") or {}
        for rule_id, label in _DIRECTOR_CROSS_RULES:
            form_val = _value_for_label(form_fields, label)
            doc_val = _value_for_label(fields, label)
            if form_val is None and doc_val is None:
                continue
            check = _compare_values(rule_id, form_val, doc_val, director.get("label"), slot)
            if check:
                checks.append(check)

    return checks


def _cross_entity_checks(form_fields: dict, business_documents: list[dict]) -> list[dict]:
    by_rule: dict[str, dict] = {}
    by_rule["onboarding_form"] = {"fields": form_fields}
    for document in business_documents:
        rule_key = document.get("rule_document_type")
        if rule_key:
            by_rule[rule_key] = document

    checks: list[dict] = []
    for rule_id, label, left_key, right_key in _CROSS_ENTITY_RULES:
        left = by_rule.get(left_key) or {}
        right = by_rule.get(right_key) or {}
        left_val = _value_for_label(left.get("fields") or {}, label)
        right_val = _value_for_label(right.get("fields") or {}, label)
        if left_val is None and right_val is None:
            continue
        check = _compare_values(
            rule_id,
            left_val,
            right_val,
            left_key,
            right_key,
        )
        if check:
            checks.append(check)
    return checks


def _compare_values(rule_id: str, left, right, left_source: str, right_source: str) -> dict | None:
    if left is None or right is None:
        return {
            "description": f"Compare {rule_id.replace('.', ' ')}",
            "status": "NOT_AVAILABLE",
            "left_source": left_source,
            "right_source": right_source,
            "left_value": left,
            "right_value": right,
        }
    field = rule_id.split(".")[-1]
    canonical = {
        "cin": "cin",
        "company_name": "account_holder_name",
        "date_of_incorporation": "date_of_birth",
        "gstin": "gstin",
        "legal_name": "company_name",
        "name": "account_holder_name",
        "pan": "pan",
        "dob": "date_of_birth",
        "aadhaar": "aadhaar",
    }.get(field, "account_holder_name")
    score, _masked = score_values(canonical, left, right)
    status = "MATCHED" if score is not None and score > 45 else "NOT_MATCHED"
    return {
        "description": f"Cross-check {rule_id.replace('.', ' ')}",
        "status": status,
        "left_source": left_source,
        "right_source": right_source,
        "left_value": stringify(left),
        "right_value": stringify(right),
        "match_score": score,
    }


def _value_for_label(fields: dict, expected_label: str) -> object | None:
    target = compact_label(expected_label)
    for label, value in (fields or {}).items():
        if compact_label(label) == target and _has_value(value):
            return _unwrap(value)
        if fuzz.token_set_ratio(target, compact_label(label)) >= 88 and _has_value(value):
            return _unwrap(value)
    return None


def _unwrap(value) -> object | None:
    if isinstance(value, dict) and "value" in value:
        return value.get("value")
    return value


def _has_value(value) -> bool:
    unwrapped = _unwrap(value)
    if unwrapped is None:
        return False
    return bool(str(unwrapped).strip())


def matrix_title(rule_key: str) -> str:
    matrix = load_consistency_matrix()
    block = matrix.get(rule_key) or {}
    return block.get("title") or rule_key.replace("_", " ").title()
