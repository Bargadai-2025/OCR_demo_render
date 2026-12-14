import logging
import time

from app.config import settings
from app.services.audit_service import record_event
from app.services.confidence_service import (
    NOT_AVAILABLE,
    OVERALL_REVIEW,
    UNABLE_TO_READ,
    classify,
    combine_field_statuses,
    overall_status,
    sort_key,
)
from app.services.document_service import (
    assert_supported_document,
    cleanup_temp,
    prepare_form_pages,
    prepare_pages,
)
from app.services.inference_service import inference_service
from app.services.extended_comparison_service import assemble_extended_comparison
from app.services.structured_onboarding_service import assemble_structured_onboarding
from app.services.validation_view_service import build_validation_view
from app.services.extraction_service import complete_extracted_pages, extract_document
from app.services.form_template_service import (
    apply_template_to_page_fields,
    attach_form_individuals,
    extraction_prompt_for_page,
    match_template_from_pdf_bytes,
)
from app.prompts.business_document_prompt import business_rule_keys
from app.services.attachment_rule_service import display_label_for_rule, resolve_attachment_rule_key
from app.services.business_document_extraction_service import prompt_suffix_for_rule
from app.documents.registry import get_registry
from app.services.packet_classification_service import vision_classify_attachment_pages
from app.services.packet_segmentation_service import (
    annotate_template_match,
    form_page_numbers,
    pdf_page_texts,
    refresh_packet_scan_after_extract,
    segment_labels_for_group,
)
from app.services.packet_service import packet_page_kind, split_packet_pages
from app.services.kyc_aadhaar_extraction_service import sanitize_document_aadhaar_values
from app.services.kyc_document_classifier import (
    KYC_KIND_AADHAAR,
    KYC_KIND_DRIVING_LICENCE,
    KYC_KIND_PAN,
    KYC_KIND_PASSPORT,
    classify_kyc_document,
)
from app.services.field_mapping_service import (
    align_generic_fields,
    comparable_fields,
    display_name_for,
    map_extracted_fields,
    source_document_label,
)
from app.services.matching_service import score_values
from app.services.normalization_service import normalize_for_compare, stringify
from app.services.session_service import create_session, new_document_id
from app.utils.file_utils import UploadError, looks_like_pdf, sanitize_filename

logger = logging.getLogger(__name__)


def run_verification(
    form_name: str | None,
    form_bytes: bytes,
    kyc_files: list[tuple[str | None, bytes]],
    on_progress=None,
) -> dict:
    if not kyc_files:
        raise UploadError("Upload at least one KYC document.", status_code=400)
    if len(kyc_files) > settings.max_kyc_documents:
        raise UploadError(
            f"Upload at most {settings.max_kyc_documents} KYC documents.",
            status_code=400,
        )

    assert_supported_document(form_bytes)
    for _name, data in kyc_files:
        assert_supported_document(data)

    started = time.perf_counter()
    session_id = create_session()
    form_doc = _extract_with_progress(
        form_bytes,
        form_name,
        session_id,
        on_progress,
        role="form",
        index=None,
    )
    kyc_docs = [
        _extract_with_progress(
            data,
            name,
            session_id,
            on_progress,
            role="kyc",
            index=index,
        )
        for index, (name, data) in enumerate(kyc_files)
    ]
    result = assemble_verification(form_doc, kyc_docs)
    result["session_id"] = session_id
    result["duration_ms"] = int((time.perf_counter() - started) * 1000)
    record_event(
        {
            "event": "verification",
            "form_filename": form_doc["filename"],
            "kyc_filenames": [doc["filename"] for doc in kyc_docs],
            "form_document_type": form_doc.get("document_type"),
            "kyc_document_types": [doc.get("document_type") for doc in kyc_docs],
            "overall_status": result["overall_status"],
            "field_statuses": {row["field"]: row["status"] for row in result["comparison"]},
            "duration_ms": result["duration_ms"],
            "status": "completed",
        }
    )
    logger.info(
        "verification finished overall_status=%s fields=%s duration_ms=%s",
        result["overall_status"],
        len(result["comparison"]),
        result["duration_ms"],
    )
    return result


