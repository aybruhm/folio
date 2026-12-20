from uuid import UUID

from fastapi import Depends, HTTPException, Request, status
from jose import JWTError
from sqlalchemy.ext.asyncio import AsyncSession

from application.analytics.portfolio_analytics_service import PortfolioAnalyticsService
from application.assets.asset_service import AssetService
from application.auth.services import AuthService
from application.eoy_wrap_service import EoyWrapService
from application.goals.goal_service import GoalService
from application.market_data.benchmark_fx_service import BenchmarkFxService
from application.market_data.custom_market_data_service import (
    CustomMarketDataService,
)
from application.portfolio.portfolio_service import PortfolioService
from application.trades.csv_import_service import CsvImportService
from application.trades.trade_service import TradeService
from domain.entities.models import User
from infrastructure.composition import (
    asset_service,
    auth_service,
    benchmark_fx_service,
    custom_market_data_service,
    csv_import_service,
    eoy_wrap_service,
    goal_service,
    portfolio_analytics_service,
    portfolio_service,
    trade_service,
)
from infrastructure.db.postgres.engine import get_session
from infrastructure.db.postgres.users.dao import UserRepository
from infrastructure.market_data.benchmark_cache import BenchmarkCache
from infrastructure.security.jwt import decode_access_token


def get_auth_service() -> AuthService:
    return auth_service


def get_portfolio_service() -> PortfolioService:
    return portfolio_service


def get_trade_service() -> TradeService:
    return trade_service


def get_csv_import_service() -> CsvImportService:
    return csv_import_service


def get_goal_service() -> GoalService:
    return goal_service


def get_portfolio_analytics_service() -> PortfolioAnalyticsService:
    return portfolio_analytics_service


def get_benchmark_fx_service() -> BenchmarkFxService:
    return benchmark_fx_service


def get_custom_market_data_service() -> CustomMarketDataService:
    return custom_market_data_service


def get_asset_service() -> AssetService:
    return asset_service


def get_eoy_wrap_service() -> EoyWrapService:
    return eoy_wrap_service


async def get_current_user(
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> User:
    token = request.cookies.get("access_token")
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated"
        )

    try:
        payload = decode_access_token(token)
        user_id = UUID(payload["sub"])
    except (JWTError, KeyError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated"
        )

    user = await UserRepository(session).get_by_id(user_id)
    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated"
        )

    return user


async def get_optional_current_user(
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> User | None:
    try:
        return await get_current_user(request, session)
    except HTTPException as error:
        if error.status_code == status.HTTP_401_UNAUTHORIZED:
            return None
        raise


async def invalidate_benchmark_cache():
    """Drop cached benchmark comparisons once a route that changes trades or
    portfolios has run, so the next comparison reflects the change."""
    try:
        yield
    finally:
        await BenchmarkCache().invalidate()
