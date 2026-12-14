"""Legacy shim — MOA ownership lives in app.documents.moa."""

from app.documents.moa.ownership import absorb_unknown_neighbors_for_moa  # noqa: F401

__all__ = ["absorb_unknown_neighbors_for_moa"]
