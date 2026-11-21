import { networkInterfaces } from "node:os";
import type { NextConfig } from "next";

const BACKEND_URL = process.env.BACKEND_URL ?? "http://localhost:8000";
// The local stack from `supabase start` in app/, or the hosted project's URL
const SUPABASE_URL = process.env.SUPABASE_URL ?? "http://127.0.0.1:54321";

// This machine's LAN addresses, so a phone on the same Wi-Fi can open the dev server.
function lanAddresses(): string[] {
  return Object.values(networkInterfaces())
    .flatMap((addresses) => addresses ?? [])
    .filter((address) => address.family === "IPv4" && !address.internal)
    .map((address) => address.address);
}

const nextConfig: NextConfig = {
  // The dev server only accepts localhost by default; also allow the LAN and quick tunnels.
  allowedDevOrigins: [...lanAddresses(), "*.trycloudflare.com"],
  // Out of the way of the user menu at the bottom of the sidebar
  devIndicators: { position: "bottom-right" },

  // Proxy API calls to FastAPI so the browser only talks to one origin: no CORS, and no
  // mixed-content errors when the page is served over HTTPS for camera access.
  experimental: {
    // Photo inspections wait on SAM 3, which can take minutes on a CPU (and the first one
    // downloads the model). The proxy's default 30 s would cut them off.
    proxyTimeout: 10 * 60_000,
  },

  // The page was renamed when the sidebar came in
  async redirects() {
    return [{ source: "/monitoring", destination: "/sensors", permanent: true }];
  },

  // Supabase goes through the same origin for the same reasons: sign-in and the signed
  // photo URLs the backend hands out (under /supabase/storage) work wherever the page does.
  async rewrites() {
    return [
      { source: "/api/:path*", destination: `${BACKEND_URL}/api/:path*` },
      { source: "/supabase/:path*", destination: `${SUPABASE_URL}/:path*` },
    ];
  },
};

export default nextConfig;
