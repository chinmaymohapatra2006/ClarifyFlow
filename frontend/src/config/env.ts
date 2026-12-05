/**
 * Centralized public frontend configuration.
 * Only VITE_* public variables are read here; never store service-role keys or DB secrets.
 */

const DEFAULT_API_BASE_URL = "http://localhost:8000";

function normalizeBaseUrl(rawUrl: string | undefined): string {
  const trimmed = rawUrl?.trim();
  if (!trimmed) {
    return DEFAULT_API_BASE_URL;
  }
  return trimmed.replace(/\/+$/, "");
}

function optionalTrimmed(value: string | undefined): string | null {
  const trimmed = value?.trim();
  return trimmed ? trimmed : null;
}

export const env = {
  apiBaseUrl: normalizeBaseUrl(import.meta.env.VITE_API_BASE_URL),
  supabaseUrl: optionalTrimmed(import.meta.env.VITE_SUPABASE_URL),
  supabasePublishableKey: optionalTrimmed(import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY),
} as const;
