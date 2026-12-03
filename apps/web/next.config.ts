import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // The Docker image sets GHOSTQA_STANDALONE=1 for a small self-contained server.
  output: process.env.GHOSTQA_STANDALONE ? "standalone" : undefined,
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
