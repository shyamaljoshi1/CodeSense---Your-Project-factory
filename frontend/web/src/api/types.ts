// Mirrors backend/app/schemas.py (read-only contract: the backend is not changed by the UI).

export type Modality = "code" | "doc" | "config" | "pdf" | "image" | "openapi" | "sql" | "log" | "test_report";

export interface Citation {
  id: number;
  path: string;
  modality: Modality;
  start_line?: number | null;
  end_line?: number | null;
  symbol?: string | null;
  page?: number | null;
  image_ref?: string | null;
}

export interface Evidence {
  id: number;
  chunk_id: string;
  citation: Citation;
  snippet: string;
  score: number;
  source_tool: string;
  injection_flag: boolean;
}

export type TraceStep = Record<string, unknown> & {
  step?: number;
  tool?: string;
  args?: string[];
  results?: number;
  new_evidence?: number;
  ms?: number;
  error?: string;
  intent?: string;
  note?: string;
};

export interface UserOut { id: number; email: string; name?: string | null; avatar?: number | null; handle?: string | null }
export interface TokenOut { access_token: string; token_type: string; expires_in: number }

export type RepoStatus = "queued" | "running" | "ready" | "ready_partial" | "failed";

export interface StatusOut {
  repo_id: string;
  name: string | null;
  status: RepoStatus;
  stage: string;
  progress: number;
  detail: string | null;
  chunks_indexed: number;
  source_type: "github" | "zip" | string;
  source_ref: string;
  branch: string | null;
  commit_sha: string | null;
  counts_by_type: Record<string, number>;
  skipped: Record<string, number>;
  errors: Array<Record<string, unknown>>;
}

export interface IngestOut { repo_id: string; status: string }

export interface ChatResult {
  answer: string;
  citations: Citation[];
  evidence: Evidence[];
  trace: TraceStep[];
  abstained: boolean;
  intent: string | null;
  conversation_id?: string | null;
  message_id?: number | null;
}

export interface ConversationOut {
  id: string;
  repo_id: string;
  title: string;
  created_at: string;
  updated_at: string;
  message_count: number;
}

export interface MessageOut {
  id: number;
  role: "user" | "assistant";
  content: string;
  payload: Partial<ChatResult>;
  created_at: string;
}

export interface ConversationDetail extends ConversationOut { messages: MessageOut[] }

export type AnalyzeMode = "architecture_consistency" | "log_rca" | "security" | "impact";

export interface Finding {
  title: string;
  detail: string;
  severity?: string | null;
  status?: string | null;
  citations: Citation[];
}

export interface AnalyzeOut { mode: string; summary: string; findings: Finding[]; trace: TraceStep[] }

export interface RepoImage {
  path: string;
  kind: string | null;
  summary: string | null;
  components: number;
  edges: number;
  has_facts: boolean;
  referenced_from: string[];
}

export interface GenerateTestsOut {
  target_behaviour: string;
  test_code: string;
  assumptions: string[];
  citations: Citation[];
  cases: Array<Record<string, unknown>>;
  removed_unsafe: string[];
  syntax_valid: boolean;
  review_required: boolean;
  executed: boolean;
}

export type StreamEvent =
  | { type: "status"; text: string }
  | { type: "partial"; text: string }
  | { type: "final"; result: ChatResult }
  | { type: "error"; status: number; detail: string; code?: string };

/** GET/PUT /api/settings/llm (BYOT). The key itself is never sent back. */
export interface LLMSettings {
  provider: "gemini";
  configured: boolean;
  key_hint: string | null;
  model: string | null;
  fast_model: string | null;
  verified_at: string | null;
  server_fallback: boolean;
  needs_reentry: boolean;
  models: string[];
}
