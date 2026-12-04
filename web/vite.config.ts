/// <reference types="vitest/config" />
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const backend = process.env.VELKGRAM_BACKEND ?? "http://localhost:8000";

export default defineConfig({
  base: "/app/",
  plugins: [react(), tailwindcss()],
  server: { proxy: { "/api": backend, "/img": backend } },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/test/setup.ts"],
    include: ["src/**/*.test.{ts,tsx}"],
  },
});
