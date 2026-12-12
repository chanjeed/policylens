import type { NextConfig } from "next";

const apiOrigin = process.env.POLICYLENS_API_ORIGIN || process.env.POLICYLENS_API_URL || "http://127.0.0.1:8000";

const config: NextConfig = {
  output: "standalone",
  agentRules: false,
  turbopack: { root: __dirname },
  poweredByHeader: false,
  headers: async () => [
    {
      source: "/:path*",
      headers: [{ key: "Referrer-Policy", value: "no-referrer" }],
    },
  ],
  rewrites: async () => [
    { source: "/api/:path*", destination: `${apiOrigin}/api/:path*` },
  ],
};

export default config;
