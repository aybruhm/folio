# Market data

Market data is the price information Folio uses to show current values and performance. Each trade can use a selected provider for its asset prices.

## Choose a provider for a trade

When you create or edit a trade, choose the market-data provider that should supply prices for that asset. The available providers and the symbols they support can differ.

Some providers need an API key. Keep provider keys in the API settings file on the server, not in trade details or other shared information. Providers may have different coverage, update schedules, and usage limits.

## Connect your own price-data service

If you run a compatible price-data API, configure it under **Settings > Market data**. The settings let you provide the API address and map the API's endpoints and response fields to Folio's expected data.

The API must be reachable from the machine running Folio. An administrator may also need to allow its address in `CUSTOM_MARKET_DATA_ALLOWED_ORIGINS` in `api/.env.prod`, then restart Folio with `make prod-up`.

The custom provider supplies historical daily prices, latest prices, and symbol lookup. Folio continues to use its built-in sources for benchmark and currency-conversion data.

For server-side configuration, see [Install Folio](installation.md).
