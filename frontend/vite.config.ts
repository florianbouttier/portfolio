import { createReadStream, lstatSync } from "node:fs";
import { join } from "node:path";
import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";

// Serve only the portal files installed after the production build. Falling
// through to Vite's SPA fallback here would embed the hub inside itself.
const alphaRankPortal: Plugin = {
  name: "alpharank-portal",
  configureServer(server) {
    const directory = join(server.config.root, "dist", "research");
    server.middlewares.use((request, response, next) => {
      const path = request.url?.split("?")[0];
      const match = path?.match(/^\/research\/(index\.html|backtest-[a-f0-9]{16}\.html|donnees-[a-f0-9]{16}\.zip)$/);
      const name = path === "/research/" ? "index.html" : match?.[1];
      if (!name) return next();
      if (request.method !== "GET" && request.method !== "HEAD") {
        response.writeHead(405, { Allow: "GET, HEAD" }).end();
        return;
      }

      const file = join(directory, name);
      const info = lstatSync(file, { throwIfNoEntry: false });
      if (!info?.isFile()) {
        response.writeHead(503, { "Content-Type": "text/plain; charset=utf-8" });
        response.end("Publication AlphaRank indisponible. Lancez scripts/sync_alpharank_portal.py depuis Portfolio.");
        return;
      }
      const zip = name.endsWith(".zip");
      response.setHeader("Content-Type", zip ? "application/zip" : "text/html; charset=utf-8");
      response.setHeader("Content-Length", info.size);
      response.setHeader("Cache-Control", "no-cache");
      if (zip) response.setHeader("Content-Disposition", `attachment; filename="${name}"`);
      if (request.method === "HEAD") response.end();
      else createReadStream(file).on("error", next).pipe(response);
    });
  },
};

export default defineConfig({
  plugins: [react(), alphaRankPortal],
  server: {
    allowedHosts: true,
    port: 5173,
    proxy: {
      "/api": {
        target: process.env.VITE_DEV_BACKEND_URL ?? "http://127.0.0.1:8001",
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api/, ""),
      },
    },
  },
});
