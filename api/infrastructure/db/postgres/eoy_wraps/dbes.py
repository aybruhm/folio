from datetime import datetime
from uuid import uuid4

from sqlalchemy import JSON, Column, DateTime, ForeignKey, Index, Integer, String
from sqlalchemy.dialects.postgresql import UUID

from infrastructure.db.postgres.base import Base


class EoyWrapModel(Base):
    __tablename__ = "eoy_wraps"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    token_digest = Column(String(64), nullable=False, unique=True)
    year = Column(Integer, nullable=False)
    snapshot = Column(JSON, nullable=False)
    created_at = Column(DateTime, nullable=False, default=datetime.now)
    revoked_at = Column(DateTime, nullable=True)

    __table_args__ = (
        Index("ix_eoy_wraps_user_id", "user_id"),
        Index("ix_eoy_wraps_user_year", "user_id", "year"),
    )
