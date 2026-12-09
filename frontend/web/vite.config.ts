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

/** Frontend env lives in frontend/web/.env (see .env.example). Only VITE_* variables reach the browser bundle. */
export default defineConfig(({ mode }) => {
  const env = { ...loadEnv(mode, __dirname, "VITE_"), ...pickVite(process.env) };
  const api = (env.VITE_API_BASE_URL ?? "").trim();
  if (!/^https?:\/\/[^\s/]+/i.test(api)) {
    throw new Error(
      "VITE_API_BASE_URL is not set (or not an http(s) URL). Set it to the backend URL in frontend/web/.env, " +
      "e.g. VITE_API_BASE_URL=http://localhost:8000, or in your host's build environment variables.",
    );
  }
  return {
    plugins: [react(), evalReports()],
    server: { port: 5173 },
    preview: { port: 4173 },
  };
});

function pickVite(src: NodeJS.ProcessEnv): Record<string, string> {
  return Object.fromEntries(Object.entries(src).filter(([k, v]) => k.startsWith("VITE_") && v !== undefined)) as Record<string, string>;
}
