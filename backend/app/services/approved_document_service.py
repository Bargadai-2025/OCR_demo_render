"""Admin-approved extraction results: storage, lookup by document name + CIN, and deletion.

The saved JSON keeps the verification or extraction shape the dashboard renders.
Each document keeps only the structured fields defined for its type. Page OCR text and the
model transcript are not stored. Field names, nested rows, and raw_value are kept.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import secrets
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb

from app.config import settings
from app.db import connect
from app.services.data_consistency_service import expected_fields_for
from app.services.normalization_service import compact_label
from app.utils.file_utils import looks_like_pdf, sanitize_filename

logger = logging.getLogger(__name__)

_CIN_PATTERN = re.compile(
    r"\b([LU])\s*(\d{5})\s*([A-Z]{2})\s*(\d{4})\s*([A-Z]{3})\s*(\d{6})\b"
)
_CIN_ALLOWED = re.compile(r"^[A-Z0-9-]{6,25}$")
# Registrar format of a company CIN: L/U, 5 digits, 2 state letters, 4 year digits, 3 type letters, 6 digits.
_CIN_FORMAT = re.compile(r"[LU]\d{5}[A-Z]{2}\d{4}[A-Z]{3}\d{6}")
_TEXT_SCAN_PAGES = 12

_SUMMARY_COLUMNS = (
    "d.id, d.document_name, d.cin, d.company_name, d.status, d.result_kind, d.file_path, d.document_hash,"
    " d.approved_by, u.username AS approved_by_username,"
    " d.approved_at, d.created_at, d.updated_at"
)


class DuplicateDocumentError(Exception):
    def __init__(self, existing: dict):
        super().__init__("An approved record already exists for this document name and CIN.")
        self.existing = existing


class ApprovedDocumentError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class MatchResult:
    matched: bool
    reason: str
    record: dict | None = None


# ---------- normalization ----------


def normalize_document_name(name: str | None) -> str:
    base = Path(str(name or "")).name
    return re.sub(r"\s+", " ", base).strip().lower()


def normalize_cin(cin: str | None) -> str:
    compact = re.sub(r"\s+", "", str(cin or "")).upper()
    return compact if _CIN_ALLOWED.fullmatch(compact) else ""


# Stored when approval is keyed by document name only (DB requires non-empty cin_normalized).
NAME_ONLY_CIN_PLACEHOLDER = "-"


def cin_for_approval(cin: str | None) -> str:
    """Optional CIN for display; approval and operator matching use document name (and file hash when enabled)."""
    cin_norm = normalize_cin(cin)
    if not cin_norm:
        return NAME_ONLY_CIN_PLACEHOLDER
    if not _CIN_FORMAT.fullmatch(cin_norm):
        raise ApprovedDocumentError(
            "The CIN must be 21 characters in the registrar format, for example L12345MH2010PLC123456. Check it against the COI."
        )
    return cin_norm


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# Keys that carry page OCR or the model transcript. Structured field values are kept.
_TEXT_DUMP_KEYS = frozenset({
    "page_text",
    "raw_text",
    "ocr_text",
    "full_text",
    "page_texts",
    "prompt",
    "model_response",
    "raw_response",
    "extraction_notes",
})

_FORM_GROUPS = ("PAN", "Aadhaar", "Form Details", "Director", "Directors", "Individual")


def project_stored_result(payload: dict) -> dict:
    """Keep the result shape the dashboard renders, with only each document type's fields.

    Page OCR, model transcripts, and fields outside that document's schema are left out.
    Field names, nested director rows, raw_value, and the metadata the viewer reads stay.
    """
    if "fields" in payload and "kyc_documents" not in payload and "validation_view" not in payload:
        return _project_image_result(payload)
    return _project_verification(payload)


def _project_image_result(payload: dict) -> dict:
    rule_key = _rule_of(payload.get("document_type"))
    return {
        "document_type": payload.get("document_type"),
        "fields": _filter_fields(payload.get("fields"), _allowed(rule_key)),
    }


def _project_verification(payload: dict) -> dict:
    kept = {
        "overall_status": payload.get("overall_status"),
        "duration_ms": payload.get("duration_ms"),
        "form": _project_document(payload.get("form") or {}, "onboarding_form"),
        "kyc_documents": [
            _project_document(doc, doc.get("rule_document_type") or doc.get("document_type"))
            for doc in payload.get("kyc_documents") or []
            if isinstance(doc, dict)
        ],
        "document_comparisons": payload.get("document_comparisons") or [],
        "kyc_conflicts": payload.get("kyc_conflicts") or [],
        "comparison": payload.get("comparison") or [],
        "comparison_kyc_columns": payload.get("comparison_kyc_columns") or [],
        "extended_comparison": payload.get("extended_comparison") or [],
        "extended_comparison_kyc_columns": payload.get("extended_comparison_kyc_columns") or [],
        "structured_onboarding": _strip_text_dumps(payload.get("structured_onboarding")),
        "packet_scan": _project_packet_scan(payload.get("packet_scan")),
        "validation_view": _project_validation_view(payload.get("validation_view")),
    }
    if payload.get("session_id"):
        kept["session_id"] = payload.get("session_id")
    if payload.get("admin_field_corrections"):
        kept["admin_field_corrections"] = payload.get("admin_field_corrections")
    if payload.get("admin_grid_overrides"):
        kept["admin_grid_overrides"] = payload.get("admin_grid_overrides")
    return kept


def _project_document(doc: dict, rule_key: str | None) -> dict:
    allowed = _allowed(rule_key)
    pages = [_project_page(page, allowed) for page in doc.get("pages") or [] if isinstance(page, dict)]
    projected = {
        "filename": doc.get("filename"),
        "document_type": doc.get("document_type"),
        "page_count": doc.get("page_count"),
        "pages": pages,
        "fields": _filter_fields(doc.get("fields"), allowed),
        "conflicts": doc.get("conflicts") or [],
        "duration_ms": doc.get("duration_ms"),
    }
    for key in (
        "rule_document_type",
        "packet_label",
        "packet_pages",
        "missing_expected_fields",
        "expected_fields",
        "explicit_new_document",
        "form_template_id",
        "form_template_title",
    ):
        if key in doc:
            projected[key] = doc.get(key)
    if doc.get("business_fields") is not None:
        projected["business_fields"] = _filter_fields(doc.get("business_fields"), allowed)
    if doc.get("business_pages") is not None:
        projected["business_pages"] = [
            _project_page(page, allowed) for page in doc.get("business_pages") or [] if isinstance(page, dict)
        ]
    return projected


def _project_page(page: dict, allowed: frozenset[str]) -> dict:
    projected = {
        "page": page.get("page"),
        "fields": _filter_fields(page.get("fields"), allowed),
    }
    if page.get("document_type") is not None:
        projected["document_type"] = page.get("document_type")
    if page.get("preview_url"):
        projected["preview_url"] = page.get("preview_url")
    if page.get("field_overlays"):
        projected["field_overlays"] = page.get("field_overlays")
    return projected


def _project_validation_view(view: dict | None) -> dict | None:
    if not isinstance(view, dict):
        return None
    documents = []
    for section in view.get("documents") or []:
        if not isinstance(section, dict):
            continue
        allowed = _allowed(section.get("type"))
        documents.append(
            {
                "document": section.get("document"),
                "type": section.get("type"),
                "pdf_pages": section.get("pdf_pages") or [],
                "pages": [_project_page(page, allowed) for page in section.get("pages") or [] if isinstance(page, dict)],
                "all_fields": _filter_fields(section.get("all_fields"), allowed),
                **(
                    {"entity_fields": _filter_fields(section.get("entity_fields"), _allowed("onboarding_form"))}
                    if section.get("entity_fields") is not None
                    else {}
                ),
                "individuals": section.get("individuals") or [],
                "expected_fields": section.get("expected_fields") or [],
                "missing_fields": section.get("missing_fields") or [],
            }
        )
    return {
        "how_to_read": view.get("how_to_read"),
        "customer_type": view.get("customer_type"),
        "form_template": view.get("form_template"),
        "documents": documents,
        "directors_summary": view.get("directors_summary") or [],
        "consistency_checks": view.get("consistency_checks") or [],
    }


def _project_packet_scan(scan: dict | None) -> dict | None:
    if not isinstance(scan, dict):
        return None
    segments = []
    for segment in scan.get("segments") or []:
        if not isinstance(segment, dict):
            continue
        segments.append(
            {
                "rule_key": segment.get("rule_key"),
                "label": segment.get("label"),
                "page_numbers": segment.get("page_numbers") or [],
            }
        )
    return {
        "form_pages": scan.get("form_pages") or [],
        "checklist": scan.get("checklist") or [],
        "segments": segments,
    }


def _filter_fields(fields: Any, allowed: frozenset[str]) -> dict:
    if not isinstance(fields, dict):
        return {}
    kept = {}
    for key, value in fields.items():
        if _is_text_dump_key(key):
            continue
        if compact_label(str(key)) not in allowed and str(key) not in _FORM_GROUPS:
            continue
        kept[key] = _strip_text_dumps(value)
    return kept


def _strip_text_dumps(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _strip_text_dumps(item) for key, item in value.items() if not _is_text_dump_key(key)}
    if isinstance(value, list):
        return [_strip_text_dumps(item) for item in value]
    return value


def _is_text_dump_key(key: Any) -> bool:
    return str(key) in _TEXT_DUMP_KEYS


def _rule_of(value: Any) -> str:
    text = str(value or "").strip().lower().replace(" ", "_").replace("-", "_")
    if "aadhaar" in text:
        return "aadhaar"
    if text in {"pan", "pancard", "pan_card"}:
        return "pan"
    return text or "unknown"


def _allowed(rule_key: str | None) -> frozenset[str]:
    key = _rule_of(rule_key)
    if key in {"aadhaar", "pan", "passport", "driving_licence"}:
        key_for_matrix = "individual"
    elif key in {"", "unknown", "other", "attachment"}:
        key_for_matrix = ""
    else:
        key_for_matrix = key
    labels: set[str] = set()
    if key_for_matrix == "onboarding_form" or key in {"onboarding_form", "form"}:
        from app.services.onboarding_form_sections import ENTITY_LABELS, INDIVIDUAL_LABELS

        labels.update(ENTITY_LABELS)
        labels.update(INDIVIDUAL_LABELS)
        labels.add("Mailing Address Email ID")
        labels.update(_FORM_GROUPS)
    from app.prompts.business_document_prompt import load_business_field_specs

    spec = load_business_field_specs().get(key) or {}
    for field in spec.get("scalar_fields") or []:
        labels.add(field.get("label") or "")
        labels.add(field.get("key") or "")
    for group in spec.get("repeating_groups") or []:
        labels.add(group.get("label") or "")
        labels.add(group.get("key") or "")
        for field in group.get("item_fields") or []:
            labels.add(field.get("label") or "")
            labels.add(field.get("key") or "")
    if key_for_matrix:
        labels.update(expected_fields_for(key_for_matrix))
    return frozenset(compact_label(label) for label in labels if label)


def result_kind_of(payload: Any) -> str:
    if not isinstance(payload, dict):
        raise ApprovedDocumentError("The extraction result must be a JSON object.")
    if "kyc_documents" in payload or "form" in payload or "validation_view" in payload:
        return "verification"
    if "fields" in payload:
        return "extraction"
    raise ApprovedDocumentError("The extraction result is not a verification or extraction response.")


def cins_from_pdf_text(data: bytes) -> list[str]:
    """CIN values printed in the PDF text layer. Scanned pages without text yield nothing."""
    if not looks_like_pdf(data):
        return []
    import pymupdf

    found: list[str] = []
    try:
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            for index in range(min(doc.page_count, _TEXT_SCAN_PAGES)):
                text = (doc[index].get_text() or "").upper()
                for match in _CIN_PATTERN.finditer(text):
                    value = "".join(match.groups())
                    if value not in found:
                        found.append(value)
    except Exception as exc:
        logger.warning("approved match could not read PDF text error=%s", exc.__class__.__name__)
        return []
    return found


# ---------- file storage ----------


def _storage_root() -> Path:
    root = settings.approved_documents_dir.resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def _store_file(document_name: str, data: bytes) -> str:
    folder = _storage_root() / secrets.token_hex(12)
    folder.mkdir(parents=True, exist_ok=False)
    path = folder / sanitize_filename(document_name)
    path.write_bytes(data)
    return path.relative_to(settings.uploads_dir.resolve()).as_posix()


def resolve_stored_file(file_path: str) -> Path | None:
    root = _storage_root()
    path = (settings.uploads_dir.resolve() / file_path).resolve()
    if not path.is_relative_to(root):
        return None
    return path


def _remove_stored_folder(file_path: str | None) -> None:
    if not file_path:
        return
    path = resolve_stored_file(file_path)
    if path is None:
        return
    folder = path.parent
    if folder.resolve() != _storage_root() and folder.is_dir():
        shutil.rmtree(folder)


# ---------- records ----------


def _summary(row: dict) -> dict:
    return {
        "id": row["id"],
        "document_name": row["document_name"],
        "cin": row["cin"],
        "company_name": row.get("company_name") or "",
        "status": row.get("status") or "published",
        "result_kind": row["result_kind"],
        "file_path": row["file_path"],
        "document_hash": row["document_hash"],
        "approved_by": row["approved_by"],
        "approved_by_username": row.get("approved_by_username"),
        "approved_at": row["approved_at"].isoformat() if row.get("approved_at") else None,
        "created_at": row["created_at"].isoformat() if row.get("created_at") else None,
        "updated_at": row["updated_at"].isoformat() if row.get("updated_at") else None,
    }


def _find_by_key(conn, name_norm: str, cin_norm: str) -> dict | None:
    return conn.execute(
        f"SELECT {_SUMMARY_COLUMNS} FROM approved_documents d JOIN app_users u ON u.id = d.approved_by"
        " WHERE d.document_name_normalized = %s AND d.cin_normalized = %s",
        (name_norm, cin_norm),
    ).fetchone()


def list_approved_documents() -> list[dict]:
    with connect() as conn:
        rows = conn.execute(
            f"SELECT {_SUMMARY_COLUMNS} FROM approved_documents d JOIN app_users u ON u.id = d.approved_by"
            " ORDER BY d.approved_at DESC, d.id DESC"
        ).fetchall()
    return [_summary(row) for row in rows]


def get_approved_document(document_id: int) -> dict | None:
    with connect() as conn:
        row = conn.execute(
            f"SELECT {_SUMMARY_COLUMNS}, d.extracted_json FROM approved_documents d"
            " JOIN app_users u ON u.id = d.approved_by WHERE d.id = %s",
            (document_id,),
        ).fetchone()
    if row is None:
        return None
    return {**_summary(row), "extracted_json": row["extracted_json"]}


def delete_approved_document(document_id: int) -> dict:
    """Delete the record and its stored file together.

    The file is moved aside first. If the database delete fails, it is moved back, so a record
    never points at a missing file. After the delete commits, the moved file is removed.
    """
    with connect() as conn:
        row = conn.execute(
            "SELECT id, document_name, file_path FROM approved_documents WHERE id = %s FOR UPDATE",
            (document_id,),
        ).fetchone()
        if row is None:
            raise ApprovedDocumentError("The saved document was not found.", status_code=404)

        original = resolve_stored_file(row["file_path"])
        parked: Path | None = None
        if original is not None and original.parent.is_dir() and original.parent != _storage_root():
            parked = original.parent.with_name(f"{original.parent.name}.deleting")
            original.parent.rename(parked)
        try:
            conn.execute("DELETE FROM approved_documents WHERE id = %s", (document_id,))
            conn.commit()
        except BaseException:
            if parked is not None and parked.exists():
                parked.rename(original.parent)
            raise

    file_removed = True
    if parked is not None:
        try:
            shutil.rmtree(parked)
        except OSError as exc:
            file_removed = False
            logger.warning("approved document deleted but stored file remains path=%s error=%s", parked, exc)
    logger.info("approved document deleted id=%s file_removed=%s", document_id, file_removed)
    return {"id": document_id, "document_name": row["document_name"], "file_removed": file_removed}


# ---------- matching ----------


def match_approved_document(file_name: str, file_bytes: bytes, cin_hint: str | None = None) -> MatchResult:
    """Find a published Admin-saved record by normalized packet filename only. CIN and file bytes are not used."""
    _ = cin_hint
    _ = file_bytes
    name_norm = normalize_document_name(file_name)
    if not name_norm:
        return MatchResult(False, "missing_document_name")

    with connect() as conn:
        published = conn.execute(
            "SELECT id FROM approved_documents"
            " WHERE document_name_normalized = %s AND status = 'published' AND approved_by IS NOT NULL"
            " ORDER BY approved_at DESC NULLS LAST, id DESC",
            (name_norm,),
        ).fetchall()
        if not published:
            return MatchResult(False, "no_approved_record")
        if len(published) > 1:
            logger.info(
                "approved match name=%s multiple published rows count=%s; using newest",
                name_norm,
                len(published),
            )
        row_id = published[0]["id"]
        return MatchResult(True, "document_name", _load_for_match(conn, row_id))


def upsert_draft_saved_record(
    *,
    document_name: str,
    cin: str,
    company_name: str,
    file_bytes: bytes,
    extracted_json: Any,
    admin_id: int,
) -> dict:
    """Insert or update a draft row after Admin completes verification on Upload home."""
    name_norm = normalize_document_name(document_name)
    if not name_norm:
        raise ApprovedDocumentError("The document name is missing.")
    cin_norm = cin_for_approval(cin)
    cin_display = cin_norm if cin_norm != NAME_ONLY_CIN_PLACEHOLDER else (normalize_cin(cin) or NAME_ONLY_CIN_PLACEHOLDER)
    kind = result_kind_of(extracted_json)
    extracted_json = project_stored_result(extracted_json)
    document_hash = sha256_hex(file_bytes)
    original_name = Path(str(document_name)).name.strip()
    company = (company_name or "").strip()

    with connect() as conn:
        existing = conn.execute(
            "SELECT id, file_path FROM approved_documents"
            " WHERE document_name_normalized = %s AND cin_normalized = %s",
            (name_norm, cin_norm),
        ).fetchone()
        if existing:
            old_path = existing["file_path"]
            new_path = _store_file(original_name, file_bytes)
            row = conn.execute(
                "UPDATE approved_documents SET document_name = %s, cin = %s, company_name = %s, status = 'draft',"
                " result_kind = %s, extracted_json = %s, file_path = %s, document_hash = %s,"
                " approved_by = %s, updated_at = now()"
                " WHERE id = %s RETURNING id",
                (original_name, cin_display, company, kind, Jsonb(extracted_json), new_path, document_hash, admin_id, existing["id"]),
            ).fetchone()
            if old_path != new_path:
                _remove_stored_folder(old_path)
        else:
            new_path = _store_file(original_name, file_bytes)
            row = conn.execute(
                "INSERT INTO approved_documents (document_name, cin, company_name, status,"
                " document_name_normalized, cin_normalized, result_kind, extracted_json, file_path,"
                " document_hash, approved_by)"
                " VALUES (%s, %s, %s, 'draft', %s, %s, %s, %s, %s, %s, %s) RETURNING id",
                (
                    original_name,
                    cin_display,
                    company,
                    name_norm,
                    cin_norm,
                    kind,
                    Jsonb(extracted_json),
                    new_path,
                    document_hash,
                    admin_id,
                ),
            ).fetchone()
        saved = _summary(
            conn.execute(
                f"SELECT {_SUMMARY_COLUMNS} FROM approved_documents d JOIN app_users u ON u.id = d.approved_by"
                " WHERE d.id = %s",
                (row["id"],),
            ).fetchone()
        )
    logger.info("saved draft record id=%s name=%s", saved["id"], original_name)
    return saved


def update_saved_record(
    *,
    record_id: int,
    extracted_json: Any,
    company_name: str | None,
    publish: bool,
    admin_id: int,
) -> dict:
    """Persist admin edits; optionally publish for operator matching.

    The draft was already projected on creation; re-projecting here could silently drop a value the
    Admin typed into a Not Found cell, so only OCR text dumps are stripped.
    """
    if not isinstance(extracted_json, dict):
        raise ApprovedDocumentError("The record data must be a JSON object.")
    extracted_json = _strip_text_dumps(extracted_json)
    with connect() as conn:
        row = conn.execute(
            "SELECT id, document_name_normalized, file_path, status FROM approved_documents WHERE id = %s FOR UPDATE",
            (record_id,),
        ).fetchone()
        if row is None:
            raise ApprovedDocumentError("The saved record was not found.", status_code=404)

        status = "published" if publish else row["status"]
        company = company_name if company_name is not None else None
        fields = ["extracted_json = %s", "updated_at = now()", "approved_by = %s"]
        params: list[Any] = [Jsonb(extracted_json), admin_id]
        if company is not None:
            fields.append("company_name = %s")
            params.append(company.strip())
        if publish:
            fields.append("status = 'published'")
            fields.append("approved_at = now()")
            name_norm = row["document_name_normalized"]
            others = conn.execute(
                "SELECT id, file_path FROM approved_documents"
                " WHERE document_name_normalized = %s AND status = 'published' AND id <> %s",
                (name_norm, record_id),
            ).fetchall()
            for other in others:
                conn.execute("DELETE FROM approved_documents WHERE id = %s", (other["id"],))
                _remove_stored_folder(other["file_path"])
        params.append(record_id)
        conn.execute(
            f"UPDATE approved_documents SET {', '.join(fields)} WHERE id = %s",
            params,
        )
        saved = _summary(
            conn.execute(
                f"SELECT {_SUMMARY_COLUMNS} FROM approved_documents d JOIN app_users u ON u.id = d.approved_by"
                " WHERE d.id = %s",
                (record_id,),
            ).fetchone()
        )
    logger.info("saved record updated id=%s publish=%s status=%s", record_id, publish, status)
    return saved


def list_saved_records() -> list[dict]:
    with connect() as conn:
        rows = conn.execute(
            f"SELECT {_SUMMARY_COLUMNS} FROM approved_documents d JOIN app_users u ON u.id = d.approved_by"
            " ORDER BY d.updated_at DESC, d.id DESC"
        ).fetchall()
    return [_summary(row) for row in rows]


def get_saved_record(record_id: int) -> dict | None:
    return get_approved_document(record_id)


def _load_for_match(conn, document_id: int) -> dict:
    row = conn.execute(
        f"SELECT {_SUMMARY_COLUMNS}, d.extracted_json FROM approved_documents d"
        " JOIN app_users u ON u.id = d.approved_by WHERE d.id = %s",
        (document_id,),
    ).fetchone()
    return {**_summary(row), "extracted_json": row["extracted_json"]}


def parse_extracted_json(raw: bytes) -> Any:
    if len(raw) > settings.max_approved_json_bytes:
        raise ApprovedDocumentError("The extraction result is too large to store.", status_code=413)
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ApprovedDocumentError("The extraction result is not valid JSON.") from exc
