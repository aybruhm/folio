import asyncio
import json
import logging
from datetime import date
from typing import Any, Awaitable, Callable, Protocol
from urllib.parse import urlsplit
from uuid import UUID

import aiohttp

from domain.value_objects.money import AssetMetadata, Currency

logger = logging.getLogger(__name__)

DEFAULT_CUSTOM_MARKET_DATA_CONFIG = {
    "base_url": "",
    "history_path": "/api/v1/prices",
    "latest_path": "/api/v1/latest",
    "symbols_path": "/api/v1/symbols",
    "history_symbol_param": "symbol",
    "latest_symbol_param": "symbol",
    "from_param": "from",
    "to_param": "to",
    "limit_param": "limit",
    "offset_param": "offset",
    "history_data_path": "data",
    "latest_data_path": "data",
    "symbols_data_path": "data",
    "history_symbol_field": "symbol",
    "history_date_field": "date",
    "history_price_field": "close",
    "latest_symbol_field": "symbol",
    "latest_date_field": "date",
    "latest_price_field": "close",
    "symbols_symbol_field": "symbol",
    "symbols_name_field": "name",
    "symbols_asset_type_field": "asset_type",
    "page_size": 10000,
}


class CustomMarketDataConfigReader(Protocol):
    async def get_by_user(self, user_id: UUID) -> dict | None: ...


