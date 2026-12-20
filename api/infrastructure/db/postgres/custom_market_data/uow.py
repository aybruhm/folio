from infrastructure.db.postgres.custom_market_data.dao import (
    CustomMarketDataConfigRepository,
)
from infrastructure.db.postgres.engine import async_session


class CustomMarketDataUnitOfWork:
    async def __aenter__(self):
        self.session = async_session()
        self.repository = CustomMarketDataConfigRepository(self.session)
        return self

    async def __aexit__(self, exc_type, exc_value, traceback):
        try:
            if exc_type:
                await self.session.rollback()
            else:
                await self.session.commit()
        finally:
            await self.session.close()
