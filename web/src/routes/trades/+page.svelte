<script lang="ts">
    import Card from "#lib/components/Card.svelte";
    import Skeleton from "#lib/components/Skeleton.svelte";
    import TradeTable from "#lib/components/TradeTable.svelte";
    import Button from "#lib/components/Button.svelte";
    import Modal from "#lib/components/Modal.svelte";
    import TradeForm from "#lib/components/TradeForm.svelte";
    import Select from "#lib/components/Select.svelte";
    import Input from "#lib/components/Input.svelte";
    import SearchPagination from "#lib/components/SearchPagination.svelte";
    import Amount from "#lib/components/Amount.svelte";
    import BulkTradeForm from "#lib/components/BulkTradeForm.svelte";
    import {
        newBulkRow,
        rowToPendingInput,
        rowsFromPending,
        toBulkPayload,
        type BulkRow,
    } from "#lib/utils/bulkTrades.js";
    import type { BulkTradeRowError } from "#lib/api/types/index.js";
    import { formatCurrency, formatDateTime, formatQuantity } from "#lib/utils/format.js";
    import {
        pendingTrades,
        refreshPendingTrades,
        removePendingTrade,
        updatePendingTrade,
        type PendingTrade,
    } from "#lib/stores/pendingTrades.js";
    import { currentPortfolio, portfolios } from "#lib/stores/index.js";
    import { api } from "#lib/api/client.js";
    import { TradeController, PortfolioController } from "#lib/api/controllers/index.js";
    import type {
        CreateTradeRequest,
        MarketDataProvider,
        Trade,
    } from "#lib/api/types/index.js";
    import {
        invalidateAllHoldings,
        invalidateAllAnalytics,
        invalidateBatchPriceHistory,
        invalidatePortfolioHoldings,
        setCachedAnalytics,
    } from "#lib/cache/index.js";
    import { cacheRefreshCounter } from "#lib/stores/cacheRefresh.js";
    import { onMount } from "svelte";
    import { page } from "$app/state";

    let loading = true;
    let trades: Trade[] = [];
    let showNewModal = false;
    let showEditModal = false;
    let showBulkDeleteModal = false;
    let showBulkProviderModal = false;
    let editingTrade: any = null;
    let tradeTypeFilter = "all";
    let searchTerm = "";
    // Inclusive trade-date range as YYYY-MM-DD; empty means unbounded.
    let startDate = "";
    let endDate = "";
    let currentPage = 1;
    let pageSize = 25;
    let totalTrades = 0;
    let serverTotalTrades = 0;
    let tradeController: TradeController;
    let portfolioController: PortfolioController;
    let selectedTradeIds = new Set<string>();
    let tradeFormLoading = false;
    let bulkProvider: MarketDataProvider | "" = "";
    let bulkProviderLoading = false;
    let bulkProviderError = "";
    let bulkProviderNotice = "";
    // ?new=true opens the new-trade modal once a portfolio is selected; the
    // selection may still be loading on a fresh page load.
    let pendingNewTrade = false;

    const tradeTypeOptions = [
        { label: "All Types", value: "all" },
        { label: "Buy", value: "buy" },
        { label: "Sell", value: "sell" },
        { label: "Dividend", value: "dividend" },
        { label: "Interest", value: "interest" },
        { label: "Fee", value: "fee" },
    ];

    const marketDataProviderOptions = [
        { label: "Yahoo Finance", value: "yfinance" },
        { label: "Tiingo", value: "tiingo" },
        { label: "NGNMarket", value: "ngnmarket" },
        { label: "NGXPulse", value: "ngxpulse" },
        { label: "TradingView", value: "tradingview" },
        { label: "Custom market data", value: "custom" },
    ];

    let lastLoadKey = "";
    let loadInProgress = false;
    let lastSearchTerm = "";
    let lastTradeTypeFilter = tradeTypeFilter;
    let lastStartDate = startDate;
    let lastEndDate = endDate;
    let lastPageSize = pageSize;
    let lastPage = currentPage;
    let lastPortfolioKey = "";

    onMount(async () => {
        tradeController = new TradeController(api.getInstance());
        portfolioController = new PortfolioController(api.getInstance());
        // Load portfolios if not already loaded
        if ($portfolios.length === 0) {
            try {
                const data = await portfolioController.listPortfolios();
                portfolios.set((data || []) as any);
            } catch (e) {
                console.error("Failed to load portfolios:", e);
            }
        }
        pendingNewTrade = page.url.searchParams.get("new") === "true";
    });

    $: if (pendingNewTrade && $currentPortfolio?.id) {
        pendingNewTrade = false;
        showNewModal = true;
    }

    $: isAggregated = !$currentPortfolio?.id;

    // Trades saved when the session expired mid-submit, for the selected portfolio.
    $: void refreshPendingTrades($currentPortfolio?.id);

    // Add several trades at once, or review every pending trade as one batch.
    let showBulkModal = false;
    let bulkFromPending = false;
    let bulkRows: BulkRow[] = [];
    let bulkServerErrors: BulkTradeRowError[] = [];
    let bulkFormError = "";

    function openBulk(fromPending = false) {
        bulkFromPending = fromPending;
        bulkServerErrors = [];
        bulkFormError = "";
        bulkRows = fromPending
            ? rowsFromPending($pendingTrades)
            : [newBulkRow(), newBulkRow(), newBulkRow()];
        showBulkModal = true;
    }

    async function submitBulk(rows: BulkRow[]) {
        const portfolioId = $currentPortfolio?.id;
        if (!portfolioId) return;
        tradeFormLoading = true;
        bulkServerErrors = [];
        bulkFormError = "";
        try {
            // Keep edits to pending rows first: if the session is gone by now,
            // the interceptor saves the batch again and they come back as edited.
            for (const row of rows) {
                if (row.pendingId) {
                    await updatePendingTrade(
                        row.pendingId,
                        rowToPendingInput(portfolioId, row),
                    );
                }
            }
            await tradeController.createTrades(toBulkPayload(portfolioId, rows));
            for (const row of rows) {
                if (row.pendingId) await removePendingTrade(row.pendingId);
            }
            await refreshPendingTrades(portfolioId);
            await invalidatePortfolioCache(portfolioId);
            showBulkModal = false;
            await loadTrades();
        } catch (e: any) {
            console.error("Failed to create trades:", e);
            if (e?.code === "bulk_trade_invalid" && Array.isArray(e?.details?.errors)) {
                bulkServerErrors = e.details.errors;
            }
            bulkFormError =
                e instanceof Error && e.message
                    ? e.message
                    : "Couldn't save these trades. Nothing was saved.";
        } finally {
            tradeFormLoading = false;
        }
    }

    // The pending trade open in the review modal; `any` like editingTrade, because
    // TradeForm types market_data_provider as a union.
    let reviewingPending: any = null;
    let pendingError = "";

    function reviewPending(t: PendingTrade) {
        pendingError = "";
        reviewingPending = { ...t };
    }

    async function discardPending(t: PendingTrade) {
        if (!confirm(`Discard the pending ${t.ticker.toUpperCase()} trade? This cannot be undone.`))
            return;
        await removePendingTrade(t.id);
        await refreshPendingTrades($currentPortfolio?.id);
    }

    async function submitPending(trade: any) {
        if (!reviewingPending) return;
        const { id, portfolio_id } = reviewingPending;
        tradeFormLoading = true;
        pendingError = "";
        try {
            // Keep the user's edits in the store first: if this submit also fails
            // because the session is gone, they come back to the edited version.
            await updatePendingTrade(id, {
                portfolio_id,
                ticker: trade.ticker,
                trade_type: trade.trade_type,
                trade_date: trade.trade_date,
                quantity: String(trade.quantity),
                price: String(trade.price),
                trade_currency: trade.trade_currency,
                fees: String(trade.fees ?? "0"),
                asset_class: trade.asset_class || "",
                market_data_provider: trade.market_data_provider || "yfinance",
            });
            await tradeController.createTrade({
                portfolio_id,
                ticker: trade.ticker,
                trade_type: trade.trade_type,
                trade_date: trade.trade_date,
                quantity: parseFloat(trade.quantity),
                price: parseFloat(trade.price),
                trade_currency: trade.trade_currency,
                fees: parseFloat(trade.fees) || 0,
                asset_class: trade.asset_class || undefined,
                market_data_provider: trade.market_data_provider || "yfinance",
            });
            await removePendingTrade(id);
            await refreshPendingTrades($currentPortfolio?.id);
            await invalidatePortfolioCache(portfolio_id);
            reviewingPending = null;
            await loadTrades();
        } catch (e) {
            console.error("Failed to submit pending trade:", e);
            pendingError =
                e instanceof Error && e.message
                    ? e.message
                    : "Couldn't submit this trade. It is still saved here.";
        } finally {
            tradeFormLoading = false;
        }
    }

    $: if (
        searchTerm !== lastSearchTerm ||
        tradeTypeFilter !== lastTradeTypeFilter ||
        startDate !== lastStartDate ||
        endDate !== lastEndDate
    ) {
        lastSearchTerm = searchTerm;
        lastTradeTypeFilter = tradeTypeFilter;
        lastStartDate = startDate;
        lastEndDate = endDate;
        currentPage = 1;
        selectedTradeIds = new Set();
    }

    $: dateRangeError = startDate && endDate && startDate > endDate ? "End date must be on or after the start date" : "";
    $: hasActiveFilters = Boolean(searchTerm) || tradeTypeFilter !== "all" || Boolean(startDate) || Boolean(endDate);

    $: if (pageSize !== lastPageSize) {
        lastPageSize = pageSize;
        currentPage = 1;
    }

    $: if (currentPage !== lastPage) {
        lastPage = currentPage;
        selectedTradeIds = new Set();
    }

    $: {
        const portfolioKey = $currentPortfolio?.id || "all";
        if (portfolioKey !== lastPortfolioKey) {
            lastPortfolioKey = portfolioKey;
            currentPage = 1;
            selectedTradeIds = new Set();
        }
    }

    $: loadKey = tradeController
        ? `${$cacheRefreshCounter}:${$currentPortfolio?.id || "all"}:${$portfolios.map((p) => p.id).join(",")}:${tradeTypeFilter}:${searchTerm}:${startDate}:${endDate}:${currentPage}:${pageSize}`
        : "";

    $: if (loadKey && loadKey !== lastLoadKey) {
        lastLoadKey = loadKey;
        void loadTrades();
    }

    async function loadTrades() {
        if (loadInProgress) return;
        loadInProgress = true;
        try {
            loading = true;
            let allTrades: Trade[] = [];

            if (isAggregated) {
                // Load trades from all portfolios
                for (const p of $portfolios) {
                    try {
                        const response = await tradeController.listTrades({
                            portfolio_id: p.id,
                            limit: 500,
                            skip: 0,
                            ticker: searchTerm ? searchTerm : undefined,
                            trade_type:
                                tradeTypeFilter === "all"
                                    ? undefined
                                    : tradeTypeFilter,
                            start_date: startDate || undefined,
                            end_date: endDate || undefined,
                        });

                        allTrades = [...allTrades, ...response.data as Trade[] || []];
                    } catch(e) {
                        console.error(`Failed to load trades for portfolio ${p.id}:`, e);
                    }
                }
                allTrades.sort((a, b) => {
                    const aTime = new Date(a.trade_date).getTime();
                    const bTime = new Date(b.trade_date).getTime();
                    return bTime - aTime;
                });
                trades = allTrades;
                serverTotalTrades = allTrades.length;
            } else {
                // Load trades for current portfolio (server-side paging)
                const response = await tradeController.listTrades({
                    portfolio_id: $currentPortfolio.id,
                    limit: pageSize,
                    skip: (currentPage - 1) * pageSize,
                    ticker: searchTerm ? searchTerm : undefined,
                    trade_type:
                        tradeTypeFilter === "all" ? undefined : tradeTypeFilter,
                    start_date: startDate || undefined,
                    end_date: endDate || undefined,
                });
                trades = response.data as Trade[] || [];
                serverTotalTrades = response.total || 0;
            }
        } catch (e) {
            console.error("Failed to load trades:", e);
        } finally {
            loading = false;
            loadInProgress = false;
        }
    }

    async function invalidatePortfolioCache(portfolioId: string) {
        await invalidateAllAnalytics();
        await invalidatePortfolioHoldings(portfolioId);
        // Warm 1y analytics in the background so next navigation is instant
        portfolioController.getPortfolioAnalytics({
            portfolio_id: portfolioId,
            timeframe: "1y",
        }).then((fresh) => {
            setCachedAnalytics(portfolioId, "1y", fresh);
        }).catch(() => { /* non-critical */ });
    }

    async function handleCreateTrade(trade: any) {
        tradeFormLoading = true;
        try {
            const tradeRequest: CreateTradeRequest = {
                portfolio_id: $currentPortfolio.id,
                ticker: trade.ticker,
                trade_type: trade.trade_type,
                trade_date: trade.trade_date,
                quantity: parseFloat(trade.quantity),
                price: parseFloat(trade.price),
                trade_currency: trade.trade_currency,
                fees: parseFloat(trade.fees) || 0,
                asset_class: trade.asset_class || undefined,
                market_data_provider: trade.market_data_provider || "yfinance",
            };
            await tradeController.createTrade(tradeRequest);
            await invalidatePortfolioCache($currentPortfolio.id);
            await loadTrades();
            showNewModal = false;
        } catch (e) {
            console.error("Failed to create trade:", e);
        } finally {
            tradeFormLoading = false;
        }
    }

    function handleEditTrade(row: any) {
        editingTrade = {
            id: row.id,
            ticker: row.ticker,
            trade_type: row.trade_type,
            trade_date: row.trade_date.slice(0, 16),
            quantity: String(row.quantity),
            price: String(row.price),
            trade_currency: row.trade_currency,
            fees: String(row.fees ?? 0),
            asset_class: row.asset_class || "",
            market_data_provider: row.market_data_provider,
        };
        showEditModal = true;
    }

    async function handleUpdateTrade(trade: any) {
        tradeFormLoading = true;
        try {
            const tradeRequest: CreateTradeRequest = {
                portfolio_id: $currentPortfolio.id,
                ticker: trade.ticker,
                trade_type: trade.trade_type,
                trade_date: trade.trade_date,
                quantity: parseFloat(trade.quantity),
                price: parseFloat(trade.price),
                trade_currency: trade.trade_currency,
                fees: parseFloat(trade.fees) || 0,
                asset_class: trade.asset_class || undefined,
                market_data_provider: trade.market_data_provider || "yfinance",
            };
            await tradeController.updateTrade(editingTrade.id, tradeRequest);
            await invalidatePortfolioCache($currentPortfolio.id);
            await loadTrades();
            showEditModal = false;
            editingTrade = null;
        } catch (e) {
            console.error("Failed to update trade:", e);
        } finally {
            tradeFormLoading = false;
        }
    }

    async function handleDeleteTrade(tradeId: string) {
        if (!confirm("Delete this trade? This cannot be undone.")) return;
        try {
            await tradeController.deleteTrade(tradeId);
            await invalidatePortfolioCache($currentPortfolio.id);
            await loadTrades();
        } catch (e) {
            console.error("Failed to delete trade:", e);
        }
    }

    async function handleBulkDelete() {
        if (
            !confirm(
                `Delete ${selectedTradeIds.size} trade(s)? This cannot be undone.`,
            )
        )
            return;
        try {
            await tradeController.deleteBulkTrades(
                Array.from(selectedTradeIds),
            );
            selectedTradeIds = new Set();
            await invalidatePortfolioCache($currentPortfolio.id);
            await loadTrades();
            showBulkDeleteModal = false;
        } catch (e) {
            console.error("Failed to delete trades:", e);
        }
    }

    function openBulkProviderUpdate(): void {
        bulkProvider = "";
        bulkProviderError = "";
        bulkProviderNotice = "";
        showBulkProviderModal = true;
    }

    async function handleBulkProviderUpdate(): Promise<void> {
        const tradeIds = Array.from(selectedTradeIds);
        if (tradeIds.length === 0 || !bulkProvider) return;

        bulkProviderLoading = true;
        bulkProviderError = "";
        bulkProviderNotice = "";
        try {
            const result = await tradeController.updateBulkMarketDataProvider({
                trade_ids: tradeIds,
                market_data_provider: bulkProvider,
            });
            selectedTradeIds = new Set();
            await Promise.all([
                invalidateAllAnalytics(),
                invalidateAllHoldings(),
                invalidateBatchPriceHistory(),
            ]);
            bulkProviderNotice = `Updated the market-data provider for ${result.updated} trade${result.updated === 1 ? "" : "s"}.`;
            showBulkProviderModal = false;
            await loadTrades();
        } catch (error) {
            console.error("Failed to update trade market-data providers:", error);
            bulkProviderError =
                error instanceof Error && error.message
                    ? error.message
                    : "Couldn't update the selected trades.";
        } finally {
            bulkProviderLoading = false;
        }
    }

    $: filteredTrades = isAggregated
        ? trades.filter((t) => {
              const matchesType =
                  tradeTypeFilter === "all" || t.trade_type === tradeTypeFilter;
            const normalizedSearch = searchTerm.trim().toLowerCase();
            const matchesSearch = !normalizedSearch || String(t.ticker).toLowerCase().includes(normalizedSearch) || t.name && String(t.name).toLowerCase().includes(normalizedSearch);

            return matchesType && matchesSearch;
        })
        : trades;

    $: totalTrades = isAggregated ? filteredTrades.length : serverTotalTrades;

    $: pagedTrades = isAggregated
        ? filteredTrades.slice(
              (currentPage - 1) * pageSize,
              currentPage * pageSize,
          )
        : trades;
