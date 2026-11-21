import { defineConfig } from "@hey-api/openapi-ts";

// Generates a typed client for the FastAPI backend into lib/client. Regenerate with
// `pnpm api:generate` (backend running) whenever a backend route or model changes.
export default defineConfig({
  input: "http://localhost:8000/openapi.json",
  output: "lib/client",
  plugins: [
    {
      name: "@hey-api/client-fetch",
      // No base URL: requests stay relative (/api/...) and go through the Next.js rewrite,
      // which also works from a phone on the LAN or a tunnel.
      baseUrl: false,
      // Calls return their data or throw an ApiError, so callers can just await them.
      throwOnError: true,
      // Sign-in, caching and error messages for every call.
      runtimeConfigPath: "./lib/client-config",
    },
  ],
});