class CustomMarketDataAdapter:
    """Maps a user's configured read-only JSON API into Folio's price interfaces."""

    _timeout = aiohttp.ClientTimeout(total=15)
    _max_response_bytes = 5_000_000
    _max_pages = 10

    def __init__(
        self,
        config: dict | None = None,
        config_loader: Callable[[], Awaitable[dict | None]] | None = None,
    ):
        self._config = config
        self._config_loader = config_loader
        self._config_lock = asyncio.Lock()

    async def get_symbols(self) -> list[dict]:
        config = await self._get_config()
        if not config:
            return []
        rows = await self._get_raw_symbols(config)
        return [
            {
                "symbol": str(
                    self._extract(row, config["symbols_symbol_field"]) or ""
                ).strip(),
                "name": self._extract(row, config["symbols_name_field"]),
                "asset_type": self._extract(row, config["symbols_asset_type_field"]),
            }
            for row in rows
            if self._extract(row, config["symbols_symbol_field"])
        ]

    async def get_asset_metadata(
        self, ticker: str, currency: str = "USD", asset_class: str = ""
    ) -> AssetMetadata | None:
        normalized = ticker.strip().upper()
        if not normalized:
            return None

        config = await self._get_config()
        if not config:
            return None
        rows = await self._get_raw_symbols(config)
        match = next(
            (
                row
                for row in rows
                if str(
                    self._extract(row, config["symbols_symbol_field"]) or ""
                ).upper()
                == normalized
            ),
            None,
        )
        if not match:
            return None

        raw_class = str(
            self._extract(match, config["symbols_asset_type_field"])
            or asset_class
            or "stock"
        ).lower()
        resolved_class = (
            "etf"
            if "etf" in raw_class
            else "crypto"
            if "crypto" in raw_class
            else "stock"
            if raw_class in {"equity", "stock", "share"}
            else asset_class or "stock"
        )
        try:
            resolved_currency = Currency(currency.upper())
        except ValueError:
            resolved_currency = Currency.USD

        return AssetMetadata(
            ticker=ticker,
            name=str(self._extract(match, config["symbols_name_field"]) or ticker),
            asset_class=resolved_class,
            currency=resolved_currency,
        )

    async def get_price_history(
        self, ticker: str, start: date, end: date
    ) -> list[tuple[date, int]]:
        config = await self._get_config()
        if not config:
            return []

        rows: list[dict] = []
        offset = 0
        page_size = int(config["page_size"])
        for _ in range(self._max_pages):
            params = {
                key: value
                for key, value in (
                    (config["history_symbol_param"], ticker),
                    (config["from_param"], start.isoformat()),
                    (config["to_param"], end.isoformat()),
                )
                if key
            }
            if config["limit_param"]:
                params[config["limit_param"]] = page_size
            if config["offset_param"]:
                params[config["offset_param"]] = offset

            payload = await self._get(config, config["history_path"], params)
            page = self._extract(payload, config["history_data_path"])
            if not isinstance(page, list) or not page:
                break
            rows.extend(page)
            if len(page) < page_size or not config["offset_param"]:
                break
            offset += len(page)

        result = []
        for row in rows:
            try:
                day = date.fromisoformat(
                    str(self._extract(row, config["history_date_field"]))[:10]
                )
                price = float(self._extract(row, config["history_price_field"]))
            except (TypeError, ValueError):
                continue
            row_symbol = self._extract(row, config["history_symbol_field"])
            if (
                start <= day <= end
                and price > 0
                and (
                    row_symbol is None
                    or str(row_symbol).upper() == ticker.strip().upper()
                )
            ):
                result.append((day, round(price * 100)))
        return sorted(result)

    async def get_current_price(self, ticker: str) -> tuple[date, int]:
        config = await self._get_config()
        if not config:
            return date.today(), 0

        params = (
            {config["latest_symbol_param"]: ticker}
            if config["latest_symbol_param"]
            else None
        )
        payload = await self._get(config, config["latest_path"], params)
        rows = self._extract(payload, config["latest_data_path"])
        if isinstance(rows, dict):
            rows = [rows]
        if not isinstance(rows, list):
            return date.today(), 0

        normalized = ticker.strip().upper()
        row = next(
            (
                item
                for item in rows
                if str(self._extract(item, config["latest_symbol_field"]) or "").upper()
                == normalized
            ),
            rows[0] if rows else None,
        )
        if not row:
            return date.today(), 0
        try:
            price_date = date.fromisoformat(
                str(self._extract(row, config["latest_date_field"]))[:10]
            )
            price = float(self._extract(row, config["latest_price_field"]))
        except (TypeError, ValueError):
            return date.today(), 0
        return (price_date, round(price * 100)) if price > 0 else (price_date, 0)

    async def _get_config(self) -> dict | None:
        if self._config is None and self._config_loader:
            async with self._config_lock:
                if self._config is None:
                    self._config = await self._config_loader()
        if not self._config:
            return None
        return {**DEFAULT_CUSTOM_MARKET_DATA_CONFIG, **self._config}

    async def _get_raw_symbols(self, config: dict) -> list[dict]:
        payload = await self._get(config, config["symbols_path"])
        rows = self._extract(payload, config["symbols_data_path"])
        return rows if isinstance(rows, list) else []

    async def _get(
        self, config: dict, path: str, params: dict | None = None
    ) -> Any:
        validate_custom_origin(config["base_url"])
        url = f'{config["base_url"].rstrip("/")}/{path.lstrip("/")}'
        try:
            async with aiohttp.ClientSession(timeout=self._timeout) as session:
                async with session.get(
                    url, params=params, allow_redirects=False
                ) as response:
                    if response.status >= 400:
                        logger.warning(
                            "Custom market-data request failed: status=%s path=%s",
                            response.status,
                            path,
                        )
                        return None
                    content_length = int(response.headers.get("Content-Length", 0))
                    if content_length > self._max_response_bytes:
                        logger.warning(
                            "Custom market-data response exceeded size limit"
                        )
                        return None
                    body = bytearray()
                    async for chunk in response.content.iter_chunked(64 * 1024):
                        body.extend(chunk)
                        if len(body) > self._max_response_bytes:
                            logger.warning(
                                "Custom market-data response exceeded size limit"
                            )
                            return None
                return json.loads(body)
        except json.JSONDecodeError as error:
            logger.warning(
                "Custom market-data response contained invalid JSON: path=%s error=%s",
                path,
                error,
            )
            return None
        except (aiohttp.ClientError, TimeoutError, ValueError) as error:
            logger.warning("Custom market-data request failed: %s", error)
            return None

    @staticmethod
    def _extract(value: Any, path: str) -> Any:
        current = value
        for segment in filter(None, path.split(".")):
            if isinstance(current, dict):
                current = current.get(segment)
            elif isinstance(current, list) and segment.isdigit():
                index = int(segment)
                current = current[index] if index < len(current) else None
            else:
                return None
        return current


def validate_custom_origin(base_url: str) -> str:
    parsed = urlsplit(base_url.strip().rstrip("/"))
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.path not in {"", "/"}
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("Base URL must be an HTTP(S) origin without a path")

    from infrastructure.config import settings

    allowed_origins = {
        item.strip().rstrip("/")
        for item in settings.CUSTOM_MARKET_DATA_ALLOWED_ORIGINS.split(",")
        if item.strip()
    }
    origin = f"{parsed.scheme}://{parsed.netloc}".lower()
    if origin not in {item.lower() for item in allowed_origins}:
        raise ValueError(
            "This origin is not allowed by the server. Ask the administrator "
            "to add it to CUSTOM_MARKET_DATA_ALLOWED_ORIGINS."
        )
    return origin
