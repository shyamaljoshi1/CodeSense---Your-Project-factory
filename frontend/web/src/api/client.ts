import type {
  AnalyzeMode, AnalyzeOut, ChatResult, ConversationDetail, ConversationOut, GenerateTestsOut, IngestOut,
  LLMSettings, RepoImage, StatusOut, StreamEvent, TokenOut, UserOut,
} from "./types";

/** Backend URL, from VITE_API_BASE_URL only (frontend/web/.env, or the host's build settings), e.g.
 *  http://localhost:8000 locally or https://codesense-api.onrender.com when deployed. vite.config.ts refuses to
 *  start or build without it. The web app's own origin must be listed in the backend's CORS_ORIGINS. */
export const API_BASE = String(import.meta.env.VITE_API_BASE_URL ?? "").trim().replace(/\/+$/, "");

const TOKEN_KEY = "cs-token";
const EXP_KEY = "cs-token-exp";
const REFRESH_BEFORE_MS = 5 * 60_000;   // renew the token when it has less than 5 minutes left

export function getToken(): string | null {
  try { return sessionStorage.getItem(TOKEN_KEY); } catch { return null; }
}
export function setToken(t: string | null, expiresInS?: number): void {
  try {
    if (t) {
      sessionStorage.setItem(TOKEN_KEY, t);
      if (expiresInS) sessionStorage.setItem(EXP_KEY, String(Date.now() + expiresInS * 1000));
    } else {
      sessionStorage.removeItem(TOKEN_KEY);
      sessionStorage.removeItem(EXP_KEY);
    }
  } catch { /* private mode */ }
}

let refreshing: Promise<void> | null = null;

/** Sliding session: swap the token for a fresh one shortly before it expires (single request even when many
 *  calls start at once). Long ingestions can be watched without being logged out after 30 minutes. */
export function refreshTokenIfNeeded(): Promise<void> {
  const token = getToken();
  let exp = 0;
  try { exp = Number(sessionStorage.getItem(EXP_KEY) || 0); } catch { /* ignore */ }
  if (!token || !exp || exp - Date.now() > REFRESH_BEFORE_MS) return Promise.resolve();
  if (!refreshing) {
    refreshing = (async () => {
      try {
        const r = await fetch(API_BASE + "/api/auth/refresh", { method: "POST", headers: { Authorization: `Bearer ${token}` } });
        if (r.ok) {
          const out = (await r.json()) as TokenOut;
          setToken(out.access_token, out.expires_in);
        } else if (r.status === 401) {
          window.dispatchEvent(new Event(UNAUTHORIZED_EVENT));
        }
      } catch { /* offline: the next call retries */ } finally {
        refreshing = null;
      }
    })();
  }
  return refreshing;
}

/** Fired on any 401 so the app can clear the session and return to Sign in. */
export const UNAUTHORIZED_EVENT = "cs:unauthorized";

export class ApiError extends Error {
  constructor(public status: number, message: string, public requestId?: string, public code?: string) { super(message); }
}

/** BYOT error codes from the backend: the user must add or fix their Gemini key in Settings. */
export const LLM_KEY_CODES = new Set(["llm_key_missing", "llm_key_invalid", "llm_model_rejected"]);
export const isLlmKeyError = (e: unknown): boolean =>
  e instanceof ApiError && !!e.code && LLM_KEY_CODES.has(e.code);
/** Fired when an AI call fails because of the user's key, so the key status refreshes. */
export const LLM_KEY_EVENT = "cs:llm-key";

function detailText(body: unknown, status: number): { msg: string; requestId?: string; code?: string } {
  if (body && typeof body === "object") {
    const b = body as Record<string, unknown>;
    const d = b.detail;
    const requestId = typeof b.request_id === "string" ? b.request_id : undefined;
    const code = typeof b.code === "string" ? b.code : undefined;
    if (typeof d === "string") return { msg: d, requestId, code };
    if (d && typeof d === "object" && "message" in (d as object)) {
      const o = d as Record<string, unknown>;
      return { msg: `${o.message}${o.status ? ` (${o.status}${o.stage ? `, ${o.stage}` : ""})` : ""}`, requestId };
    }
    if (Array.isArray(d)) return { msg: d.map((x) => (x as { msg?: string }).msg ?? String(x)).join("; "), requestId };
  }
  return { msg: `request failed (${status})` };
}

