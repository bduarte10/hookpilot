import createClient from "openapi-fetch";
import type { components, operations, paths } from "./schema";

export type { components, operations, paths };

export type ApiClient = ReturnType<typeof createClient<paths>>;

export function createApiClient(baseUrl: string): ApiClient {
  return createClient<paths>({ baseUrl });
}
