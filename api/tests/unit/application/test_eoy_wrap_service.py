import hashlib
from datetime import date, datetime
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest

from application.eoy_wrap_service import EoyWrapService
from domain.entities.models import Asset, Trade
from domain.value_objects.money import QUANTITY_SCALE, AssetClass, Currency, TradeType


class FakeTradeRepository:
    def __init__(self, trades):
        self.trades = trades

    async def list_by_portfolio(self, portfolio_id, skip=0, limit=10000):
        return self.trades[skip : skip + limit], len(self.trades)


class FakeAssetRepository:
    def __init__(self, asset):
        self.asset = asset

    async def get_by_id(self, asset_id):
        return self.asset if asset_id == self.asset.id else None


class FakePriceRepository:
    async def get_history(self, asset_id, start, end):
        return [
            (date(2025, 12, 31), 1000),
            (date(2026, 12, 31), 1300),
        ]


class FakeAssetAdapter:
    async def get_price_history(self, ticker, start, end):
        return [(date(2026, 1, 1), 10000), (date(2026, 12, 31), 11000)]


class FakeAnalyticsInteractor:
    def __init__(self, trade_repo, asset_repo):
        self.trade_repo = trade_repo
        self.asset_repo = asset_repo
        self.price_repo = FakePriceRepository()
        self.market_data = SimpleNamespace(adapters={"yfinance": FakeAssetAdapter()})

    async def get_value_series(self, portfolio_id, dates):
        values = [100.0] * len(dates)
        values[-1] = 120.0
        return values, []


class BoundaryAnalyticsInteractor(FakeAnalyticsInteractor):
    async def get_value_series(self, portfolio_id, dates):
        self.sampled_dates = dates
        values = [0.0] + [100.0] * (len(dates) - 2) + [130.0]
        return values, []


class SellFeeAnalyticsInteractor(FakeAnalyticsInteractor):
    async def get_value_series(self, portfolio_id, dates):
        return [200.0] * (len(dates) - 1) + [100.0], []


class FakeWrapRepository:
    def __init__(self):
        self.records = {}

    async def create(self, user_id, year, token_digest, snapshot):
        record = SimpleNamespace(id=uuid4(), created_at=datetime(2026, 12, 31, 12, 0))
        self.records[token_digest] = snapshot
        return record

    async def get_public(self, token_digest):
        return self.records.get(token_digest)

    async def list_by_user(self, user_id):
        return []

    async def revoke(self, wrap_id, user_id):
        return False


class FakeUnitOfWork:
    def __init__(self, portfolio_id, trade_repo, asset_repo, wrap_repo):
        self.portfolio_id = portfolio_id
        self.trade_repo = trade_repo
        self.asset_repo = asset_repo
        self.wrap_repo = wrap_repo
        self.portfolio_interactor = self

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_value, traceback):
        return None

    async def list_portfolios(self, user_id, include_archived=False):
        return [
            {
                "id": str(self.portfolio_id),
                "base_currency": "USD",
                "name": "Private portfolio name",
            }
        ]

    def analytics_interactor(
        self, currency: Currency, user_id: UUID | None = None
    ):
        return FakeAnalyticsInteractor(self.trade_repo, self.asset_repo)


class FakeBenchmarkAdapter:
    async def get_price_history(self, ticker, start, end):
        return [
            (date(2025, 12, 31), 10000),
            (date(2026, 12, 31), 11000),
        ]

    async def get_quote_currency(self, ticker):
        return "USD"


class FakeBenchmarkGateway:
    providers = ("yfinance",)
    provider_currencies = {}

    def build_adapter(self, provider):
        return FakeBenchmarkAdapter()

    def is_configured(self, adapter):
        return True


