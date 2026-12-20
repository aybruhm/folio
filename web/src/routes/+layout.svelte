<script lang="ts">
    import "../app.css";
    import Navigation from "#lib/components/Navigation.svelte";
    import Sidebar from "#lib/components/Sidebar.svelte";
    import PWAInstall from "#lib/components/PWAInstall.svelte";
    import OfflineStatus from "#lib/components/OfflineStatus.svelte";
    import { onMount } from "svelte";
    import { afterNavigate } from "$app/navigation";
    import { page } from "$app/state";
    import {
        portfolios,
        selectInitialPortfolio,
        type Portfolio,
    } from "#lib/stores/index.js";
    import { initializeAuthStore } from "#lib/stores/offlineAuth.js";
    import { syncQueuedData } from "#lib/stores/offline.js";
    import { api } from "#lib/api/client.js";
    import { PortfolioController } from "#lib/api/controllers/index.js";

    let isDark = true;
    let sidebarOpen = false;
    let portfolioController: PortfolioController;
    // This layout stays mounted across /login and the app, so the mount-time load
    // below is skipped when the first page is /login. Track it per signed-in session.
    let portfoliosLoaded = false;

    // A function, not a `$:` statement: `page` is an import, so a legacy
    // reactive statement would be computed once and never follow navigation.
    function isAuthRoute() {
        return (
            page.url.pathname.startsWith("/login") ||
            page.url.pathname.startsWith("/register")
        );
    }

    function isPublicWrapRoute() {
        return /^\/wrap\/[A-Za-z0-9_-]{40,100}$/.test(page.url.pathname);
    }

    onMount(async () => {
        if (!isAuthRoute() && !isPublicWrapRoute()) {
            initializeAuthStore();
            if (navigator.onLine && "serviceWorker" in navigator) {
                syncQueuedData();
            }
        }
        const prefersDark = window.matchMedia(
            "(prefers-color-scheme: dark)",
        ).matches;
        isDark =
            localStorage.getItem("theme") === "light"
                ? false
                : prefersDark || true;
        applyTheme();

        portfolioController = new PortfolioController(api.getInstance());
        if (!isAuthRoute() && !isPublicWrapRoute()) {
            await refreshSession();
            await loadPortfolios();
        }
    });

    function applyTheme() {
        if (isDark) {
            document.documentElement.classList.add("dark");
        } else {
            document.documentElement.classList.remove("dark");
        }
    }

    function toggleTheme() {
        isDark = !isDark;
        localStorage.setItem("theme", isDark ? "dark" : "light");
        applyTheme();
    }

    async function refreshSession() {
        if (!navigator.onLine) return;
        try {
            await api.post("/auth/refresh");
        } catch (e) {
            console.warn("Session refresh failed:", e);
        }
    }

    afterNavigate(() => {
        if (isAuthRoute()) {
            // Signed out, or about to sign in as someone else.
            portfoliosLoaded = false;
        } else if (
            !isPublicWrapRoute() &&
            !portfoliosLoaded &&
            portfolioController
        ) {
            void loadPortfolios();
        }
    });

    async function loadPortfolios() {
        portfoliosLoaded = true;
        try {
            const data = await portfolioController.listPortfolios();
            const portfolioList: Portfolio[] = ((data || []) as any[]).map(
                (p) => ({
                    ...p,
                    name: p.name || "",
                    base_currency: p.base_currency || "USD",
                    created_at: p.created_at || "",
                    updated_at: p.updated_at || "",
                }),
            );
            portfolios.set(portfolioList as any);
            selectInitialPortfolio(portfolioList);
        } catch (e) {
            console.error("Failed to load portfolios:", e);
        }
    }
</script>


{#if isAuthRoute() || isPublicWrapRoute()}
    <slot></slot>
{:else}
    <div class="flex h-screen flex-col text-foreground">
        <Navigation
            {isDark}
            onToggleTheme={toggleTheme}
            onToggleSidebar={() => (sidebarOpen = !sidebarOpen)}
        />
        <PWAInstall />
        <OfflineStatus />

        <div class="flex flex-1 overflow-hidden">
            <Sidebar open={sidebarOpen} onClose={() => (sidebarOpen = false)} />

            <main class="flex-1 overflow-auto"><slot></slot></main>
        </div>
    </div>
{/if}

<style>
    :global(body) {
        margin: 0;
        padding: 0;
        font-family: "DM Sans", system-ui, sans-serif;
    }
</style>
