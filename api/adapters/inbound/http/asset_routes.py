from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from adapters.inbound.http.dependencies import (
    get_asset_service,
    get_optional_current_user,
)
from application.assets.asset_service import AssetService
from domain.entities.models import User

router = APIRouter(prefix="/assets", tags=["assets"])


class BatchHistoryRequest(BaseModel):
    tickers: list[str]
    start_date: date | None = None
    end_date: date | None = None


@router.post("/history/batch")
async def get_price_history_batch(
    body: BatchHistoryRequest,
    current_user: User | None = Depends(get_optional_current_user),
    service: AssetService = Depends(get_asset_service),
):
    return await service.batch_history(
        body.tickers,
        body.start_date,
        body.end_date,
        current_user.id if current_user else None,
    )


@router.get("/search")
async def search_assets(
    q: str,
    service: AssetService = Depends(get_asset_service),
):
    try:
        return await service.search(q)
    except Exception as error:
        raise HTTPException(status_code=400, detail=str(error))


@router.get("/validate")
async def validate_ticker(
    ticker: str,
    provider: str = "yfinance",
    currency: str = "USD",
    asset_class: str = "",
    current_user: User | None = Depends(get_optional_current_user),
    service: AssetService = Depends(get_asset_service),
):
    try:
        return await service.validate(
            ticker,
            provider,
            currency,
            asset_class,
            current_user.id if current_user else None,
        )
    except Exception as error:
        raise HTTPException(status_code=400, detail=str(error))


@router.get("/{ticker}/history")
async def get_price_history(
    ticker: str,
    start_date: date | None = None,
    end_date: date | None = None,
    current_user: User | None = Depends(get_optional_current_user),
    service: AssetService = Depends(get_asset_service),
):
    try:
        return await service.history(
            ticker,
            start_date,
            end_date,
            current_user.id if current_user else None,
        )
    except Exception as error:
        raise HTTPException(status_code=400, detail=str(error))
