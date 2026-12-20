from collections.abc import Callable
import re
from uuid import UUID

from infrastructure.market_data.custom_adapter import (
    DEFAULT_CUSTOM_MARKET_DATA_CONFIG,
    CustomMarketDataAdapter,
    validate_custom_origin,
)


class CustomMarketDataService:
    def __init__(self, unit_of_work_factory: Callable):
        self.unit_of_work_factory = unit_of_work_factory

    async def get(self, user_id: UUID) -> dict | None:
        async with self.unit_of_work_factory() as unit_of_work:
            return await unit_of_work.repository.get_by_user(user_id)

    async def save(self, user_id: UUID, config: dict) -> dict:
        normalized = self.validate_config(config)
        async with self.unit_of_work_factory() as unit_of_work:
            return await unit_of_work.repository.save(user_id, normalized)

    async def delete(self, user_id: UUID) -> None:
        async with self.unit_of_work_factory() as unit_of_work:
            await unit_of_work.repository.delete(user_id)

    async def test(self, config: dict) -> dict:
        normalized = self.validate_config(config)
        symbols = await CustomMarketDataAdapter(config=normalized).get_symbols()
        if not symbols:
            raise ValueError("The symbols endpoint returned no usable records")
        return {"connected": True, "symbols_count": len(symbols)}

    async def symbols(self, user_id: UUID) -> list[dict]:
        config = await self.get(user_id)
        if not config:
            raise ValueError("Configure a custom market-data source first")
        self.validate_config(config)
        return await CustomMarketDataAdapter(config=config).get_symbols()

    @staticmethod
    def validate_config(config: dict) -> dict:
        normalized = {
            **DEFAULT_CUSTOM_MARKET_DATA_CONFIG,
            **config,
        }
        normalized["base_url"] = validate_custom_origin(
            str(normalized.get("base_url", ""))
        )

        for key in ("history_path", "latest_path", "symbols_path"):
            path = str(normalized.get(key, "")).strip()
            if (
                not path.startswith("/")
                or not re.fullmatch(r"/[A-Za-z0-9._~/-]*", path)
                or "?" in path
                or "#" in path
                or ".." in path.split("/")
                or len(path) > 200
            ):
                raise ValueError(f"{key} must be a fixed absolute path")
            normalized[key] = path

        for key in (
            "history_symbol_param",
            "latest_symbol_param",
            "from_param",
            "to_param",
            "limit_param",
            "offset_param",
        ):
            value = str(normalized.get(key, "")).strip()
            if value and not all(
                character.isalnum() or character in "_-" for character in value
            ):
                raise ValueError(f"{key} must be a query parameter name")
            normalized[key] = value

        for key in (
            "history_symbol_field",
            "history_date_field",
            "history_price_field",
            "latest_symbol_field",
            "latest_date_field",
            "latest_price_field",
            "symbols_symbol_field",
            "symbols_name_field",
            "symbols_asset_type_field",
        ):
            value = str(normalized.get(key, "")).strip()
            if not value or any(
                not segment.replace("_", "").replace("-", "").isalnum()
                for segment in value.split(".")
            ):
                raise ValueError(f"{key} must contain dot-separated field names")
            normalized[key] = value

        for key in (
            "history_data_path",
            "latest_data_path",
            "symbols_data_path",
        ):
            value = str(normalized.get(key, "")).strip()
            if value and any(
                not segment.replace("_", "").replace("-", "").isalnum()
                for segment in value.split(".")
            ):
                raise ValueError(f"{key} must be a dot-separated JSON path")
            normalized[key] = value

        page_size = int(normalized["page_size"])
        if not 1 <= page_size <= 10000:
            raise ValueError("page_size must be between 1 and 10000")
        normalized["page_size"] = page_size
        return normalized
