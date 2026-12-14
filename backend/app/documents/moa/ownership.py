"""MOA page grouping and unknown-continuation absorb (module-owned)."""

from __future__ import annotations

import logging
import re

from app.documents.ownership import (
    PageOwnershipGuard,
    filter_claimable_pages,
    is_absorbable_rule_key,
    is_known_rule_key,
)

logger = logging.getLogger(__name__)

_MAX_UNKNOWN_WEDGE_PAGES = 6


def absorb_unknown_neighbors_for_moa(segments: list[dict]) -> list[dict]:
    """
    At extract time only: extend MOA segment page_numbers with contiguous unknown wedges
    directly before/after the MOA block. Does not change segment rule_key or classify output.
    GST and other document types are not affected.
    """
    guard = PageOwnershipGuard.from_segments(segments)
    segments = _group_moa_until_next_header(list(segments), guard=guard)
    guard.sync_from_segments(segments)
    if not segments:
        return segments

    skip_indices: set[int] = set()
    moa_pages_by_index: dict[int, list[int]] = {}

    for index, segment in enumerate(segments):
        if segment.get("rule_key") != "moa":
            continue
        pages = list(segment.get("page_numbers") or [])

        if index > 0:
            prev = segments[index - 1]
            if prev.get("rule_key") == "unknown" and _is_moa_subscriber_sheet(prev):
                prev_pages = list(prev.get("page_numbers") or [])
                claimable = filter_claimable_pages(
                    prev_pages, claimant="moa", source_key=prev.get("rule_key"), guard=guard
                )
                if (
                    claimable
                    and len(claimable) == len(prev_pages)
                    and _can_absorb_wedge(prev_pages, pages, before=True)
                    and len(prev_pages) <= _MAX_UNKNOWN_WEDGE_PAGES
                ):
                    pages = sorted(set(prev_pages + pages))
                    skip_indices.add(index - 1)
                    guard.assign(prev_pages, "moa")
                    logger.info("moa extract absorb unknown before pages=%s into moa", prev_pages)

        if index + 1 < len(segments):
            nxt = segments[index + 1]
            if nxt.get("rule_key") == "unknown" and _is_moa_subscriber_sheet(nxt):
                nxt_pages = list(nxt.get("page_numbers") or [])
                claimable = filter_claimable_pages(
                    nxt_pages, claimant="moa", source_key=nxt.get("rule_key"), guard=guard
                )
                if (
                    claimable
                    and len(claimable) == len(nxt_pages)
                    and _can_absorb_wedge(nxt_pages, pages, before=False)
                    and len(nxt_pages) <= _MAX_UNKNOWN_WEDGE_PAGES
                ):
                    pages = sorted(set(pages + nxt_pages))
                    skip_indices.add(index + 1)
                    guard.assign(nxt_pages, "moa")
                    logger.info("moa extract absorb unknown after pages=%s into moa", nxt_pages)

        if pages != segment.get("page_numbers"):
            moa_pages_by_index[index] = pages

    out: list[dict] = []
    for index, segment in enumerate(segments):
        if index in skip_indices:
            continue
        if index in moa_pages_by_index:
            out.append({**segment, "page_numbers": moa_pages_by_index[index], "moa_extract_pages_absorbed": True})
        else:
            out.append(segment)
    return out


_SUBSCRIBER_LABELS = ("subscriber", "director detail", "details of director", "directors detail")

_COLUMN_HEADER_RE = re.compile(r"din[\s/,.-]*pan[\s/,.-]*passport[\w\s./#-]*", re.IGNORECASE)

_NEXT_DOCUMENT_HEADERS = (
    "articles of association",
    "e-aoa",
    "e aoa",
    "goods and service",
    "gst reg",
    "form gst",
    "gstin",
    "certificate of incorporation",
    "board resolution",
    "beneficial owner",
    "chartered accountant",
    "ubo",
    "aadhaar",
    "aadhar",
    "pan card",
    "permanent account",
    "income tax",
    "passport",
    "driving licence",
    "driving license",
)


def _group_moa_until_next_header(
    segments: list[dict],
    guard: PageOwnershipGuard | None = None,
) -> list[dict]:
    """Keep unknown continuation pages after an MOA until the next real document header.

    Pages already owned by another known document type (GST, COI, PAN, Aadhaar, AOA, …)
    are not absorbed. Genuine unknown continuation / subscriber sheets may still join the MOA.
    """
    if not segments:
        return segments
    guard = guard or PageOwnershipGuard.from_segments(segments)
    out: list[dict] = []
    index = 0
    total = len(segments)
    while index < total:
        segment = segments[index]
        if segment.get("rule_key") != "moa":
            out.append(segment)
            index += 1
            continue
        pages = [page for page in (segment.get("page_numbers") or []) if isinstance(page, int)]
        cursor = index + 1
        while cursor < total:
            nxt = segments[cursor]
            nxt_pages = sorted(page for page in (nxt.get("page_numbers") or []) if isinstance(page, int))
            if not pages or not nxt_pages or min(nxt_pages) != max(pages) + 1:
                break
            if _genuine_next_document(nxt):
                break
            nxt_key = nxt.get("rule_key")
            if is_known_rule_key(nxt_key) and nxt_key != "moa":
                break
            if not is_absorbable_rule_key(nxt_key):
                break
            # First GST pages are often classified as unknown while later pages are gst.
            # Do not fold that leading unknown into MOA; still allow real subscriber sheets.
            if not _is_moa_subscriber_sheet(nxt) and _next_known_rule_key(segments, cursor + 1) == "gst":
                logger.info(
                    "moa skipped leading unknown before gst pages=%s label=%r",
                    nxt_pages,
                    nxt.get("label"),
                )
                break
            claimable = filter_claimable_pages(nxt_pages, claimant="moa", source_key=nxt_key, guard=guard)
            if len(claimable) != len(nxt_pages):
                break
            pages.extend(nxt_pages)
            guard.assign(nxt_pages, "moa")
            logger.info(
                "moa kept following pages=%s rule_key=%s label=%r",
                nxt_pages,
                nxt.get("rule_key"),
                nxt.get("label"),
            )
            cursor += 1
        item = {**segment, "page_numbers": sorted(set(pages))}
        if cursor > index + 1:
            item["moa_header_pages_grouped"] = True
        out.append(item)
        index = cursor
    return out


