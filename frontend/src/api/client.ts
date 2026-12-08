import { env } from "../config/env";
import type { ApiErrorPayload } from "../types/api";

export class ApiClientError extends Error {
  readonly statusCode: number | null;
  readonly code: string;
  readonly details?: Record<string, unknown>;

  constructor(
    message: string,
    options?: {
      statusCode?: number | null;
      code?: string;
      details?: Record<string, unknown>;
    }
  ) {
    super(message);
    this.name = "ApiClientError";
    this.statusCode = options?.statusCode ?? null;
    this.code = options?.code ?? "network_error";
    this.details = options?.details;
  }
}

type AccessTokenProvider = () => string | null;
type RefreshTokenProvider = () => Promise<string | null>;
type UnauthorizedHandler = () => void;

let accessTokenProvider: AccessTokenProvider = () => null;
let refreshTokenProvider: RefreshTokenProvider | null = null;
let unauthorizedHandler: UnauthorizedHandler | null = null;
let inFlightRefresh: Promise<string | null> | null = null;

export function configureApiAuth(options: {
  getAccessToken: AccessTokenProvider;
  refreshAccessToken?: RefreshTokenProvider;
  onUnauthorized?: UnauthorizedHandler;
}): void {
  accessTokenProvider = options.getAccessToken;
  refreshTokenProvider = options.refreshAccessToken ?? null;
  unauthorizedHandler = options.onUnauthorized ?? null;
}

async function refreshAccessTokenOnce(): Promise<string | null> {
  if (!refreshTokenProvider) {
    return null;
  }
  if (!inFlightRefresh) {
    inFlightRefresh = refreshTokenProvider().finally(() => {
      inFlightRefresh = null;
    });
  }
  return await inFlightRefresh;
}

interface RequestOptions {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: unknown;
  signal?: AbortSignal;
  timeoutMs?: number;
}

export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = "GET", body, signal, timeoutMs = 15000 } = options;
  if (signal?.aborted) {
    throw new ApiClientError("Request was cancelled.", { code: "aborted" });
  }

  const controller = new AbortController();
  let timedOut = false;
  const timeoutId = window.setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);

  const abortFromCaller = () => controller.abort();
  signal?.addEventListener("abort", abortFromCaller, { once: true });

  const url = `${env.apiBaseUrl}${path.startsWith("/") ? path : `/${path}`}`;
  const headers: Record<string, string> = {
    Accept: "application/json",
  };
  if (body !== undefined) {
    headers["Content-Type"] = "application/json";
  }

  const token = accessTokenProvider();
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }

  try {
    let response = await fetch(url, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
      signal: controller.signal,
    });

    if (response.status === 401 && refreshTokenProvider) {
      let refreshedToken: string | null = null;
      try {
        refreshedToken = await refreshAccessTokenOnce();
      } catch {
        refreshedToken = null;
      }
      if (refreshedToken && refreshedToken !== token) {
        response = await fetch(url, {
          method,
          headers: { ...headers, Authorization: `Bearer ${refreshedToken}` },
          body: body !== undefined ? JSON.stringify(body) : undefined,
          signal: controller.signal,
        });
      }
    }

    if (!response.ok) {
      let errorMessage = `Backend returned HTTP ${response.status}.`;
      let errorCode = "http_error";
      let errorDetails: Record<string, unknown> | undefined;
      try {
        const parsed = (await response.json()) as Partial<ApiErrorPayload>;
        if (parsed?.error?.message) {
          errorMessage = parsed.error.message;
        }
        if (parsed?.error?.code) {
          errorCode = parsed.error.code;
        }
        if (parsed?.error?.details) {
          errorDetails = parsed.error.details;
        }
      } catch {
        // Ignore JSON parse error and keep HTTP status message.
      }
      if (response.status === 401) {
        unauthorizedHandler?.();
      }
      throw new ApiClientError(errorMessage, {
        statusCode: response.status,
        code: errorCode,
        details: errorDetails,
      });
    }

    if (response.status === 204) {
      return undefined as T;
    }

    return (await response.json()) as T;
  } catch (error) {
    if (error instanceof ApiClientError) {
      throw error;
    }
    if (error instanceof DOMException && error.name === "AbortError") {
      if (timedOut) {
        throw new ApiClientError("Request timed out while contacting the backend.", {
          code: "timeout",
        });
      }
      throw new ApiClientError("Request was cancelled.", { code: "aborted" });
    }
    throw new ApiClientError(
      "Unable to reach the backend service. Verify it is running and CORS/API URL are configured.",
      { code: "network_error" }
    );
  } finally {
    window.clearTimeout(timeoutId);
    signal?.removeEventListener("abort", abortFromCaller);
  }
}
