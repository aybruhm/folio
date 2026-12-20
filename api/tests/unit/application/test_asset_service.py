from datetime import date
from types import SimpleNamespace
from uuid import UUID

import pytest

from application.assets import asset_service as asset_service_module
from application.assets.asset_service import AssetService
from domain.value_objects.money import Currency


class FakeRepository:
    async def list_all(self) -> list[SimpleNamespace]:
        return [
            SimpleNamespace(
                ticker="STANBICETF30",
                market_data_provider="custom",
                currency=Currency.NGN,
            )
        ]


class FakeCustomMarketDataRepository:
    async def get_by_user(self, user_id: UUID) -> dict[str, str]:
        return {}


class FakeUnitOfWork:
    repository = FakeRepository()
    custom_market_data_repository = FakeCustomMarketDataRepository()

    async def __aenter__(self) -> "FakeUnitOfWork":
        return self

    async def __aexit__(
        self, exc_type: object, exc_value: object, traceback: object
    ) -> None:
        return None


class FakeCustomMarketDataAdapter:
    def __init__(self, config: dict | None = None):
        pass

    async def get_price_history(
        self, ticker: str, start: date, end: date
    ) -> list[tuple[date, int]]:
        return [(date(2026, 12, 19), 6500)]

    async def get_current_price(self, ticker: str) -> tuple[date, int]:
        return date(2026, 12, 20), 7000


class FakeGateway:
    async def fx_history(
        self, currency: str, start: date, end: date
    ) -> dict[date, int]:
        return {
            date(2026, 12, 19): 100,
            date(2026, 12, 20): 100,
        }


@pytest.mark.asyncio
async def test_batch_history_includes_custom_latest_price(monkeypatch):
    monkeypatch.setattr(
        asset_service_module, "CustomMarketDataAdapter", FakeCustomMarketDataAdapter
    )

    def unit_of_work_factory() -> FakeUnitOfWork:
        return FakeUnitOfWork()

    service = AssetService(unit_of_work_factory, FakeGateway())

    result = await service.batch_history(
        ["STANBICETF30"],
        date(2026, 11, 15),
        date(2026, 12, 20),
        UUID("00000000-0000-0000-0000-000000000001"),
    )

    holding = result["results"][0]
    assert holding["current_price"] == "70.0"
    assert holding["current_price_date"] == "2026-12-20"
    assert holding["data"] == [{"date": "2026-12-19", "close": "65.0"}]