def run_packet_verification(filename: str | None, data: bytes, on_progress=None) -> dict:
    """One PDF: separate onboarding form (template-mapped), then attachment documents."""
    if not looks_like_pdf(data):
        raise UploadError("Upload one PDF. The form must come first, followed by the KYC documents.", status_code=400)
    assert_supported_document(data)
    safe_name = sanitize_filename(filename)
    started = time.perf_counter()
    session_id = create_session()
    temp_dir = None
    page_texts = pdf_page_texts(data)
    page_count = len(page_texts)
    form_page_nums = form_page_numbers(data, page_count, page_texts)
    if not form_page_nums:
        raise UploadError("The PDF must start with the customer onboarding form.", status_code=400)

    form_template = match_template_from_pdf_bytes(data)
    try:
        temp_dir, pages = prepare_pages(data, safe_name)
        by_page_image = {item["page"]: item for item in pages}
        # Form pages only: higher DPI / max side for handwriting. Attachments keep defaults.
        try:
            _, form_hires = prepare_form_pages(
                data,
                safe_name,
                form_page_nums,
                dest_dir=temp_dir,
            )
            for item in form_hires:
                by_page_image[item["page"]] = item
        except Exception as exc:
            logger.warning("form high-res prepare failed; using default pages error=%s", exc)

        segments, packet_scan = vision_classify_attachment_pages(
            by_page_image,
            form_page_nums,
            page_count,
            on_progress,
        )
        packet_scan = annotate_template_match(packet_scan, data)

        if not segments:
            raise UploadError(
                "No attachment documents were found after the onboarding form. "
                "Include GST, COI, MOA, AOA, KYC, or other supporting pages.",
                status_code=400,
            )
        if len(segments) > settings.max_packet_segments:
            raise UploadError(
                f"The PDF contains more than {settings.max_packet_segments} attachment documents.",
                status_code=400,
            )

        _notify(
            on_progress,
            {
                "event": "packet_phase",
                "phase": "extract",
            },
        )

        form_records = []
        form_images = []
        for page_number in form_page_nums:
            image = by_page_image.get(page_number)
            if not image:
                continue
            _notify(
                on_progress,
                {
                    "event": "document",
                    "role": "form",
                    "key": "onboarding_form",
                    "index": None,
                    "filename": safe_name,
                    "step": "ocr",
                    "page": page_number,
                },
            )
            form_records.append(
                _ocr_packet_page(image, safe_name, form_template, page_number),
            )
            form_images.append(image)

        form_doc = complete_extracted_pages(
            temp_dir,
            form_images,
            form_records,
            safe_name,
            recover_applicant_name=True,
            session_id=session_id,
            doc_id=new_document_id(),
            form_template=form_template,
        )
        if form_template:
            form_doc["form_template_id"] = form_template.get("template_id")
            form_doc["form_template_title"] = form_template.get("title")
        _notify(
            on_progress,
            {
                "event": "document",
                "role": "form",
                "key": "onboarding_form",
                "index": None,
                "filename": safe_name,
                "step": "extracted",
                "document_type": form_doc.get("document_type"),
                "page_count": form_doc.get("page_count"),
                "field_count": len(form_doc.get("fields") or {}),
                "form_template_id": form_doc.get("form_template_id"),
            },
        )

        # Pre-extract ownership chain runs through the document registry in locked order
        # (COI → UBO → GST → AOA → AOA reclaim → MOA absorb → AOA → BR).
        registry = get_registry()
        extract_segments = registry.run_pre_extract(segments)
        kyc_docs = []
        for index, segment in enumerate(extract_segments):
            label = segment_labels_for_group(segment)
            page_nums = segment["page_numbers"]
            segment_images = [by_page_image[n] for n in page_nums if n in by_page_image]
            _notify(
                on_progress,
                {
                    "event": "document",
                    "role": "kyc",
                    "key": segment["rule_key"],
                    "index": index,
                    "filename": label,
                    "step": "identified",
                    "page_numbers": page_nums,
                },
            )
            _notify(
                on_progress,
                {
                    "event": "document",
                    "role": "kyc",
                    "key": segment["rule_key"],
                    "index": index,
                    "filename": label,
                    "step": "ocr",
                    "document_type": segment["rule_key"],
                },
            )
            segment_records = []
            rule_key = segment["rule_key"]
            resolved_key = rule_key
            seg_page_count = len(segment_images)
            for page_index, image in enumerate(segment_images, start=1):
                prompt_key = resolved_key if resolved_key in business_rule_keys() else None
                record = _ocr_packet_page(
                    image,
                    safe_name,
                    form_template=None,
                    page_number=image["page"],
                    attachment_rule_key=prompt_key,
                    page_index_in_document=page_index,
                    pages_in_document=seg_page_count,
                )
                if registry.should_region_enhance(prompt_key) and temp_dir:
                    from app.services.moa_aoa_region_extraction_service import (
                        enhance_business_page_with_regions,
                    )

                    record = enhance_business_page_with_regions(
                        temp_dir,
                        image["path"],
                        record,
                        prompt_key,
                        page_index_in_document=page_index,
                        pages_in_document=seg_page_count,
                    )
                segment_records.append(record)
                _refine_segment_kind(segment_records[-1])
                if page_index == 1 and resolved_key == "unknown":
                    guess = resolve_attachment_rule_key(
                        {
                            "document_type": segment_records[0].get("document_type"),
                            "filename": label,
                            "pages": [segment_records[0]],
                            "fields": {},
                        },
                        None,
                    )
                    if guess not in (None, "unknown"):
                        resolved_key = guess

            if registry.should_recover(resolved_key) and segment_records:
                from app.documents.ubo.extract import recover_ubo_fields

                segment_records = recover_ubo_fields(
                    segment_records, segment_images, inference_service.extract_image
                )

            document = complete_extracted_pages(
                temp_dir,
                segment_images,
                segment_records,
                f"{label}.pdf",
                recover_applicant_name=False,
                session_id=session_id,
                doc_id=new_document_id(),
            )
            if not document.get("document_type"):
                document["document_type"] = resolved_key
            resolved_key = resolve_attachment_rule_key(document, resolved_key)
            document["rule_document_type"] = resolved_key
            document["packet_label"] = display_label_for_rule(resolved_key) if resolved_key != "unknown" else label
            if resolved_key in business_rule_keys():
                document = registry.apply_profile(document, resolved_key)
            document["packet_pages"] = page_nums
            document["explicit_new_document"] = bool(segment.get("explicit_new_document"))
            kyc_docs.append(document)
            _notify(
                on_progress,
                {
                    "event": "document",
                    "role": "kyc",
                    "key": document.get("rule_document_type") or segment["rule_key"],
                    "index": index,
                    "filename": label,
                    "step": "extracted",
                    "document_type": document.get("document_type"),
                    "page_count": document.get("page_count"),
                    "field_count": len(document.get("fields") or {}),
                },
            )
        kyc_docs = registry.run_post_extract(kyc_docs)
    finally:
        cleanup_temp(temp_dir)

    packet_scan = refresh_packet_scan_after_extract(packet_scan, form_doc, kyc_docs)
    result = assemble_verification(form_doc, kyc_docs, packet_scan=packet_scan)
    result["packet_scan"] = packet_scan
    result["session_id"] = session_id
    result["duration_ms"] = int((time.perf_counter() - started) * 1000)
    record_event(
        {
            "event": "verification",
            "form_filename": form_doc["filename"],
            "kyc_filenames": [doc["filename"] for doc in kyc_docs],
            "form_document_type": form_doc.get("document_type"),
            "kyc_document_types": [doc.get("document_type") for doc in kyc_docs],
            "overall_status": result["overall_status"],
            "field_statuses": {row["field"]: row["status"] for row in result["comparison"]},
            "duration_ms": result["duration_ms"],
            "status": "completed",
        }
    )
    return result


