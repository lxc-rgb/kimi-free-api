from __future__ import annotations

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from app.routes.chat import router as chat_router
from app.routes.conversation import router as conversation_router
from app.routes.models import router as models_router
from app.routes.token import router as token_router
from app.services.kimi_client import KimiAPIError

app = FastAPI(title="kimi-free-api-python", version="0.1.0")
app.include_router(models_router)
app.include_router(token_router)
app.include_router(chat_router)
app.include_router(conversation_router)


@app.get("/")
async def root() -> dict[str, str]:
    return {"message": "欢迎使用 kimi-free-api Python 版本，接口请使用 /v1/chat/completions"}


@app.exception_handler(KimiAPIError)
async def kimi_api_error_handler(_, exc: KimiAPIError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"detail": str(exc)})
