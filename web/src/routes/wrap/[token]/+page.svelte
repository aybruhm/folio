<script lang="ts">
    import { onMount } from "svelte";
    import { page } from "$app/state";
    import { api } from "#lib/api/client.js";
    import { EoyWrapController } from "#lib/api/controllers/index.js";
    import type { EoyWrapSnapshot } from "#lib/api/types/index.js";
    import { formatCurrency, formatPercent } from "#lib/utils/format.js";

    let snapshot: EoyWrapSnapshot | null = null;
    let error = "";
    let loading = true;

    onMount(async () => {
        try {
            snapshot = await new EoyWrapController(api.getInstance()).getPublic(
                page.params.token,
            );
        } catch (e) {
            error = e instanceof Error ? e.message : "This wrap is unavailable";
        } finally {
            loading = false;
        }
    });
</script>

<svelte:head>
    <title>{snapshot ? `${snapshot.year} Year in Review — Folio` : "Year in Review — Folio"}</title>
    <meta name="robots" content="noindex, nofollow, noarchive" />
    <meta name="referrer" content="no-referrer" />
    <meta name="description" content="A shared Folio investing year in review." />
</svelte:head>

<main class="min-h-screen bg-background px-4 py-10 text-foreground md:px-8 md:py-16">
    <div class="mx-auto max-w-5xl space-y-8">
        <header class="space-y-3">
            <p class="text-xs font-semibold uppercase tracking-[0.25em] text-primary">Folio · Year in Review</p>
            {#if snapshot}
                <h1 class="font-serif text-5xl md:text-7xl">{snapshot.year}</h1>
                <p class="text-sm text-muted-foreground">
                    {snapshot.year_complete ? "Your full investing year" : `Year to date through ${snapshot.end_date}`}
                    · Combined portfolios · {snapshot.currency}
                </p>
            {:else}
                <h1 class="font-serif text-4xl md:text-6xl">A year worth looking back on.</h1>
            {/if}
        </header>

        {#if loading}
            <div class="rounded-2xl border border-border p-8 text-muted-foreground">Loading this wrap…</div>
        {:else if error || !snapshot}
            <div role="alert" class="rounded-2xl border border-border p-8">
                <h2 class="font-serif text-2xl">This wrap is unavailable</h2>
                <p class="mt-2 text-sm text-muted-foreground">{error || "The link may have been revoked."}</p>
            </div>
        {:else}
            <section class="grid gap-4 md:grid-cols-3">
                <article class="rounded-2xl border border-border bg-card p-6">
                    <p class="text-xs uppercase tracking-wider text-muted-foreground">Your return</p>
                    <p class="mt-3 font-serif text-4xl {snapshot.returns.portfolio_pct >= 0 ? 'text-positive' : 'text-negative'}">
                        {formatPercent(snapshot.returns.portfolio_pct)}
                    </p>
                    <p class="mt-3 text-sm text-muted-foreground">
                        {formatPercent(snapshot.returns.excess_pct)} versus {snapshot.benchmark.name}
                    </p>
                </article>
                <article class="rounded-2xl border border-border bg-card p-6">
                    <p class="text-xs uppercase tracking-wider text-muted-foreground">Benchmark · {snapshot.benchmark.name}</p>
                    <p class="mt-3 font-serif text-4xl {snapshot.benchmark.return_pct >= 0 ? 'text-positive' : 'text-negative'}">
                        {formatPercent(snapshot.benchmark.return_pct)}
                    </p>
                    <p class="mt-3 text-sm text-muted-foreground">{snapshot.benchmark.ticker}</p>
                </article>
                <article class="rounded-2xl border border-border bg-card p-6">
                    <p class="text-xs uppercase tracking-wider text-muted-foreground">Investor Kind</p>
                    <p class="mt-3 font-serif text-3xl">{snapshot.investor_kind.label}</p>
                    <p class="mt-3 text-sm text-muted-foreground">{snapshot.investor_kind.description}</p>
                </article>
            </section>

            <section class="grid gap-4 md:grid-cols-3">
                <article class="rounded-2xl border border-border bg-card p-6 md:col-span-3">
                    <p class="text-xs uppercase tracking-wider text-muted-foreground">Your MVP holding</p>
                    {#if snapshot.mvp}
                        <div class="mt-3 flex flex-wrap items-end justify-between gap-3">
                            <div>
                                <h2 class="font-serif text-3xl">{snapshot.mvp.name}</h2>
                                <p class="text-sm text-muted-foreground">{snapshot.mvp.ticker} · biggest contribution to annual gains</p>
                            </div>
                            <p class="font-serif text-3xl text-positive">{formatCurrency(snapshot.mvp.contribution, snapshot.currency)}</p>
                        </div>
                    {:else}
                        <p class="mt-3 text-muted-foreground">There isn’t enough price history to identify a top contributor.</p>
                    {/if}
                </article>
                <article class="rounded-2xl border border-border bg-card p-6">
                    <p class="text-xs uppercase tracking-wider text-muted-foreground">Best sell</p>
                    {#if snapshot.best_trade}
                        <h2 class="mt-3 font-serif text-2xl">{snapshot.best_trade.ticker}</h2>
                        <p class="mt-1 text-xs text-muted-foreground">{snapshot.best_trade.date}</p>
                        <p class="mt-4 font-serif text-2xl text-positive">{formatCurrency(snapshot.best_trade.pnl, snapshot.currency)}</p>
                    {:else}
                        <p class="mt-3 text-sm text-muted-foreground">No realized sell trades this year.</p>
                    {/if}
                </article>
                <article class="rounded-2xl border border-border bg-card p-6">
                    <p class="text-xs uppercase tracking-wider text-muted-foreground">Worst sell</p>
                    {#if snapshot.worst_trade}
                        <h2 class="mt-3 font-serif text-2xl">{snapshot.worst_trade.ticker}</h2>
                        <p class="mt-1 text-xs text-muted-foreground">{snapshot.worst_trade.date}</p>
                        <p class="mt-4 font-serif text-2xl text-negative">{formatCurrency(snapshot.worst_trade.pnl, snapshot.currency)}</p>
                    {:else}
                        <p class="mt-3 text-sm text-muted-foreground">No realized sell trades this year.</p>
                    {/if}
                </article>
                <article class="rounded-2xl border border-border bg-card p-6">
                    <p class="text-xs uppercase tracking-wider text-muted-foreground">Dividends</p>
                    {#if snapshot.dividends.length}
                        <ul class="mt-3 space-y-2">
                            {#each snapshot.dividends as dividend (dividend.ticker)}
                                <li class="flex justify-between gap-3 text-sm">
                                    <span>{dividend.ticker}</span>
                                    <span class="font-medium">{formatCurrency(dividend.amount, snapshot.currency)}</span>
                                </li>
                            {/each}
                        </ul>
                    {:else}
                        <p class="mt-3 text-sm text-muted-foreground">No dividends recorded this year.</p>
                    {/if}
                </article>
                <article class="rounded-2xl border border-border bg-card p-6">
                    <p class="text-xs uppercase tracking-wider text-muted-foreground">Interest</p>
                    {#if snapshot.interest?.length}
                        <ul class="mt-3 space-y-2">
                            {#each snapshot.interest as item (item.ticker)}
                                <li class="flex justify-between gap-3 text-sm">
                                    <span>{item.ticker}</span>
                                    <span class="font-medium">{formatCurrency(item.amount, snapshot.currency)}</span>
                                </li>
                            {/each}
                        </ul>
                    {:else}
                        <p class="mt-3 text-sm text-muted-foreground">No interest recorded this year.</p>
                    {/if}
                </article>
            </section>

            <footer class="border-t border-border pt-5 text-center text-xs text-muted-foreground">
                Shared from Folio · Figures reflect trades and prices recorded through {snapshot.end_date}.
            </footer>
        {/if}
    </div>
</main>
