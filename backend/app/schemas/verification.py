from typing import Any

from pydantic import BaseModel, Field


class PageExtraction(BaseModel):
    page: int
    document_type: str | None = None
    fields: dict[str, Any] = Field(default_factory=dict)
    preview_url: str | None = None


class DocumentExtraction(BaseModel):
    filename: str
    document_type: str | None = None
    page_count: int
    pages: list[PageExtraction]
    fields: dict[str, Any] = Field(default_factory=dict)
    conflicts: list[dict[str, Any]] = Field(default_factory=list)
    duration_ms: int | None = None


class EvidenceSource(BaseModel):
    filename: str | None = None
    document_type: str | None = None
    page: int | None = None
    field: str
    value: Any = None


class ComparisonRow(BaseModel):
    field: str
    canonical_field: str | None = None
    display_name: str | None = None
    form_field: str | None = None
    form_value: Any = None
    form_values: list[Any] = Field(default_factory=list)
    form_conflict: bool = False
    kyc_field: str | None = None
    kyc_value: Any = None
    kyc_values: list[Any] = Field(default_factory=list)
    kyc_conflict: bool = False
    kyc_cells: dict[str, Any] | None = None
    source_document: str | None = None
    source_filename: str | None = None
    sources: list[EvidenceSource] = Field(default_factory=list)
    ocr_confidence_form: None = None
    ocr_confidence_kyc: None = None
    match_confidence: int | None = None
    match_score: int | None = None
    match_summary: str | None = None
    status: str


class DocumentComparison(BaseModel):
    source_document: str
    filename: str | None = None
    document_type: str | None = None
    status: str | None = None
    rows: list[ComparisonRow] = Field(default_factory=list)
    kyc_kinds: list[str] = Field(default_factory=list)


class VerificationResponse(BaseModel):
    overall_status: str
    duration_ms: int | None = None
    session_id: str | None = None
    form: DocumentExtraction
    kyc_documents: list[DocumentExtraction]
    document_comparisons: list[DocumentComparison] = Field(default_factory=list)
    kyc_conflicts: list[dict[str, Any]] = Field(default_factory=list)
    comparison: list[ComparisonRow]
    comparison_kyc_columns: list[dict[str, str]] = Field(default_factory=list)
    extended_comparison: list[ComparisonRow] = Field(default_factory=list)
    extended_comparison_kyc_columns: list[dict[str, str]] = Field(default_factory=list)
    structured_onboarding: dict[str, Any] | None = None
    packet_scan: dict[str, Any] | None = None
    validation_view: dict[str, Any] | None = None
