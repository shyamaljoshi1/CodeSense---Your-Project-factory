import type {
  AnalyzeMode, AnalyzeOut, ChatResult, ConversationDetail, ConversationOut, GenerateTestsOut, IngestOut,
  RepoImage, StatusOut, StreamEvent, TokenOut, UserOut,
} from "./types";

const TOKEN_KEY = "cs-token";

export function getToken(): string | null {
  try { return sessionStorage.getItem(TOKEN_KEY); } catch { return null; }
}
export function setToken(t: string | null): void {
  try { t ? sessionStorage.setItem(TOKEN_KEY, t) : sessionStorage.removeItem(TOKEN_KEY); } catch { /* private mode */ }
}

/** Fired on any 401 so the app can clear the session and return to Sign in. */
export const UNAUTHORIZED_EVENT = "cs:unauthorized";

export class ApiError extends Error {
  constructor(public status: number, message: string, public requestId?: string) { super(message); }
}

function detailText(body: unknown, status: number): { msg: string; requestId?: string } {
  if (body && typeof body === "object") {
    const b = body as Record<string, unknown>;
    const d = b.detail;
    const requestId = typeof b.request_id === "string" ? b.request_id : undefined;
    if (typeof d === "string") return { msg: d, requestId };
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
    res = await fetch(path, { method, headers, body, signal: ctrl.signal });
  } catch (e) {
    throw new ApiError(0, ctrl.signal.aborted ? "request timed out" : "API unreachable: is the backend running on port 8000?");
  } finally {
    if (timer) clearTimeout(timer);
  }
  if (res.status === 401 && path !== "/api/auth/login") {
    window.dispatchEvent(new Event(UNAUTHORIZED_EVENT));
  }
  if (!res.ok) {
    let parsed: unknown = null;
    try { parsed = await res.json(); } catch { /* not JSON */ }
    const { msg, requestId } = detailText(parsed, res.status);
    throw new ApiError(res.status, msg, requestId);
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
  const token = getToken();
  let res: Response;
  try {
    res = await fetch("/api/chat/stream", {
      method: "POST", signal,
      headers: { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}) },
      body: JSON.stringify(body),
    });
  } catch {
    yield { type: "error", status: 0, detail: "API unreachable: is the backend running on port 8000?" };
    return;
  }
  if (res.status === 401) window.dispatchEvent(new Event(UNAUTHORIZED_EVENT));
  if (!res.ok || !res.body) {
    let parsed: unknown = null;
    try { parsed = await res.json(); } catch { /* ignore */ }
    yield { type: "error", status: res.status, detail: detailText(parsed, res.status).msg };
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
        yield ev;
        if (ev.type === "final" || ev.type === "error") return;
      } catch { /* skip a malformed line */ }
    }
  }
  yield { type: "error", status: 0, detail: "the stream ended without an answer" };
}

export type { ChatResult };
