import { defineConfig } from "@hey-api/openapi-ts";

// Generates a typed client for the FastAPI backend into lib/client. Regenerate with
// `pnpm api:generate` (backend running) whenever a backend route or model changes.
export default defineConfig({
  input: "http://localhost:8000/openapi.json",
  output: "lib/client",
  // No base URL: requests stay relative (/api/...) and go through the Next.js rewrite,
  // which also works from a phone on the LAN or a tunnel.
  plugins: [{ name: "@hey-api/client-fetch", baseUrl: false }],
});
