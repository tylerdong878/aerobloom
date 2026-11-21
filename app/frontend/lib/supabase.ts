// Sign-in with Supabase Auth. The dashboard's data still comes from FastAPI (lib/client);
// this is only for the session and its access token.

import { createClient, type SupabaseClient } from "@supabase/supabase-js";

let instance: SupabaseClient | null = null;

/** The Supabase client, through the /supabase proxy in next.config.ts. Browser only. */
export function supabase(): SupabaseClient {
  if (instance === null) {
    const key = process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY;
    if (!key) {
      throw new Error("NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY isn't set. See app/frontend/.env.example.");
    }
    instance = createClient(`${window.location.origin}/supabase`, key, {
      auth: { storageKey: "aerobloom-auth" },
    });
  }
  return instance;
}

/** The current access token, refreshed first if it's about to expire. Null when signed out. */
export async function accessToken(): Promise<string | null> {
  const { data } = await supabase().auth.getSession();
  return data.session?.access_token ?? null;
}
