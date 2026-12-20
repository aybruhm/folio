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
from infrastructure.db.postgres.assets.uow import AssetUnitOfWork
from infrastructure.db.postgres.auth_uow import AuthUnitOfWork
from infrastructure.db.postgres.csv_import_uow import CsvImportUnitOfWork
from infrastructure.db.postgres.custom_market_data.uow import (
    CustomMarketDataUnitOfWork,
)
from infrastructure.db.postgres.eoy_wraps.uow import EoyWrapUnitOfWork
from infrastructure.db.postgres.goal_uow import GoalUnitOfWork
from infrastructure.db.postgres.portfolio_analytics_uow import (
    PortfolioAnalyticsUnitOfWork,
)
from infrastructure.db.postgres.portfolio_uow import PortfolioUnitOfWork
from infrastructure.db.postgres.trade_uow import TradeUnitOfWork
from infrastructure.market_data.asset_gateway import AssetGateway
from infrastructure.market_data.benchmark_fx_gateway import BenchmarkFxGateway
from infrastructure.market_data.benchmark_gateway import BenchmarkGateway
from infrastructure.market_data.price_cache import PriceCache

auth_service = AuthService(AuthUnitOfWork)
portfolio_service = PortfolioService(PortfolioUnitOfWork)
trade_service = TradeService(TradeUnitOfWork, PriceCache())
csv_import_service = CsvImportService(CsvImportUnitOfWork)
goal_service = GoalService(GoalUnitOfWork)
portfolio_analytics_service = PortfolioAnalyticsService(
    PortfolioAnalyticsUnitOfWork, BenchmarkGateway()
)
benchmark_fx_service = BenchmarkFxService(BenchmarkFxGateway().adapter)
custom_market_data_service = CustomMarketDataService(CustomMarketDataUnitOfWork)
asset_service = AssetService(AssetUnitOfWork, AssetGateway())
eoy_wrap_service = EoyWrapService(EoyWrapUnitOfWork, BenchmarkGateway())
