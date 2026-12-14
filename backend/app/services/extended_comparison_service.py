"""Extended form-vs-Aadhaar/PAN comparisons (Tab 2 wide table)."""

from app.services.confidence_service import sort_key
from app.services.field_mapping_service import (
    is_noise_field,
    map_extracted_fields,
    source_document_label,
)
from app.services.kyc_document_classifier import KYC_KIND_AADHAAR, KYC_KIND_PAN, classify_kyc_document


def list_form_extraction_fields(form_doc: dict) -> list[dict]:
    """All non-noise fields extracted from the form with original labels (tests / optional use)."""
    from app.services.field_mapping_service import display_name_for

    entries: list[dict] = []
    seen: set[tuple] = set()
    for page in form_doc.get("pages") or []:
        page_type = page.get("document_type") or form_doc.get("document_type")
        for item in map_extracted_fields(page.get("fields") or {}, page_type):
            canonical = item["canonical"]
            if is_noise_field(canonical):
                continue
            dedupe_key = (page.get("page"), item["original_field_name"], canonical)
            if dedupe_key in seen:
                continue
            seen.add(dedupe_key)
            entries.append(
                {
                    "page": page.get("page"),
                    "field_label": item["original_field_name"],
                    "canonical_field": canonical,
                    "display_name": display_name_for(canonical),
                    "value": item["original_value"],
                }
            )
    entries.sort(key=lambda row: (row.get("page") or 0, row["field_label"]))
    return entries


def _extended_canonical_fields(form_doc: dict, form_profile: dict) -> list[str]:
    fields = set(form_profile.keys())
    for page in form_doc.get("pages") or []:
        page_type = page.get("document_type") or form_doc.get("document_type")
        for item in map_extracted_fields(page.get("fields") or {}, page_type):
            if not is_noise_field(item["canonical"]):
                fields.add(item["canonical"])
    return sorted(fields, key=sort_key)


def _compare_to_kyc_kind(canonical: str, kinds: frozenset) -> bool:
    if is_noise_field(canonical):
        return False
    if canonical == "aadhaar":
        return KYC_KIND_AADHAAR in kinds
    if canonical == "pan":
        return KYC_KIND_PAN in kinds
    if canonical in {"passport_number", "driving_licence_number"}:
        return False
    return KYC_KIND_AADHAAR in kinds or KYC_KIND_PAN in kinds


def assemble_extended_comparison(form_doc: dict, kyc_docs: list[dict]) -> dict:
    from app.services.verification_service import (
        _align_profiles,
        _compare_field,
        _profile,
        _source_column_label,
        _wide_comparison,
    )

    form_profile = _profile([form_doc])
    canonicals = _extended_canonical_fields(form_doc, form_profile)

    document_comparisons: list[dict] = []
    for index, kyc_doc in enumerate(kyc_docs):
        kinds = classify_kyc_document(
            kyc_doc.get("document_type"),
            kyc_doc.get("filename"),
            kyc_doc.get("fields"),
        )
        if KYC_KIND_AADHAAR not in kinds and KYC_KIND_PAN not in kinds:
            continue

        kyc_profile = _profile([kyc_doc])
        aligned_form = dict(form_profile)
        aligned_kyc = dict(kyc_profile)
        _align_profiles(aligned_form, aligned_kyc)

        rows = []
        for field in canonicals:
            if not _compare_to_kyc_kind(field, kinds):
                continue
            row = _compare_field(field, aligned_form.get(field), aligned_kyc.get(field))
            row["source_document"] = source_document_label(kyc_doc)
            row["source_filename"] = kyc_doc.get("filename")
            rows.append(row)

        kind = source_document_label(kyc_doc)
        document_comparisons.append(
            {
                "source_document": f"{kind}::{index}",
                "filename": kyc_doc.get("filename"),
                "document_type": kyc_doc.get("document_type"),
                "status": None,
                "rows": rows,
            }
        )

    comparison, comparison_kyc_columns = _wide_comparison(document_comparisons)
    for column, item in zip(comparison_kyc_columns, document_comparisons, strict=True):
        kind = source_document_label(item)
        label = _source_column_label(kind)
        filename = item.get("filename")
        column["label"] = f"{label} ({filename})" if filename else label

    return {
        "extended_comparison": comparison,
        "extended_comparison_kyc_columns": comparison_kyc_columns,
    }
