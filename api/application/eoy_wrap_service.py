import hashlib
import re
import secrets
from collections import defaultdict
from collections.abc import Callable
from datetime import date, datetime, time, timedelta, timezone
from typing import Protocol
from uuid import UUID

from application.analytics.benchmark import (
    chain_returns,
    normalize_currency,
    price_return_series,
    sample_dates,
)
from application.analytics.benchmarks import (
    benchmark_currency,
    benchmark_name,
    benchmark_provider,
    list_catalog,
)
from application.analytics.portfolio_analytics import (
    fetch_fx_factor,
    fetch_fx_factor_history,
)
from application.analytics.summary import make_factor_lookup
from domain.services.eoy_wrap import investor_kind, trade_day
from domain.services.market_data import normalize_provider
from domain.value_objects.money import QUANTITY_SCALE, Currency


class EoyWrapError(Exception):
    def __init__(self, status_code: int, detail: str):
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)


class EoyWrapUnitOfWork(Protocol):
    portfolio_interactor: object
    wrap_repo: object

    def analytics_interactor(self, currency: Currency, user_id: UUID): ...

    async def __aenter__(self) -> "EoyWrapUnitOfWork": ...

    async def __aexit__(self, exc_type, exc_value, traceback) -> None: ...


class EoyWrapService:
    def __init__(
        self,
        unit_of_work_factory: Callable[[], EoyWrapUnitOfWork],
        benchmark_gateway,
        today: Callable[[], date] = date.today,
    ):
        self.unit_of_work_factory = unit_of_work_factory
        self.benchmark_gateway = benchmark_gateway
        self.today = today

    async def create(
        self,
        user_id: UUID,
        year: int,
        benchmark: str,
        currency: str,
    ) -> dict:
        today = self.today()
        if year < 2000 or year > today.year:
            raise EoyWrapError(422, "Year must be between 2000 and the current year")
        symbol = benchmark.strip().upper()
        catalog = {item["ticker"]: item for item in list_catalog()}
        if symbol not in catalog:
            raise EoyWrapError(422, "Choose a benchmark from the supported catalog")
        try:
            display_currency = Currency(currency.upper())
        except ValueError:
            raise EoyWrapError(422, "Unknown reporting currency")

        start = date(year, 1, 1) - timedelta(days=1)
        end = min(date(year, 12, 31), today)
        token = secrets.token_urlsafe(32)
        digest = hashlib.sha256(token.encode("ascii")).hexdigest()

        async with self.unit_of_work_factory() as unit_of_work:
            snapshot = await self._build_snapshot(
                unit_of_work, user_id, year, symbol, display_currency, start, end
            )
            record = await unit_of_work.wrap_repo.create(
                user_id, year, digest, snapshot
            )
            return {
                "id": str(record.id),
                "token": token,
                "year": year,
                "created_at": record.created_at.isoformat(),
                "snapshot": snapshot,
            }

    async def list_wraps(self, user_id: UUID) -> list[dict]:
        async with self.unit_of_work_factory() as unit_of_work:
            return await unit_of_work.wrap_repo.list_by_user(user_id)

    async def revoke(self, user_id: UUID, wrap_id: UUID) -> None:
        async with self.unit_of_work_factory() as unit_of_work:
            if not await unit_of_work.wrap_repo.revoke(wrap_id, user_id):
                raise EoyWrapError(404, "Wrap not found")

    async def get_public(self, token: str) -> dict:
        if not re.fullmatch(r"[A-Za-z0-9_-]{40,100}", token):
            raise EoyWrapError(404, "Wrap not found")
        digest = hashlib.sha256(token.encode("ascii")).hexdigest()
        async with self.unit_of_work_factory() as unit_of_work:
            snapshot = await unit_of_work.wrap_repo.get_public(digest)
            if snapshot is None:
                raise EoyWrapError(404, "Wrap not found")
            return snapshot

    async def _build_snapshot(
        self,
        unit_of_work,
        user_id: UUID,
        year: int,
        benchmark: str,
        display_currency: Currency,
        start: date,
        end: date,
    ) -> dict:
        portfolios = await unit_of_work.portfolio_interactor.list_portfolios(
            user_id, include_archived=True
        )
        if not portfolios:
            raise EoyWrapError(422, "Create a portfolio before generating a wrap")

        dates = sample_dates(start, end)
        values = [0.0] * len(dates)
        cash_flows: list[tuple[date, float]] = []
        positions: dict[tuple[str, str], dict] = {}
        annual_dividends: dict[str, float] = defaultdict(float)
        sales: list[dict] = []
        trades_this_year = []
        portfolio_data = []
        all_trades = []
        for portfolio in portfolios:
            portfolio_id = UUID(portfolio["id"])
            portfolio_currency = Currency(portfolio.get("base_currency", "USD"))
            interactor = unit_of_work.analytics_interactor(
                portfolio_currency, user_id
            )
            trades = await self._all_trades(interactor.trade_repo, portfolio_id)
            trades.sort(key=self._trade_order)
            portfolio_data.append(
                (portfolio, portfolio_id, portfolio_currency, interactor, trades)
            )
            all_trades.extend(trades)

        fx_start = min((trade_day(trade) for trade in all_trades), default=start)
        fx_cache: dict[tuple[str, str], Callable[[date], float]] = {}
        year_end = end

        for _, portfolio_id, portfolio_currency, interactor, trades in portfolio_data:
            portfolio_values = await interactor.get_value_series(portfolio_id, dates)
            if portfolio_values is not None:
                raw_values, _ = portfolio_values
                retained_income = []
                for trade in trades:
                    day = trade_day(trade)
                    if day <= start or day > end:
                        continue
                    if trade.trade_type.value == "dividend":
                        amount = (
                            (trade.quantity * trade.price) // QUANTITY_SCALE
                            - (trade.fees or 0)
                        ) / 100
                    elif trade.trade_type.value == "fee":
                        amount = (
                            -(
                                (trade.quantity * trade.price) // QUANTITY_SCALE
                                + (trade.fees or 0)
                            )
                            / 100
                        )
                    else:
                        continue
                    factor = await self._factor_on(
                        trade.trade_currency.value,
                        portfolio_currency.value,
                        day,
                        fx_cache,
                        fx_start,
                        end,
                    )
                    retained_income.append((day, amount * factor))
                raw_values = [
                    value
                    + sum(
                        amount
                        for income_day, amount in retained_income
                        if income_day <= day
                    )
                    for value, day in zip(raw_values, dates)
                ]
                factor_on = await self._fx_lookup(
                    portfolio_currency.value,
                    display_currency.value,
                    fx_start,
                    end,
                    fx_cache,
                )
                values = [
                    accumulated + value * factor_on(day)
                    for accumulated, value, day in zip(values, raw_values, dates)
                ]
                for trade in trades:
                    day = trade_day(trade)
                    if (
                        day <= start
                        or day > end
                        or trade.trade_type.value not in {"buy", "sell"}
                    ):
                        continue
                    gross = (trade.quantity * trade.price) // QUANTITY_SCALE
                    fees = trade.fees or 0
                    amount = (
                        gross + fees
                        if trade.trade_type.value == "buy"
                        else gross - fees
                    )
                    trade_factor = await self._factor_on(
                        trade.trade_currency.value,
                        portfolio_currency.value,
                        day,
                        fx_cache,
                        fx_start,
                        end,
                    )
                    direction = 1 if trade.trade_type.value == "buy" else -1
                    cash_flows.append(
                        (
                            day,
                            direction * amount / 100 * trade_factor * factor_on(day),
                        )
                    )

            for trade in trades:
                if trade_day(trade) > year_end:
                    continue
                key = (str(portfolio_id), trade.ticker)
                position = positions.setdefault(
                    key,
                    {
                        "ticker": trade.ticker,
                        "asset_id": trade.asset_id,
                        "trades": [],
                        "quantity": 0,
                        "cost": 0.0,
                        "year_buys": 0.0,
                        "year_sales": 0.0,
                        "year_dividends": 0.0,
                        "year_fees": 0.0,
                        "start_quantity": 0,
                        "end_quantity": 0,
                        "asset": None,
                        "analytics": interactor,
                    },
                )
                position["trades"].append(trade)
                day = trade_day(trade)
                if day.year == year:
                    trades_this_year.append(trade)

        if not positions:
            raise EoyWrapError(422, "No portfolio trades were recorded this year")

        for position in positions.values():
            interactor = position["analytics"]
            asset = await interactor.asset_repo.get_by_id(position["asset_id"])
            position["asset"] = asset
            asset_currency = (
                asset.currency if asset else position["trades"][0].trade_currency
            )
            ticker = position["ticker"]
            buy_total = 0.0
            sale_total = 0.0
            dividend_total = 0.0
            fee_total = 0.0
            for trade in position["trades"]:
                day = trade_day(trade)
                factor = await self._factor_on(
                    trade.trade_currency.value,
                    display_currency.value,
                    day,
                    fx_cache,
                    fx_start,
                    end,
                )
                gross = (trade.quantity * trade.price) // QUANTITY_SCALE / 100
                fees = (trade.fees or 0) / 100
                if trade.trade_type.value == "buy":
                    cost = (gross + fees) * factor
                    if day <= start:
                        position["quantity"] += trade.quantity
                        position["cost"] += cost
                    elif day <= end:
                        buy_total += cost
                        position["quantity"] += trade.quantity
                        position["cost"] += cost
                    if day <= start:
                        position["start_quantity"] += trade.quantity
                    if day <= end:
                        position["end_quantity"] += trade.quantity
                elif trade.trade_type.value == "sell":
                    proceeds = (gross - fees) * factor
                    matched_quantity = min(trade.quantity, max(0, position["quantity"]))
                    realized = 0.0
                    if matched_quantity and position["quantity"]:
                        cost_basis = (
                            position["cost"] * matched_quantity / position["quantity"]
                        )
                        realized = (
                            proceeds * matched_quantity / trade.quantity - cost_basis
                        )
                        position["quantity"] -= matched_quantity
                        position["cost"] -= cost_basis
                    if day <= start:
                        position["start_quantity"] -= trade.quantity
                    if day <= end:
                        position["end_quantity"] -= trade.quantity
                    if day.year == year:
                        sale_total += proceeds
                        if matched_quantity:
                            sales.append(
                                {
                                    "ticker": ticker,
                                    "date": day.isoformat(),
                                    "pnl": round(realized, 2),
                                }
                            )
                elif trade.trade_type.value == "dividend" and day.year == year:
                    dividend_total += (gross - fees) * factor
                elif trade.trade_type.value == "fee" and day.year == year:
                    fee_total += (gross + fees) * factor

            position["year_buys"] = buy_total
            position["year_sales"] = sale_total
            position["year_dividends"] = dividend_total
            position["year_fees"] = fee_total
            if dividend_total:
                annual_dividends[ticker] += dividend_total

        contributions: dict[str, float] = defaultdict(float)
        names: dict[str, str] = {}
        for position in positions.values():
            asset = position["asset"]
            ticker = position["ticker"]
            asset_currency = (
                asset.currency.value
                if asset
                else position["trades"][0].trade_currency.value
            )
            start_value = await self._position_value(
                position,
                position["start_quantity"],
                start,
                asset_currency,
                display_currency.value,
                fx_cache,
                fx_start,
                end,
            )
            end_value = await self._position_value(
                position,
                position["end_quantity"],
                end,
                asset_currency,
                display_currency.value,
                fx_cache,
                fx_start,
                end,
            )
            contributions[ticker] += (
                end_value
                - start_value
                - position["year_buys"]
                + position["year_sales"]
                - position["year_fees"]
            )
            if asset:
                names[ticker] = asset.name

        total_returns = chain_returns(dates, values, cash_flows)
        benchmark_payload = await self._benchmark_result(
            benchmark, display_currency, dates, start, end, fx_cache
        )
        contribution_values = {
            ticker: round(value, 2)
            for ticker, value in contributions.items()
            if abs(value) >= 0.01
        }
        mvp_ticker = max(contribution_values, key=contribution_values.get, default=None)
        dividend_rows = [
            {"ticker": ticker, "amount": round(amount, 2)}
            for ticker, amount in sorted(
                annual_dividends.items(), key=lambda item: item[1], reverse=True
            )
            if amount > 0
        ]
        best_sale = max(sales, key=lambda sale: sale["pnl"], default=None)
        worst_sale = min(sales, key=lambda sale: sale["pnl"], default=None)

        return {
            "year": year,
            "start_date": (start + timedelta(days=1)).isoformat(),
            "end_date": end.isoformat(),
            "year_complete": end == date(year, 12, 31),
            "currency": display_currency.value,
            "returns": {
                "portfolio_pct": round(total_returns[-1] * 100, 2)
                if total_returns
                else 0.0,
                "benchmark_pct": benchmark_payload["return_pct"],
                "excess_pct": round(
                    (total_returns[-1] * 100 if total_returns else 0.0)
                    - benchmark_payload["return_pct"],
                    2,
                ),
            },
            "benchmark": benchmark_payload,
            "mvp": (
                {
                    "ticker": mvp_ticker,
                    "name": names.get(mvp_ticker, mvp_ticker),
                    "contribution": contribution_values[mvp_ticker],
                }
                if mvp_ticker
                else None
            ),
            "best_trade": best_sale,
            "worst_trade": worst_sale,
            "dividends": dividend_rows,
            "investor_kind": investor_kind(trades_this_year),
        }

    async def _benchmark_result(
        self,
        ticker: str,
        display_currency: Currency,
        dates: list[date],
        start: date,
        end: date,
        fx_cache: dict,
    ) -> dict:
        provider = benchmark_provider(ticker)
        if provider not in self.benchmark_gateway.providers:
            raise EoyWrapError(422, "The selected benchmark provider is unavailable")
        adapter = self.benchmark_gateway.build_adapter(provider)
        if not self.benchmark_gateway.is_configured(adapter):
            raise EoyWrapError(503, "The selected benchmark provider is not configured")
        closes = await adapter.get_price_history(
            ticker, start - timedelta(days=10), end + timedelta(days=1)
        )
        if not closes:
            raise EoyWrapError(503, "Benchmark prices are unavailable for this year")

        quote_currency = benchmark_currency(ticker)
        unit_scale = 1.0
        if provider in self.benchmark_gateway.provider_currencies:
            quote_currency = self.benchmark_gateway.provider_currencies[provider]
        elif hasattr(adapter, "get_quote_currency"):
            raw_currency = await adapter.get_quote_currency(ticker)
            quote_currency = normalize_currency(raw_currency)
            if raw_currency in {"GBp", "GBX", "ZAc", "ZAC", "ILA"}:
                unit_scale = 0.01
        quote_currency = normalize_currency(quote_currency)
        if not quote_currency:
            raise EoyWrapError(503, "Benchmark currency could not be determined")

        factor_on = await self._fx_lookup(
            quote_currency, display_currency.value, start, end, fx_cache
        )
        converted = [
            (day, close / 100 * unit_scale * factor_on(day)) for day, close in closes
        ]
        returns = price_return_series(converted, dates)
        if not returns:
            raise EoyWrapError(503, "Benchmark prices are unavailable for this year")
        return {
            "ticker": ticker,
            "name": benchmark_name(ticker),
            "return_pct": round(returns[-1] * 100, 2),
        }

    async def _position_value(
        self,
        position: dict,
        quantity: int,
        day: date,
        asset_currency: str,
        display_currency: str,
        fx_cache: dict,
        fx_start: date,
        history_end: date,
    ) -> float:
        if quantity <= 0:
            return 0.0
        asset = position["asset"]
        if asset and asset.asset_class.value == "cash":
            price = 100
        else:
            price = await self._price_on(position, day)
        if not price:
            raise EoyWrapError(
                503, f"Historical prices are unavailable for {position['ticker']}"
            )
        value = (quantity * price) // QUANTITY_SCALE / 100
        factor = await self._factor_on(
            asset_currency,
            display_currency,
            day,
            fx_cache,
            fx_start,
            history_end,
        )
        return value * factor

    async def _price_on(self, position: dict, day: date) -> int:
        asset = position["asset"]
        asset_id = position["asset_id"]
        analytics = position["analytics"]
        history = await analytics.price_repo.get_history(
            asset_id, day - timedelta(days=10), day
        )
        if not history:
            provider = (
                getattr(position["trades"][-1], "market_data_provider", None)
                or getattr(asset, "market_data_provider", None)
                or "yfinance"
            )
            provider = normalize_provider(provider)
            adapter = analytics.market_data.adapters.get(provider)
            if adapter is None:
                adapter = analytics.market_data.adapters["yfinance"]
            history = await adapter.get_price_history(
                position["ticker"], day - timedelta(days=10), day + timedelta(days=1)
            )
        earlier = [
            (date_value, close) for date_value, close in history if date_value <= day
        ]
        return max(earlier, key=lambda row: row[0])[1] if earlier else 0

    async def _all_trades(self, repository, portfolio_id: UUID) -> list:
        trades = []
        skip = 0
        while True:
            batch, total = await repository.list_by_portfolio(
                portfolio_id, skip=skip, limit=10000
            )
            trades.extend(batch)
            skip += len(batch)
            if not batch or skip >= total:
                return trades

    @staticmethod
    def _trade_order(trade):
        trade_date = trade.trade_date
        if not isinstance(trade_date, datetime):
            trade_date = datetime.combine(trade_date, time.min)
        if trade_date.tzinfo is not None:
            trade_date = trade_date.astimezone(timezone.utc).replace(tzinfo=None)

        created_at = getattr(trade, "created_at", None)
        if not isinstance(created_at, datetime):
            created_at = trade_date
        elif created_at.tzinfo is not None:
            created_at = created_at.astimezone(timezone.utc).replace(tzinfo=None)
        return trade_date, created_at, str(getattr(trade, "id", ""))

    async def _fx_lookup(
        self,
        source: str,
        target: str,
        start: date,
        end: date,
        cache: dict[tuple[str, str], Callable[[date], float]],
    ) -> Callable[[date], float]:
        key = source, target
        if key in cache:
            return cache[key]
        if source == target:
            cache[key] = lambda _day: 1.0
            return cache[key]
        history = await fetch_fx_factor_history(
            source, target, start - timedelta(days=7), end
        )
        lookup = make_factor_lookup(history)
        current = await fetch_fx_factor(source, target)
        if lookup is None and not current:
            raise EoyWrapError(503, f"Could not convert {source} values to {target}")
        cache[key] = lookup if lookup is not None else lambda _day: current
        return cache[key]

    async def _factor_on(
        self,
        source: str,
        target: str,
        day: date,
        cache: dict,
        start: date,
        end: date,
    ) -> float:
        return (await self._fx_lookup(source, target, start, end, cache))(day)
