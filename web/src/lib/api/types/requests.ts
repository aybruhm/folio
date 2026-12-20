import type { Currency, TradeType } from "./common";

export interface CreatePortfolioRequest {
    name: string;
    base_currency: Currency;
    description?: string | null;
}

export interface UpdatePortfolioRequest {
    name?: string | null;
    description?: string | null;
}

export type MarketDataProvider =
    | "yfinance"
    | "tiingo"
    | "ngnmarket"
    | "ngxpulse"
    | "tradingview"
    | "custom";

export interface CustomMarketDataConfig {
    base_url: string;
    history_path: string;
    latest_path: string;
    symbols_path: string;
    history_symbol_param: string;
    latest_symbol_param: string;
    from_param: string;
    to_param: string;
    limit_param: string;
    offset_param: string;
    history_data_path: string;
    latest_data_path: string;
    symbols_data_path: string;
    history_symbol_field: string;
    history_date_field: string;
    history_price_field: string;
    latest_symbol_field: string;
    latest_date_field: string;
    latest_price_field: string;
    symbols_symbol_field: string;
    symbols_name_field: string;
    symbols_asset_type_field: string;
    page_size: number;
}

export interface CreateTradeRequest {
    portfolio_id: string;
    ticker: string;
    trade_type: TradeType;
    trade_date: string;
    quantity: number | string;
    price: number | string;
    trade_currency: Currency;
    fees?: number | string;
    notes?: string | null;
    asset_class?: string;
    market_data_provider?: MarketDataProvider;
}

// One row of a bulk create: a trade without its portfolio, which is shared.
export type BulkTradeRow = Omit<CreateTradeRequest, "portfolio_id">;

export interface BulkCreateTradeRequest {
    portfolio_id: string;
    trades: BulkTradeRow[];
}

export interface BulkUpdateMarketDataProviderRequest {
    trade_ids: string[];
    market_data_provider: MarketDataProvider;
}

export interface ListTradesQuery {
    portfolio_id: string;
    ticker?: string | null;
    trade_type?: string | null;
    start_date?: string | null;
    end_date?: string | null;
    skip?: number;
    limit?: number;
}

export interface CreateGoalRequest {
    name: string;
    target_net_worth: number | string;
    target_net_worth_currency: Currency;
    target_date: string;
    monthly_savings: number | string;
    monthly_savings_currency: Currency;
    expected_annual_return: number | string;
}

export interface ValidateCsvRequest {
    file: File;
    mapping: Record<string, unknown>;
    date_format: string;
}

export interface ConfirmImportRequest {
    file: File;
    mapping: Record<string, unknown>;
    portfolio_id: string;
    date_format: string;
    profile_name?: string | null;
}

export interface SearchAssetsQuery {
    q: string;
}

export interface GetPriceHistoryQuery {
    ticker: string;
    start_date?: string | null;
    end_date?: string | null;
}

export interface GetBatchPriceHistoryQuery {
    tickers: string[];
    start_date?: string | null;
    end_date?: string | null;
}

export interface GetHoldingsQuery {
    portfolio_id: string;
    in_currency?: string | null;
}

export interface GetPortfolioAnalyticsQuery {
    portfolio_id: string;
    timeframe?: string;
    in_currency?: string | null;
}

export interface GetPerformanceQuery {
    portfolio_id: string;
}

export interface GetAllocationQuery {
    portfolio_id: string;
    group_by?: string;
}

export interface AnalyticsSummaryQuery {
    timeframe?: string;
    in_currency?: string;
}

export interface ListPortfolioAnalyticsQuery {
    timeframe?: string;
    in_currency?: string;
    include_archived?: boolean;
}

export type BenchmarkPeriod = "ytd" | "3m" | "6m" | "1y" | "3y" | "5y" | "10y";

export type BenchmarkProvider = "yfinance" | "ngxpulse" | "ngnmarket";

export interface BenchmarkComparisonQuery {
    benchmark: string;
    period: BenchmarkPeriod;
    in_currency?: string;
    // Omit to compare all portfolios together.
    portfolio_id?: string | null;
    // Where the benchmark's prices come from. Omit for catalog tickers: the API knows.
    provider?: BenchmarkProvider | null;
}

export interface CreateEoyWrapRequest {
    year: number;
    benchmark: string;
    currency: string;
}

export interface AddBenchmarkQuery {
    ticker: string;
    name: string;
}

export interface GetFxRatesRequest {
    currencies: string[];
}
