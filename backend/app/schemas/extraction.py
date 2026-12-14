from typing import Any

from pydantic import BaseModel


class ExtractionResponse(BaseModel):
    document_type: str | None = None
    fields: dict[str, Any]


class HealthResponse(BaseModel):
    status: str
    ready: bool
    model_path: str | None = None
    mmproj_path: str | None = None
    llama_server_path: str | None = None
    llama_server_url: str | None = None
    error: str | None = None
