import logging
import time

from app.services.audit_service import record_event
from app.services.document_service import (
    cleanup_temp,
    crop_aadhaar_number_region,
    crop_document_number_region,
    crop_identity_details_region,
    crop_name_region,
    crop_pan_number_region,
    prepare_form_pages,
    prepare_pages,
)
from app.services.kyc_document_classifier import (
    KYC_KIND_DRIVING_LICENCE,
    KYC_KIND_PASSPORT,
    classify_kyc_document,
)
from app.services.kyc_field_fallback_service import (
    kyc_field_fallback_plan,
    merge_kyc_field_fallback,
)
from app.services.kyc_aadhaar_extraction_service import refine_kyc_aadhaar_extraction
from app.services.gender_field_service import apply_gender_fallback, has_resolved_gender
from app.services.kyc_identifier_service import (
    apply_pan_fallback,
    expected_kyc_identifiers,
    has_valid_pan,
    kyc_identifier_needs_fallback,
    merge_kyc_identifier_fallback,
    reconcile_identifiers_in_fields,
)
from app.services.session_service import save_page_preview
from app.services.field_mapping_service import resolve_canonical, unpack_extracted_field
from app.services.inference_service import (
    InferenceCallError,
    ModelNotReadyError,
    inference_service,
)
from app.services.name_fallback_service import applicant_name_needs_fallback, merge_name_fallback
from app.utils.json_parser import ExtractionParseError
from app.services.normalization_service import normalize_for_compare, stringify
from app.utils.file_utils import looks_like_pdf, sanitize_filename
from app.services.form_template_service import (
    apply_template_to_page_fields,
    attach_form_individuals,
    extraction_prompt_for_page,
    match_template_from_pdf_bytes,
)

logger = logging.getLogger(__name__)


def extract_document(
    data: bytes,
    filename: str | None,
    session_id: str | None = None,
    doc_id: str | None = None,
    recover_applicant_name: bool = False,
) -> dict:
    safe_name = sanitize_filename(filename)
    started = time.perf_counter()
    logger.info("document extract started filename=%s bytes=%s", safe_name, len(data))
    form_template = None
    if recover_applicant_name and looks_like_pdf(data):
        form_template = match_template_from_pdf_bytes(data)
        if form_template:
            logger.info(
                "form template matched template_id=%s filename=%s",
                form_template.get("template_id"),
                safe_name,
            )
    temp_dir = None
    try:
        if form_template and looks_like_pdf(data):
            # Standalone form extract: all pages at form DPI. Packet path upgrades form pages only.
            temp_dir, pages = prepare_form_pages(data, safe_name)
        else:
            temp_dir, pages = prepare_pages(data, safe_name)
        logger.info("document pages prepared filename=%s page_count=%s", safe_name, len(pages))
        page_results = []
        for page in pages:
            prompt_suffix = None
            if form_template:
                prompt_suffix = extraction_prompt_for_page(form_template, page["page"])
            extracted = inference_service.extract_image(
                page["path"],
                source_filename=safe_name,
                prompt_suffix=prompt_suffix,
            )
            record = {
                "page": page["page"],
                "document_type": extracted.get("document_type"),
                "fields": extracted.get("fields") or {},
            }
            if form_template and prompt_suffix:
                record = apply_template_to_page_fields(record, form_template)
                record = attach_form_individuals(record, extracted)
            if session_id and doc_id:
                record["preview_url"] = save_page_preview(
                    session_id, doc_id, page["page"], page["path"]
                )
            page_results.append(record)
        if recover_applicant_name and page_results:
            if form_template:
                from app.documents.onboarding_form.handwriting import enhance_onboarding_form_pages

                enhance_onboarding_form_pages(temp_dir, pages, page_results, form_template)
            _recover_applicant_name(temp_dir, pages, page_results)
            _recover_document_pan(temp_dir, pages, page_results, safe_name)
            _recover_document_gender(pages, page_results)
        elif page_results:
            _recover_kyc_document(temp_dir, pages, page_results, safe_name)
        merged = merge_page_fields(page_results)
        if form_template:
            merged["form_template_id"] = form_template.get("template_id")
            merged["form_template_title"] = form_template.get("title")
        duration_ms = int((time.perf_counter() - started) * 1000)
        record_event(
            {
                "event": "document_extracted",
                "filename": safe_name,
                "document_type": merged["document_type"],
                "page_count": len(page_results),
                "duration_ms": duration_ms,
                "form_template_id": merged.get("form_template_id"),
                "status": "extracted",
            }
        )
        logger.info(
            "document extracted filename=%s pages=%s document_type=%s form_template=%s duration_ms=%s",
            safe_name,
            len(page_results),
            merged["document_type"],
            merged.get("form_template_id"),
            duration_ms,
        )
        out = {
            "filename": safe_name,
            "document_type": merged["document_type"],
            "page_count": len(page_results),
            "pages": page_results,
            "fields": merged["fields"],
            "conflicts": merged["conflicts"],
            "duration_ms": duration_ms,
        }
        if merged.get("form_template_id"):
            out["form_template_id"] = merged["form_template_id"]
            out["form_template_title"] = merged.get("form_template_title")
        return out
    finally:
        cleanup_temp(temp_dir)


