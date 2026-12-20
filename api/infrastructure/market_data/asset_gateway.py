import math
from datetime import date

import yfinance as yf

from domain.value_objects.money import Currency
from infrastructure.market_data.ngnmarket_adapter import NgnMarketAdapter
from infrastructure.market_data.ngxpulse_adapter import NgxPulseAdapter
from infrastructure.market_data.tiingo_adapter import TiingoAdapter
from infrastructure.market_data.tradingview_adapter import TradingviewAdapter
from infrastructure.market_data.yfinance_adapter import YFinanceAdapter
from infrastructure.market_data.yfinance_closes import valid_closes


def _scaled_fx_rate(rate: float, inverse: bool = False) -> int:
    if not math.isfinite(rate) or rate <= 0:
        return 0
    if inverse:
        return -round(rate * 100)
    scaled = round(rate * 100)
    if scaled:
        return scaled
    inverse_rate = 100 / rate
    return -round(inverse_rate) if math.isfinite(inverse_rate) else 0


class AssetGateway:
    adapters = {
        "yfinance": YFinanceAdapter,
        "tiingo": TiingoAdapter,
        "tradingview": TradingviewAdapter,
        "ngnmarket": NgnMarketAdapter,
        "ngxpulse": NgxPulseAdapter,
    }

    def adapter(self, provider: str):
        return self.adapters[provider]()

    async def fx_history(
        self, currency: str, start: date, end: date
    ) -> dict[date, int]:
        if currency == "USD":
            return {}
        for ticker, multiplier in (
            (f"{currency}USD=X", 1),
            (f"USD{currency}=X", -1),
        ):
            try:
                closes = valid_closes(yf.Ticker(ticker).history(start=start, end=end))
                if not closes.empty:
                    result = {
                        index.date(): _scaled_fx_rate(
                            float(close), inverse=multiplier < 0
                        )
                        for index, close in closes.items()
                    }
                    if any(result.values()):
                        return result
            except Exception:
                pass
        if currency == "NGN":
            try:
                history = await NgnMarketAdapter().get_historical_forex_rates(
                    Currency.NGN, Currency.USD, start_date=start, end_date=end
                )
                result = {
                    date.fromisoformat(str(item["date"])): _scaled_fx_rate(
                        float(item["rate"])
                    )
                    for item in history
                    if item.get("date") and item.get("rate") is not None
                }
                if result and any(result.values()):
                    return result
            except Exception:
                pass
        return {}
