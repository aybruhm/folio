from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from infrastructure.db.postgres.custom_market_data.dbes import (
    CustomMarketDataConfigModel,
)


class CustomMarketDataConfigRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_by_user(self, user_id: UUID) -> dict | None:
        result = await self.session.execute(
            select(CustomMarketDataConfigModel).where(
                CustomMarketDataConfigModel.user_id == user_id
            )
        )
        model = result.scalar_one_or_none()
        return dict(model.config) if model else None

    async def save(self, user_id: UUID, config: dict) -> dict:
        result = await self.session.execute(
            select(CustomMarketDataConfigModel).where(
                CustomMarketDataConfigModel.user_id == user_id
            )
        )
        model = result.scalar_one_or_none()
        if model:
            model.config = config
            model.updated_at = datetime.now()
        else:
            model = CustomMarketDataConfigModel(user_id=user_id, config=config)
            self.session.add(model)
        await self.session.flush()
        return dict(model.config)

    async def delete(self, user_id: UUID) -> None:
        result = await self.session.execute(
            select(CustomMarketDataConfigModel).where(
                CustomMarketDataConfigModel.user_id == user_id
            )
        )
        model = result.scalar_one_or_none()
        if model:
            await self.session.delete(model)
            await self.session.flush()
