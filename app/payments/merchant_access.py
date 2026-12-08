import httpx
from fastapi import HTTPException
from app.core.auth import AuthContext
from app.core.config import settings

async def assert_merchant_access(context: AuthContext, merchant_id: str) -> None:
    """Verify ownership against OS Supabase merchants table using caller JWT/RLS."""
    if not settings.supabase_url or not settings.supabase_anon_key:
        raise HTTPException(status_code=503, detail="Merchant authorization is not configured")
    url = f"{settings.supabase_url.rstrip('/')}/rest/v1/merchants"
    params = {"select": "id", "id": f"eq.{merchant_id}", "user_id": f"eq.{context.user['id']}", "limit": "1"}
    headers = {"apikey": settings.supabase_anon_key, "Authorization": f"Bearer {context.access_token}"}
    try:
        async with httpx.AsyncClient(timeout=settings.auth_timeout_seconds) as client:
            response = await client.get(url, params=params, headers=headers)
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="Merchant authorization service unavailable") from exc
    if response.status_code != 200:
        raise HTTPException(status_code=503, detail="Merchant authorization service unavailable")
    try:
        rows = response.json()
    except ValueError as exc:
        raise HTTPException(status_code=503, detail="Invalid merchant authorization response") from exc
    if not isinstance(rows, list) or not rows:
        raise HTTPException(status_code=404, detail="Merchant not found")
