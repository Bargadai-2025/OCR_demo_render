"""Legacy generic absorb helpers (not used by live packet verify).

Live packet ownership runs through ``app.documents.registry`` and per-document
modules (MOA absorb, GST/COI/AOA/BR/UBO consolidate). This module remains only
for older call sites / historical tests.
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

_MAX_UNKNOWN_WEDGE_PAGES = 8

_DEFAULT_ABSORB_RULES = frozenset({"moa", "gst"})


def expand_business_segments_for_extraction(
    segments: list[dict],
    rule_keys: frozenset[str] | set[str] | None = None,
) -> list[dict]:
    """Apply unknown-wedge absorption for each rule_key in order (e.g. MOA then GST)."""
    keys = rule_keys or _DEFAULT_ABSORB_RULES
    out = segments
    for rule_key in keys:
        out = absorb_unknown_neighbors_for_rule(out, rule_key)
    return out


def absorb_unknown_neighbors_for_rule(segments: list[dict], rule_key: str) -> list[dict]:
    if not segments or not rule_key:
        return segments

    skip_indices: set[int] = set()
    expanded_by_index: dict[int, list[int]] = {}

    for index, segment in enumerate(segments):
        if segment.get("rule_key") != rule_key:
            continue
        pages = list(segment.get("page_numbers") or [])

        if index > 0:
            prev = segments[index - 1]
            if prev.get("rule_key") == "unknown":
                prev_pages = list(prev.get("page_numbers") or [])
                if _can_absorb_wedge(prev_pages, pages, before=True) and len(prev_pages) <= _MAX_UNKNOWN_WEDGE_PAGES:
                    pages = sorted(set(prev_pages + pages))
                    skip_indices.add(index - 1)
                    logger.info("%s extract absorb unknown before pages=%s", rule_key, prev_pages)

        if index + 1 < len(segments):
            nxt = segments[index + 1]
            if nxt.get("rule_key") == "unknown":
                nxt_pages = list(nxt.get("page_numbers") or [])
                if _can_absorb_wedge(nxt_pages, pages, before=False) and len(nxt_pages) <= _MAX_UNKNOWN_WEDGE_PAGES:
                    pages = sorted(set(pages + nxt_pages))
                    skip_indices.add(index + 1)
                    logger.info("%s extract absorb unknown after pages=%s", rule_key, nxt_pages)

        if pages != segment.get("page_numbers"):
            expanded_by_index[index] = pages

    out: list[dict] = []
    for index, segment in enumerate(segments):
        if index in skip_indices:
            continue
        if index in expanded_by_index:
            flag = f"{segment.get('rule_key') or 'business'}_extract_pages_absorbed"
            out.append({**segment, "page_numbers": expanded_by_index[index], flag: True})
        else:
            out.append(segment)
    return out


def _can_absorb_wedge(wedge_pages: list[int], anchor_pages: list[int], *, before: bool) -> bool:
    if not wedge_pages or not anchor_pages:
        return False
    wedge_pages = sorted(wedge_pages)
    anchor_pages = sorted(anchor_pages)
    if before:
        return anchor_pages[0] == wedge_pages[-1] + 1
    return wedge_pages[0] == anchor_pages[-1] + 1
