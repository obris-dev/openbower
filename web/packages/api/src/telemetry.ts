// What this browser sends to usage analytics, decided by the app's own
// server (GET /v1/telemetry/config): the app carries no analytics key or
// identity of its own.

import { AnalyticsConfigSchema, type AnalyticsConfig } from "@bower/schema";
import { z } from "zod";

import { http, type ApiResult } from "./request.ts";
import { apiRoutes } from "./routes.ts";

// The deployment is a server-owned enum: a member this bundle predates
// reads as unknown, and the analytics client sends nothing for it.
const TolerantAnalyticsConfigSchema = AnalyticsConfigSchema.extend({ deployment: z.string() });
export type RenderableAnalyticsConfig = Omit<AnalyticsConfig, "deployment"> & { deployment: string };

export async function fetchAnalyticsConfig(): Promise<ApiResult<RenderableAnalyticsConfig>> {
  return http.get(apiRoutes.telemetry.config, TolerantAnalyticsConfigSchema);
}
