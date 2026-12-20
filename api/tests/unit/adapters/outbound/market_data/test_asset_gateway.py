from datetime import date

import pandas as pd
import pytest

from domain.value_objects.money import Currency
import infrastructure.market_data.asset_gateway as asset_gateway_module
from infrastructure.market_data.asset_gateway import AssetGateway


@pytest.mark.asyncio
async def test_fx_history_preserves_subcent_rates_as_inverse(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeNgnMarketAdapter:
        called = False

        async def get_historical_forex_rates(
            self,
            source: Currency,
            target: Currency,
            start_date: date | None = None,
            end_date: date | None = None,
        ) -> None:
            type(self).called = True
            return None

    class FakeTicker:
        def __init__(self, symbol: str) -> None:
            self.symbol = symbol

        def history(self, start: date, end: date) -> pd.DataFrame:
            return pd.DataFrame(
                {"Close": [0.0007]},
                index=pd.to_datetime(["2026-12-01"]),
            )

    monkeypatch.setattr(
        asset_gateway_module, "NgnMarketAdapter", FakeNgnMarketAdapter
    )
    monkeypatch.setattr(asset_gateway_module.yf, "Ticker", FakeTicker)

    rates = await AssetGateway().fx_history(
        "NGN", date(2026, 12, 1), date(2026, 12, 1)
    )

    assert rates == {date(2026, 12, 1): -142857}
    assert not FakeNgnMarketAdapter.called
