from uuid import UUID

from application.analytics.analytics_interactor import AnalyticsInteractor
from application.portfolio.portfolio_interactor import PortfolioInteractor
from domain.value_objects.money import Currency
from infrastructure.db.postgres.assets.dao import AssetRepository
from infrastructure.db.postgres.engine import async_session
from infrastructure.db.postgres.eoy_wraps.dao import EoyWrapRepository
from infrastructure.db.postgres.portfolios.dao import PortfolioRepository
from infrastructure.db.postgres.prices.dao import (
    FxRateRepository,
    PriceHistoryRepository,
)
from infrastructure.db.postgres.trades.dao import TradeRepository
from infrastructure.market_data.analytics_gateway import AnalyticsMarketDataGateway
from infrastructure.db.postgres.custom_market_data.dao import (
    CustomMarketDataConfigRepository,
)


class EoyWrapUnitOfWork:
    async def __aenter__(self):
        self.session = async_session()
        self.portfolio_interactor = PortfolioInteractor(
            PortfolioRepository(self.session)
        )
        self.wrap_repo = EoyWrapRepository(self.session)
        return self

    def analytics_interactor(
        self, currency: Currency, user_id: UUID | None = None
    ) -> AnalyticsInteractor:
        return AnalyticsInteractor(
            TradeRepository(self.session),
            AssetRepository(self.session),
            PriceHistoryRepository(self.session),
            FxRateRepository(self.session),
            currency,
            AnalyticsMarketDataGateway(
                CustomMarketDataConfigRepository(self.session), user_id
            ),
        )

    async def __aexit__(self, exc_type, exc_value, traceback):
        try:
            if exc_type:
                await self.session.rollback()
            else:
                await self.session.commit()
        finally:
            await self.session.close()
