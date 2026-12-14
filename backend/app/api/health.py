from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.db import database_configured

router = APIRouter()


@router.get("/health")
def health():
    db_ok = database_configured()
    payload = {
        "ready": True,
        "mode": "demo",
        "database_configured": db_ok,
    }
    return JSONResponse(status_code=200, content=payload)
