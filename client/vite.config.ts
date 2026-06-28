/// <reference types="vitest" />
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  test: {
    environment: "node",
    include: ["src/**/*.test.ts", "src/**/*.test.tsx"],
  },
  server: {
    host: "0.0.0.0",
    port: 5173,
    proxy: {
      "/api": `http://${process.env.API_HOST ?? "localhost"}:8000`,
      "/health": `http://${process.env.API_HOST ?? "localhost"}:8000`,
      "/generated": `http://${process.env.API_HOST ?? "localhost"}:8000`,
    },
  },
});
