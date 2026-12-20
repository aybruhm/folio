import type { AxiosInstance } from "axios";
import type {
    CreateEoyWrapRequest,
    CreateEoyWrapResponse,
    EoyWrapRecord,
    EoyWrapSnapshot,
} from "../types";

export class EoyWrapController {
    constructor(private client: AxiosInstance) {}

    async create(data: CreateEoyWrapRequest): Promise<CreateEoyWrapResponse> {
        const response = await this.client.post("/eoy-wraps/", data);
        if (response.status < 200 || response.status >= 300) {
            throw new Error(response.data?.detail || "Could not create wrap");
        }
        return response.data;
    }

    async list(): Promise<EoyWrapRecord[]> {
        const response = await this.client.get("/eoy-wraps/");
        if (response.status < 200 || response.status >= 300) {
            throw new Error(response.data?.detail || "Could not load wraps");
        }
        return response.data;
    }

    async revoke(wrapId: string): Promise<void> {
        const response = await this.client.delete(`/eoy-wraps/${wrapId}`);
        if (response.status < 200 || response.status >= 300) {
            throw new Error(response.data?.detail || "Could not revoke wrap");
        }
    }

    async getPublic(token: string): Promise<EoyWrapSnapshot> {
        const response = await this.client.get(
            `/public/eoy-wraps/${encodeURIComponent(token)}`,
        );
        if (response.status < 200 || response.status >= 300) {
            throw new Error(response.data?.detail || "This wrap is unavailable");
        }
        return response.data;
    }
}
