from dataclasses import replace
from datetime import date, datetime
from uuid import UUID, uuid4

from domain.entities.models import Asset, Trade
from domain.ports.inbound.use_cases import CreateTradeRequest, ITradeUseCase
from domain.ports.outbound.repositories import (
    IAssetRepository,
    IPortfolioRepository,
    ITradeRepository,
)
from domain.services.market_data import (
    SUPPORTED_MARKET_DATA_PROVIDERS,
    normalize_provider,
)
from domain.value_objects.money import QUANTITY_SCALE, AssetClass, Currency, TradeType

TradeRepository = AssetRepository = PortfolioRepository = None
YFinanceAdapter = TiingoAdapter = NgnMarketAdapter = NgxPulseAdapter = (
    TradingviewAdapter
) = None


class _LegacyMarketDataGateway:
    def __init__(self):
        self.adapters = {
            "yfinance": YFinanceAdapter,
            "tiingo": TiingoAdapter,
            "ngnmarket": NgnMarketAdapter,
            "ngxpulse": NgxPulseAdapter,
            "tradingview": TradingviewAdapter,
        }

    async def get_asset_metadata(self, ticker, currency, provider):
        adapter = self.adapters[normalize_provider(provider)]()
        return await adapter.get_asset_metadata(ticker, currency.value)


class BulkTradeError(ValueError):
    """One or more rows of a bulk create were rejected. `errors` is a list of
    {"index": row position, "message": reason}; nothing has been saved."""

    def __init__(self, errors: list[dict]):
        super().__init__(f"{len(errors)} trade(s) could not be created")
        self.errors = errors


