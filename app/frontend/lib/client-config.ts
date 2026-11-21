// How the generated client (lib/client) makes every call: signed in with the Supabase
// access token, never cached, and failing with an ApiError a person can act on.
// openapi-ts.config.ts points the generator here; regenerate after changing its export.

import type { CreateClientConfig } from "./client/client.gen";
import { ApiError } from "./errors";
import { accessToken, supabase } from "./supabase";

export const createClientConfig: CreateClientConfig = (config) => ({
  ...config,
  cache: "no-store",
  // Sent as a Bearer token on every route that needs one.
  auth: async () => (await accessToken()) ?? undefined,
  fetch: checkedFetch,
});

async function checkedFetch(...args: Parameters<typeof fetch>): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(...args);
  } catch {
    throw new ApiError("Can't reach the backend. Is it running?", "offline");
  }
  if (response.ok) return response;

  const body = await response.json().catch(() => null);
  const detail = typeof body?.detail === "string" ? body.detail : null;
  if (response.status === 401) {
    // The session ended (or was never valid): back to the sign-in page.
    void supabase().auth.signOut({ scope: "local" });
  }
  if (response.status === 404 && !detail) {
    const path = new URL(response.url).pathname;
    throw new ApiError(`The backend doesn't provide ${path} yet.`, "missing", 404);
  }
  if (response.status >= 500 && !detail) {
    throw new ApiError("The backend hit an error. Check its terminal.", "failed", response.status);
  }
  throw new ApiError(detail ?? `Request failed (${response.status})`, "failed", response.status);
}
