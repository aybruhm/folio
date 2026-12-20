import logging
import warnings
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from adapters.inbound.http import (
    asset_routes,
    auth_routes,
    benchmark_fx_routes,
    custom_market_data_routes,
    eoy_wrap_routes,
    goal_routes,
    portfolio_routes,
    trade_routes,
)
from infrastructure.config import settings

logger = logging.getLogger(__name__)

# yfinance still passes inplace=True to pandas, which pandas 3.1 deprecates and
# warns about on every fetch. Silence it for yfinance only, so deprecations in
# our own code still show.
try:
    from pandas.errors import Pandas4Warning

    warnings.filterwarnings("ignore", category=Pandas4Warning, module=r"yfinance\b")
except ImportError:  # pandas < 3.1 has no Pandas4Warning
    pass


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting Folio API...")
    # Pre-warm Valkey connection (lazy-init on first use, but explicit here)
    try:
        from infrastructure.cache.valkey_client import get_valkey_client

        get_valkey_client()
        logger.info("Valkey cache client initialised")
    except Exception as exc:
        logger.error(f"Valkey cache client initialisation failed (non-fatal): {exc}")

    # Start the background scheduler for cache warming and EOD jobs
    try:
        from infrastructure.scheduler.jobs import init_scheduler

        await init_scheduler()
    except Exception as exc:
        logger.error(f"Scheduler initialisation failed (non-fatal): {exc}")

    try:
        yield
    finally:
        from infrastructure.scheduler.jobs import shutdown_scheduler

        await shutdown_scheduler()

        from infrastructure.market_data.ngnmarket_adapter import NgnMarketAdapter
        from infrastructure.cache.valkey_client import close_valkey_client

        await NgnMarketAdapter.close_shared_session()
        await close_valkey_client()
        logger.info("Shutting down Folio API...")


app = FastAPI(
    title="Folio API",
    description="Self-hosted investment tracking platform",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.ALLOWED_ORIGINS.split(","),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
async def health_check():
    return {"status": "healthy"}


v1_router = APIRouter(prefix="/api/v1")

v1_router.include_router(auth_routes.router)
v1_router.include_router(portfolio_routes.router)
v1_router.include_router(trade_routes.router)
v1_router.include_router(goal_routes.router)
v1_router.include_router(asset_routes.router)
v1_router.include_router(benchmark_fx_routes.router_benchmarks)
v1_router.include_router(benchmark_fx_routes.router_fx)
v1_router.include_router(custom_market_data_routes.router)
v1_router.include_router(eoy_wrap_routes.router)
v1_router.include_router(eoy_wrap_routes.public_router)

app.include_router(v1_router)

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
