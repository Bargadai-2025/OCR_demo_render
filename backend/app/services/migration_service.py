"""Apply numbered SQL migrations once each, in order."""

from __future__ import annotations

import logging
from pathlib import Path

from app.config import settings
from app.db import connect

logger = logging.getLogger(__name__)

# Arbitrary constant so concurrent app starts do not apply the same migration twice.
_ADVISORY_LOCK_KEY = 7_204_311_552


def pending_migrations(applied: set[str], directory: Path | None = None) -> list[Path]:
    folder = directory or settings.migrations_dir
    if not folder.is_dir():
        return []
    return [path for path in sorted(folder.glob("*.sql")) if path.stem not in applied]


def apply_migrations() -> list[str]:
    applied_now: list[str] = []
    with connect() as conn:
        conn.execute("SELECT pg_advisory_lock(%s)", (_ADVISORY_LOCK_KEY,))
        try:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS schema_migrations ("
                " version TEXT PRIMARY KEY,"
                " applied_at TIMESTAMPTZ NOT NULL DEFAULT now())"
            )
            conn.commit()
            applied = {row["version"] for row in conn.execute("SELECT version FROM schema_migrations")}
            for path in pending_migrations(applied):
                with conn.transaction():
                    conn.execute(path.read_text(encoding="utf-8"))
                    conn.execute("INSERT INTO schema_migrations (version) VALUES (%s)", (path.stem,))
                applied_now.append(path.stem)
                logger.info("applied migration %s", path.stem)
        finally:
            conn.execute("SELECT pg_advisory_unlock(%s)", (_ADVISORY_LOCK_KEY,))
            conn.commit()
    return applied_now