@pytest.mark.asyncio
async def test_create_wrap_freezes_annual_summary_and_hashes_public_token():
    portfolio_id = uuid4()
    user_id = uuid4()
    asset = Asset(
        id=uuid4(),
        ticker="ACME",
        name="Acme Inc.",
        asset_class=AssetClass.STOCK,
        currency=Currency.USD,
    )
    trades = [
        Trade(
            id=uuid4(),
            portfolio_id=portfolio_id,
            asset_id=asset.id,
            ticker="ACME",
            trade_type=TradeType.BUY,
            trade_date=datetime(2025, 5, 1),
            quantity=10 * QUANTITY_SCALE,
            price=1000,
            trade_currency=Currency.USD,
        ),
        Trade(
            id=uuid4(),
            portfolio_id=portfolio_id,
            asset_id=asset.id,
            ticker="ACME",
            trade_type=TradeType.SELL,
            trade_date=datetime(2026, 6, 1),
            quantity=5 * QUANTITY_SCALE,
            price=1200,
            trade_currency=Currency.USD,
        ),
        Trade(
            id=uuid4(),
            portfolio_id=portfolio_id,
            asset_id=asset.id,
            ticker="ACME",
            trade_type=TradeType.DIVIDEND,
            trade_date=datetime(2026, 7, 1),
            quantity=QUANTITY_SCALE,
            price=1000,
            trade_currency=Currency.USD,
        ),
        Trade(
            id=uuid4(),
            portfolio_id=portfolio_id,
            asset_id=asset.id,
            ticker="ACME",
            trade_type=TradeType.INTEREST,
            trade_date=datetime(2026, 8, 1),
            quantity=QUANTITY_SCALE,
            price=500,
            trade_currency=Currency.USD,
        ),
    ]
    trade_repo = FakeTradeRepository(trades)
    asset_repo = FakeAssetRepository(asset)
    wrap_repo = FakeWrapRepository()
    unit_of_work = FakeUnitOfWork(portfolio_id, trade_repo, asset_repo, wrap_repo)
    service = EoyWrapService(
        lambda: unit_of_work,
        FakeBenchmarkGateway(),
        today=lambda: date(2026, 12, 31),
    )

    created = await service.create(user_id, 2026, "^GSPC", "USD")

    assert created["snapshot"]["returns"]["benchmark_pct"] == 10.0
    assert created["snapshot"]["mvp"] == {
        "ticker": "ACME",
        "name": "Acme Inc.",
        "contribution": 40.0,
    }
    assert created["snapshot"]["best_trade"] == {
        "ticker": "ACME",
        "date": "2026-06-01",
        "pnl": 10.0,
    }
    assert created["snapshot"]["dividends"] == [{"ticker": "ACME", "amount": 10.0}]
    assert created["snapshot"]["interest"] == [{"ticker": "ACME", "amount": 5.0}]
    assert "Private portfolio name" not in str(created["snapshot"])
    assert created["token"] not in wrap_repo.records
    digest = hashlib.sha256(created["token"].encode("ascii")).hexdigest()
    assert await service.get_public(created["token"]) == wrap_repo.records[digest]


@pytest.mark.asyncio
async def test_year_start_buy_is_a_flow_after_prior_year_closing_value():
    portfolio_id = uuid4()
    asset = Asset(
        id=uuid4(),
        ticker="ACME",
        name="Acme Inc.",
        asset_class=AssetClass.STOCK,
        currency=Currency.USD,
    )
    trade = Trade(
        id=uuid4(),
        portfolio_id=portfolio_id,
        asset_id=asset.id,
        ticker="ACME",
        trade_type=TradeType.BUY,
        trade_date=datetime(2026, 1, 1),
        quantity=10 * QUANTITY_SCALE,
        price=1000,
        trade_currency=Currency.USD,
    )
    trade_repo = FakeTradeRepository([trade])
    wrap_repo = FakeWrapRepository()
    unit_of_work = FakeUnitOfWork(
        portfolio_id, trade_repo, FakeAssetRepository(asset), wrap_repo
    )
    def boundary_interactor(
        currency: Currency, user_id: UUID | None = None
    ) -> BoundaryAnalyticsInteractor:
        return BoundaryAnalyticsInteractor(
            trade_repo, FakeAssetRepository(asset)
        )

    unit_of_work.analytics_interactor = boundary_interactor
    service = EoyWrapService(
        lambda: unit_of_work,
        FakeBenchmarkGateway(),
        today=lambda: date(2026, 12, 31),
    )

    created = await service.create(uuid4(), 2026, "^GSPC", "USD")

    assert created["snapshot"]["start_date"] == "2026-01-01"
    assert created["snapshot"]["returns"]["portfolio_pct"] == 30.0


