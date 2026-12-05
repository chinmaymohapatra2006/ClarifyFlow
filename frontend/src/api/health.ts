import type { HealthResponse } from "../types/api";
import type { StorageModeResponse } from "../types/contracts";
import { apiRequest } from "./client";

export async function fetchBackendHealth(signal?: AbortSignal): Promise<HealthResponse> {
  return apiRequest<HealthResponse>("/api/health", { signal });
}

export async function fetchStorageMode(signal?: AbortSignal): Promise<StorageModeResponse> {
  return apiRequest<StorageModeResponse>("/api/config/storage-mode", { signal });
}
