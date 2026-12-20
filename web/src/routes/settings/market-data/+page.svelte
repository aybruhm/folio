<script lang="ts">
    import { onMount } from "svelte";
    import Button from "#lib/components/Button.svelte";
    import { api } from "#lib/api/client.js";
    import { CustomMarketDataController } from "#lib/api/controllers/index.js";
    import type { CustomMarketDataConfig } from "#lib/api/types/requests";
    import { invalidateBatchPriceHistory } from "#lib/cache/index.js";
    import { triggerCacheRefresh } from "#lib/stores/cacheRefresh.js";

    const defaults: CustomMarketDataConfig = {
        base_url: "",
        history_path: "/api/v1/prices",
        latest_path: "/api/v1/latest",
        symbols_path: "/api/v1/symbols",
        history_symbol_param: "symbol",
        latest_symbol_param: "symbol",
        from_param: "from",
        to_param: "to",
        limit_param: "limit",
        offset_param: "offset",
        history_data_path: "data",
        latest_data_path: "data",
        symbols_data_path: "data",
        history_symbol_field: "symbol",
        history_date_field: "date",
        history_price_field: "close",
        latest_symbol_field: "symbol",
        latest_date_field: "date",
        latest_price_field: "close",
        symbols_symbol_field: "symbol",
        symbols_name_field: "name",
        symbols_asset_type_field: "asset_type",
        page_size: 10000,
    };

    let controller: CustomMarketDataController;
    let config = { ...defaults };
    let loading = true;
    let saving = false;
    let testing = false;
    let loadingSymbols = false;
    let notice = "";
    let error = "";
    let symbols: Array<{ symbol: string; name?: string; asset_type?: string }> = [];
    let symbolQuery = "";

    const endpointFields = [
        ["history_path", "Historical daily prices endpoint"],
        ["latest_path", "Latest prices endpoint"],
        ["symbols_path", "Symbols endpoint"],
    ] as const;
    const parameterFields = [
        ["history_symbol_param", "History symbol query parameter"],
        ["latest_symbol_param", "Latest-price symbol query parameter"],
        ["from_param", "Start date query parameter"],
        ["to_param", "End date query parameter"],
        ["limit_param", "Page-size query parameter"],
        ["offset_param", "Page-offset query parameter"],
        ["page_size", "Page size"],
    ] as const;
    const responseFields = [
        ["history_data_path", "Historical rows JSON path"],
        ["latest_data_path", "Latest rows JSON path"],
        ["symbols_data_path", "Symbol rows JSON path"],
        ["history_symbol_field", "History symbol field"],
        ["history_date_field", "History date field"],
        ["history_price_field", "History price field"],
        ["latest_symbol_field", "Latest-price symbol field"],
        ["latest_date_field", "Latest-price date field"],
        ["latest_price_field", "Latest-price value field"],
        ["symbols_symbol_field", "Symbols symbol field"],
        ["symbols_name_field", "Symbols name field"],
        ["symbols_asset_type_field", "Symbols asset-type field"],
    ] as const;

    onMount(async () => {
        controller = new CustomMarketDataController(api.getInstance());
        try {
            config = { ...defaults, ...(await controller.getConfig()) };
        } catch (cause) {
            error = "Could not load custom market-data settings.";
        } finally {
            loading = false;
        }
    });

    function errorMessage(cause: unknown): string {
        const detail = (cause as any)?.response?.data?.detail;
        return typeof detail === "string" ? detail : "The request failed.";
    }

    async function save() {
        saving = true;
        error = "";
        notice = "";
        try {
            config = { ...defaults, ...(await controller.saveConfig(config)) };
            await invalidateBatchPriceHistory();
            triggerCacheRefresh();
            notice = "Custom market-data settings saved.";
        } catch (cause) {
            error = errorMessage(cause);
        } finally {
            saving = false;
        }
    }

    async function testConnection() {
        testing = true;
        error = "";
        notice = "";
        symbols = [];
        try {
            const result = await controller.testConfig(config);
            notice = `Connected. Found ${result.symbols_count} symbols.`;
        } catch (cause) {
            error = errorMessage(cause);
        } finally {
            testing = false;
        }
    }

    async function loadSymbols() {
        loadingSymbols = true;
        error = "";
        try {
            symbols = await controller.listSymbols(symbolQuery);
        } catch (cause) {
            error = errorMessage(cause);
        } finally {
            loadingSymbols = false;
        }
    }

    async function remove() {
        if (!confirm("Remove your custom market-data configuration?")) return;
        error = "";
        notice = "";
        try {
            await controller.deleteConfig();
            config = { ...defaults };
            symbols = [];
            await invalidateBatchPriceHistory();
            triggerCacheRefresh();
            notice = "Custom market-data settings removed.";
        } catch (cause) {
            error = errorMessage(cause);
        }
    }
</script>

<svelte:head>
    <title>Custom Market Data | Folio</title>
</svelte:head>

