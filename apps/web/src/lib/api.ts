import { createApiClient, type components } from "@hookpilot/api-client";

export type HealthResponse = components["schemas"]["HealthResponse"];

const apiBaseUrl = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export const apiClient = createApiClient(apiBaseUrl);
export { apiBaseUrl };
