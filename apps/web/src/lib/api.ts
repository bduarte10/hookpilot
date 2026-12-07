import { createApiClient, type components } from "@hookpilot/api-client";

export type HealthResponse = components["schemas"]["HealthResponse"];
export type TelemetryOverviewResponse = components["schemas"]["TelemetryOverviewResponse"];
export type EndpointHealthSummary = components["schemas"]["EndpointHealthSummary"];
export type EndpointRead = components["schemas"]["EndpointRead"];
export type EndpointCreatedResponse = components["schemas"]["EndpointCreatedResponse"];
export type WebhookEventRead = components["schemas"]["WebhookEventRead"];
export type WebhookEventDetail = components["schemas"]["WebhookEventDetail"];
export type SchemaDriftAlertRead = components["schemas"]["SchemaDriftAlertRead"];
export type SimulationResponse = components["schemas"]["SimulationResponse"];

const apiBaseUrl = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export const apiClient = createApiClient(apiBaseUrl);
export { apiBaseUrl };
