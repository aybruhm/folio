from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from infrastructure.db.postgres.eoy_wraps.dbes import EoyWrapModel


class EoyWrapRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(
        self,
        user_id: UUID,
        year: int,
        token_digest: str,
        snapshot: dict,
    ) -> EoyWrapModel:
        model = EoyWrapModel(
            user_id=user_id,
            year=year,
            token_digest=token_digest,
            snapshot=snapshot,
        )
        self.session.add(model)
        await self.session.flush()
        return model

    async def get_public(self, token_digest: str) -> dict | None:
        result = await self.session.execute(
            select(EoyWrapModel.snapshot).where(
                EoyWrapModel.token_digest == token_digest,
                EoyWrapModel.revoked_at.is_(None),
            )
        )
        return result.scalar_one_or_none()

    async def list_by_user(self, user_id: UUID) -> list[dict]:
        result = await self.session.execute(
            select(EoyWrapModel)
            .where(EoyWrapModel.user_id == user_id)
            .order_by(EoyWrapModel.created_at.desc())
        )
        return [
            {
                "id": str(model.id),
                "year": model.year,
                "created_at": model.created_at.isoformat(),
                "revoked": model.revoked_at is not None,
                "benchmark": model.snapshot["benchmark"]["ticker"],
                "currency": model.snapshot["currency"],
            }
            for model in result.scalars().all()
        ]

    async def revoke(self, wrap_id: UUID, user_id: UUID) -> bool:
        result = await self.session.execute(
            select(EoyWrapModel).where(
                EoyWrapModel.id == wrap_id,
                EoyWrapModel.user_id == user_id,
            )
        )
        model = result.scalar_one_or_none()
        if model is None or model.revoked_at is not None:
            return False
        model.revoked_at = datetime.now()
        await self.session.flush()
        return True
