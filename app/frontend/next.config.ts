import { networkInterfaces } from "node:os";
import type { NextConfig } from "next";

const BACKEND_URL = process.env.BACKEND_URL ?? "http://localhost:8000";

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

  // Proxy API calls to FastAPI so the browser only talks to one origin: no CORS, and no
  // mixed-content errors when the page is served over HTTPS for camera access.
  experimental: {
    // Photo inspections wait on SAM 3, which can take minutes on a CPU (and the first one
    // downloads the model). The proxy's default 30 s would cut them off.
    proxyTimeout: 10 * 60_000,
  },

  async rewrites() {
    return [{ source: "/api/:path*", destination: `${BACKEND_URL}/api/:path*` }];
  },
};

export default nextConfig;
