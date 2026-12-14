"""Page ownership guard: known document types cannot steal each other's pages."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

logger = logging.getLogger(__name__)

_CATALOG_PATH = Path(__file__).resolve().parent.parent / "data" / "packet_document_catalog.json"

# Continuations that may still be absorbed by document modules.
ABSORBABLE_KEYS = frozenset({"unknown", None, ""})


@lru_cache(maxsize=1)
def known_rule_keys() -> frozenset[str]:
    """Registered document rule keys from the packet catalog (business + identity)."""
    with _CATALOG_PATH.open(encoding="utf-8") as handle:
        catalog = json.load(handle)
    keys: set[str] = set()
    for group in ("business", "identity"):
        for item in catalog.get(group) or []:
            key = item.get("rule_key")
            if key:
                keys.add(str(key))
    keys.update({"onboarding_form", "individual"})
    return frozenset(keys)


def is_known_rule_key(rule_key: str | None) -> bool:
    if rule_key is None:
        return False
    key = str(rule_key).strip()
    if not key or key == "unknown":
        return False
    return key in known_rule_keys()


def is_absorbable_rule_key(rule_key: str | None) -> bool:
    if rule_key is None:
        return True
    key = str(rule_key).strip()
    return key in ABSORBABLE_KEYS or key == "unknown"


@dataclass(frozen=True)
class CrossModulePolicy:
    """Explicit permission for one module to claim pages from another known type."""

    claimant: str
    allowed_sources: frozenset[str]


# Single source of truth: AOA may reclaim misclassified subscriber sheets from PAN/passport only.
AOA_RECLAIM_POLICY = CrossModulePolicy(
    claimant="aoa",
    allowed_sources=frozenset({"pan", "passport"}),
)
AOA_RECLAIM_SOURCES = AOA_RECLAIM_POLICY.allowed_sources


@dataclass
class PageOwnershipGuard:
    """Tracks page → owning rule_key after each ownership step."""

    owners: dict[int, str] = field(default_factory=dict)
    policies: tuple[CrossModulePolicy, ...] = field(default_factory=lambda: (AOA_RECLAIM_POLICY,))

    @classmethod
    def from_segments(cls, segments: list[dict]) -> "PageOwnershipGuard":
        guard = cls()
        guard.sync_from_segments(segments)
        return guard

    @classmethod
    def from_documents(cls, documents: list[dict]) -> "PageOwnershipGuard":
        guard = cls()
        guard.sync_from_documents(documents)
        return guard

    def sync_from_segments(self, segments: list[dict]) -> None:
        self.owners.clear()
        for segment in segments or []:
            key = segment.get("rule_key")
            if not is_known_rule_key(key):
                continue
            for page in segment.get("page_numbers") or []:
                if isinstance(page, int):
                    self.owners[page] = str(key)

    def sync_from_documents(self, documents: list[dict]) -> None:
        """Index extracted docs by rule_document_type + packet_pages."""
        self.owners.clear()
        for doc in documents or []:
            if not doc:
                continue
            key = doc.get("rule_document_type") or doc.get("document_type")
            if not is_known_rule_key(key):
                continue
            for page in doc.get("packet_pages") or []:
                if isinstance(page, int):
                    self.owners[page] = str(key)

    def owner_of(self, page: int) -> str | None:
        return self.owners.get(page)

    def policy_allows(self, claimant: str, source_key: str | None) -> bool:
        """True only for an explicit CrossModulePolicy on a known source type.

        Absorbable keys (unknown) never grant a transfer — they only matter for unowned pages.
        """
        if not source_key or is_absorbable_rule_key(source_key):
            return False
        for policy in self.policies:
            if policy.claimant == claimant and source_key in policy.allowed_sources:
                return True
        return False

    def can_claim_page(self, page: int, claimant: str, source_key: str | None = None) -> bool:
        """Return True when claimant may take this page.

        Unowned pages are claimable when the source is absorbable, the claimant itself, or an
        explicit reclaim policy source. Pages owned by another known type are blocked unless
        an explicit CrossModulePolicy allows transfer from that owner — ``source_key="unknown"``
        cannot override a known owner.
        """
        current = self.owners.get(page)
        if current is None:
            if source_key is None or is_absorbable_rule_key(source_key) or source_key == claimant:
                return True
            return self.policy_allows(claimant, source_key)
        if current == claimant:
            return True
        # Owned by another type: only explicit policy on the *owner* (not absorbable source_key).
        if self.policy_allows(claimant, current):
            return True
        if is_known_rule_key(current) and current != claimant:
            logger.info(
                "ownership guard blocked page=%s claim_by=%s owned_by=%s source=%s",
                page,
                claimant,
                current,
                source_key,
            )
            return False
        return True

    def can_claim_pages(
        self,
        pages: list[int],
        claimant: str,
        source_key: str | None = None,
    ) -> bool:
        return all(self.can_claim_page(page, claimant, source_key) for page in pages if isinstance(page, int))

    def assign(self, pages: list[int], claimant: str) -> None:
        for page in pages:
            if isinstance(page, int):
                self.owners[page] = claimant


def filter_claimable_pages(
    pages: list[int],
    *,
    claimant: str,
    source_key: str | None,
    guard: PageOwnershipGuard | None,
) -> list[int]:
    """Return the subset of pages the claimant is allowed to take."""
    if guard is None:
        guard = PageOwnershipGuard()
    return [page for page in pages if isinstance(page, int) and guard.can_claim_page(page, claimant, source_key)]