def _ocr_packet_page(
    image: dict,
    safe_name: str,
    form_template: dict | None,
    page_number: int,
    attachment_rule_key: str | None = None,
    page_index_in_document: int = 1,
    pages_in_document: int = 1,
) -> dict:
    prompt_suffix = None
    if form_template:
        prompt_suffix = extraction_prompt_for_page(form_template, page_number)
    elif attachment_rule_key:
        prompt_suffix = prompt_suffix_for_rule(
            attachment_rule_key,
            page_number,
            page_index_in_document=page_index_in_document,
            pages_in_document=pages_in_document,
        )
    extracted = inference_service.extract_image(
        image["path"],
        source_filename=safe_name,
        prompt_suffix=prompt_suffix,
    )
    record = {
        "page": image["page"],
        "document_type": extracted.get("document_type"),
        "fields": extracted.get("fields") or {},
    }
    if form_template and prompt_suffix:
        record = apply_template_to_page_fields(record, form_template)
        record = attach_form_individuals(record, extracted)
    return record


def _refine_segment_kind(record: dict) -> None:
    kind = packet_page_kind(record)
    if kind:
        record["document_type"] = record.get("document_type") or kind


def _extract_with_progress(data, filename, session_id, on_progress, role, index):
    safe_name = sanitize_filename(filename)
    _notify(
        on_progress,
        {
            "event": "document",
            "role": role,
            "index": index,
            "filename": safe_name,
            "step": "ocr",
        },
    )
    document = extract_document(
        data,
        filename,
        session_id=session_id,
        doc_id=new_document_id(),
        recover_applicant_name=role == "form",
    )
    _notify(
        on_progress,
        {
            "event": "document",
            "role": role,
            "index": index,
            "filename": document["filename"],
            "step": "extracted",
            "document_type": document.get("document_type"),
            "page_count": document.get("page_count"),
            "field_count": len(document.get("fields") or {}),
        },
    )
    return document


