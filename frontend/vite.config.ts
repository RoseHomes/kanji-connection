import { defineConfig } from "vitest/config";
import { existsSync } from "node:fs";
import process from "node:process";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { loadEnv } from "vite";
import { requirePublicAuthConfig } from "./src/auth-config.ts";
import { audioIndexPaths } from "./src/audio-index-paths.ts";
import {
  PUBLIC_BROWSER_ENV_PREFIXES,
  requireProductionConfig,
} from "./src/deployment-config.ts";
export default defineConfig(({ mode, command }) => {
  const env = loadEnv(mode, ".", PUBLIC_BROWSER_ENV_PREFIXES);
  requirePublicAuthConfig(
    env.VITE_SUPABASE_URL,
    env.VITE_SUPABASE_PUBLISHABLE_KEY,
  );
  if (
    command === "build" &&
    (mode !== "demo" || process.env.VERCEL === "1" || process.env.VERCEL_ENV)
  ) {
    requireProductionConfig(env);
    for (const path of Object.values(audioIndexPaths)) {
      if (!existsSync(new URL(`./public${path}`, import.meta.url))) {
        throw new Error(`Missing published audio index: public${path}. Check both .vercelignore files.`);
      }
    }
  }
  return {
    // Match loadEnv so platform metadata and unrelated VITE_ values never enter
    // import.meta.env. Keep validation for all variables that can enter it.
    envPrefix: PUBLIC_BROWSER_ENV_PREFIXES,
    plugins: [react(), tailwindcss()],
    server: {
      ...(mode === "editorial"
        ? {
            host: "127.0.0.1",
            port: 5174,
            strictPort: true,
            fs: {
              strict: true,
              allow: ["."],
              deny: ["**/.env", "**/.env.*", "**/.git/**", "**/private/**"],
            },
          }
        : {}),
      proxy: {
        "/api":
          mode === "development" && process.env.N1_LOCAL_API === "8191"
            ? "http://127.0.0.1:8191"
            : mode === "development" && process.env.N2_LOCAL_API === "8189"
            ? "http://127.0.0.1:8189"
            : mode === "development" && process.env.N3_LOCAL_API === "8187"
            ? "http://127.0.0.1:8187"
            : mode === "development" && process.env.N4_LOCAL_API === "8185"
            ? "http://127.0.0.1:8185"
            : mode === "editorial"
            ? "http://127.0.0.1:8001"
            : "http://127.0.0.1:8000",
        ...(mode === "development" && process.env.N5_LOCAL_API === "8184"
          ? {
              "/assets/japanese-audio-n5-index.json": {
                target: "http://127.0.0.1:8184",
                rewrite: () => "/__n5_audio/index.json",
              },
              "/__n5_audio": "http://127.0.0.1:8184",
            }
          : {}),
        ...(mode === "development" && process.env.N4_LOCAL_API === "8185"
          ? {
              "/assets/japanese-audio-n4-index.json": {
                target: "http://127.0.0.1:8185",
                rewrite: () => "/__n4_audio/index.json",
              },
              "/__n4_audio": "http://127.0.0.1:8185",
            }
          : {}),
        ...(mode === "development" && process.env.N3_LOCAL_API === "8187"
          ? {
              "/assets/japanese-audio-n3-index.json": {
                target: "http://127.0.0.1:8187",
                rewrite: () => "/__n3_audio/index.json",
              },
              "/__n3_audio": "http://127.0.0.1:8187",
            }
          : {}),
        ...(mode === "development" && process.env.N2_LOCAL_API === "8189"
          ? {
              "/assets/japanese-audio-n2-index.json": {
                target: "http://127.0.0.1:8189",
                rewrite: () => "/__n2_audio/index.json",
              },
              "/__n2_audio": "http://127.0.0.1:8189",
            }
          : {}),
        ...(mode === "development" && process.env.N1_LOCAL_API === "8191"
          ? {
              "/assets/japanese-audio-n1-index.json": {
                target: "http://127.0.0.1:8191",
                rewrite: () => "/__n1_audio/index.json",
              },
              "/__n1_audio": "http://127.0.0.1:8191",
            }
          : {}),
        ...(mode === "editorial"
          ? { "/__editorial": "http://127.0.0.1:8001" }
          : {}),
      },
    },
    test: {
      include: ["src/**/*.test.{ts,tsx}"],
      environment: "jsdom",
      setupFiles: ["./src/test-setup.ts"],
    },
  };
});