def complete_extracted_pages(
    temp_dir,
    pages: list[dict],
    page_results: list[dict],
    filename: str | None,
    recover_applicant_name: bool,
    session_id: str | None = None,
    doc_id: str | None = None,
    form_template: dict | None = None,
) -> dict:
    """Run form or KYC recovery for an already extracted page group and merge it."""
    safe_name = sanitize_filename(filename)
    if session_id and doc_id:
        for image, record in zip(pages, page_results):
            if not record.get("preview_url"):
                record["preview_url"] = save_page_preview(session_id, doc_id, record["page"], image["path"])
    if recover_applicant_name and page_results:
        if form_template:
            from app.documents.onboarding_form.handwriting import enhance_onboarding_form_pages

            enhance_onboarding_form_pages(temp_dir, pages, page_results, form_template)
        _recover_applicant_name(temp_dir, pages, page_results)
        _recover_document_pan(temp_dir, pages, page_results, safe_name)
        _recover_document_gender(pages, page_results)
    elif page_results:
        _recover_kyc_document(temp_dir, pages, page_results, safe_name)
    merged = merge_page_fields(page_results)
    return {
        "filename": safe_name,
        "document_type": merged["document_type"],
        "page_count": len(page_results),
        "pages": page_results,
        "fields": merged["fields"],
        "conflicts": merged["conflicts"],
        "duration_ms": 0,
    }


def _recover_kyc_document(
    temp_dir,
    pages: list[dict],
    page_results: list[dict],
    filename: str,
) -> None:
    page = page_results[0]
    document_type = page.get("document_type")
    page_path = pages[0]["path"]
    fields = reconcile_identifiers_in_fields(page.get("fields") or {}, document_type, filename)

    aadhaar_fallback_fields = None
    if "aadhaar" in expected_kyc_identifiers(document_type, filename, fields):
        crop_path = temp_dir / "aadhaar-id-region.jpg"
        try:
            crop_aadhaar_number_region(page_path, crop_path)
            logger.info("running targeted aadhaar number extraction pass")
            aadhaar_fallback_fields = inference_service.extract_aadhaar_number(crop_path).get(
                "fields"
            )
        except (InferenceCallError, ModelNotReadyError, ExtractionParseError) as exc:
            logger.warning("aadhaar number fallback failed: %s", exc)
        fields = refine_kyc_aadhaar_extraction(
            fields,
            document_type,
            filename,
            aadhaar_fallback_fields,
        )

    for target in sorted(kyc_identifier_needs_fallback(fields, document_type, filename)):
        if target == "aadhaar":
            continue
        crop_path = temp_dir / f"{target}-id-region.jpg"
        try:
            crop_pan_number_region(page_path, crop_path)
            logger.info("pan missing or invalid; running number-only fallback")
            fallback = inference_service.extract_pan_number(crop_path)
            fields = merge_kyc_identifier_fallback(
                fields,
                fallback.get("fields"),
                document_type,
                filename,
            )
        except (InferenceCallError, ModelNotReadyError, ExtractionParseError) as exc:
            logger.warning("kyc identifier fallback failed for %s: %s", target, exc)

    fields = reconcile_identifiers_in_fields(fields, document_type, filename)
    page["fields"] = _recover_kyc_fields(temp_dir, page_path, fields, document_type, filename)


def _recover_kyc_fields(
    temp_dir,
    page_path,
    fields: dict,
    document_type: str | None,
    filename: str,
) -> dict:
    kinds = classify_kyc_document(document_type, filename, fields)
    if not kinds:
        return fields

    plan = kyc_field_fallback_plan(fields, document_type, filename)
    if plan & {"account_holder_name", "date_of_birth"}:
        crop_path = temp_dir / "kyc-demographics-region.jpg"
        try:
            crop_identity_details_region(page_path, crop_path)
            logger.info("kyc demographics missing; running name/dob fallback")
            fallback = inference_service.extract_kyc_demographics(crop_path)
            fields = merge_kyc_field_fallback(fields, fallback.get("fields"), document_type, filename)
        except (InferenceCallError, ModelNotReadyError, ExtractionParseError) as exc:
            logger.warning("kyc demographics fallback failed: %s", exc)

    if KYC_KIND_DRIVING_LICENCE in kinds and "driving_licence_number" in kyc_field_fallback_plan(
        fields, document_type, filename
    ):
        crop_path = temp_dir / "dl-number-region.jpg"
        try:
            crop_document_number_region(page_path, crop_path)
            logger.info("driving licence number missing; running fallback")
            fallback = inference_service.extract_driving_licence_number(crop_path)
            fields = merge_kyc_field_fallback(fields, fallback.get("fields"), document_type, filename)
        except (InferenceCallError, ModelNotReadyError, ExtractionParseError) as exc:
            logger.warning("driving licence fallback failed: %s", exc)

    if KYC_KIND_PASSPORT in kinds and "passport_number" in kyc_field_fallback_plan(
        fields, document_type, filename
    ):
        crop_path = temp_dir / "passport-number-region.jpg"
        try:
            crop_document_number_region(page_path, crop_path)
            logger.info("passport number missing; running fallback")
            fallback = inference_service.extract_passport_number(crop_path)
            fields = merge_kyc_field_fallback(fields, fallback.get("fields"), document_type, filename)
        except (InferenceCallError, ModelNotReadyError, ExtractionParseError) as exc:
            logger.warning("passport number fallback failed: %s", exc)

    return fields