def _notify(callback, event):
    if callback is not None:
        callback(event)


def assemble_verification(
    form_doc: dict,
    kyc_docs: list[dict],
    packet_scan: dict | None = None,
) -> dict:
    form_profile = _profile([form_doc])
    document_comparisons = []

    identity_kinds = frozenset(
        {KYC_KIND_AADHAAR, KYC_KIND_PAN, KYC_KIND_PASSPORT, KYC_KIND_DRIVING_LICENCE}
    )
    for kyc_doc in kyc_docs:
        kinds = classify_kyc_document(
            kyc_doc.get("document_type"),
            kyc_doc.get("filename"),
            kyc_doc.get("fields"),
        )
        if not kinds & identity_kinds:
            continue
        kyc_profile = _profile([kyc_doc])
        _align_profiles(form_profile, kyc_profile)
        source = source_document_label(kyc_doc)
        rows = []
        for field in sorted(comparable_fields(set(form_profile), set(kyc_profile)), key=sort_key):
            row = _compare_field(field, form_profile.get(field), kyc_profile.get(field))
            row["source_document"] = source
            row["source_filename"] = kyc_doc.get("filename")
            rows.append(row)
        document_comparisons.append(
            {
                "source_document": source,
                "filename": kyc_doc.get("filename"),
                "document_type": kyc_doc.get("document_type"),
                "status": overall_status(rows),
                "rows": rows,
            }
        )

    kyc_conflicts = _kyc_conflicts(kyc_docs)
    comparison, comparison_kyc_columns = _wide_comparison(document_comparisons)
    status = overall_status(comparison)
    if kyc_conflicts and status != "NOT_MATCHED":
        status = OVERALL_REVIEW

    extended = assemble_extended_comparison(form_doc, kyc_docs)
    structured = assemble_structured_onboarding(form_doc, kyc_docs)
    validation_view = build_validation_view(form_doc, kyc_docs, structured, packet_scan)
    return {
        "overall_status": status,
        "form": form_doc,
        "kyc_documents": kyc_docs,
        "document_comparisons": document_comparisons,
        "kyc_conflicts": kyc_conflicts,
        "comparison": comparison,
        "comparison_kyc_columns": comparison_kyc_columns,
        "extended_comparison": extended["extended_comparison"],
        "extended_comparison_kyc_columns": extended["extended_comparison_kyc_columns"],
        "structured_onboarding": structured,
        "validation_view": validation_view,
    }


