import type { NextConfig } from "next";

// The browser only talks to the Next.js server; API calls are proxied to the backend
// over the internal Docker network, so the backend never needs a public origin.
const backendUrl = process.env.BACKEND_INTERNAL_URL ?? "http://backend:8000";

// Next.js buffers proxied request bodies up to this size (default 10 MB) and silently truncates
// anything larger, so it must cover the backend's upload limit plus multipart overhead.
const importMaxFileMb = Number(process.env.IMPORT_MAX_FILE_MB ?? 20);
const proxyBodyLimitMb = (Number.isFinite(importMaxFileMb) && importMaxFileMb > 0 ? importMaxFileMb : 20) + 2;

const nextConfig: NextConfig = {
  output: "standalone",
  poweredByHeader: false,
  experimental: {
    proxyClientMaxBodySize: `${proxyBodyLimitMb}mb`,
  },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${backendUrl}/api/:path*` }];
  },
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "X-Frame-Options", value: "DENY" },
          { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
        ],
      },
    ];
  },
};

export default nextConfig;