def _next_known_rule_key(segments: list[dict], start_index: int) -> str | None:
    """Return the next known document rule_key at or after start_index, skipping absorbable gaps."""
    for index in range(start_index, len(segments)):
        key = segments[index].get("rule_key")
        if is_known_rule_key(key):
            return str(key)
        if not is_absorbable_rule_key(key):
            return None
    return None


def _genuine_next_document(segment: dict) -> bool:
    """True when this segment's title is the header of a document other than the MOA."""
    label = _COLUMN_HEADER_RE.sub(" ", str(segment.get("label") or "").lower())
    compact = "".join(ch for ch in label if ch.isalnum())
    if "memorandumofassociation" in compact or "emoa" in compact:
        return False
    if "eaoa" in compact or "articlesofassociation" in compact:
        return True
    # GST cover pages often omit the full "goods and service tax" phrase in the vision title.
    if "gstin" in compact or "gstreg" in compact or compact.startswith("formgst"):
        return True
    if "gst" in compact and ("certificate" in compact or "registration" in compact):
        return True
    return any(hint in label for hint in _NEXT_DOCUMENT_HEADERS)


def _group_following_subscriber_pages(segments: list[dict]) -> list[dict]:
    """Keep a subscriber/director sheet on the MOA it follows."""
    if not segments:
        return segments
    out: list[dict] = []
    index = 0
    while index < len(segments):
        segment = segments[index]
        if segment.get("rule_key") != "moa":
            out.append(segment)
            index += 1
            continue
        pages = [page for page in (segment.get("page_numbers") or []) if isinstance(page, int)]
        grouped = False
        nxt_index = index + 1
        while nxt_index < len(segments):
            nxt = segments[nxt_index]
            nxt_pages = sorted(page for page in (nxt.get("page_numbers") or []) if isinstance(page, int))
            if not nxt_pages or not _can_absorb_wedge([nxt_pages[0]], pages, before=False):
                break
            if not _is_moa_subscriber_sheet(nxt):
                break
            pages.append(nxt_pages[0])
            grouped = True
            logger.info(
                "moa grouping kept subscriber page=%s from rule_key=%s label=%r",
                nxt_pages[0],
                nxt.get("rule_key"),
                nxt.get("label"),
            )
            rest = nxt_pages[1:]
            if rest:
                segments[nxt_index] = {**nxt, "page_numbers": rest}
                break
            nxt_index += 1
        item = {**segment, "page_numbers": sorted(set(pages))}
        if grouped:
            item["moa_subscriber_pages_grouped"] = True
        out.append(item)
        index = nxt_index
    return out


def _is_moa_subscriber_sheet(segment: dict) -> bool:
    """True for a subscriber table that was split off the MOA, not for another document's header."""
    label = str(segment.get("label") or "").lower()
    compact = "".join(ch for ch in label if ch.isalnum())
    if "memorandumofassociation" in compact or "emoa" in compact:
        return False
    if "articlesofassociation" in compact or "eaoa" in compact:
        return False
    if _real_other_document_title(label):
        return False
    if any(hint in label for hint in _SUBSCRIBER_LABELS) or compact in {
        "director",
        "directors",
        "subscriber",
        "subscribers",
    }:
        return True
    if segment.get("rule_key") in {
        "coi",
        "br",
        "ubo_ca",
        "aadhaar",
        "driving_licence",
        "debit_card_application",
        "cib",
    }:
        return False
    return False


def _real_other_document_title(label: str) -> bool:
    """A certificate or identity document, not a subscriber column that mentions PAN or GST."""
    headers = (
        "goods and service",
        "gst reg",
        "form gst",
        "gstin",
        "pan card",
        "permanent account",
        "income tax",
        "certificate of incorporation",
        "board resolution",
        "beneficial owner",
        "chartered accountant",
        "aadhaar",
        "aadhar",
        "driving licence",
        "driving license",
    )
    return any(hint in label for hint in headers)


def _can_absorb_wedge(wedge_pages: list[int], moa_pages: list[int], *, before: bool) -> bool:
    if not wedge_pages or not moa_pages:
        return False
    wedge_pages = sorted(wedge_pages)
    moa_pages = sorted(moa_pages)
    if before:
        return moa_pages[0] == wedge_pages[-1] + 1
    return wedge_pages[0] == moa_pages[-1] + 1
