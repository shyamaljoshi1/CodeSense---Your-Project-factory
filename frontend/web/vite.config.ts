import fs from "node:fs";
import path from "node:path";
import type { Connect, Plugin } from "vite";
import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";

/**
 * The backend has no endpoint for evaluation reports: they are files written by eval/run_eval.py.
 * This plugin serves eval/results/report_<repo_id>.md (read-only) to the Evaluation screen,
 * in both `vite` (dev) and `vite preview`.
 */
const RESULTS_DIR = path.resolve(__dirname, "../../eval/results");
const REPO_ID = /^[A-Za-z0-9-]{1,64}$/;

function evalReports(): Plugin {
  const handler: Connect.NextHandleFunction = (req, res, next) => {
    const m = /^\/eval-report\/([^/?#]+)/.exec(req.url ?? "");
    if (!m) return next();
    const id = decodeURIComponent(m[1]);
    if (!REPO_ID.test(id)) {
      res.statusCode = 400;
      return res.end("bad project id");
    }
    const file = path.join(RESULTS_DIR, `report_${id}.md`);
    if (!fs.existsSync(file)) {
      res.statusCode = 404;
      return res.end("no report");
    }
    res.setHeader("Content-Type", "text/markdown; charset=utf-8");
    res.setHeader("Cache-Control", "no-store");
    fs.createReadStream(file).pipe(res);
  };
  return {
    name: "codesense-eval-reports",
    configureServer(server) {
      server.middlewares.use(handler);
    },
    configurePreviewServer(server) {
      server.middlewares.use(handler);
    },
  };
}

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, path.resolve(__dirname, "../.."), "");
  const target = env.API_BASE_URL || "http://localhost:8000";
  const proxy = {
    "/api": { target, changeOrigin: true },
    "/health": { target, changeOrigin: true },
  };
  return {
    plugins: [react(), evalReports()],
    server: { port: 5173, proxy },
    preview: { port: 4173, proxy },
  };
});
