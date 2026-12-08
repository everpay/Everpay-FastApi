from fastapi import APIRouter, Depends
from app.core.auth import get_current_user
from app.providers.registry import PROVIDER_COVERAGE
from app.payments.router import router as payments_router
from app.api.v1.didit import router as didit_router

router = APIRouter()
router.include_router(didit_router)

@router.get("/me", tags=["identity"])
async def who_am_i(user: dict = Depends(get_current_user)):
    app_metadata = user.get("app_metadata") or {}
    return {"id": user["id"], "email": user.get("email"), "role": app_metadata.get("role")}

@router.get("/providers", tags=["providers"])
async def provider_catalog(user: dict = Depends(get_current_user)):
    """Authenticated, read-only view of adapter implementation and activation boundaries."""
    return {"providers": PROVIDER_COVERAGE, "payment_execution_enabled": False}

router.include_router(payments_router)