@pytest.mark.asyncio
async def test_same_day_sales_use_chronological_average_cost_basis():
    portfolio_id = uuid4()
    asset = Asset(
        id=uuid4(),
        ticker="ACME",
        name="Acme Inc.",
        asset_class=AssetClass.STOCK,
        currency=Currency.USD,
    )
    trades = [
        Trade(
            id=uuid4(),
            portfolio_id=portfolio_id,
            asset_id=asset.id,
            ticker="ACME",
            trade_type=TradeType.SELL,
            trade_date=datetime(2026, 2, 1, 11),
            quantity=QUANTITY_SCALE,
            price=3000,
            trade_currency=Currency.USD,
        ),
        Trade(
            id=uuid4(),
            portfolio_id=portfolio_id,
            asset_id=asset.id,
            ticker="ACME",
            trade_type=TradeType.BUY,
            trade_date=datetime(2026, 2, 1, 10),
            quantity=QUANTITY_SCALE,
            price=2000,
            trade_currency=Currency.USD,
        ),
        Trade(
            id=uuid4(),
            portfolio_id=portfolio_id,
            asset_id=asset.id,
            ticker="ACME",
            trade_type=TradeType.BUY,
            trade_date=datetime(2026, 2, 1, 9),
            quantity=QUANTITY_SCALE,
            price=1000,
            trade_currency=Currency.USD,
        ),
    ]
    trade_repo = FakeTradeRepository(trades)
    wrap_repo = FakeWrapRepository()
    unit_of_work = FakeUnitOfWork(
        portfolio_id, trade_repo, FakeAssetRepository(asset), wrap_repo
    )
    service = EoyWrapService(
        lambda: unit_of_work,
        FakeBenchmarkGateway(),
        today=lambda: date(2026, 12, 31),
    )

    created = await service.create(uuid4(), 2026, "^GSPC", "USD")

    assert created["snapshot"]["best_trade"] == {
        "ticker": "ACME",
        "date": "2026-02-01",
        "pnl": 15.0,
    }


@pytest.mark.asyncio
async def test_sell_fee_is_not_treated_as_cash_withdrawal():
    portfolio_id = uuid4()
    asset = Asset(
        id=uuid4(),
        ticker="ACME",
        name="Acme Inc.",
        asset_class=AssetClass.STOCK,
        currency=Currency.USD,
    )
    trades = [
        Trade(
            id=uuid4(),
            portfolio_id=portfolio_id,
            asset_id=asset.id,
            ticker="ACME",
            trade_type=TradeType.SELL,
            trade_date=datetime(2026, 12, 31),
            quantity=5 * QUANTITY_SCALE,
            price=2000,
            fees=1000,
            trade_currency=Currency.USD,
        ),
        Trade(
            id=uuid4(),
            portfolio_id=portfolio_id,
            asset_id=asset.id,
            ticker="ACME",
            trade_type=TradeType.BUY,
            trade_date=datetime(2025, 5, 1),
            quantity=10 * QUANTITY_SCALE,
            price=2000,
            trade_currency=Currency.USD,
        ),
    ]
    trade_repo = FakeTradeRepository(trades)
    asset_repo = FakeAssetRepository(asset)
    unit_of_work = FakeUnitOfWork(
        portfolio_id, trade_repo, asset_repo, FakeWrapRepository()
    )
    def sell_fee_interactor(
        currency: Currency, user_id: UUID | None = None
    ) -> SellFeeAnalyticsInteractor:
        return SellFeeAnalyticsInteractor(
            trade_repo, asset_repo
        )

    unit_of_work.analytics_interactor = sell_fee_interactor
    service = EoyWrapService(
        lambda: unit_of_work,
        FakeBenchmarkGateway(),
        today=lambda: date(2026, 12, 31),
    )

    created = await service.create(uuid4(), 2026, "^GSPC", "USD")

    assert created["snapshot"]["returns"]["portfolio_pct"] == -5.0
