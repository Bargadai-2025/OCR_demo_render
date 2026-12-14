from app.config import settings

MATCHED = "MATCHED"
PARTIALLY_MATCHED = "PARTIALLY_MATCHED"
NOT_MATCHED = "NOT_MATCHED"
NOT_AVAILABLE = "NOT_AVAILABLE"
UNABLE_TO_READ = "UNABLE_TO_READ"

OVERALL_MATCHED = "MATCHED"
OVERALL_REVIEW = "REVIEW_REQUIRED"
OVERALL_NOT_MATCHED = "NOT_MATCHED"

FIELD_ORDER = (
    "account_holder_name",
    "name",
    "date_of_birth",
    "gender",
    "father_name",
    "mother_name",
    "nominee_name",
    "pan",
    "aadhaar",
    "passport_number",
    "driving_licence_number",
    "phone",
    "email",
    "address",
    "permanent_address",
    "pin_code",
    "account_number",
    "ifsc",
)


def classify(field: str, score: int, masked: bool, conflict: bool) -> str:
    del field, masked, conflict
    if score > settings.match_matched_above:
        return MATCHED
    return NOT_MATCHED


def overall_status(rows: list[dict]) -> str:
    if any(
        row["status"] == NOT_MATCHED and row["field"] in settings.hard_mismatch_fields
        for row in rows
    ):
        return OVERALL_NOT_MATCHED
    if any(row.get("form_conflict") or row.get("kyc_conflict") for row in rows):
        return OVERALL_REVIEW
    if any(row["status"] in {PARTIALLY_MATCHED, NOT_MATCHED, UNABLE_TO_READ} for row in rows):
        return OVERALL_REVIEW
    if any(row["status"] == MATCHED for row in rows):
        return OVERALL_MATCHED
    return OVERALL_REVIEW


def sort_key(field: str) -> tuple[int, str]:
    if field in FIELD_ORDER:
        return (FIELD_ORDER.index(field), field)
    return (len(FIELD_ORDER), field)


def combine_field_statuses(statuses: list[str]) -> str:
    """Worst status among compared sides. Absent (NOT_AVAILABLE) does not override a real match."""
    active = [status for status in statuses if status and status != NOT_AVAILABLE]
    if not active:
        return NOT_AVAILABLE
    if NOT_MATCHED in active:
        return NOT_MATCHED
    if UNABLE_TO_READ in active:
        return UNABLE_TO_READ
    if PARTIALLY_MATCHED in active:
        return PARTIALLY_MATCHED
    if all(status == MATCHED for status in active):
        return MATCHED
    return PARTIALLY_MATCHED
