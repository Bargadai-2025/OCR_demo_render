"""Normalized field regions for MOA/AOA extraction (layout hints, not fixed upload page numbers)."""

from __future__ import annotations

from app.services.document_reference_service import get_reference_for_rule, page_role_key

# Fallback when reference JSON has no field_regions (typical e-MOA / e-AOA scan layout)
_MOA_FIELD_REGIONS = {
    "multi_page": {
        "first": [
            {"field_key": "name", "label": "Name (entity)", "bbox_norm": [0.04, 0.05, 0.96, 0.20]},
            {"field_key": "objects_pursued", "label": "Objects pursued", "bbox_norm": [0.04, 0.14, 0.96, 0.82]},
            {
                "field_key": "subscriber_details",
                "label": "Subscriber Details",
                "bbox_norm": [0.02, 0.02, 0.98, 0.98],
            },
        ],
        "middle": [
            {"field_key": "objects_pursued", "label": "Objects pursued", "bbox_norm": [0.04, 0.06, 0.96, 0.45]},
            {
                "field_key": "subscriber_details",
                "label": "Subscriber Details",
                "bbox_norm": [0.02, 0.02, 0.98, 0.98],
            },
        ],
        "last": [
            {"field_key": "objects_pursued", "label": "Objects pursued", "bbox_norm": [0.04, 0.05, 0.96, 0.42]},
            {
                "field_key": "subscriber_details",
                "label": "Subscriber Details",
                "bbox_norm": [0.02, 0.02, 0.98, 0.98],
            },
        ],
    },
    "single_page": [
        {"field_key": "name", "label": "Name (entity)", "bbox_norm": [0.04, 0.05, 0.96, 0.18]},
        {"field_key": "objects_pursued", "label": "Objects pursued", "bbox_norm": [0.04, 0.12, 0.96, 0.55]},
        {
            "field_key": "subscriber_details",
            "label": "Subscriber Details",
            "bbox_norm": [0.02, 0.02, 0.98, 0.98],
        },
    ],
}

_GST_FIELD_REGIONS = {
    "multi_page": {
        "first": [
            {
                "field_key": "certificate_panel",
                "label": "GST certificate labeled rows",
                "bbox_norm": [0.03, 0.08, 0.97, 0.95],
            },
        ],
        "middle": [
            {
                "field_key": "certificate_panel",
                "label": "GST certificate continuation",
                "bbox_norm": [0.03, 0.08, 0.97, 0.90],
            },
        ],
        "last": [
            {
                "field_key": "certificate_panel",
                "label": "GST certificate fields",
                "bbox_norm": [0.03, 0.08, 0.97, 0.92],
            },
            {
                "field_key": "managing_directors",
                "label": "Details of Managing Directors",
                "bbox_norm": [0.03, 0.10, 0.97, 0.95],
            },
        ],
    },
    "single_page": [
        {
            "field_key": "certificate_panel",
            "label": "GST certificate labeled rows",
            "bbox_norm": [0.03, 0.08, 0.97, 0.92],
        },
        {
            "field_key": "managing_directors",
            "label": "Details of Managing Directors",
            "bbox_norm": [0.03, 0.48, 0.97, 0.92],
        },
    ],
}

_AOA_FIELD_REGIONS = {
    "multi_page": {
        "first": [],
        "middle": [],
        "last": [
            {
                "field_key": "subscriber_details",
                "label": "Subscriber Details",
                "bbox_norm": [0.04, 0.32, 0.96, 0.88],
            },
        ],
    },
    "single_page": [
        {
            "field_key": "subscriber_details",
            "label": "Subscriber Details",
            "bbox_norm": [0.04, 0.30, 0.96, 0.88],
        },
    ],
}


_AOA_SUBSCRIBER_REGION = {
    "field_key": "subscriber_details",
    "label": "Subscriber Details",
    "bbox_norm": [0.02, 0.02, 0.98, 0.98],
}


def list_field_regions(
    rule_key: str,
    *,
    page_index_in_document: int,
    pages_in_document: int,
) -> list[dict]:
    if rule_key == "aoa":
        return [dict(_AOA_SUBSCRIBER_REGION)]

    reference = get_reference_for_rule(rule_key)
    role = page_role_key(
        reference or {},
        page_index_in_document=page_index_in_document,
        pages_in_document=pages_in_document,
    )
    regions_map = None
    if reference:
        regions_map = reference.get("field_regions")
    if not regions_map:
        if rule_key == "moa":
            regions_map = _MOA_FIELD_REGIONS
        elif rule_key == "aoa":
            regions_map = _AOA_FIELD_REGIONS
        elif rule_key == "gst":
            regions_map = _GST_FIELD_REGIONS
        else:
            regions_map = None
    if not regions_map:
        return []

    if role == "single_page":
        return [dict(r) for r in regions_map.get("single_page") or []]

    role_cfg = (regions_map.get("multi_page") or {}).get(role) or []
    return [dict(r) for r in role_cfg]
