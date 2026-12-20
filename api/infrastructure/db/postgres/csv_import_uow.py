from application.trades.csv_import_interactor import CsvImportInteractor
from infrastructure.db.postgres.engine import async_session
from infrastructure.db.postgres.assets.dao import AssetRepository
from infrastructure.db.postgres.trades.dao import TradeRepository
from infrastructure.market_data.csv_import_gateway import CsvImportMarketDataGateway
from infrastructure.db.postgres.portfolios.dao import PortfolioRepository
from infrastructure.db.postgres.custom_market_data.dao import (
    CustomMarketDataConfigRepository,
)


class CsvImportUnitOfWork:
    async def __aenter__(self):
        self.session = async_session()
        self.interactor = CsvImportInteractor(
            TradeRepository(self.session),
            AssetRepository(self.session),
            CsvImportMarketDataGateway(CustomMarketDataConfigRepository(self.session)),
            portfolio_repo=PortfolioRepository(self.session),
        )
        return self

    async def __aexit__(self, exc_type, exc_value, traceback):
        try:
            if exc_type:
                await self.session.rollback()
            else:
                await self.session.commit()
        finally:
            await self.session.close()
