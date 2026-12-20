from datetime import datetime
from uuid import uuid4

from sqlalchemy import Column, DateTime, ForeignKey, JSON
from sqlalchemy.dialects.postgresql import UUID

from infrastructure.db.postgres.base import Base


class CustomMarketDataConfigModel(Base):
    __tablename__ = "custom_market_data_configs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    config = Column(JSON, nullable=False)
    updated_at = Column(DateTime, nullable=False, default=datetime.now)

