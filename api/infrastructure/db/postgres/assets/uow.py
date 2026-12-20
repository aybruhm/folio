from infrastructure.db.postgres.assets.dao import AssetRepository
from infrastructure.db.postgres.engine import async_session
from infrastructure.db.postgres.custom_market_data.dao import (
    CustomMarketDataConfigRepository,
)


class AssetUnitOfWork:
    async def __aenter__(self):
        self.session = async_session()
        self.repository = AssetRepository(self.session)
        self.custom_market_data_repository = CustomMarketDataConfigRepository(
            self.session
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
