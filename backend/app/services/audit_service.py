import json
import threading
from datetime import datetime, timezone

from app.config import settings

_lock = threading.Lock()
_BLOCKED_KEYS = {
    "fields",
    "pages",
    "sources",
    "comparison",
    "conflicts",
    "document_comparisons",
    "kyc_conflicts",
}


def public_event(event: dict) -> dict:
    cleaned = {"timestamp": datetime.now(timezone.utc).isoformat()}
    for key, value in event.items():
        if key in _BLOCKED_KEYS or "value" in key:
            continue
        cleaned[key] = value
    return cleaned


def record_event(event: dict) -> None:
    safe = public_event(event)
    settings.logs_dir.mkdir(parents=True, exist_ok=True)
    path = settings.logs_dir / "audit.jsonl"
    line = json.dumps(safe, ensure_ascii=False)
    with _lock:
        with path.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")
