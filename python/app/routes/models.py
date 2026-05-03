from __future__ import annotations

from fastapi import APIRouter

from app.schemas import ModelCard, ModelsResponse

router = APIRouter(prefix="/v1", tags=["models"])


@router.get("/models", response_model=ModelsResponse)
async def list_models() -> ModelsResponse:
    return ModelsResponse(
        data=[
            ModelCard(id="moonshot-v1"),
            ModelCard(id="moonshot-v1-8k"),
            ModelCard(id="moonshot-v1-32k"),
            ModelCard(id="moonshot-v1-128k"),
            ModelCard(id="moonshot-v1-vision"),
        ]
    )
