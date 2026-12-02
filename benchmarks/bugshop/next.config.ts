import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // The Docker image sets BUGSHOP_STANDALONE=1 to get a small self-contained server.
  output: process.env.BUGSHOP_STANDALONE ? "standalone" : undefined,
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
