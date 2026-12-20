from datetime import date, datetime, timedelta
from uuid import UUID

from application.analytics.timeframe import timeframe_start
from domain.ports.inbound.use_cases import IAnalyticsUseCase
from domain.ports.outbound.repositories import (
    IAssetRepository,
    IFxRateRepository,
    IPriceHistoryRepository,
    ITradeRepository,
)
from domain.services.performance import (
    AllocationService,
    PerformanceInputs,
    PerformanceService,
)
from domain.services.market_data import normalize_provider
from domain.value_objects.money import QUANTITY_SCALE, Currency

TradeRepository = AssetRepository = PriceHistoryRepository = FxRateRepository = None
YFinanceAdapter = TiingoAdapter = NgnMarketAdapter = NgxPulseAdapter = (
    TradingviewAdapter
) = None
PriceCache = None


def last_close(history):
    if history is None or getattr(history, "empty", False):
        return None
    try:
        values = history["Close"].dropna()
        return float(values.iloc[-1]) if len(values) else None
    except (KeyError, IndexError, TypeError, ValueError):
        return None


class _LegacyAnalyticsGateway:
    def __init__(self):
        self.adapters = {
            "yfinance": YFinanceAdapter,
            "tiingo": TiingoAdapter,
            "ngnmarket": NgnMarketAdapter,
            "ngxpulse": NgxPulseAdapter,
            "tradingview": TradingviewAdapter,
        }

    async def current_price(self, provider, symbol):
        if provider == "ngnmarket":
            chart = await self.adapters[provider]().get_index_chart(symbol)
            if chart and chart.get("data"):
                item = chart["data"][-1]
                price = item.get("index_value")
                if price is not None:
                    return date.today(), round(float(price) * 100)
            return date.today(), 0
        return await self.adapters[provider]().get_current_price(symbol)

    def cache(self):
        return PriceCache()

    def ticker(self, symbol):
        import yfinance as yf

        return yf.Ticker(symbol)

    def last_close(self, history):
        return last_close(history)


def _trade_day(trade) -> date:
    trade_date = trade.trade_date
    return trade_date.date() if hasattr(trade_date, "date") else trade_date


def _income_amount_int(trade) -> int:
    gross = (trade.quantity * trade.price) // QUANTITY_SCALE
    fees = trade.fees or 0
    if trade.trade_type.value in ("dividend", "interest"):
        return gross - fees
    if trade.trade_type.value == "fee":
        return -(gross + fees)
    return 0


