"""Central document registry: connect rule_key → module hooks without big-bang rewrites."""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from app.documents.protocol import DocumentModule

# Exact pre-extract order from verification_service (load-bearing).
# Each entry is (rule_key, processor_name) looked up on the module's `processors` map
# via DocumentModule.pre_extract named registration in module builders.
_PRE_EXTRACT_PIPELINE: tuple[tuple[str, str], ...] = (
    ("coi", "consolidate"),
    ("ubo_ca", "consolidate"),
    ("gst", "consolidate"),
    ("aoa", "consolidate"),
    ("aoa", "reclaim"),
    ("moa", "absorb"),
    ("aoa", "consolidate"),
    ("br", "consolidate"),
)

_POST_EXTRACT_PIPELINE: tuple[tuple[str, str], ...] = (
    ("aoa", "associate_attachments"),
    ("aoa", "return_leading_subscriber"),
)


class DocumentRegistry:
    def __init__(self) -> None:
        self._modules: dict[str, DocumentModule] = {}
        self._processors: dict[str, dict[str, Any]] = {}

    def register(self, module: DocumentModule, processors: dict[str, Any] | None = None) -> None:
        self._modules[module.rule_key] = module
        if processors:
            self._processors[module.rule_key] = dict(processors)

    def get(self, rule_key: str | None) -> DocumentModule | None:
        if not rule_key:
            return None
        return self._modules.get(rule_key)

    def known_keys(self) -> frozenset[str]:
        return frozenset(self._modules.keys())

    def processor(self, rule_key: str, name: str):
        return (self._processors.get(rule_key) or {}).get(name)

    def run_pre_extract(self, segments: list[dict]) -> list[dict]:
        current = list(segments or [])
        for rule_key, name in _PRE_EXTRACT_PIPELINE:
            fn = self.processor(rule_key, name)
            if fn is None:
                continue
            current = fn(current)
        return current

    def run_post_extract(self, documents: list[dict]) -> list[dict]:
        current = list(documents or [])
        for rule_key, name in _POST_EXTRACT_PIPELINE:
            fn = self.processor(rule_key, name)
            if fn is None:
                continue
            current = fn(current)
        return current

    def apply_profile(self, document: dict, rule_key: str) -> dict:
        module = self.get(rule_key)
        if module and module.apply_profile is not None:
            return module.apply_profile(document, rule_key)
        from app.services.business_document_extraction_service import apply_business_document_profile

        return apply_business_document_profile(document, rule_key)

    def should_region_enhance(self, rule_key: str | None) -> bool:
        module = self.get(rule_key)
        return bool(module and module.region_enhance)

    def should_recover(self, rule_key: str | None) -> bool:
        module = self.get(rule_key)
        return bool(module and module.recovery)

    def classification_aliases(self) -> dict[str, str]:
        """Merge per-module classifier aliases (later modules do not override earlier keys)."""
        merged: dict[str, str] = {}
        for module in self._modules.values():
            contrib = module.classification
            if not contrib:
                continue
            for alias, rule_key in (contrib.aliases or {}).items():
                merged.setdefault(str(alias).strip().lower(), rule_key)
        return merged

    def classify_from_normalized_key(self, key: str) -> str | None:
        """Ask registered modules to resolve a normalized document_type key."""
        text = (key or "").strip().lower()
        if not text:
            return None
        for module in self._modules.values():
            contrib = module.classification
            if not contrib or contrib.normalize_key is None:
                continue
            hit = contrib.normalize_key(text)
            if hit:
                return hit
        return None

    def classify_from_title(self, title: str | None) -> str | None:
        """Ask registered modules to recover a rule_key from a visible page title."""
        for module in self._modules.values():
            contrib = module.classification
            if not contrib or contrib.from_title is None:
                continue
            hit = contrib.from_title(title)
            if hit:
                return hit
        return None


def _build_registry() -> DocumentRegistry:
    registry = DocumentRegistry()

    # Import module builders (each registers itself).
    from app.documents import aoa, br, coi, gst, moa, onboarding_form, pan, aadhaar, ubo, kyc

    for package in (coi, ubo, gst, aoa, moa, br, pan, aadhaar, kyc, onboarding_form):
        module, processors = package.build_module()
        registry.register(module, processors)
    return registry


@lru_cache(maxsize=1)
def get_registry() -> DocumentRegistry:
    return _build_registry()