def _wide_comparison(document_comparisons: list[dict]) -> tuple[list[dict], list[dict]]:
    """One row per field with separate KYC document columns (Aadhaar, PAN, etc.)."""
    sources = [item["source_document"] for item in document_comparisons]
    columns = [
        {"source": item["source_document"], "label": _source_column_label(item["source_document"])}
        for item in document_comparisons
    ]

    by_field: dict[str, dict[str, dict]] = {}
    for document in document_comparisons:
        source = document["source_document"]
        for row in document["rows"]:
            by_field.setdefault(row["field"], {})[source] = row

    wide = []
    for field in sorted(by_field, key=sort_key):
        per_source = by_field[field]
        sample = next(iter(per_source.values()))
        cells = {}
        for source in sources:
            row = per_source.get(source)
            if row is None:
                cells[source] = {
                    "value": None,
                    "match_confidence": None,
                    "status": NOT_AVAILABLE,
                }
                continue
            kyc_display = row["kyc_values"] if row.get("kyc_conflict") else row.get("kyc_value")
            cells[source] = {
                "value": kyc_display,
                "match_confidence": row.get("match_confidence"),
                "status": row.get("status"),
            }

        statuses = [cell["status"] for cell in cells.values()]
        scores = [cell["match_confidence"] for cell in cells.values() if cell["match_confidence"] is not None]
        wide_row = {
            "field": field,
            "canonical_field": sample.get("canonical_field") or field,
            "display_name": sample.get("display_name") or display_name_for(field),
            "form_field": sample.get("form_field"),
            "form_value": sample.get("form_value"),
            "form_values": sample.get("form_values") or [],
            "form_conflict": sample.get("form_conflict", False),
            "form_normalized": sample.get("form_normalized"),
            "kyc_cells": cells,
            "match_confidence": scores[0] if len(scores) == 1 else None,
            "match_summary": _match_summary(sources, cells),
            "status": combine_field_statuses(statuses),
        }
        if len(sources) == 1:
            only_row = per_source.get(sources[0], sample)
            wide_row.update(
                {
                    "kyc_field": only_row.get("kyc_field"),
                    "kyc_value": only_row.get("kyc_values") if only_row.get("kyc_conflict") else only_row.get("kyc_value"),
                    "kyc_values": only_row.get("kyc_values") or [],
                    "kyc_conflict": only_row.get("kyc_conflict", False),
                    "kyc_normalized": only_row.get("kyc_normalized"),
                    "source_document": sources[0],
                    "source_filename": only_row.get("source_filename"),
                    "ocr_confidence_form": only_row.get("ocr_confidence_form"),
                    "ocr_confidence_kyc": only_row.get("ocr_confidence_kyc"),
                }
            )
        wide.append(wide_row)
    return wide, columns


def _source_column_label(source: str) -> str:
    labels = {
        "aadhaar": "Aadhaar",
        "pan": "PAN",
        "passport": "Passport",
        "driving_licence": "Driving Licence",
        "voter_id": "Voter ID",
    }
    return labels.get(source, source.replace("_", " ").title())


def _match_summary(sources: list[str], cells: dict) -> str | None:
    parts = []
    for source in sources:
        score = cells.get(source, {}).get("match_confidence")
        if score is None:
            continue
        parts.append(f"{score}%")
    if not parts:
        return None
    return " · ".join(parts)


def _align_profiles(form_profile: dict, kyc_profile: dict) -> None:
    alignment = align_generic_fields(form_profile, kyc_profile)
    for kyc_key, form_key in alignment.items():
        if kyc_key == form_key or kyc_key not in kyc_profile:
            continue
        incoming = kyc_profile.pop(kyc_key)
        current = kyc_profile.get(form_key)
        kyc_profile[form_key] = _merge_slots(current, incoming) if current else incoming


