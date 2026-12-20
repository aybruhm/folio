import pytest

from application.market_data.custom_market_data_service import (
    CustomMarketDataService,
)
from infrastructure.config import settings
from infrastructure.market_data.custom_adapter import (
    DEFAULT_CUSTOM_MARKET_DATA_CONFIG,
)


def _config(**overrides):
    return {
        **DEFAULT_CUSTOM_MARKET_DATA_CONFIG,
        "base_url": "https://prices.example",
        **overrides,
    }


def test_validate_config_accepts_allowlisted_origin_and_normalizes_fields(monkeypatch):
    monkeypatch.setattr(
        settings,
        "CUSTOM_MARKET_DATA_ALLOWED_ORIGINS",
        "https://prices.example,https://other.example",
        raising=False,
    )

    config = CustomMarketDataService.validate_config(
        _config(base_url="https://prices.example/")
    )

    assert config["base_url"] == "https://prices.example"
    assert config["page_size"] == 10000


def test_validate_config_rejects_non_allowlisted_origin(monkeypatch):
    monkeypatch.setattr(
        settings,
        "CUSTOM_MARKET_DATA_ALLOWED_ORIGINS",
        "https://prices.example",
        raising=False,
    )

    with pytest.raises(ValueError, match="not allowed"):
        CustomMarketDataService.validate_config(
            _config(base_url="http://127.0.0.1:8000")
        )


def test_validate_config_rejects_dynamic_endpoint_paths(monkeypatch):
    monkeypatch.setattr(
        settings,
        "CUSTOM_MARKET_DATA_ALLOWED_ORIGINS",
        "https://prices.example",
        raising=False,
    )

    with pytest.raises(ValueError, match="fixed absolute path"):
        CustomMarketDataService.validate_config(
            _config(history_path="/prices/{symbol}")
        )
