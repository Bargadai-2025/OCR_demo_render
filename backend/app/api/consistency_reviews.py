import asyncio

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.auth import current_user
from app.db import DatabaseNotConfiguredError
from app.services import consistency_review_service as service
from app.services.auth_service import AuthUser

router = APIRouter()


class ReviewedValue(BaseModel):
    document: str = ""
    value: str | None = ""
    status: str = ""


class ReviewRequest(BaseModel):
    case_id: str
    tab: str
    subject: str
    field: str
    signature: str
    subject_label: str = ""
    values: list[ReviewedValue] = Field(default_factory=list)


def _http(exc: Exception) -> HTTPException:
    if isinstance(exc, service.ConsistencyReviewError):
        return HTTPException(status_code=400, detail=str(exc))
    if isinstance(exc, DatabaseNotConfiguredError):
        return HTTPException(status_code=503, detail="The review database is not configured.")
    raise exc


@router.get("/consistency-reviews")
async def list_reviews(case_id: str, _user: AuthUser = Depends(current_user)):
    """Saved Reviewed marks for one case. Small rows only; no document is read."""
    try:
        reviews = await asyncio.to_thread(service.list_reviews, case_id)
    except Exception as exc:
        raise _http(exc) from exc
    return {"reviews": reviews}


@router.post("/consistency-reviews")
async def mark_reviewed(body: ReviewRequest, user: AuthUser = Depends(current_user)):
    try:
        review = await asyncio.to_thread(
            service.save_review,
            case_id=body.case_id,
            tab=body.tab,
            subject=body.subject,
            field=body.field,
            signature=body.signature,
            subject_label=body.subject_label,
            values=[item.model_dump() for item in body.values],
            reviewed_by=user.username,
        )
    except Exception as exc:
        raise _http(exc) from exc
    return {"review": review}


@router.delete("/consistency-reviews")
async def clear_review(
    case_id: str,
    tab: str,
    subject: str,
    field: str,
    _user: AuthUser = Depends(current_user),
):
    try:
        removed = await asyncio.to_thread(
            service.delete_review, case_id=case_id, tab=tab, subject=subject, field=field
        )
    except Exception as exc:
        raise _http(exc) from exc
    return {"removed": removed}
