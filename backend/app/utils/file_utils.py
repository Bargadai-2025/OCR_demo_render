import re
from pathlib import Path

from fastapi import UploadFile


class UploadError(Exception):
    def __init__(self, message: str, status_code: int):
        super().__init__(message)
        self.status_code = status_code


def detect_image_format(data: bytes) -> str | None:
    if data.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def looks_like_pdf(data: bytes) -> bool:
    return data.startswith(b"%PDF")


def sanitize_filename(name: str | None) -> str:
    base = Path(name or "").name
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", base)
    cleaned = cleaned.strip("._") or "upload"
    return cleaned[:120]


async def read_upload(upload: UploadFile, max_bytes: int) -> bytes:
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await upload.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise UploadError(
                f"File exceeds the {max_bytes} byte upload limit.",
                status_code=413,
            )
        chunks.append(chunk)
    if total == 0:
        raise UploadError("Uploaded file is empty.", status_code=400)
    return b"".join(chunks)
