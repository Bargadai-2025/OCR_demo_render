"""Saved "Reviewed" decisions for Consistency Check rows.

A review belongs to one case, one tab, one subject (the company or one individual) and one field.
It never applies to another field or person. It stores the fingerprint (`signature`) of the values
the reviewer saw; the screen treats the field as reviewed only while that fingerprint still matches
the current extracted values, so a changed value reopens the field.

Only small rows are read and written. Nothing here reads documents or calls the extraction model.
"""

from __future__ import annotations

from typing import Any

from psycopg.types.json import Jsonb

from app.db import connect

_MAX_VALUES = 40
_MAX_VALUE_CHARS = 600


class ConsistencyReviewError(ValueError):
    """The request names no usable case, tab, subject or field."""


def _text(value: Any, label: str, limit: int, *, required: bool = True) -> str:
    text = str(value if value is not None else "").strip()
    if required and not text:
        raise ConsistencyReviewError(f"{label} is required.")
    if len(text) > limit:
        raise ConsistencyReviewError(f"{label} is too long.")
    return text


def _snapshot(values: Any) -> list[dict[str, str]]:
    """Keep a short, plain list of {document, value} pairs as the audit trail."""
    if not isinstance(values, list):
        return []
    kept: list[dict[str, str]] = []
    for item in values[:_MAX_VALUES]:
        if not isinstance(item, dict):
            continue
        kept.append(
            {
                "document": str(item.get("document") or "")[:100],
                "value": str(item.get("value") if item.get("value") is not None else "")[:_MAX_VALUE_CHARS],
                "status": str(item.get("status") or "")[:50],
            }
        )
    return kept


def _public(row: dict) -> dict:
    return {
        "case_id": row["case_id"],
        "tab": row["tab"],
        "subject": row["subject_key"],
        "subject_label": row["subject_label"],
        "field": row["field_key"],
        "signature": row["signature"],
        "reviewed_by": row["reviewed_by"],
        "reviewed_at": row["reviewed_at"].isoformat() if row["reviewed_at"] else None,
    }


def list_reviews(case_id: str) -> list[dict]:
    case = _text(case_id, "Case", 200)
    with connect() as conn:
        rows = conn.execute(
            "SELECT case_id, tab, subject_key, subject_label, field_key, signature, reviewed_by, reviewed_at"
            " FROM consistency_reviews WHERE case_id = %s ORDER BY reviewed_at DESC, id DESC",
            (case,),
        ).fetchall()
    return [_public(row) for row in rows]


def save_review(
    *,
    case_id: str,
    tab: str,
    subject: str,
    field: str,
    signature: str,
    reviewed_by: str,
    subject_label: str = "",
    values: Any = None,
) -> dict:
    case = _text(case_id, "Case", 200)
    tab_name = _text(tab, "Tab", 100)
    subject_key = _text(subject, "Subject", 300)
    field_key = _text(field, "Field", 200)
    fingerprint = _text(signature, "Signature", 100)
    label = _text(subject_label, "Subject label", 300, required=False)
    with connect() as conn:
        row = conn.execute(
            "INSERT INTO consistency_reviews"
            " (case_id, tab, subject_key, subject_label, field_key, signature, values_snapshot, reviewed_by)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s)"
            " ON CONFLICT (case_id, tab, subject_key, field_key) DO UPDATE SET"
            " signature = EXCLUDED.signature, subject_label = EXCLUDED.subject_label,"
            " values_snapshot = EXCLUDED.values_snapshot, reviewed_by = EXCLUDED.reviewed_by, reviewed_at = now()"
            " RETURNING case_id, tab, subject_key, subject_label, field_key, signature, reviewed_by, reviewed_at",
            (case, tab_name, subject_key, label, field_key, fingerprint, Jsonb(_snapshot(values)), reviewed_by or "user"),
        ).fetchone()
    return _public(row)


def delete_review(*, case_id: str, tab: str, subject: str, field: str) -> bool:
    case = _text(case_id, "Case", 200)
    with connect() as conn:
        cursor = conn.execute(
            "DELETE FROM consistency_reviews WHERE case_id = %s AND tab = %s AND subject_key = %s AND field_key = %s",
            (case, _text(tab, "Tab", 100), _text(subject, "Subject", 300), _text(field, "Field", 200)),
        )
        return cursor.rowcount > 0