def _recover_document_pan(temp_dir, pages: list[dict], page_results: list[dict], filename: str) -> None:
    """PAN-only pass on entity form pages (1–2). Signatory PAN on later pages must not skip company PAN recovery."""
    del temp_dir
    for page, image in zip(page_results, pages):
        page_number = page.get("page")
        if page_number not in (1, 2):
            continue
        document_type = page.get("document_type")
        if has_valid_pan(page.get("fields"), document_type):
            continue
        try:
            logger.info("form pan missing; running page-level pan pass page=%s", page_number)
            fallback = inference_service.extract_form_pan(image["path"])
            updated = apply_pan_fallback(
                page.get("fields") or {},
                _fallback_fields(fallback),
                document_type,
                filename,
                accept_without_slot=True,
            )
        except (InferenceCallError, ModelNotReadyError, ExtractionParseError) as exc:
            logger.warning("form pan fallback failed page=%s error=%s", page_number, exc)
            continue
        page["fields"] = updated


def _recover_document_gender(pages: list[dict], page_results: list[dict]) -> None:
    """Gender-only pass when the form has no clear Male or Female value."""
    if any(has_resolved_gender(page.get("fields"), page.get("document_type")) for page in page_results):
        logger.info("form gender recovery skipped reason=already_resolved")
        return
    for page, image in zip(page_results, pages):
        try:
            logger.info("form gender missing; running page-level gender pass page=%s", page.get("page"))
            fallback = inference_service.extract_form_gender(image["path"])
            updated = apply_gender_fallback(page.get("fields") or {}, _fallback_fields(fallback))
        except (InferenceCallError, ModelNotReadyError, ExtractionParseError) as exc:
            logger.warning("form gender fallback failed page=%s error=%s", page.get("page"), exc)
            continue
        page["fields"] = updated
        if has_resolved_gender(updated, page.get("document_type")):
            return


def _fallback_fields(payload) -> dict | None:
    if not isinstance(payload, dict):
        return None
    fields = payload.get("fields")
    return fields if isinstance(fields, dict) else None


def _recover_applicant_name(temp_dir, pages: list[dict], page_results: list[dict]) -> None:
    merged = merge_page_fields(page_results)
    if not applicant_name_needs_fallback(merged["fields"]):
        return
    fallback_fields = {}
    try:
        crop_path = temp_dir / "name-region.jpg"
        crop_name_region(pages[0]["path"], crop_path)
        logger.info("applicant name missing; running name-only fallback")
        fallback = inference_service.extract_applicant_name(crop_path)
        fallback_fields = fallback.get("fields") or {}
    except (InferenceCallError, ModelNotReadyError, ExtractionParseError) as exc:
        logger.warning("applicant name fallback failed: %s", exc)
    page_results[0]["fields"] = merge_name_fallback(page_results[0].get("fields"), fallback_fields)


def merge_page_fields(pages: list[dict]) -> dict:
    buckets: dict[str, list[dict]] = {}
    document_types = []
    for page in pages:
        if page.get("document_type"):
            document_types.append(page["document_type"])
        for key, value in (page.get("fields") or {}).items():
            record = unpack_extracted_field(key, value)
            buckets.setdefault(record["original_field_name"], []).append(
                {
                    "page": page["page"],
                    "raw": value,
                    "value": record["original_value"],
                    "semantic_field": record["semantic_field"],
                }
            )

    fields = {}
    conflicts = []
    for key, items in buckets.items():
        present = [item for item in items if stringify(item["value"]) is not None]
        if not present:
            fields[key] = _merged_field_value(items[0], None)
            continue
        distinct = []
        for item in present:
            canonical = resolve_canonical(
                key,
                item["value"],
                semantic_field=item.get("semantic_field"),
            )
            normalized = normalize_for_compare(canonical, item["value"])
            if normalized not in distinct:
                distinct.append(normalized)
        if len(distinct) <= 1:
            fields[key] = _merged_field_value(present[0], present[0]["value"])
        else:
            values = [item["value"] for item in present]
            fields[key] = _merged_field_value(present[0], values)
            conflicts.append(
                {
                    "field": key,
                    "pages": [item["page"] for item in present],
                    "values": values,
                }
            )

    document_type = document_types[0] if document_types else None
    return {"document_type": document_type, "fields": fields, "conflicts": conflicts}


def _merged_field_value(item: dict, value):
    raw = item.get("raw")
    if isinstance(raw, dict) and ("value" in raw or "semantic_field" in raw or "canonical_field" in raw):
        merged = dict(raw)
        merged["value"] = value
        return merged
    return value
