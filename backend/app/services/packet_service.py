"""Split one uploaded PDF into a leading form and the KYC documents that follow it."""

from app.services.field_mapping_service import _is_form_document
from app.services.normalization_service import compact_label

KYC_SCAN_LABELS = {
    "aadhaar": "Aadhaar",
    "pan": "PAN",
    "passport": "Passport",
    "driving_licence": "Driving Licence",
    "voter_id": "Voter ID",
    "kyc": "KYC document",
}


def packet_page_kind(page: dict) -> str | None:
    """Identity-card kind from the page's own document type.

    A form that merely contains a PAN field stays a form. Kind is taken from the
    model document type, not from field labels.
    """
    document_type = str(page.get("document_type") or "")
    if _is_form_document(document_type):
        return None
    blob = compact_label(document_type)
    if "aadhaar" in blob or "uidai" in blob:
        return "aadhaar"
    if any(token in blob for token in ("pancard", "permanentaccount", "incometax", "taxdepartment")):
        return "pan"
    if blob == "pan" or blob.endswith("pan") or blob.startswith("pan"):
        return "pan"
    if "passport" in blob:
        return "passport"
    if any(token in blob for token in ("drivinglicence", "drivinglicense")):
        return "driving_licence"
    if "voter" in blob:
        return "voter_id"
    return None


def split_packet_pages(pages: list[dict]) -> tuple[list[dict], list[dict]]:
    """Return form pages, then KYC groups. The form is the leading non-KYC run."""
    form_pages: list[dict] = []
    groups: list[dict] = []
    seen_kyc = False
    for page in pages:
        kind = packet_page_kind(page)
        if not seen_kyc and kind is None:
            form_pages.append(page)
            continue
        seen_kyc = True
        kind = kind or "kyc"
        if groups and groups[-1]["kind"] == kind:
            groups[-1]["pages"].append(page)
        else:
            groups.append({"kind": kind, "label": KYC_SCAN_LABELS.get(kind, "KYC document"), "pages": [page]})
    return form_pages, groups
