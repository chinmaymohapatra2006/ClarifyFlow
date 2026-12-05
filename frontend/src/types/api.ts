/**
 * Shared API contracts synchronized with backend Pydantic schemas.
 */

export * from "./contracts";

export interface HealthResponse {
  status: "ok";
  service: string;
  version: string;
}

export interface ApiErrorPayload {
  error: {
    code: string;
    message: string;
    details?: Record<string, unknown>;
  };
}
