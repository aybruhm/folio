from uuid import UUID

from infrastructure.market_data.ngnmarket_adapter import NgnMarketAdapter
from infrastructure.market_data.ngxpulse_adapter import NgxPulseAdapter
from infrastructure.market_data.tiingo_adapter import TiingoAdapter
from infrastructure.market_data.tradingview_adapter import TradingviewAdapter
from infrastructure.market_data.yfinance_adapter import YFinanceAdapter
from infrastructure.market_data.custom_adapter import (
    CustomMarketDataAdapter,
    CustomMarketDataConfigReader,
)
from domain.services.market_data import normalize_provider
from domain.value_objects.money import Currency


class CsvImportMarketDataGateway:
    def __init__(
        self,
        custom_config_repository: CustomMarketDataConfigReader | None = None,
    ) -> None:
        self.custom_config_repository = custom_config_repository
        self.adapters = {
            "yfinance": YFinanceAdapter(),
            "tiingo": TiingoAdapter(),
            "ngnmarket": NgnMarketAdapter(),
            "ngxpulse": NgxPulseAdapter(),
            "tradingview": TradingviewAdapter(),
        }

    async def get_asset_metadata(
        self,
        ticker: str,
        currency: Currency,
        provider: str,
        asset_class: str,
        user_id: UUID | None = None,
    ):
        selected = normalize_provider(provider)
        if selected == "custom":
            if user_id is None or self.custom_config_repository is None:
                return None
            config = await self.custom_config_repository.get_by_user(user_id)
            return await CustomMarketDataAdapter(config=config).get_asset_metadata(
                ticker, currency.value, asset_class
            )
        order = {
            "tiingo": ["tiingo", "tradingview", "ngnmarket", "yfinance"],
            "ngnmarket": ["ngnmarket", "tradingview", "tiingo", "yfinance"],
            "tradingview": ["tradingview", "tiingo", "ngnmarket", "yfinance"],
            "ngxpulse": ["ngxpulse", "tiingo", "tradingview", "yfinance"],
            "yfinance": ["yfinance"],
        }[selected]
        for name in order:
            adapter = self.adapters[name]
            if name in {"ngnmarket", "ngxpulse"}:
                metadata = await adapter.get_asset_metadata(
                    ticker, currency.value, asset_class
                )
            else:
                metadata = await adapter.get_asset_metadata(ticker, currency.value)
            if metadata:
                return metadata
        return None
