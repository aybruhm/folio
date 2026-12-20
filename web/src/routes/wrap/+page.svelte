<script lang="ts">
    import { goto } from "$app/navigation";
    import { onMount } from "svelte";
    import Button from "#lib/components/Button.svelte";
    import Card from "#lib/components/Card.svelte";
    import { api } from "#lib/api/client.js";
    import { CURRENCIES } from "#lib/constants/currencies.js";
    import {
        AssetController,
        EoyWrapController,
    } from "#lib/api/controllers/index.js";
    import type {
        BenchmarkOption,
        EoyWrapRecord,
    } from "#lib/api/types/index.js";
    import { formatCurrency, formatPercent } from "#lib/utils/format.js";
    import { isYearInReviewSeason } from "#lib/utils/eoy-wrap.js";

    let controller: EoyWrapController;
    let isAvailable = false;
    let benchmarks: BenchmarkOption[] = [];
    let year = new Date().getFullYear();
    let benchmark = "^GSPC";
    let currency = "USD";
    let wraps: EoyWrapRecord[] = [];
    let shareUrl = "";
    let shareRecordId = "";
    let message = "";
    let error = "";
    let loading = true;
    let publishing = false;
    let copied = false;

    onMount(async () => {
        if (!isYearInReviewSeason()) {
            await goto("/portfolios", { replaceState: true });
            return;
        }
        isAvailable = true;
        controller = new EoyWrapController(api.getInstance());
        try {
            benchmark =
                localStorage.getItem("folio.benchmark") || benchmark;
        } catch {
            benchmark = "^GSPC";
        }
        try {
            const [catalog, records] = await Promise.all([
                new AssetController(api.getInstance()).listBenchmarks(),
                controller.list(),
            ]);
            benchmarks = catalog;
            if (!benchmarks.some((option) => option.ticker === benchmark)) {
                benchmark = "^GSPC";
            }
            wraps = records;
        } catch (e) {
            error = e instanceof Error ? e.message : "Could not load wrap settings";
        } finally {
            loading = false;
        }
    });

    async function publish() {
        error = "";
        message = "";
        copied = false;
        publishing = true;
        try {
            const created = await controller.create({ year, benchmark, currency });
            shareUrl = `${window.location.origin}/wrap/${created.token}`;
            shareRecordId = created.id;
            wraps = await controller.list();
            message = "Your wrap is published. Anyone with this link can view it.";
        } catch (e) {
            error = e instanceof Error ? e.message : "Could not publish wrap";
        } finally {
            publishing = false;
        }
    }

    async function copyLink() {
        try {
            await navigator.clipboard.writeText(shareUrl);
            copied = true;
        } catch {
            error = "Copy failed. Select and copy the link above.";
        }
    }

    async function revoke(record: EoyWrapRecord) {
        if (!confirm(`Revoke the ${record.year} wrap link? It will stop working immediately.`)) {
            return;
        }
        error = "";
        try {
            await controller.revoke(record.id);
            wraps = await controller.list();
            if (shareRecordId === record.id) {
                shareUrl = "";
                shareRecordId = "";
            }
        } catch (e) {
            error = e instanceof Error ? e.message : "Could not revoke wrap";
        }
    }
</script>

<svelte:head>
    <title>Year in Review — Folio</title>
</svelte:head>

{#if isAvailable}
    <div class="min-h-screen p-4 md:p-8 mx-auto max-w-4xl space-y-6">
        <div>
            <p class="text-xs font-semibold uppercase tracking-[0.2em] text-primary">Folio Year in Review</p>
            <h1 class="mt-2 font-serif text-3xl text-foreground md:text-5xl">Your investing year, in one story.</h1>
            <p class="mt-3 max-w-2xl text-sm text-muted-foreground">
                See how all your portfolios performed, which holdings and trades mattered, and what your activity says about you as an investor.
            </p>
        </div>

        <Card title="Create a shareable wrap" subtitle="Choose the year, benchmark, and currency for your combined portfolios.">
            <div class="grid gap-4 md:grid-cols-3">
                <label class="space-y-2 text-sm text-muted-foreground">
                    <span>Year</span>
                    <input
                        class="h-10 w-full rounded-md border border-input bg-background px-3 text-foreground"
                        type="number"
                        min="2000"
                        max={new Date().getFullYear()}
                        bind:value={year}
                    />
                </label>
                <label class="space-y-2 text-sm text-muted-foreground">
                    <span>Benchmark</span>
                    <select
                        class="h-10 w-full rounded-md border border-input bg-background px-3 text-foreground"
                        bind:value={benchmark}
                    >
                        {#each benchmarks as option}
                            <option value={option.ticker}>{option.name}</option>
                        {/each}
                    </select>
                </label>
                <label class="space-y-2 text-sm text-muted-foreground">
                    <span>Reporting currency</span>
                    <select
                        class="h-10 w-full rounded-md border border-input bg-background px-3 text-foreground"
                        bind:value={currency}
                    >
                        {#each CURRENCIES as option}
                            <option value={option.value}>{option.label}</option>
                        {/each}
                    </select>
                </label>
            </div>
            <div class="mt-5 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                <p class="max-w-xl text-xs text-muted-foreground">
                    The public page includes your returns, holding and trade symbols, P&amp;L, dividends, interest, and Investor Kind. It omits your name, email, and portfolio names. Anyone with the link can view it.
                </p>
                <Button disabled={loading || publishing} on:click={publish}>
                    {publishing ? "Creating…" : "Create share link"}
                </Button>
            </div>
        </Card>

        {#if shareUrl}
            <Card title="Your share link">
                <div class="flex flex-col gap-3 sm:flex-row">
                    <input
                        class="h-10 min-w-0 flex-1 rounded-md border border-input bg-muted px-3 text-sm text-foreground"
                        readonly
                        value={shareUrl}
                    />
                    <Button variant="outline" on:click={copyLink}>{copied ? "Copied" : "Copy link"}</Button>
                    <Button variant="ghost" href={shareUrl}>View wrap</Button>
                </div>
            </Card>
        {/if}

        {#if message}
            <p class="rounded-md border border-positive/30 bg-positive/10 p-3 text-sm text-positive">{message}</p>
        {/if}
        {#if error}
            <p role="alert" class="rounded-md border border-destructive/30 bg-destructive/10 p-3 text-sm text-destructive">{error}</p>
        {/if}

        <Card
            title="Published links"
            subtitle="Links are shown only when created. If you lose one, revoke it and publish a new wrap. Revoked links stop working immediately."
        >
            {#if loading}
                <p class="text-sm text-muted-foreground">Loading links…</p>
            {:else if wraps.length === 0}
                <p class="text-sm text-muted-foreground">You have not published a wrap yet.</p>
            {:else}
                <div class="divide-y divide-border">
                    {#each wraps as record (record.id)}
                        <div class="flex flex-col gap-3 py-4 sm:flex-row sm:items-center sm:justify-between">
                            <div>
                                <p class="font-medium text-foreground">{record.year} wrap · {record.benchmark} · {record.currency}</p>
                                <p class="text-xs text-muted-foreground">
                                    Created {new Date(record.created_at).toLocaleDateString()} · {record.revoked ? "Revoked" : "Active"}
                                </p>
                            </div>
                            {#if !record.revoked}
                                <Button variant="destructive" size="sm" on:click={() => revoke(record)}>Revoke link</Button>
                            {/if}
                        </div>
                    {/each}
                </div>
            {/if}
        </Card>
    </div>
{/if}