class AnalyticsInteractor(IAnalyticsUseCase):
    def __init__(
        self,
        trade_repo: ITradeRepository | None = None,
        asset_repo: IAssetRepository | None = None,
        price_repo: IPriceHistoryRepository | None = None,
        fx_repo: IFxRateRepository | None = None,
        portfolio_base_currency: Currency = Currency.USD,
        market_data=None,
        session=None,
    ):
        if isinstance(asset_repo, Currency) and session is None:
            legacy_currency = asset_repo
            session = trade_repo
            trade_repo = None
            asset_repo = None
            portfolio_base_currency = legacy_currency
        self.trade_repo = trade_repo or TradeRepository(session)
        self.asset_repo = asset_repo or AssetRepository(session)
        self.price_repo = price_repo or PriceHistoryRepository(session)
        self.fx_repo = fx_repo or FxRateRepository(session)
        self.market_data = market_data or _LegacyAnalyticsGateway()
        self.yfinance = self._adapter("yfinance")
        self.tiingo = self._adapter("tiingo")
        self.ngnmarket = self._adapter("ngnmarket")
        self.ngxpulse = self._adapter("ngxpulse")
        self.tradingview = self._adapter("tradingview")
        self.custom = self._adapter("custom")
        self.base_currency = portfolio_base_currency

    def _adapter(self, provider):
        adapter = self.market_data.adapters.get(provider)
        if adapter is None:
            return None
        return adapter() if isinstance(adapter, type) else adapter

    async def _get_price_from_provider(self, symbol: str, provider: str):
        selected = normalize_provider(provider)

        if selected == "ngnmarket":
            chart = await self.ngnmarket.get_index_chart(symbol)
            if chart and chart.get("data"):
                item = chart["data"][-1]
                price = item.get("index_value")
                if price is not None:
                    return date.today(), round(float(price) * 100)
            return date.today(), 0
        if selected == "custom":
            if self.custom:
                return await self.custom.get_current_price(symbol)
            return date.today(), 0
        return await getattr(self, selected).get_current_price(symbol)

    async def _resolve_price(
        self, asset_id: UUID, ticker: str, provider_hint: str | None = None
    ) -> int:
        asset = await self.asset_repo.get_by_id(asset_id)
        symbol = ticker.upper()
        if asset and asset.asset_class.value == "crypto" and "-" not in symbol:
            symbol = f"{symbol}-{asset.currency.value}"

        provider = normalize_provider(
            provider_hint or (asset.market_data_provider if asset else "yfinance")
        )

        if provider == "tiingo" and "." in symbol:
            symbol = symbol.replace(".", "-")

        # Check Valkey cache before making any upstream calls.
        # A cached sentinel (price=0) means the ticker previously
        # returned no price — skip the lookup entirely.
        cache = self.market_data.cache()
        if provider != "custom":
            cached = await cache.get_price(symbol)
            if cached is not None:
                return cached[1]

        price_date, price = await self._get_price_from_provider(symbol, provider)

        # Persist successful non-yfinance lookups too, so reloads don't
        # repeatedly hit upstream APIs (especially rate-limited providers).
        if price > 0 and provider != "custom":
            await cache.set_price(symbol, price_date or date.today(), price)
            return price
        if price > 0:
            return price

        # If all providers returned 0, the YFinanceAdapter will have
        # already cached a sentinel in get_current_price. If a
        # non-yfinance provider was used directly we cache one here.
        if provider != "custom":
            await cache.set_price(symbol, date.today(), 0)

        return price

    async def _get_fx_rate(self, from_ccy: str, to_ccy: str) -> int:
        """Return the ×100 rate for *from_ccy* → *to_ccy*.

        Checks the Valkey-backed PriceCache first; falls back to a
        direct Yahoo Finance lookup via the ``{from}{to}=X`` ticker.
        """
        if from_ccy == to_ccy:
            return 100

        # In-memory fallback cache (survives Valkey connection failures)
        if not hasattr(self, "_fx_rate_cache"):
            self._fx_rate_cache: dict[tuple[str, str], int] = {}

        mem_key = (from_ccy, to_ccy)
        if mem_key in self._fx_rate_cache:
            return self._fx_rate_cache[mem_key]

        # Check Valkey cache first
        cache = self.market_data.cache()
        cached = await cache.get_fx_rate(from_ccy, to_ccy)
        if cached is not None:
            self._fx_rate_cache[mem_key] = cached
            return cached

        # Allow tests to inject a fake Ticker via _fx_ticker_factory
        factory = getattr(self, "_fx_ticker_factory", None)
        if factory is None:
            factory = self.market_data.ticker

        async def _fetch_one(frm: str, to: str) -> int:
            ticker = f"{frm}{to}=X"
            try:
                t = factory(ticker)
                close = self.market_data.last_close(t.history(period="1d"))
                return round(close * 100) if close is not None else 0
            except Exception:
                return 0

        # Try direct rate first
        rate = await _fetch_one(from_ccy, to_ccy)

        # If direct rate is zero (weak→strong), try inverse and use division
        if rate == 0:
            inv_rate = await _fetch_one(to_ccy, from_ccy)
            if inv_rate > 0:
                self._fx_rate_cache[mem_key] = -inv_rate
                await cache.set_fx_rate(from_ccy, to_ccy, -inv_rate)
                return -inv_rate

        self._fx_rate_cache[mem_key] = rate
        await cache.set_fx_rate(from_ccy, to_ccy, rate)
        return rate

    async def _convert_amount(self, amount: int, from_ccy: str, to_ccy: str) -> int:
        """Convert *amount* (×100 int) from *from_ccy* to *to_ccy*."""
        if from_ccy == to_ccy:
            return amount
        rate = await self._get_fx_rate(from_ccy, to_ccy)
        if rate == 0:
            return amount
        if rate < 0:
            # Inverse rate: amount * 100 / |rate|
            return (amount * 100) // -rate
        # Direct rate: amount * rate / 100
        return (amount * rate) // 100

    async def get_holdings(
        self, portfolio_id: UUID, in_currency: Currency | None = None
    ) -> list[dict]:
        trades, _ = await self.trade_repo.list_by_portfolio(
            portfolio_id, skip=0, limit=10000
        )

        holdings_by_asset: dict = {}
        trades_sorted = sorted(
            trades,
            key=lambda t: (
                t.trade_date.date() if hasattr(t.trade_date, "date") else t.trade_date
            ),
        )

        for trade in trades_sorted:
            if trade.ticker not in holdings_by_asset:
                holdings_by_asset[trade.ticker] = {
                    "asset_id": trade.asset_id,
                    "ticker": trade.ticker,
                    "trades": [],
                    "income_trades": [],
                }

            if trade.trade_type.value in ("buy", "sell"):
                holdings_by_asset[trade.ticker]["trades"].append(trade)
            elif trade.trade_type.value in ("dividend", "interest", "fee"):
                holdings_by_asset[trade.ticker]["income_trades"].append(trade)

        result = []
        for ticker, holding_data in holdings_by_asset.items():
            asset = await self.asset_repo.get_by_id(holding_data["asset_id"])
            is_cash = bool(asset and asset.asset_class.value == "cash")
            # The asset's native currency (what prices are quoted in)
            asset_currency = asset.currency if asset else self.base_currency
            provider_hint = None
            if holding_data["trades"]:
                provider_hint = getattr(
                    holding_data["trades"][-1], "market_data_provider", None
                )

            if not provider_hint and asset:
                provider_hint = getattr(asset, "market_data_provider", None)

            income_total_int = 0
            for trade in holding_data["income_trades"]:
                income_amount_int = _income_amount_int(trade)
                income_total_int += await self._convert_amount(
                    income_amount_int,
                    trade.trade_currency.value,
                    self.base_currency.value,
                )

            if is_cash:
                cash_balance_int = 0  # ×100 — built in base currency
                principal_balance_int = 0
                total_invested_int = (
                    0  # sum of all deposits (buys), never reduced by sells
                )
                for trade in holding_data["trades"]:
                    trade_value_int = (trade.quantity * trade.price) // QUANTITY_SCALE
                    converted = await self._convert_amount(
                        trade_value_int,
                        trade.trade_currency.value,
                        self.base_currency.value,
                    )
                    if trade.trade_type.value == "buy":
                        cash_balance_int += converted
                        principal_balance_int += converted
                        total_invested_int += converted
                    elif trade.trade_type.value == "sell":
                        cash_balance_int -= converted
                        principal_balance_int -= converted

                cash_balance_int += income_total_int

                if cash_balance_int <= 0:
                    continue

                cost_basis_int = principal_balance_int
                market_value_int = cash_balance_int
                current_price_int = 100  # $1.00 equivalent
                total_return_int = market_value_int - cost_basis_int
                quantity_int = (
                    cash_balance_int * QUANTITY_SCALE // 100
                )  # at $1, quantity = balance
            else:
                # FIFO lots — costs converted to base currency per trade
                lots: list[
                    dict
                ] = []  # [{"qty": int(×QUANTITY_SCALE), "cost": int(×100 in base ccy)}]
                total_invested_int = 0  # sum of all buy costs, never reduced by sells
                for trade in holding_data["trades"]:
                    if trade.trade_type.value == "buy":
                        trade_cost_in_trade_ccy = (
                            trade.quantity * trade.price
                        ) // QUANTITY_SCALE + trade.fees
                        trade_cost_in_base = await self._convert_amount(
                            trade_cost_in_trade_ccy,
                            trade.trade_currency.value,
                            self.base_currency.value,
                        )
                        total_invested_int += trade_cost_in_base
                        lots.append({"qty": trade.quantity, "cost": trade_cost_in_base})
                    elif trade.trade_type.value == "sell":
                        remaining_to_sell = trade.quantity
                        while remaining_to_sell > 0 and lots:
                            lot = lots[0]
                            take_qty = min(remaining_to_sell, lot["qty"])
                            take_cost = (lot["cost"] * take_qty) // lot["qty"]

                            lot["qty"] -= take_qty
                            lot["cost"] -= take_cost
                            remaining_to_sell -= take_qty

                            if lot["qty"] <= 0:
                                lots.pop(0)

                quantity_int = sum(lot["qty"] for lot in lots)
                if quantity_int <= 0:
                    if income_total_int <= 0:
                        continue
                    cost_basis_int = 0
                    current_price_int = 0
                    market_value_int = income_total_int
                    total_return_int = income_total_int
                    total_invested_int = 0
                else:
                    # Cost basis is already in base currency
                    cost_basis_int = sum(lot["cost"] for lot in lots)

                    # Price comes from the provider in the asset's native currency
                    price_in_asset_ccy = await self._resolve_price(
                        holding_data["asset_id"], ticker, provider_hint=provider_hint
                    )
                    if price_in_asset_ccy == 0:
                        latest = await self.price_repo.get_latest(
                            holding_data["asset_id"]
                        )
                        if latest:
                            price_in_asset_ccy = latest[1]

                    # Convert price from asset currency to base currency
                    current_price_int = await self._convert_amount(
                        price_in_asset_ccy,
                        asset_currency.value,
                        self.base_currency.value,
                    )

                    # Market value includes income retained in the portfolio.
                    market_value_int = (
                        (quantity_int * current_price_int) // QUANTITY_SCALE
                        + income_total_int
                    )
                    total_return_int = market_value_int - cost_basis_int

            result.append(
                {
                    "asset_id": str(holding_data["asset_id"]),
                    "ticker": ticker,
                    "name": asset.name if asset else ticker,
                    "quantity": quantity_int / QUANTITY_SCALE,
                    "current_price": current_price_int / 100,
                    "market_value": market_value_int / 100,
                    "cost_basis": cost_basis_int / 100,
                    "total_invested": total_invested_int / 100,
                    "total_return": total_return_int / 100,
                    "total_return_percent": (
                        round(total_return_int / cost_basis_int * 100, 2)
                        if cost_basis_int > 0
                        else 0.0
                    ),
                    "weight_percent": "0",
                }
            )

        return result

    async def get_performance_inputs(
        self,
        portfolio_id: UUID,
        start_date: date | None = None,
        end_date: date | None = None,
    ) -> PerformanceInputs | None:
        """TWR/MWR inputs in the base currency, or None without trades.

        With *start_date*, the beginning value is the portfolio's value at the
        end of that day and only later flows count. A *start_date* on or
        before the first trade means all-time.
        """
        trades, _ = await self.trade_repo.list_by_portfolio(
            portfolio_id, skip=0, limit=10000
        )
        if not trades:
            return None

        trades_sorted = sorted(trades, key=_trade_day)
        first_trade_date = _trade_day(trades_sorted[0])
        window_start = (
            start_date if start_date and start_date > first_trade_date else None
        )

        cash_flows = await self._trade_cash_flows(trades_sorted, window_start)

        beginning_value = 0.0
        if window_start:
            [beginning_value] = await self._portfolio_values_on(
                trades_sorted, [window_start]
            )

        holdings = await self.get_holdings(portfolio_id)
        ending_value = sum(h["market_value"] for h in holdings)

        return PerformanceInputs(
            beginning_value=beginning_value,
            ending_value=ending_value,
            start_date=window_start or first_trade_date,
            end_date=end_date or date.today(),
            cash_flows=cash_flows,
        )

    async def _trade_cash_flows(
        self, trades_sorted: list, after: date | None
    ) -> list[tuple[date, float]]:
        """(date, amount) for each buy (+) and sell (-) after `after`, in the base
        currency, fees included."""
        cash_flows: list[tuple[date, float]] = []
        for t in trades_sorted:
            if t.trade_type.value not in ["buy", "sell"]:
                continue
            trade_date = _trade_day(t)
            if after and trade_date <= after:
                continue
            # Trade value in trade currency (×100 int)
            trade_value_int = (t.quantity * t.price) // QUANTITY_SCALE + t.fees
            # Convert to base currency
            converted = await self._convert_amount(
                trade_value_int,
                t.trade_currency.value,
                self.base_currency.value,
            )
            amount = converted / 100

            if t.trade_type.value == "buy":
                cash_flows.append((trade_date, amount))
            else:
                cash_flows.append((trade_date, -amount))
        return cash_flows

    async def get_first_trade_date(self, portfolio_id: UUID) -> date | None:
        trades, _ = await self.trade_repo.list_by_portfolio(
            portfolio_id, skip=0, limit=10000
        )
        return min((_trade_day(t) for t in trades), default=None)

    async def get_value_series(
        self, portfolio_id: UUID, dates: list[date]
    ) -> tuple[list[float], list[tuple[date, float]]] | None:
        """Value at the end of each date (base currency) and the buys and sells
        in (dates[0], dates[-1]], or None for a portfolio without trades.

        When the last date is today it is today's live holdings value, matching
        the dashboard, instead of the last stored price.
        """
        trades = await self._list_all_portfolio_trades(portfolio_id)
        if not trades or not dates:
            return None

        trades_sorted = sorted(trades, key=_trade_day)
        values = await self._portfolio_values_on(trades_sorted, dates)
        if dates[-1] == date.today():
            holdings = await self.get_holdings(portfolio_id, self.base_currency)
            values[-1] = float(sum(h["market_value"] for h in holdings))
        flows = [
            (d, amount)
            for d, amount in await self._trade_cash_flows(trades_sorted, dates[0])
            if d <= dates[-1]
        ]
        return values, flows

    async def _list_all_portfolio_trades(self, portfolio_id: UUID) -> list:
        trades = []
        skip = 0
        while True:
            batch, total = await self.trade_repo.list_by_portfolio(
                portfolio_id, skip=skip, limit=10000
            )
            trades.extend(batch)
            skip += len(batch)
            if not batch or skip >= total:
                return trades

    async def calculate_performance(
        self,
        portfolio_id: UUID,
        start_date: date | None = None,
        end_date: date | None = None,
    ) -> dict:
        inputs = await self.get_performance_inputs(portfolio_id, start_date, end_date)
        return PerformanceService.summarize(inputs)

    async def get_allocation(
        self, portfolio_id: UUID, group_by: str = "asset_class"
    ) -> list[dict]:
        holdings = await self.get_holdings(portfolio_id)

        asset_classes = {}
        for h in holdings:
            asset = await self.asset_repo.get_by_ticker(h["ticker"])
            asset_classes[h["ticker"]] = asset.asset_class.value if asset else "stock"

        allocation = AllocationService.group_by_attribute(
            [
                {
                    "asset_class": asset_classes[h["ticker"]],
                    "ticker": h["ticker"],
                    "market_value": h["market_value"],
                }
                for h in holdings
            ],
            group_by,
        )

        return [
            {
                "name": item["name"],
                "value": str(item["value"]),
                "weight_percent": str(item["weight_percent"]),
            }
            for item in allocation
        ]

    async def _portfolio_values_on(
        self, trades_sorted: list, sample_dates: list[date]
    ) -> list[float]:
        """Portfolio value in the base currency at the end of each sample date.

        *trades_sorted* must be non-empty and sorted by trade date.
        """
        first_date = _trade_day(trades_sorted[0])
        end_date = max(max(sample_dates), first_date)

        # Fetch stored price history for every asset in one pass
        asset_ids = {t.asset_id: t.ticker for t in trades_sorted}
        price_map: dict = {}  # ticker -> {date -> price_int (×100)}
        ticker_is_cash: dict = {}
        ticker_asset_currency: dict = {}  # ticker -> Currency (asset's native currency)
        fallback_current_price: dict = {}
        latest_provider_for_ticker = {}
        first_trade_date_by_asset: dict[UUID, date] = {}
        first_trade_date_by_ticker: dict[str, date] = {}
        for t in trades_sorted:
            latest_provider_for_ticker[t.ticker] = getattr(
                t, "market_data_provider", None
            )
            trade_date = _trade_day(t)
            first_trade_date_by_asset.setdefault(t.asset_id, trade_date)
            first_trade_date_by_ticker.setdefault(t.ticker, trade_date)

        for asset_id, ticker in asset_ids.items():
            asset = await self.asset_repo.get_by_id(asset_id)
            asset_first_date = first_trade_date_by_asset[asset_id]
            is_cash = bool(asset and asset.asset_class.value == "cash")
            ticker_is_cash[ticker] = is_cash
            ticker_asset_currency[ticker] = (
                asset.currency if asset else self.base_currency
            )

            provider_hint = latest_provider_for_ticker.get(ticker)
            if not provider_hint and asset:
                provider_hint = getattr(asset, "market_data_provider", None)
            if normalize_provider(provider_hint) == "custom" and self.custom:
                history = await self.custom.get_price_history(
                    ticker, asset_first_date, end_date
                )
                price_map[ticker] = {day: price for day, price in history}
            else:
                history = await self.price_repo.get_history(
                    asset_id, asset_first_date, end_date
                )
                price_map[ticker] = {day: price for day, price in history}

            # Last-resort fallback if there is no historical price at all.
            if is_cash:
                fallback_current_price[ticker] = 100  # $1.00 for cash instruments
            else:
                fallback_current_price[ticker] = await self._resolve_price(
                    asset_id, ticker, provider_hint=provider_hint
                )

        def _price_on(ticker: str, target: date) -> int:
            ph = price_map.get(ticker, {})
            d = target
            while d >= first_trade_date_by_ticker.get(ticker, first_date):
                if d in ph:
                    return ph[d]
                d -= timedelta(days=1)
            return 0

        values: list[float] = []
        for sample_date in sample_dates:
            positions: dict = {}
            last_trade_price: dict = {}
            income_by_ticker: dict[str, int] = {}

            for t in trades_sorted:
                t_date = (
                    t.trade_date.date()
                    if hasattr(t.trade_date, "date")
                    else t.trade_date
                )
                if t_date > sample_date:
                    break
                if t.trade_type.value == "buy":
                    positions[t.ticker] = positions.get(t.ticker, 0) + t.quantity
                    last_trade_price[t.ticker] = t.price
                elif t.trade_type.value == "sell":
                    positions[t.ticker] = positions.get(t.ticker, 0) - t.quantity
                    last_trade_price[t.ticker] = t.price
                elif t.trade_type.value in ("dividend", "interest", "fee"):
                    income_amount_int = await self._convert_amount(
                        _income_amount_int(t),
                        t.trade_currency.value,
                        self.base_currency.value,
                    )
                    income_by_ticker[t.ticker] = (
                        income_by_ticker.get(t.ticker, 0) + income_amount_int
                    )
                    positions.setdefault(t.ticker, 0)

            portfolio_value = 0.0
            for ticker, qty_int in positions.items():
                asset_ccy = ticker_asset_currency.get(ticker, self.base_currency)

                if ticker_is_cash.get(ticker):
                    cash_balance_int = 0  # ×100 — built in base currency
                    for t in trades_sorted:
                        t_date = (
                            t.trade_date.date()
                            if hasattr(t.trade_date, "date")
                            else t.trade_date
                        )
                        if t_date > sample_date:
                            break
                        if t.ticker != ticker:
                            continue
                        trade_value_int = (t.quantity * t.price) // QUANTITY_SCALE
                        converted = await self._convert_amount(
                            trade_value_int,
                            t.trade_currency.value,
                            self.base_currency.value,
                        )
                        if t.trade_type.value == "buy":
                            cash_balance_int += converted
                        elif t.trade_type.value == "sell":
                            cash_balance_int -= converted

                    cash_balance_int += income_by_ticker.get(ticker, 0)
                    if cash_balance_int > 0:
                        portfolio_value += cash_balance_int / 100
                    continue

                if qty_int <= 0:
                    portfolio_value += income_by_ticker.get(ticker, 0) / 100
                    continue

                # Prefer historical price, then fallback to last known trade price,
                # then finally current market price.
                price_int = _price_on(ticker, sample_date)
                if price_int == 0:
                    price_int = int(last_trade_price.get(ticker, 0))
                if price_int == 0:
                    price_int = int(fallback_current_price.get(ticker, 0))

                # Value in asset currency (×100 int), then convert to base
                value_in_asset_ccy = (qty_int * price_int) // QUANTITY_SCALE
                converted = await self._convert_amount(
                    value_in_asset_ccy,
                    asset_ccy.value,
                    self.base_currency.value,
                )
                portfolio_value += (
                    converted + income_by_ticker.get(ticker, 0)
                ) / 100

            values.append(portfolio_value)

        return values

    async def get_performance_history(
        self, portfolio_id: UUID, timeframe: str = "all"
    ) -> list[dict]:
        trades, _ = await self.trade_repo.list_by_portfolio(
            portfolio_id, skip=0, limit=10000
        )
        if not trades:
            return []

        trades_sorted = sorted(trades, key=_trade_day)
        first_date = _trade_day(trades_sorted[0])
        end_date = date.today()

        window_start = timeframe_start(timeframe, end_date)
        if not window_start or window_start < first_date:
            window_start = first_date

        # The window's opening value, then month-end samples up to today
        sample_dates: list[date] = [window_start]
        month_start = window_start.replace(day=1)
        while month_start <= end_date:
            next_month_start = (
                month_start.replace(day=28) + timedelta(days=4)
            ).replace(day=1)
            month_end = next_month_start - timedelta(days=1)
            sample = min(month_end, end_date)
            if sample > window_start:
                sample_dates.append(sample)
            month_start = next_month_start

        if sample_dates[-1] != end_date:
            sample_dates.append(end_date)

        values = await self._portfolio_values_on(trades_sorted, sample_dates)

        result = []
        for sample_date, portfolio_value in zip(sample_dates, values):
            label = sample_date.strftime("%b %Y")
            point = {"name": label, "value": round(portfolio_value, 2)}
            if result and result[-1]["name"] == label:
                result[-1] = point
            else:
                result.append(point)

        # Replace the last data point with the actual current holdings value
        # so the chart always ends at the real portfolio value, not a stale
        # historical price.
        holdings = await self.get_holdings(portfolio_id, self.base_currency)
        current_total = sum(h["market_value"] for h in holdings)
        if result:
            today_label = date.today().strftime("%b %Y")
            result[-1] = {"name": today_label, "value": round(current_total, 2)}

        return result

    async def get_contribution_history(
        self, portfolio_id: UUID, start_date: date | None = None
    ) -> list[dict]:
        """Net buys minus sells per month; only months after *start_date*."""
        trades, _ = await self.trade_repo.list_by_portfolio(
            portfolio_id, skip=0, limit=10000
        )
        if not trades:
            return []

        monthly: dict = {}
        for t in trades:
            if t.trade_type.value not in ("buy", "sell"):
                continue
            t_date = _trade_day(t)
            if start_date and t_date <= start_date:
                continue
            key = t_date.strftime("%b %Y")
            # Trade value in trade currency (×100 int)
            trade_value_int = (t.quantity * t.price) // QUANTITY_SCALE
            # Convert to base currency
            converted = await self._convert_amount(
                trade_value_int,
                t.trade_currency.value,
                self.base_currency.value,
            )
            amount = converted / 100
            if t.trade_type.value == "buy":
                monthly[key] = monthly.get(key, 0.0) + amount
            else:
                monthly[key] = monthly.get(key, 0.0) - amount

        return sorted(
            [{"name": k, "value": round(v, 2)} for k, v in monthly.items()],
            key=lambda x: datetime.strptime(x["name"], "%b %Y"),
        )

    async def get_sector_breakdown(self, portfolio_id: UUID) -> list[dict]:
        holdings = await self.get_holdings(portfolio_id)

        sectors: dict = {}
        for h in holdings:
            asset = await self.asset_repo.get_by_ticker(h["ticker"])
            sector = (asset.sector or "Unknown") if asset else "Unknown"
            sectors[sector] = sectors.get(sector, 0.0) + h["market_value"]

        total = sum(sectors.values())
        return [
            {"label": s, "value": round(v, 2)}
            for s, v in sorted(sectors.items(), key=lambda x: x[1], reverse=True)
        ]
