"""Protocol for per-document processing modules."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Protocol


SegmentProcessor = Callable[[list[dict]], list[dict]]
DocumentProcessor = Callable[[list[dict]], list[dict]]
ProfileFn = Callable[[dict, str], dict]
NormalizeKeyFn = Callable[[str], str | None]
TitleKeyFn = Callable[[str | None], str | None]


@dataclass(frozen=True)
class ClassificationContrib:
    """Document-owned classification contributions for the shared packet classifier."""

    aliases: dict[str, str] = field(default_factory=dict)
    normalize_key: NormalizeKeyFn | None = None
    from_title: TitleKeyFn | None = None


@dataclass(frozen=True)
class DocumentModule:
    """Descriptor registered for one document rule_key."""

    rule_key: str
    label: str
    # Ordered pre-extract segment processors owned by this module (may be empty).
    pre_extract: tuple[SegmentProcessor, ...] = ()
    # Post-extract document list processors (AOA associate / return leading, etc.).
    post_extract: tuple[DocumentProcessor, ...] = ()
    # Optional profile merger; falls back to shared business profile when None.
    apply_profile: ProfileFn | None = None
    # Keys this module may reclaim from (cross-module policy sources).
    reclaim_from: frozenset[str] = field(default_factory=frozenset)
    # Whether region OCR enhancement runs for this type.
    region_enhance: bool = False
    # Whether UBO-style recovery runs after page OCR.
    recovery: bool = False
    # Optional classify aliases / title recovery owned by this module.
    classification: ClassificationContrib | None = None


class SupportsDocumentModule(Protocol):
    rule_key: str
    label: str
    pre_extract: tuple[SegmentProcessor, ...]
    post_extract: tuple[DocumentProcessor, ...]
    apply_profile: ProfileFn | None
    reclaim_from: frozenset[str]
    region_enhance: bool
    recovery: bool
    classification: ClassificationContrib | None
