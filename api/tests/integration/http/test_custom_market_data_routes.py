import pytest

from adapters.inbound.http import dependencies
from infrastructure.market_data.custom_adapter import (
    DEFAULT_CUSTOM_MARKET_DATA_CONFIG,
)
from main import app


class FakeCustomMarketDataService:
    def __init__(self):
        self.configs = {}

    async def get(self, user_id):
        return self.configs.get(user_id)

    async def save(self, user_id, config):
        self.configs[user_id] = config
        return config

    async def delete(self, user_id):
        self.configs.pop(user_id, None)

    async def symbols(self, user_id):
        return [
            {"symbol": "DANGCEM", "name": "Dangote Cement", "asset_type": "equity"}
        ]


@pytest.mark.integration
@pytest.mark.happy_path
def test_custom_market_data_configuration_and_symbols_are_user_scoped(
    authed_client, fake_user, monkeypatch
):
    service = FakeCustomMarketDataService()
    monkeypatch.setitem(
        app.dependency_overrides,
        dependencies.get_custom_market_data_service,
        lambda: service,
    )
    config = {
        **DEFAULT_CUSTOM_MARKET_DATA_CONFIG,
        "base_url": "https://prices.example",
    }

    saved = authed_client.put("/api/v1/market-data/custom/", json=config)
    assert saved.status_code == 200
    assert service.configs[fake_user.id]["base_url"] == "https://prices.example"

    symbols = authed_client.get(
        "/api/v1/market-data/custom/symbols", params={"q": "dang", "limit": 10}
    )
    assert symbols.status_code == 200
    assert symbols.json() == [
        {"symbol": "DANGCEM", "name": "Dangote Cement", "asset_type": "equity"}
    ]

    deleted = authed_client.delete("/api/v1/market-data/custom/")
    assert deleted.status_code == 204
    assert fake_user.id not in service.configs