def _compare_field(field: str, form_slot: dict | None, kyc_slot: dict | None) -> dict:
    form_conflict = bool(form_slot and form_slot["conflict"])
    kyc_conflict = bool(kyc_slot and kyc_slot["conflict"])
    conflict = form_conflict or kyc_conflict
    form_state = _state(form_slot)
    kyc_state = _state(kyc_slot)

    masked = False
    if form_state == "unreadable" or kyc_state == "unreadable":
        status = UNABLE_TO_READ
        score = None
    elif form_state == "missing" or kyc_state == "missing":
        status = NOT_AVAILABLE
        score = None
    else:
        score, masked = _best_score(field, form_slot, kyc_slot)
        status = classify(field, score, masked, conflict)

    row = {
        "field": field,
        "canonical_field": field,
        "display_name": display_name_for(field),
        "form_field": _first_field_name(form_slot),
        "form_value": _display(form_slot),
        "form_values": list(form_slot["values"]) if form_slot else [],
        "form_conflict": form_conflict,
        "kyc_field": _first_field_name(kyc_slot),
        "kyc_value": _display(kyc_slot),
        "kyc_values": list(kyc_slot["values"]) if kyc_slot else [],
        "kyc_conflict": kyc_conflict,
        "sources": list(kyc_slot["sources"]) if kyc_slot else [],
        "ocr_confidence_form": None,
        "ocr_confidence_kyc": None,
        "form_normalized": _normalized_text(form_slot),
        "kyc_normalized": _normalized_text(kyc_slot),
        "match_confidence": score,
        "match_score": score,
        "status": status,
    }
    derived = form_slot if form_slot and form_slot.get("derived") else None
    if derived is None and kyc_slot and kyc_slot.get("derived"):
        derived = kyc_slot
    if derived:
        row["canonical_field"] = "applicant_full_name"
        row["display_name"] = display_name_for("applicant_full_name")
        row["derived_from"] = list(derived.get("derived_from") or [])
    return row


def _best_score(field: str, form_slot: dict, kyc_slot: dict) -> tuple[int, bool]:
    best = 0
    masked = False
    for left in form_slot["values"]:
        for right in kyc_slot["values"]:
            score, this_masked = score_values(field, left, right)
            masked = masked or this_masked
            best = max(best, score)
    return best, masked


def _profile(documents: list[dict]) -> dict:
    grouped: dict[str, list[dict]] = {}
    for document in documents:
        document_type = document.get("document_type")
        for page in document.get("pages") or []:
            page_type = page.get("document_type") or document_type
            page_fields = sanitize_document_aadhaar_values(
                page.get("fields") or {}, page_type
            )
            for item in map_extracted_fields(page_fields, page_type):
                grouped.setdefault(item["canonical"], []).append(
                    {
                        "filename": document.get("filename"),
                        "document_type": page_type,
                        "page": page.get("page"),
                        "field": item["original_field_name"],
                        "original_field_name": item["original_field_name"],
                        "semantic_field": item["semantic_field"],
                        "canonical_field": item["canonical_field"],
                        "value": item["original_value"],
                    }
                )

    profile = {}
    for canonical, sources in grouped.items():
        values = [_visible_value(source["value"]) for source in sources]
        values = [value for value in values if value is not None]
        normalized = []
        for value in values:
            text = normalize_for_compare(canonical, value)
            if text and text not in normalized:
                normalized.append(text)
        profile[canonical] = {
            "sources": sources,
            "values": values,
            "normalized": normalized,
            "conflict": len(normalized) > 1,
            "unreadable": bool(sources) and not values,
        }
    return _derive_applicant_name(profile)


