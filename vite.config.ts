import { defineConfig, Plugin } from "vite";
import react from "@vitejs/plugin-react-swc";
import path from "path";
import { cpSync } from "node:fs";
import express from "express";
import { createServer } from "./server";

const handTracking = "node_modules/@mediapipe/tasks-vision/wasm";

// https://vitejs.dev/config/
export default defineConfig(({ mode }) => ({
  server: {
    host: "::",
    port: 8081,
    watch: {
      // The bundled runtimes live here; watching them reloads the page on every
      // pip/npm write.
      ignored: ["**/.tools/**", "**/.venv/**", "**/models/**", "**/dist/**"],
    },
    fs: {
      allow: ["./client", "./shared", "./"],
      deny: [".env", ".env.*", "*.{crt,pem}", "**/.git/**", "server/**"],
    },
  },
  build: {
    outDir: "dist/spa",
  },
  plugins: [react(), expressPlugin(), {
    name: "hosted-hand-tracking",
    apply: "build",
    writeBundle() {
      if (mode !== "desktop") cpSync(handTracking, "dist/spa/vision", {recursive: true});
    }
  }],
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./client"),
      "@shared": path.resolve(__dirname, "./shared"),
    },
  },
}));

function expressPlugin(): Plugin {
  return {
    name: "express-plugin",
    apply: "serve", // Only apply during development (serve mode)
    configureServer(server) {
      const app = createServer();
      app.use("/vision", express.static(handTracking));

      // Add Express app as middleware to Vite dev server
      server.middlewares.use(app);
    },
  };
}
