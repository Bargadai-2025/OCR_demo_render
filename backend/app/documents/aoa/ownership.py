"""AOA segment consolidate / reclaim / post-extract page moves."""

from __future__ import annotations

from app.services.aoa_extraction_service import (  # noqa: F401
    associate_aoa_attachments,
    consolidate_aoa_segments,
    reclaim_subscriber_pages,
    return_leading_subscriber_pages,
)
