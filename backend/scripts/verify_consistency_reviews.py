"""Check migration 0002 and the Consistency Check review API against the real PostgreSQL database.

    python backend/scripts/verify_consistency_reviews.py            # dry run + apply + API checks
    python backend/scripts/verify_consistency_reviews.py --dry-run  # only test 0002 in a rolled-back transaction

Steps:
  1. Run 0002_consistency_reviews.sql inside a transaction that is rolled back (proves the SQL is valid).
  2. Apply pending migrations with the app's own runner, then confirm 0002 is recorded and the table,
     columns and unique key exist.
  3. Call GET, POST (create and overwrite), DELETE and a bad POST through the real API router with a
     signed User token, using a throwaway case id. Every row it wrote is deleted at the end.
"""

from __future__ import annotations

import argparse
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import psycopg  # noqa: E402

from app.config import settings  # noqa: E402
from app.db import connect, database_configured  # noqa: E402

MIGRATION = "0002_consistency_reviews"
EXPECTED_COLUMNS = {
    "id", "case_id", "tab", "subject_key", "subject_label", "field_key",
    "signature", "values_snapshot", "reviewed_by", "reviewed_at",
}


def check(condition: bool, message: str) -> None:
    print(("PASS  " if condition else "FAIL  ") + message)
    if not condition:
        raise SystemExit(1)


def dry_run() -> None:
    sql = (settings.migrations_dir / f"{MIGRATION}.sql").read_text(encoding="utf-8")
    with connect() as conn:
        try:
            with conn.transaction():
                conn.execute(sql)
                raise psycopg.Rollback()
        except psycopg.Error as exc:
            check(False, f"0002 SQL failed in a rolled-back transaction: {exc}")
    check(True, "0002 SQL runs on this database (transaction rolled back, nothing kept)")


def apply_and_inspect() -> None:
    from app.services.migration_service import apply_migrations

    applied = apply_migrations()
    print(f"INFO  migrations applied now: {applied or 'none (already up to date)'}")
    with connect() as conn:
        recorded = conn.execute("SELECT 1 FROM schema_migrations WHERE version = %s", (MIGRATION,)).fetchone()
        columns = {
            row["column_name"]
            for row in conn.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_name = 'consistency_reviews'"
            ).fetchall()
        }
        unique = conn.execute(
            "SELECT 1 FROM pg_constraint WHERE conname = 'consistency_reviews_row_key' AND contype = 'u'"
        ).fetchone()
    check(bool(recorded), f"{MIGRATION} is recorded in schema_migrations")
    check(EXPECTED_COLUMNS <= columns, f"consistency_reviews has all columns (missing: {sorted(EXPECTED_COLUMNS - columns)})")
    check(bool(unique), "unique key (case_id, tab, subject_key, field_key) exists")


def api_round_trip() -> None:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.api.consistency_reviews import router
    from app.services.auth_service import AuthUser, issue_token

    app = FastAPI()
    app.include_router(router, prefix="/api")
    client = TestClient(app)
    headers = {"Authorization": "Bearer " + issue_token(AuthUser(id=0, username="verify-script", role="user"))}
    case_id = f"__verify__{uuid.uuid4().hex}"
    row = {"case_id": case_id, "tab": "Directors", "subject": "pan:ABCDE1234F", "field": "PAN"}
    try:
        res = client.get("/api/consistency-reviews", params={"case_id": case_id})
        check(res.status_code == 401, "GET without sign-in is refused (401)")

        res = client.get("/api/consistency-reviews", params={"case_id": case_id}, headers=headers)
        check(res.status_code == 200 and res.json()["reviews"] == [], "GET on a new case returns no reviews")

        body = {**row, "signature": "sig-one", "subject_label": "TEST PERSON",
                "values": [{"document": "PAN Card", "value": "ABCDE1234F", "status": "Mismatch"}]}
        res = client.post("/api/consistency-reviews", json=body, headers=headers)
        check(res.status_code == 200 and res.json()["review"]["signature"] == "sig-one", "POST saves a review")
        check(res.json()["review"]["reviewed_by"] == "verify-script", "POST records who reviewed it")

        res = client.post("/api/consistency-reviews", json={**body, "signature": "sig-two"}, headers=headers)
        check(res.status_code == 200, "POST again on the same field succeeds (overwrite)")
        reviews = client.get("/api/consistency-reviews", params={"case_id": case_id}, headers=headers).json()["reviews"]
        check(len(reviews) == 1 and reviews[0]["signature"] == "sig-two", "overwrite keeps one row with the new signature")

        other = {**body, "subject": "pan:ZZZZZ9999Z"}
        client.post("/api/consistency-reviews", json=other, headers=headers)
        reviews = client.get("/api/consistency-reviews", params={"case_id": case_id}, headers=headers).json()["reviews"]
        check(len(reviews) == 2, "a review for another person is a separate row")

        res = client.delete("/api/consistency-reviews", params=row, headers=headers)
        check(res.status_code == 200 and res.json()["removed"] is True, "DELETE removes the review")
        reviews = client.get("/api/consistency-reviews", params={"case_id": case_id}, headers=headers).json()["reviews"]
        check([item["subject"] for item in reviews] == ["pan:ZZZZZ9999Z"], "DELETE removed only that field/person")

        res = client.delete("/api/consistency-reviews", params=row, headers=headers)
        check(res.status_code == 200 and res.json()["removed"] is False, "DELETE of a missing review reports removed=false")

        res = client.post("/api/consistency-reviews", json={**body, "field": "  "}, headers=headers)
        check(res.status_code == 400, "POST with a blank field is rejected (400)")
    finally:
        with connect() as conn:
            conn.execute("DELETE FROM consistency_reviews WHERE case_id = %s", (case_id,))
        print(f"INFO  cleaned up test rows for {case_id}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true", help="only test the migration SQL, change nothing")
    args = parser.parse_args()
    if not database_configured():
        print("DATABASE_URL is not set (project .env or environment). Nothing was checked.")
        raise SystemExit(2)
    dry_run()
    if args.dry_run:
        return
    apply_and_inspect()
    api_round_trip()
    print("All checks passed.")


if __name__ == "__main__":
    main()
