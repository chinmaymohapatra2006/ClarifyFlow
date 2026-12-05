import { createClient, type SupabaseClient } from "@supabase/supabase-js";
import { env } from "../config/env";

let cachedClient: SupabaseClient | null | undefined;

/**
 * Return a Supabase Auth client when public Supabase config is set, or null
 * when running in local development memory mode without Supabase credentials.
 */
export function getSupabaseClient(): SupabaseClient | null {
  if (cachedClient !== undefined) {
    return cachedClient;
  }
  if (!env.supabaseUrl || !env.supabasePublishableKey) {
    cachedClient = null;
    return null;
  }
  cachedClient = createClient(env.supabaseUrl, env.supabasePublishableKey, {
    auth: {
      persistSession: true,
      autoRefreshToken: true,
    },
  });
  return cachedClient;
}