<div class="mx-auto max-w-4xl space-y-6 p-6">
    <header>
        <h1 class="text-2xl font-semibold">Custom market data</h1>
        <p class="mt-2 text-sm text-muted-foreground">
            Connect a read-only market-data API for your own trades. Choose
            “Custom market data” in the trade form after saving these settings.
        </p>
    </header>

    {#if error}
        <p role="alert" class="rounded-lg border border-destructive/40 p-3 text-sm text-destructive">{error}</p>
    {/if}
    {#if notice}
        <p role="status" class="rounded-lg border border-border p-3 text-sm">{notice}</p>
    {/if}

    {#if loading}
        <p class="text-sm text-muted-foreground">Loading settings…</p>
    {:else}
        <form class="space-y-6" on:submit|preventDefault={save}>
            <section class="space-y-4 rounded-xl border border-border p-5">
                <h2 class="font-medium">Connection</h2>
                <label class="block space-y-1">
                    <span class="text-sm">Base URL</span>
                    <input
                        bind:value={config.base_url}
                        type="url"
                        required
                        placeholder="https://market-data.example.com"
                        class="w-full rounded-md border border-border bg-background px-3 py-2 text-sm"
                    />
                    <span class="text-xs text-muted-foreground">
                        The server must allow this origin in CUSTOM_MARKET_DATA_ALLOWED_ORIGINS.
                    </span>
                </label>
            </section>

            <section class="space-y-4 rounded-xl border border-border p-5">
                <h2 class="font-medium">Endpoints</h2>
                {#each endpointFields as [key, label]}
                    <label class="block space-y-1">
                        <span class="text-sm">{label}</span>
                        <input
                            bind:value={config[key]}
                            class="w-full rounded-md border border-border bg-background px-3 py-2 text-sm"
                        />
                    </label>
                {/each}
            </section>

            <section class="space-y-4 rounded-xl border border-border p-5">
                <h2 class="font-medium">Request parameters</h2>
                {#each parameterFields as [key, label]}
                    <label class="block space-y-1">
                        <span class="text-sm">{label}</span>
                        <input
                            bind:value={config[key]}
                            type={key === "page_size" ? "number" : "text"}
                            min={key === "page_size" ? 1 : undefined}
                            max={key === "page_size" ? 10000 : undefined}
                            class="w-full rounded-md border border-border bg-background px-3 py-2 text-sm"
                        />
                    </label>
                {/each}
            </section>

            <section class="space-y-4 rounded-xl border border-border p-5">
                <h2 class="font-medium">Response field mappings</h2>
                <p class="text-xs text-muted-foreground">
                    Use dot-separated JSON paths, for example <code>data</code>
                    or <code>result.prices</code>.
                </p>
                {#each responseFields as [key, label]}
                    <label class="block space-y-1">
                        <span class="text-sm">{label}</span>
                        <input
                            bind:value={config[key]}
                            class="w-full rounded-md border border-border bg-background px-3 py-2 text-sm"
                        />
                    </label>
                {/each}
            </section>

            <div class="flex flex-wrap gap-3">
                <Button type="submit" disabled={saving || testing}>
                    {saving ? "Saving…" : "Save settings"}
                </Button>
                <Button type="button" variant="outline" disabled={saving || testing} on:click={testConnection}>
                    {testing ? "Testing…" : "Test connection"}
                </Button>
                <Button type="button" variant="outline" disabled={saving} on:click={remove}>
                    Remove configuration
                </Button>
            </div>
        </form>

        <section class="space-y-4 rounded-xl border border-border p-5">
            <div>
                <h2 class="font-medium">Symbols</h2>
                <p class="mt-1 text-sm text-muted-foreground">
                    Query the configured symbols endpoint to check symbol and asset-type mappings.
                </p>
            </div>
            <div class="flex gap-2">
                <input
                    bind:value={symbolQuery}
                    placeholder="Filter by symbol or name"
                    class="min-w-0 flex-1 rounded-md border border-border bg-background px-3 py-2 text-sm"
                />
                <Button type="button" variant="outline" disabled={loadingSymbols} on:click={loadSymbols}>
                    {loadingSymbols ? "Loading…" : "Load symbols"}
                </Button>
            </div>
            {#if symbols.length}
                <div class="max-h-72 overflow-auto rounded-md border border-border">
                    <table class="w-full text-left text-sm">
                        <thead class="sticky top-0 bg-muted">
                            <tr><th class="p-2">Symbol</th><th class="p-2">Name</th><th class="p-2">Type</th></tr>
                        </thead>
                        <tbody>
                            {#each symbols as item (item.symbol)}
                                <tr class="border-t border-border">
                                    <td class="p-2 font-medium">{item.symbol}</td>
                                    <td class="p-2">{item.name || "—"}</td>
                                    <td class="p-2">{item.asset_type || "—"}</td>
                                </tr>
                            {/each}
                        </tbody>
                    </table>
                </div>
            {/if}
        </section>
    {/if}
</div>