class TradeInteractor(ITradeUseCase):
    def __init__(
        self,
        trade_repo: ITradeRepository | None = None,
        asset_repo: IAssetRepository | None = None,
        portfolio_repo: IPortfolioRepository | None = None,
        market_data=None,
        session=None,
    ):
        self.trade_repo = trade_repo or TradeRepository(session)
        self.asset_repo = asset_repo or AssetRepository(session)
        self.portfolio_repo = portfolio_repo or PortfolioRepository(session)
        self.market_data = market_data or _LegacyMarketDataGateway()

    async def _get_asset_metadata(
        self,
        ticker: str,
        currency: Currency,
        provider: str,
        user_id: UUID | None = None,
    ):
        if normalize_provider(provider) == "custom":
            return await self.market_data.get_asset_metadata(
                ticker, currency, provider, user_id=user_id
            )
        return await self.market_data.get_asset_metadata(ticker, currency, provider)

    async def _resolve_asset(
        self,
        ticker: str,
        currency: Currency,
        asset_class: AssetClass | None,
        market_data_provider: str,
        user_id: UUID | None = None,
    ) -> Asset | None:
        asset = await self.asset_repo.get_by_ticker(ticker)
        if not asset:
            if asset_class == AssetClass.CASH:
                asset = Asset(
                    id=uuid4(),
                    ticker=ticker,
                    name=ticker,
                    asset_class=AssetClass.CASH,
                    currency=currency,
                    market_data_provider=normalize_provider(market_data_provider),
                )
                await self.asset_repo.add(asset)
            else:
                metadata = await self._get_asset_metadata(
                    ticker, currency, market_data_provider, user_id
                )
                if not metadata:
                    raise ValueError(f"Cannot find asset metadata for {ticker}")
                selected_provider = normalize_provider(market_data_provider)
                asset = Asset.from_metadata(
                    ticker, metadata, market_data_provider=selected_provider
                )
                await self.asset_repo.add(asset)

        elif asset.asset_class != AssetClass.CASH:
            effective_provider = market_data_provider or asset.market_data_provider
            metadata = await self._get_asset_metadata(
                ticker, currency, effective_provider, user_id
            )
            selected_provider = normalize_provider(effective_provider)
            if metadata and (
                asset.asset_class.value != metadata.asset_class
                or asset.currency.value != metadata.currency.value
                or asset.market_data_provider != selected_provider
            ):
                await self.asset_repo.update_classification(
                    asset.id,
                    metadata.asset_class,
                    metadata.currency.value,
                    selected_provider,
                )
                asset = await self.asset_repo.get_by_ticker(ticker)

        return asset

    async def create_trade(self, request: CreateTradeRequest) -> UUID:
        portfolio = await self.portfolio_repo.get_by_id(request.portfolio_id)
        if not portfolio:
            raise ValueError(f"Portfolio {request.portfolio_id} not found")

        asset = await self._resolve_asset(
            request.ticker,
            request.trade_currency,
            request.asset_class,
            request.market_data_provider,
            portfolio.user_id,
        )

        trade = Trade(
            id=uuid4(),
            portfolio_id=request.portfolio_id,
            asset_id=asset.id,
            ticker=request.ticker,
            trade_type=request.trade_type,
            trade_date=request.trade_date,
            quantity=request.quantity,
            price=request.price,
            trade_currency=request.trade_currency,
            fees=request.fees,
            market_data_provider=normalize_provider(request.market_data_provider),
            created_at=datetime.now(),
        )

        await self.trade_repo.add(trade)
        return trade.id

    async def create_trades(self, requests: list[CreateTradeRequest]) -> list[UUID]:
        # Every row is attempted so the caller gets all the problems at once.
        # The caller must roll back when this raises: earlier rows are flushed.
        trade_ids: list[UUID] = []
        errors: list[dict] = []
        for index, request in enumerate(requests):
            try:
                trade_ids.append(await self.create_trade(request))
            except ValueError as e:
                errors.append({"index": index, "message": str(e)})
        if errors:
            raise BulkTradeError(errors)
        return trade_ids

    async def get_trade(self, trade_id: UUID) -> dict:
        trade = await self.trade_repo.get_by_id(trade_id)
        if not trade:
            raise ValueError(f"Trade {trade_id} not found")

        asset = await self.asset_repo.get_by_id(trade.asset_id)
        return self._trade_to_dict(
            trade,
            asset.name if asset else None,
            asset.asset_class.value if asset else None,
        )

    async def list_trades(
        self,
        portfolio_id: UUID | None = None,
        ticker: str | None = None,
        trade_type: TradeType | None = None,
        start_date: date | None = None,
        end_date: date | None = None,
        skip: int = 0,
        limit: int = 100,
    ) -> tuple[list[dict], int]:
        if portfolio_id:
            trades, total = await self.trade_repo.list_by_portfolio(
                portfolio_id,
                ticker,
                trade_type,
                start_date,
                end_date,
                skip,
                limit,
            )
        else:
            raise ValueError("portfolio_id required for listing trades")

        result = []
        for t in trades:
            name, asset_class = await self._get_asset_info(t.asset_id)
            result.append(self._trade_to_dict(t, name, asset_class))
        return result, total

    async def _get_asset_info(self, asset_id: UUID) -> tuple[str | None, str | None]:
        asset = await self.asset_repo.get_by_id(asset_id)
        if asset:
            return asset.name, asset.asset_class.value
        return None, None

    async def update_trade(self, trade_id: UUID, request: CreateTradeRequest) -> None:
        trade = await self.trade_repo.get_by_id(trade_id)
        if not trade:
            raise ValueError(f"Trade {trade_id} not found")

        portfolio = await self.portfolio_repo.get_by_id(request.portfolio_id)
        if not portfolio:
            raise ValueError(f"Portfolio {request.portfolio_id} not found")

        asset = await self._resolve_asset(
            request.ticker,
            request.trade_currency,
            request.asset_class,
            request.market_data_provider,
            portfolio.user_id,
        )

        updated_trade = replace(
            trade,
            asset_id=asset.id,
            ticker=request.ticker,
            trade_type=request.trade_type,
            trade_date=request.trade_date,
            quantity=request.quantity,
            price=request.price,
            trade_currency=request.trade_currency,
            fees=request.fees,
            market_data_provider=normalize_provider(request.market_data_provider),
        )

        await self.trade_repo.update(updated_trade)

    async def update_market_data_provider(
        self, trade_ids: list[UUID], provider: str, user_id: UUID
    ) -> list[str]:
        if not trade_ids:
            raise ValueError("No trade IDs provided")
        if len(set(trade_ids)) != len(trade_ids):
            raise ValueError("Duplicate trade IDs are not allowed")

        selected_provider = provider.strip().lower()
        if selected_provider not in SUPPORTED_MARKET_DATA_PROVIDERS:
            raise ValueError("Unsupported market-data provider")

        selected_trades: list[Trade] = []
        for trade_id in trade_ids:
            trade = await self.trade_repo.get_by_id(trade_id)
            if not trade:
                raise ValueError(f"Trade {trade_id} not found")

            portfolio = await self.portfolio_repo.get_by_id(trade.portfolio_id)
            if not portfolio:
                raise ValueError(f"Portfolio {trade.portfolio_id} not found")
            if portfolio.user_id != user_id:
                raise PermissionError("Access denied")
            selected_trades.append(trade)

        for trade in selected_trades:
            await self.trade_repo.update(
                replace(trade, market_data_provider=selected_provider)
            )

        return [trade.ticker for trade in selected_trades]

    async def delete_trade(self, trade_id: UUID) -> None:
        trade = await self.trade_repo.get_by_id(trade_id)
        if not trade:
            raise ValueError(f"Trade {trade_id} not found")

        await self.trade_repo.delete(trade_id)

    async def delete_batch_trades(self, trade_ids: list[UUID]) -> int:
        if not trade_ids:
            raise ValueError("No trade IDs provided")
        return await self.trade_repo.delete_batch(trade_ids)

    @staticmethod
    def _trade_to_dict(
        trade: Trade,
        asset_name: str | None = None,
        asset_class: str | None = None,
    ) -> dict:
        return {
            "id": str(trade.id),
            "portfolio_id": str(trade.portfolio_id),
            "asset_id": str(trade.asset_id),
            "ticker": trade.ticker,
            "name": asset_name,
            "asset_class": asset_class,
            "trade_type": trade.trade_type.value,
            "trade_date": trade.trade_date.isoformat(),
            "quantity": trade.quantity / QUANTITY_SCALE,
            "price": trade.price / 100,
            "trade_currency": trade.trade_currency.value,
            "fees": trade.fees / 100,
            "notes": trade.notes,
            "market_data_provider": trade.market_data_provider,
            "created_at": trade.created_at.isoformat(),
        }