async function request<T>(method: string, path: string, opts: { json?: unknown; form?: BodyInit; timeoutMs?: number;
  signal?: AbortSignal; raw?: boolean } = {}): Promise<T> {
  if (!path.startsWith("/api/auth/")) await refreshTokenIfNeeded();
  const headers: Record<string, string> = {};
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  let body: BodyInit | undefined;
  if (opts.json !== undefined) { headers["Content-Type"] = "application/json"; body = JSON.stringify(opts.json); }
  else if (opts.form !== undefined) body = opts.form;

  const ctrl = new AbortController();
  const timer = opts.timeoutMs ? setTimeout(() => ctrl.abort(), opts.timeoutMs) : undefined;
  opts.signal?.addEventListener("abort", () => ctrl.abort());
  let res: Response;
  try {
    res = await fetch(API_BASE + path, { method, headers, body, signal: ctrl.signal });
  } catch (e) {
    throw new ApiError(0, ctrl.signal.aborted ? "request timed out" : "API unreachable: is the backend running?");
  } finally {
    if (timer) clearTimeout(timer);
  }
  if (res.status === 401 && path !== "/api/auth/login") {
    window.dispatchEvent(new Event(UNAUTHORIZED_EVENT));
  }
  if (!res.ok) {
    let parsed: unknown = null;
    try { parsed = await res.json(); } catch { /* not JSON */ }
    const { msg, requestId, code } = detailText(parsed, res.status);
    if (code && LLM_KEY_CODES.has(code)) window.dispatchEvent(new Event(LLM_KEY_EVENT));
    throw new ApiError(res.status, msg, requestId, code);
  }
  if (opts.raw) return res as unknown as T;
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

export const api = {
  // auth
  register: (name: string, email: string, password: string) => request<UserOut>("POST", "/api/auth/register", { json: { name, email, password } }),
  login: (email: string, password: string) => {
    const form = new URLSearchParams({ username: email, password });
    return request<TokenOut>("POST", "/api/auth/login", { form });
  },
  logout: () => request<void>("POST", "/api/auth/logout"),
  me: () => request<UserOut>("GET", "/api/auth/me"),
  updateMe: (body: { avatar: number }) => request<UserOut>("PATCH", "/api/auth/me", { json: body }),

  // BYOT: the user's own Gemini key (never returned by the API, only its last 4 characters)
  llmSettings: () => request<LLMSettings>("GET", "/api/settings/llm"),
  llmModels: () => request<string[]>("GET", "/api/settings/llm/models", { timeoutMs: 40000 }),
  saveLlmSettings: (body: { api_key?: string; model?: string }) =>
    request<LLMSettings>("PUT", "/api/settings/llm", { json: body, timeoutMs: 60000 }),
  deleteLlmSettings: () => request<void>("DELETE", "/api/settings/llm"),

  // projects
  listRepos: () => request<StatusOut[]>("GET", "/api/repository"),
  status: (id: string, signal?: AbortSignal) =>
    request<StatusOut>("GET", `/api/repository/${id}/status`, { timeoutMs: 4000, signal }),
  ingestUrl: (github_url: string, ref?: string) =>
    request<IngestOut>("POST", "/api/repository/ingest", { json: ref ? { github_url, ref } : { github_url } }),
  ingestZip: (file: File) => {
    const fd = new FormData();
    fd.append("file", file, file.name);
    return request<IngestOut>("POST", "/api/repository/ingest", { form: fd });
  },
  renameRepo: (id: string, name: string) => request<StatusOut>("PATCH", `/api/repository/${id}`, { json: { name } }),
  /** Hard delete: the project, its index (chunks + embeddings, graph, image facts), chats and files. */
  deleteRepo: (id: string) => request<void>("DELETE", `/api/repository/${id}`),
  images: (id: string) => request<RepoImage[]>("GET", `/api/repository/${id}/images`),
  imageBlob: (id: string, path: string) =>
    request<Response>("GET", `/api/repository/${id}/image?path=${encodeURIComponent(path)}`, { raw: true }).then((r) => r.blob()),

  // conversations
  conversations: (repoId: string) => request<ConversationOut[]>("GET", `/api/repository/${repoId}/conversations`),
  conversation: (cid: string) => request<ConversationDetail>("GET", `/api/conversations/${cid}`),
  renameConversation: (cid: string, title: string) =>
    request<ConversationOut>("PATCH", `/api/conversations/${cid}`, { json: { title } }),
  deleteConversation: (cid: string) => request<void>("DELETE", `/api/conversations/${cid}`),

  // analysis
  analyze: (body: { repo_id: string; mode: AnalyzeMode; target?: string | null; artefact_ref?: string | null; log_text?: string | null }) =>
    request<AnalyzeOut>("POST", "/api/analyze", { json: body }),
  generateTests: (repo_id: string, target: string) =>
    request<GenerateTestsOut>("POST", "/api/generate-tests", { json: { repo_id, target, framework: "pytest" } }),

  // evaluation report: a static file served by the Vite plugin (see vite.config.ts), not by the backend
  evalReport: async (repoId: string): Promise<string | null> => {
    const r = await fetch(`/eval-report/${encodeURIComponent(repoId)}`);
    if (r.status === 404) return null;
    if (!r.ok) throw new ApiError(r.status, "could not read the report");
    return r.text();
  },
};

/** POST /api/chat/stream: yields NDJSON events until "final" or "error". */
export async function* chatStream(body: { repo_id: string; question: string; top_k: number; conversation_id?: string },
  signal?: AbortSignal): AsyncGenerator<StreamEvent> {
  await refreshTokenIfNeeded();
  const token = getToken();
  let res: Response;
  try {
    res = await fetch(API_BASE + "/api/chat/stream", {
      method: "POST", signal,
      headers: { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}) },
      body: JSON.stringify(body),
    });
  } catch {
    yield { type: "error", status: 0, detail: "API unreachable: is the backend running?" };
    return;
  }
  if (res.status === 401) window.dispatchEvent(new Event(UNAUTHORIZED_EVENT));
  if (!res.ok || !res.body) {
    let parsed: unknown = null;
    try { parsed = await res.json(); } catch { /* ignore */ }
    const { msg, code } = detailText(parsed, res.status);
    if (code && LLM_KEY_CODES.has(code)) window.dispatchEvent(new Event(LLM_KEY_EVENT));
    yield { type: "error", status: res.status, detail: msg, code };
    return;
  }
  const reader = res.body.getReader();
  const dec = new TextDecoder();
  let buf = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    let nl: number;
    while ((nl = buf.indexOf("\n")) >= 0) {
      const line = buf.slice(0, nl).trim();
      buf = buf.slice(nl + 1);
      if (!line) continue;
      try {
        const ev = JSON.parse(line) as StreamEvent;
        if (ev.type === "error" && ev.code && LLM_KEY_CODES.has(ev.code)) window.dispatchEvent(new Event(LLM_KEY_EVENT));
        yield ev;
        if (ev.type === "final" || ev.type === "error") return;
      } catch { /* skip a malformed line */ }
    }
  }
  yield { type: "error", status: 0, detail: "the stream ended without an answer" };
}

export type { ChatResult };
