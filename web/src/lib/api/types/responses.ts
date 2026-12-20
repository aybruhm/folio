import type { Portfolio, Trade, Goal, Asset, Benchmark } from "./common";
import type { BenchmarkProvider } from "./requests";

export type ListPortfoliosResponse = Portfolio[];

export type GetPortfolioResponse = Portfolio;

export type CreatePortfolioResponse = Portfolio;

export type UpdatePortfolioResponse = Portfolio;

export interface ListTradesResponse {
    data: Trade[];
    total: number;
    skip: number;
    limit: number;
}

export type GetTradeResponse = Trade;

export type CreateTradeResponse = Trade;

export type UpdateTradeResponse = Trade;

export type ListGoalsResponse = Goal[];

export type GetGoalResponse = Goal;

export type CreateGoalResponse = Goal;

export type UpdateGoalResponse = Goal;

export interface GetHoldingsResponse {
    data: Array<{
        ticker: string;
        name: string;
        quantity: number;
        avg_price: number;
        current_price: number;
        total_value: number;
        gain_loss: number;
        gain_loss_percent: number;
    }>;
    currency: string;
    total_value: number;
}

export interface GetPortfolioAnalyticsResponse {
    portfolio_id: string;
    total_invested: number;
    current_value: number;
    total_gain_loss: number;
    total_gain_loss_percent: number;
    twr: string;
    mwr: string;
    allocation: { label: string; value: number }[];
    top_holdings: { ticker: string; name?: string; value: number; percent: number }[];
    performance_history: { name: string; value: number }[];
    contribution_history: { name: string; value: number }[];
    sector_breakdown: { label: string; value: number }[];
    timeframe: string;
}

export type ListPortfolioAnalyticsResponse = GetPortfolioAnalyticsResponse[];

// All active portfolios merged server-side, converted to `currency`.
export interface AnalyticsSummaryResponse
    extends Omit<GetPortfolioAnalyticsResponse, "portfolio_id"> {
    currency: string;
    portfolio_count: number;
    // Left out because their FX rate was unavailable.
    excluded_portfolio_ids: string[];
}

export interface GetPerformanceResponse {
    twr: string;
    mwr: string;
    start_date: string;
    end_date: string;
}

export type GetAllocationResponse = Array<{
    name: string;
    value: string;
    weight_percent: string;
}>;

export interface SearchAssetsResponse {
    data: Asset[];
}

export interface GetPriceHistoryResponse {
    ticker: string;
    current_price?: string | number | null;
    current_price_date?: string | null;
    data: Array<{
        date: string;
        close: string | number;
    }>;
}

export interface BulkCreateTradeResponse {
    created: number;
    trades: Trade[];
}

export interface BulkUpdateMarketDataProviderResponse {
    updated: number;
}

export interface BulkTradeRowError {
    index: number;
    message: string;
}

export interface GetBatchPriceHistoryResponse {
    results: GetPriceHistoryResponse[];
}

export interface ValidateTickerResponse {
    ticker: string;
    provider: "yfinance" | "tiingo" | "ngnmarket" | "tradingview";
    supported: boolean;
}

// A suggested benchmark from GET /benchmarks/.
export interface BenchmarkOption {
    ticker: string;
    name: string;
    category: string;
    provider: BenchmarkProvider;
}

export type ListBenchmarksResponse = BenchmarkOption[];

// GET /portfolios/analytics/benchmark. Returns are percent; series values are
// cumulative percent since start_date, so both lines begin at 0.
export interface BenchmarkComparisonResponse {
    // When the API computed this (ISO, UTC). Results are cached for 35 minutes.
    generated_at: string;
    period: string;
    currency: string;
    requested_start: string;
    start_date: string;
    end_date: string;
    // What moved start_date later than requested_start, if anything.
    limited_by: "portfolio" | "benchmark" | null;
    portfolio_count: number;
    excluded_portfolio_ids: string[];
    portfolio: { return_pct: number; annualized_pct: number | null };
    benchmark: {
        ticker: string;
        provider: BenchmarkProvider;
        name: string;
        quote_currency: string | null;
        // False when its currency could not be converted to `currency`.
        converted: boolean;
        return_pct: number;
        annualized_pct: number | null;
    };
    // Percentage points: portfolio minus benchmark.
    excess_return_pct: number;
    series: { date: string; portfolio: number; benchmark: number }[];
}

export interface EoyWrapSnapshot {
    year: number;
    start_date: string;
    end_date: string;
    year_complete: boolean;
    currency: string;
    returns: {
        portfolio_pct: number;
        benchmark_pct: number;
        excess_pct: number;
    };
    benchmark: {
        ticker: string;
        name: string;
        return_pct: number;
    };
    mvp: {
        ticker: string;
        name: string;
        contribution: number;
    } | null;
    best_trade: {
        ticker: string;
        date: string;
        pnl: number;
    } | null;
    worst_trade: {
        ticker: string;
        date: string;
        pnl: number;
    } | null;
    dividends: { ticker: string; amount: number }[];
    interest?: { ticker: string; amount: number }[];
    investor_kind: {
        kind: string;
        label: string;
        description: string;
    };
}

export interface CreateEoyWrapResponse {
    id: string;
    token: string;
    year: number;
    created_at: string;
    snapshot: EoyWrapSnapshot;
}

export interface EoyWrapRecord {
    id: string;
    year: number;
    created_at: string;
    revoked: boolean;
    benchmark: string;
    currency: string;
}

export interface AddBenchmarkResponse {
    data: Benchmark;
}

export interface ValidateCsvResponse {
    valid_count: number;
    error_count: number;
    errors: Array<{ row: number; error: string }>;
    sample_valid_rows: Record<string, unknown>[];
}

export interface ConfirmImportResponse {
    import_batch_id: string;
    imported_count: number;
    rejected_count: number;
    rejection_details: Array<{ row: number; error: string }>;
}

export interface GetProjectionResponse {
    goal_id: string;
    projected_value: number;
    on_track: boolean;
    shortfall: number | null;
    projected_date: string;
}

export interface GetFxRatesResponse {
    rates: Record<string, number>;
    base_currency: string;
    timestamp: string;
}
