import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Emit .next/standalone: a minimal server.js plus only the files it uses (Dockerfile).
  output: "standalone",
  cacheComponents: true,
  partialPrefetching: true,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