</script>

<svelte:head><title>Trades — Folio</title></svelte:head>

<div class="min-h-screen p-4 md:p-6">
    <div class="mx-auto max-w-6xl space-y-6">
        <!-- Header -->
        <div
            class="flex flex-col gap-4 sm:gap-6 sm:items-start sm:justify-between md:flex-row md:items-center"
        >
            <div class="space-y-2">
                <h1 class="font-serif text-3xl md:text-4xl text-foreground">
                    Trades
                </h1>
                <p class="text-xs md:text-sm text-muted-foreground">
                    {#if $currentPortfolio?.id}
                        Transaction history for {$currentPortfolio?.name}
                    {:else}
                        All trades (Aggregated)
                    {/if}
                </p>
            </div>
            <div class="flex gap-2 w-full sm:w-auto">
                <Button
                    variant="outline"
                    href="/trades/import"
                    class="flex-1 sm:flex-none {!$currentPortfolio?.id
                        ? 'opacity-50 cursor-not-allowed'
                        : ''}"
                    disabled={!$currentPortfolio?.id}
                >
                    <svg
                        class="mr-2 h-4 w-4"
                        fill="none"
                        stroke="currentColor"
                        viewBox="0 0 24 24"
                    >
                        <path
                            stroke-linecap="round"
                            stroke-linejoin="round"
                            stroke-width="2"
                            d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-8l-4-4m0 0L8 8m4-4v12"
                        ></path>
                    </svg>
                    Import CSV
                </Button>
                <Button
                    variant="outline"
                    on:click={() => openBulk()}
                    class="flex-1 sm:flex-none {!$currentPortfolio?.id ? 'opacity-50 cursor-not-allowed' : ''}"
                    disabled={!$currentPortfolio?.id}
                >
                    Add Multiple
                </Button>
                <Button
                    variant="default"
                    on:click={() => showNewModal = true}
                    class="flex-1 sm:flex-none {!$currentPortfolio?.id ? 'opacity-50 cursor-not-allowed' : ''}"
                    disabled={!$currentPortfolio?.id}
                >
                    <svg
                        class="mr-2 h-4 w-4"
                        fill="none"
                        stroke="currentColor"
                        viewBox="0 0 24 24"
                    >
                        <path
                            stroke-linecap="round"
                            stroke-linejoin="round"
                            stroke-width="2"
                            d="M12 4v16m8-8H4"
                        ></path>
                    </svg>
                    New Trade
                </Button>
            </div>
        </div>

        <!-- Pending trades: saved when the session expired during a submit -->
        {#if !isAggregated && $pendingTrades.length > 0}
            <Card
                title="Pending trades ({$pendingTrades.length})"
                subtitle="Saved on this device when your session expired. Review each one and submit it again, or discard it."
            >
                {#if $pendingTrades.length > 1}
                    <div class="mb-3 flex justify-end">
                        <Button
                            variant="outline"
                            size="sm"
                            on:click={() => openBulk(true)}
                            >Review all {$pendingTrades.length} together</Button
                        >
                    </div>
                {/if}
                <div class="divide-y divide-border">
                    {#each $pendingTrades as t (t.id)}
                        <div
                            class="flex flex-col gap-3 py-3 first:pt-0 last:pb-0 sm:flex-row sm:items-center sm:justify-between"
                        >
                            <div class="text-sm">
                                <span class="font-medium">{t.ticker.toUpperCase()}</span>
                                <span
                                    class="ml-2 text-xs uppercase text-muted-foreground"
                                    >{t.trade_type}</span
                                >
                                <p class="text-xs text-muted-foreground">
                                    {formatDateTime(t.trade_date)} ·
                                    <Amount value={formatQuantity(t.quantity)} /> ×
                                    <Amount
                                        value={formatCurrency(t.price, t.trade_currency)}
                                    />
                                </p>
                            </div>
                            <div class="flex gap-2">
                                <Button
                                    variant="default"
                                    size="sm"
                                    on:click={() => reviewPending(t)}
                                    >Review &amp; submit</Button
                                >
                                <Button
                                    variant="outline"
                                    size="sm"
                                    on:click={() => discardPending(t)}>Discard</Button
                                >
                            </div>
                        </div>
                    {/each}
                </div>
            </Card>
        {/if}

        <!-- Search + Filters -->
        <Card>
            <SearchPagination
                bind:search={searchTerm}
                searchLabel="Search by ticker or name"
                searchPlaceholder="e.g. AAPL or Apple"
                bind:page={currentPage}
                bind:pageSize
                total={totalTrades}
            >
                <svelte:fragment slot="filters">
                    <div class="min-w-[180px]">
                        <Select
                            label="Filter by type"
                            bind:value={tradeTypeFilter}
                            options={tradeTypeOptions}
                        />
                    </div>

                    <div class="min-w-[150px]"><Input label="From" type="date" bind:value={startDate} /></div>

                    <div class="min-w-[150px]">
                        <Input
                            label="To"
                            type="date"
                            bind:value={endDate}
                            error={dateRangeError}
                        />
                    </div>
                    {#if startDate || endDate}
                        <Button
                            variant="ghost"
                            class="h-10"
                            on:click={() => {
                                startDate = "";
                                endDate = "";
                            }}
                        >
                            Clear dates
                        </Button>
                    {/if}
                </svelte:fragment>
            </SearchPagination>
        </Card>

        <!-- Trades Table -->
        {#if loading}
            <Card>
                <div class="flex gap-4">
                    <Skeleton className="h-10 flex-1 rounded-md" />
                    <Skeleton className="h-10 w-40 rounded-md" />
                </div>
            </Card>
            <Card>
                <div class="space-y-3">
                    <div class="flex gap-4 border-b border-border pb-3">
                        {#each Array(6) as _}
                            <Skeleton className="h-4 flex-1" />
                        {/each}
                    </div>
                    {#each Array(8) as _}
                        <div class="flex gap-4">
                            {#each Array(6) as _}
                                <Skeleton className="h-4 flex-1" />
                            {/each}
                        </div>
                    {/each}
                </div>
            </Card>
        {:else if totalTrades === 0}
            <Card
                title="No trades"
                subtitle="Create your first trade to track investments"
            >
                <div class="py-8 text-center">
                    <p class="mb-4 text-muted-foreground">
                        {hasActiveFilters
                            ? "No trades match the current filters."
                            : "You don't have any trades yet."}
                    </p>
                    <Button
                        variant="default"
                        on:click={() => showNewModal = true}
                    >Create First Trade</Button>
                </div>
            </Card>
        {:else}
            <Card title="Trade History">
                {#if bulkProviderNotice}
                    <p class="mb-4 text-sm text-positive" role="status">
                        {bulkProviderNotice}
                    </p>
                {/if}
                {#if selectedTradeIds.size > 0}
                    <div
                        class="mb-4 flex items-center justify-between gap-4 bg-blue-50 dark:bg-blue-950 p-3 rounded border border-blue-200 dark:border-blue-800"
                    >
                        <span class="text-sm text-blue-900 dark:text-blue-100">
                            {selectedTradeIds.size} trade{selectedTradeIds.size !==
                            1
                                ? "s"
                                : ""} selected
                        </span>
                        <div class="flex flex-wrap justify-end gap-2">
                            <Button
                                variant="outline"
                                on:click={openBulkProviderUpdate}
                                class="text-sm"
                            >
                                Update Market Data
                            </Button>
                            <Button
                                variant="destructive"
                                on:click={() => showBulkDeleteModal = true}
                                class="text-sm"
                            >
                                Delete Selected
                            </Button>
                        </div>
                    </div>
                {/if}
                <div class="overflow-x-auto -mx-4 md:mx-0">
                    <TradeTable
                        trades={pagedTrades}
                        bind:selectedIds={selectedTradeIds}
                        onEdit={handleEditTrade}
                        onDelete={handleDeleteTrade}
                    />
                </div>
            </Card>
        {/if}
    </div>
</div>

<!-- New Trade Modal -->
<Modal
    open={showNewModal}
    title="Create Trade"
    onClose={() => showNewModal = false}
>
    <TradeForm
        isLoading={tradeFormLoading}
        onSubmit={handleCreateTrade}
        trade={{
            ticker: "",
            trade_type: "buy",
            trade_date: new Date().toISOString().slice(0, 16),
            quantity: "",
            price: "",
            trade_currency: "USD",
            fees: "0",
            market_data_provider: "yfinance",
        }}
    />
    <svelte:fragment slot="footer">
        <Button
            variant="outline"
            on:click={() => showNewModal = false}
        >Cancel</Button>
    </svelte:fragment>
</Modal>

<!-- Add Multiple Trades / Review All Pending -->
<Modal
    open={showBulkModal}
    size="xl"
    title={bulkFromPending ? "Review pending trades" : "Add multiple trades"}
    onClose={() => (showBulkModal = false)}
>
    <BulkTradeForm
        bind:rows={bulkRows}
        isLoading={tradeFormLoading}
        serverErrors={bulkServerErrors}
        formError={bulkFormError}
        onSubmit={submitBulk}
    />
    <svelte:fragment slot="footer">
        <Button variant="outline" on:click={() => (showBulkModal = false)}
            >Cancel</Button
        >
    </svelte:fragment>
</Modal>

<!-- Review Pending Trade Modal -->
{#if reviewingPending}
    <Modal
        open={true}
        title="Review pending trade"
        onClose={() => (reviewingPending = null)}
    >
        {#if pendingError}
            <p class="mb-3 text-sm text-destructive" role="alert">{pendingError}</p>
        {/if}
        <TradeForm
            isLoading={tradeFormLoading}
            onSubmit={submitPending}
            trade={reviewingPending}
        />
        <svelte:fragment slot="footer">
            <Button variant="outline" on:click={() => (reviewingPending = null)}
                >Cancel</Button
            >
        </svelte:fragment>
    </Modal>
{/if}

<!-- Edit Trade Modal -->
{#if editingTrade}
    <Modal
        open={showEditModal}
        title="Edit Trade"
        onClose={() => {
            showEditModal = false;
            editingTrade = null;
        }}
    >
        <TradeForm
            isLoading={tradeFormLoading}
            onSubmit={handleUpdateTrade}
            trade={editingTrade}
        />
        <svelte:fragment slot="footer">
            <Button
                variant="outline"
                on:click={() => {
                    showEditModal = false;
                    editingTrade = null;
                }}
            >
                Cancel
            </Button>
        </svelte:fragment>
    </Modal>
{/if}

<!-- Bulk Update Market-Data Provider Modal -->
<Modal
    open={showBulkProviderModal}
    title="Update Market-Data Provider"
    onClose={() => (showBulkProviderModal = false)}
>
    <div class="space-y-4">
        <p class="text-sm text-muted-foreground">
            Change the provider used for {selectedTradeIds.size} selected
            trade{selectedTradeIds.size === 1 ? "" : "s"}. Trade details will
            remain unchanged.
        </p>
        {#if bulkProviderError}
            <p class="text-sm text-destructive" role="alert">
                {bulkProviderError}
            </p>
        {/if}
        <Select
            label="Market-data provider"
            bind:value={bulkProvider}
            options={marketDataProviderOptions}
            placeholder="Choose a provider"
            required
            disabled={bulkProviderLoading}
        />
        {#if bulkProvider === "custom"}
            <p class="text-xs text-muted-foreground">
                Custom market data must be configured in
                <a class="underline underline-offset-2" href="/settings/market-data">
                    Settings
                </a>.
            </p>
        {/if}
    </div>
    <svelte:fragment slot="footer">
        <Button
            variant="outline"
            disabled={bulkProviderLoading}
            on:click={() => (showBulkProviderModal = false)}
        >
            Cancel
        </Button>
        <Button
            disabled={bulkProviderLoading || !bulkProvider}
            on:click={handleBulkProviderUpdate}
        >
            {bulkProviderLoading
                ? "Updating..."
                : `Update ${selectedTradeIds.size} Trade${selectedTradeIds.size === 1 ? "" : "s"}`}
        </Button>
    </svelte:fragment>
</Modal>

<!-- Bulk Delete Modal -->
<Modal
    open={showBulkDeleteModal}
    title="Delete Selected Trades"
    onClose={() => showBulkDeleteModal = false}
>
    <div class="space-y-4">
        <p class="text-muted-foreground">
            Are you sure you want to delete {selectedTradeIds.size} trade{selectedTradeIds.size !==
            1
                ? "s"
                : ""}? This cannot be undone.
        </p>
    </div>
    <svelte:fragment slot="footer">
        <Button
            variant="outline"
            on:click={() => showBulkDeleteModal = false}
        >Cancel</Button>

        <Button variant="destructive" on:click={handleBulkDelete}>Delete {selectedTradeIds.size} Trade{selectedTradeIds.size !== 1 ? "s" : ""}</Button>
    </svelte:fragment>
</Modal>
