"""Report MOA-related segment boundaries for zarito (classify as-is, MOA absorb for extract)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.services.document_service import cleanup_temp, prepare_pages
from app.services.moa_extraction_service import absorb_unknown_neighbors_for_moa
from app.services.packet_classification_service import build_segments_from_classifications, vision_classify_attachment_pages
from app.services.packet_segmentation_service import form_page_numbers, pdf_page_texts
from app.services.validation_view_service import build_validation_view
from app.services.business_document_extraction_service import apply_business_document_profile
from app.prompts.business_document_prompt import business_rule_keys


def main() -> None:
    pdf_path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(r"C:\Users\dell\Downloads\zarito_data_solutions.pdf")
    data = pdf_path.read_bytes()
    texts = pdf_page_texts(data)
    form = form_page_numbers(data, len(texts), texts)
    temp_dir, pages = prepare_pages(data, pdf_path.name)
    by_page = {item["page"]: item for item in pages}
    try:
        segments, _ = vision_classify_attachment_pages(by_page, form, len(texts), None)
    finally:
        cleanup_temp(temp_dir)

    extract_segments = absorb_unknown_neighbors_for_moa(segments)
    report = {
        "form_pages": form,
        "classify_segments": segments,
        "extract_segments_moa_expanded": extract_segments,
        "pages_19_22_classify": [],
        "pages_19_22_extract": None,
    }
    for seg in segments:
        if any(p in seg.get("page_numbers", []) for p in range(19, 23)):
            report["pages_19_22_classify"].append(seg)
    for seg in extract_segments:
        if seg.get("rule_key") == "moa":
            if any(p in seg.get("page_numbers", []) for p in range(19, 23)):
                report["pages_19_22_extract"] = seg

    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
