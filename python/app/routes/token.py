from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from app.config import Settings, get_settings, normalize_access_token
from app.schemas import TokenCheckRequest
from app.services.kimi_client import KimiAPIError, KimiClient

router = APIRouter(prefix="/token", tags=["token"])


def get_kimi_client(settings: Settings = Depends(get_settings)) -> KimiClient:
    return KimiClient(settings)


@router.post("/check")
async def check_token(
    payload: TokenCheckRequest,
    client: KimiClient = Depends(get_kimi_client),
) -> dict[str, bool]:
    token = normalize_access_token(payload.token)
    if not token:
        raise HTTPException(status_code=400, detail="缺少有效 token")
    try:
        live = await client.get_token_live_status(token)
    except KimiAPIError as err:
        raise HTTPException(status_code=err.status_code, detail=str(err)) from err
    return {"live": live}
