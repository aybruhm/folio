import asyncio
from datetime import date

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from infrastructure.market_data.custom_adapter import (
    CustomMarketDataAdapter,
    DEFAULT_CUSTOM_MARKET_DATA_CONFIG,
)


def _config(**overrides: object) -> dict:
    return {
        **DEFAULT_CUSTOM_MARKET_DATA_CONFIG,
        "base_url": "https://prices.example",
        **overrides,
    }


@pytest.mark.asyncio
async def test_history_maps_ngx_rows_and_passes_configured_query_fields(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    adapter = CustomMarketDataAdapter(
        _config(
            history_symbol_param="ticker",
            history_symbol_field="ticker",
            history_date_field="tradeDate",
            history_price_field="settlement",
            latest_symbol_field="code",
            latest_date_field="quoted_on",
            latest_price_field="last",
        )
    )
    requests = []

    async def fake_get(
        config: dict, path: str, params: dict | None = None
    ) -> dict:
        requests.append((path, params))
        return {
            "data": [
                {
                    "tradeDate": "2026-03-02",
                    "ticker": "ACME",
                    "settlement": 12.34,
                },
                {
                    "tradeDate": "2026-03-03",
                    "ticker": "ACME",
                    "settlement": 12.56,
                },
            ]
        }

    monkeypatch.setattr(adapter, "_get", fake_get)

    prices = await adapter.get_price_history(
        "ACME", date(2026, 3, 1), date(2026, 3, 3)
    )

    assert prices == [(date(2026, 3, 2), 1234), (date(2026, 3, 3), 1256)]
    assert requests[0] == (
        "/api/v1/prices",
        {
            "ticker": "ACME",
            "from": "2026-03-01",
            "to": "2026-03-03",
            "limit": 10000,
            "offset": 0,
        },
    )


@pytest.mark.asyncio
async def test_latest_and_symbols_use_custom_field_mappings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = _config(
        latest_data_path="result.quotes",
        symbols_data_path="result.assets",
        latest_date_field="quoted_on",
        latest_price_field="last",
        latest_symbol_field="code",
        symbols_symbol_field="code",
        symbols_name_field="label",
        symbols_asset_type_field="kind",
    )
    adapter = CustomMarketDataAdapter(config)

    async def fake_get(
        request_config: dict, path: str, params: dict | None = None
    ) -> dict:
        if path == config["latest_path"]:
            return {
                "result": {
                    "quotes": [
                        {
                            "code": "ACME",
                            "quoted_on": "2026-03-03",
                            "last": 12.56,
                        }
                    ]
                }
            }
        return {
            "result": {
                "assets": [
                    {"code": "ACME", "label": "Acme Ltd", "kind": "equity"},
                    {"code": "FUND", "label": "Index Fund", "kind": "etf"},
                ]
            }
        }

    monkeypatch.setattr(adapter, "_get", fake_get)

    assert await adapter.get_current_price("ACME") == (date(2026, 3, 3), 1256)
    assert await adapter.get_symbols() == [
        {"symbol": "ACME", "name": "Acme Ltd", "asset_type": "equity"},
        {"symbol": "FUND", "name": "Index Fund", "asset_type": "etf"},
    ]
    metadata = await adapter.get_asset_metadata("FUND", "NGN")
    assert metadata is not None
    assert metadata.asset_class == "etf"
    assert metadata.currency.value == "NGN"


@pytest.mark.asyncio
async def test_get_reads_full_streamed_json_response(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    expected_data = "x" * 8192

    async def handler(_request: web.Request) -> web.StreamResponse:
        response = web.StreamResponse(
            headers={"Content-Type": "application/json"}
        )
        await response.prepare(_request)
        await response.write(b'{"data":"')
        await asyncio.sleep(0.01)
        await response.write(expected_data.encode())
        await asyncio.sleep(0.01)
        await response.write(b'"}')
        await response.write_eof()
        return response

    app = web.Application()
    app.router.add_get("/api/v1/prices", handler)
    server = TestServer(app)
    await server.start_server()
    monkeypatch.setattr(
        "infrastructure.market_data.custom_adapter.validate_custom_origin",
        lambda base_url: base_url,
    )

    try:
        payload = await CustomMarketDataAdapter()._get(
            {"base_url": str(server.make_url("/")).rstrip("/")},
            "/api/v1/prices",
        )
    finally:
        await server.close()

    assert payload == {"data": expected_data}
