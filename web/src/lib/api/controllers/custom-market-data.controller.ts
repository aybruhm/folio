import type { AxiosInstance } from "axios";
import type { CustomMarketDataConfig } from "../types/requests";

export class CustomMarketDataController {
    constructor(private client: AxiosInstance) {}

    async getConfig(): Promise<CustomMarketDataConfig> {
        const response = await this.client.get("/market-data/custom/");
        return response.data;
    }

    async saveConfig(
        config: CustomMarketDataConfig,
    ): Promise<CustomMarketDataConfig> {
        const response = await this.client.put("/market-data/custom/", config);
        return response.data;
    }

    async deleteConfig(): Promise<void> {
        await this.client.delete("/market-data/custom/");
    }

    async testConfig(
        config: CustomMarketDataConfig,
    ): Promise<{ connected: boolean; symbols_count: number }> {
        const response = await this.client.post(
            "/market-data/custom/test",
            config,
        );
        return response.data;
    }

    async listSymbols(
        query?: string,
    ): Promise<Array<{ symbol: string; name?: string; asset_type?: string }>> {
        const response = await this.client.get("/market-data/custom/symbols", {
            params: { q: query, limit: 100 },
        });
        return response.data;
    }
}