def _derive_applicant_name(profile: dict) -> dict:
    """Join applicant title/first/middle/last without touching relative or entity names."""
    order = (
        "applicant_title",
        "applicant_first_name",
        "applicant_middle_name",
        "applicant_last_name",
    )
    present = [key for key in order if key in profile]
    if not any(key in profile for key in ("applicant_first_name", "applicant_middle_name", "applicant_last_name")):
        return profile

    holder = profile.get("account_holder_name")
    if holder and holder["values"] and not holder["unreadable"]:
        return profile

    required = ("applicant_first_name", "applicant_last_name")
    uncertain = any(profile[key]["unreadable"] or not profile[key]["values"] for key in required if key in profile)
    parts = []
    labels = []
    sources = []
    for key in present:
        slot = profile[key]
        sources.extend(slot["sources"])
        if slot["unreadable"] or not slot["values"]:
            continue
        text = stringify(slot["values"][0])
        if not text:
            continue
        parts.append(text)
        label = _first_field_name(slot)
        if label:
            labels.append(label)

    if not parts and not uncertain:
        return profile

    joined = " ".join(parts)
    normalized = []
    if joined and not uncertain:
        text = normalize_for_compare("account_holder_name", joined)
        if text:
            normalized.append(text)
    profile["account_holder_name"] = {
        "sources": [
            {
                "filename": sources[0].get("filename") if sources else None,
                "document_type": sources[0].get("document_type") if sources else None,
                "page": sources[0].get("page") if sources else None,
                "field": " + ".join(labels) or "applicant_full_name",
                "original_field_name": " + ".join(labels) or "applicant_full_name",
                "semantic_field": "applicant_full_name",
                "canonical_field": "applicant_full_name",
                "value": joined or None,
            }
        ],
        "values": [joined] if joined and not uncertain else [],
        "normalized": normalized,
        "conflict": False,
        "unreadable": uncertain or not joined,
        "derived": True,
        "derived_from": labels,
    }
    return profile


def _normalized_text(slot: dict | None):
    if not slot or not slot.get("normalized"):
        return None
    if len(slot["normalized"]) == 1:
        return slot["normalized"][0]
    return list(slot["normalized"])


def _kyc_conflicts(kyc_docs: list[dict]) -> list[dict]:
    """Keep disagreeing KYC evidence separate. Do not overwrite or merge values."""
    by_field: dict[str, list[dict]] = {}
    for document in kyc_docs:
        source = source_document_label(document)
        profile = _profile([document])
        for field, slot in profile.items():
            if not slot["values"]:
                continue
            by_field.setdefault(field, []).append(
                {
                    "source_document": source,
                    "filename": document.get("filename"),
                    "document_type": document.get("document_type"),
                    "field": _first_field_name(slot),
                    "values": list(slot["values"]),
                    "normalized": list(slot["normalized"]),
                }
            )

    conflicts = []
    for field, evidence in by_field.items():
        if len(evidence) < 2:
            continue
        distinct = []
        for item in evidence:
            for text in item["normalized"]:
                if text not in distinct:
                    distinct.append(text)
        if len(distinct) <= 1:
            continue
        conflicts.append(
            {
                "field": field,
                "canonical_field": field,
                "sources": [
                    {
                        "source_document": item["source_document"],
                        "filename": item["filename"],
                        "document_type": item["document_type"],
                        "field": item["field"],
                        "values": item["values"],
                    }
                    for item in evidence
                ],
            }
        )
    return conflicts


def _merge_slots(left: dict, right: dict) -> dict:
    sources = left["sources"] + right["sources"]
    values = left["values"] + right["values"]
    normalized = list(left["normalized"])
    for item in right["normalized"]:
        if item not in normalized:
            normalized.append(item)
    return {
        "sources": sources,
        "values": values,
        "normalized": normalized,
        "conflict": len(normalized) > 1,
        "unreadable": bool(sources) and not values,
    }


def _state(slot: dict | None) -> str:
    if slot is None:
        return "missing"
    if slot["unreadable"] or not slot["values"]:
        return "unreadable"
    return "value"


def _visible_value(value):
    if isinstance(value, dict):
        if "value" in value:
            return _visible_value(value.get("value"))
        if "original_value" in value:
            return _visible_value(value.get("original_value"))
        return None
    return stringify(value)


def _display(slot: dict | None):
    if not slot or not slot["values"]:
        return None
    shown = [_visible_value(value) for value in slot["values"]]
    shown = [value for value in shown if value is not None]
    if not shown:
        return None
    if slot["conflict"]:
        return shown
    return shown[0]


def _first_field_name(slot: dict | None) -> str | None:
    if not slot or not slot["sources"]:
        return None
    return slot["sources"][0].get("original_field_name") or slot["sources"][0].get("field")
