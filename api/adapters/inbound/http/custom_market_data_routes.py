from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field

from adapters.inbound.http.dependencies import (
    get_current_user,
    get_custom_market_data_service,
)
from application.market_data.custom_market_data_service import (
    CustomMarketDataService,
)
from domain.entities.models import User
from infrastructure.market_data.custom_adapter import (
    DEFAULT_CUSTOM_MARKET_DATA_CONFIG,
)

router = APIRouter(prefix="/market-data/custom", tags=["custom market data"])


class CustomMarketDataConfigBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base_url: str = Field(max_length=500)
    history_path: str = Field(default="/api/v1/prices", max_length=200)
    latest_path: str = Field(default="/api/v1/latest", max_length=200)
    symbols_path: str = Field(default="/api/v1/symbols", max_length=200)
    history_symbol_param: str = Field(default="symbol", max_length=80)
    latest_symbol_param: str = Field(default="symbol", max_length=80)
    from_param: str = Field(default="from", max_length=80)
    to_param: str = Field(default="to", max_length=80)
    limit_param: str = Field(default="limit", max_length=80)
    offset_param: str = Field(default="offset", max_length=80)
    history_data_path: str = Field(default="data", max_length=200)
    latest_data_path: str = Field(default="data", max_length=200)
    symbols_data_path: str = Field(default="data", max_length=200)
    history_symbol_field: str = Field(default="symbol", max_length=100)
    history_date_field: str = Field(default="date", max_length=100)
    history_price_field: str = Field(default="close", max_length=100)
    latest_symbol_field: str = Field(default="symbol", max_length=100)
    latest_date_field: str = Field(default="date", max_length=100)
    latest_price_field: str = Field(default="close", max_length=100)
    symbols_symbol_field: str = Field(default="symbol", max_length=100)
    symbols_name_field: str = Field(default="name", max_length=100)
    symbols_asset_type_field: str = Field(default="asset_type", max_length=100)
    page_size: int = Field(default=10000, ge=1, le=10000)


@router.get("/")
async def get_config(
    current_user: User = Depends(get_current_user),
    service: CustomMarketDataService = Depends(get_custom_market_data_service),
):
    config = await service.get(current_user.id)
    return config or DEFAULT_CUSTOM_MARKET_DATA_CONFIG


@router.put("/")
async def save_config(
    body: CustomMarketDataConfigBody,
    current_user: User = Depends(get_current_user),
    service: CustomMarketDataService = Depends(get_custom_market_data_service),
):
    try:
        return await service.save(current_user.id, body.model_dump())
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error))


@router.delete("/", status_code=204)
async def delete_config(
    current_user: User = Depends(get_current_user),
    service: CustomMarketDataService = Depends(get_custom_market_data_service),
):
    await service.delete(current_user.id)
    return Response(status_code=204)


@router.post("/test")
async def test_config(
    body: CustomMarketDataConfigBody,
    _: User = Depends(get_current_user),
    service: CustomMarketDataService = Depends(get_custom_market_data_service),
):
    try:
        return await service.test(body.model_dump())
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error))


@router.get("/symbols")
async def list_symbols(
    q: str | None = None,
    limit: int = 100,
    current_user: User = Depends(get_current_user),
    service: CustomMarketDataService = Depends(get_custom_market_data_service),
):
    if not 1 <= limit <= 500:
        raise HTTPException(status_code=422, detail="limit must be between 1 and 500")
    try:
        symbols = await service.symbols(current_user.id)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error))
    if q:
        query = q.strip().casefold()
        symbols = [
            item
            for item in symbols
            if query
            in str(item.get("symbol", "")).casefold()
            or query in str(item.get("name", "")).casefold()
        ]
    return symbols[:limit]
