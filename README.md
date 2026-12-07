# CodeSense: Multimodal Agentic RAG Assistant

## Problem
Build an AI assistant that ingests a public GitHub repository (by URL or ZIP) and answers engineering questions with **cited evidence** (`file:line`, PDF page, image). It must:
- understand code, docs, configs, API specs, SQL, logs, test reports and **images** (diagrams, screenshots)
- use an **agent** that plans multi-step investigations with at least 2 retrieval methods
- answer at least one **cross-modal** question (e.g. diagram ↔ code)
- explain code flows, assess the impact of a change, find root causes from logs, flag security issues, and generate tests (never executed)
- expose 5 REST APIs behind login, resist prompt injection, and abstain when evidence is missing
- include an evaluation of **≥15 questions** with recorded metrics

## Workflow
```mermaid
flowchart LR
    UI["Streamlit"] --> API["FastAPI + JWT"]
    API --> F["Fetch<br/>git clone / safe unzip"]
    F --> P["Parse + chunk<br/>ast · headings · PyMuPDF · windows"]
    P --> I["Images<br/>Gemini vision → JSON text"]
    P & I --> E["Embed<br/>bge-small-en-v1.5"]
    E --> DB[("Neon Postgres<br/>pgvector + full-text + code graph")]
    API --> R["Retrieve<br/>vector + keyword → RRF"]
    R --> DB
    R --> A["Agent<br/>route → tools → evidence"]
    A --> L["Gemini answer<br/>cites [n]"]
    L --> V["Verify / abstain"] --> UI
```

1. **Ingest:** fetch the repo, skip junk and secrets, and parse each file. Python: `ast` (one chunk per function or class, with line numbers). Markdown: heading sections. PDF: PyMuPDF pages. Other files: small parsers.
2. **Images:** Gemini turns each diagram or screenshot into JSON (components, edges, visible text), which is stored as searchable text.
3. **Index:** embed every chunk locally with `bge-small-en-v1.5` and store it in Neon (pgvector, full-text search, import/call edges).
4. **Ask:** combine vector and keyword search; the agent runs the tools for the question type; Gemini answers only from the evidence; the verifier checks citations or abstains.

**APIs:** `POST /api/repository/ingest` · `GET /api/repository/{id}/status` · `POST /api/chat` · `POST /api/analyze` · `POST /api/generate-tests` (plus `/api/auth/register|login|logout`, and `GET /api/repository/{id}/images` · `GET /api/repository/{id}/image?path=` for the UI).

### Agent and analysis (Phase 2)
- **`/chat`**: `guard_input → route → plan → act → reflect → synthesize → verify`. Routing and the single reflect step are rule-based, so each question costs one Gemini call. Each intent runs a fixed tool plan:
  - `flow_explain`: callees over 2 hops, then docs.
  - `dependency_impact`: callers, importing files and tests.
  - `cross_modal`: image facts, then entity links to code.
  - `log_investigation`: stack frames mapped to repo lines, callers and raise sites.
  - `security`: regex scan, then the code around each hit.

  The trace lists every tool call. Requests for the system prompt, env vars or keys are refused. Off-topic questions abstain.
- **`/analyze`**: fixed tool sequences plus one LLM narrative. If Gemini is down or rate-limited, the deterministic findings are still returned.
  - `architecture_consistency`: diagram components are linked to code (rapidfuzz name match + embedding similarity, threshold 0.6). Each diagram edge is labelled **confirmed** / **not found in code** using a file-level import/call path within 3 hops. Code dependencies missing from the diagram are labelled **undocumented**, and components with no code anchor **unmapped**. UI screenshots are traced instead: visible text → exact string in code/templates → handler. Images skipped by the ingest cap (`MAX_IMAGES_VLM`) are sent to the vision model on first use and cached.
  - `log_rca`: frame paths from other machines are suffix-matched to repo files, and site-packages frames are treated as external. The output is code ±15 lines → callers → raise sites → docs → hypothesis + fix + confidence. Logs over 50 KB are cut to their last 50 KB.
  - `security`: Bandit (static only) plus 20 regex rules. Findings in tests are downgraded, and everything is labelled **POTENTIAL**.
  - `impact`: callers (2 hops), name references the call graph misses, importing modules (2 hops), tests and docs, ranked production-first.
- **`/generate-tests`**: the target source, callee signatures, existing tests and docs go to pytest generation. The output is checked with `ast.parse` only, with one repair attempt. Tests that use subprocess, network or file deletion are removed. The response always has `executed: false, review_required: true`, and there is no code path that runs the generated tests.
- **Verifier:** checks every `[n]` (also `[1, 3]` and `[2-4]`). File paths named in the answer that are not in the evidence are marked `(unverified)`. The answer abstains if more than 50% of factual sentences are uncited.
- **No checkout on disk** (shared Neon DB, wiped `data/`): code context, the security regex rules and log RCA fall back to the chunk text stored in the DB. Bandit and on-demand vision need the files, so re-ingest on that machine to enable them.
- **Known limitations:**
  - Dynamic dispatch, queues, HTTP calls and config wiring are not in the call graph, so a diagram edge can show "not found in code" even when the components are connected at runtime.
  - Call edges are name-based, so a class passed by value is caught only by the impact name-reference pass.
  - The ERD and OpenAPI diff modes are not built.

**Stack:** FastAPI · Streamlit · Neon Postgres + pgvector · Google Gemini · sentence-transformers.

## Local setup
Requirements: Python 3.12, Git, a Neon connection string, a Gemini API key.

```bash
# 1. Create the environment (Windows)
py -3.12 -m venv .venv
.venv\Scripts\activate
# macOS/Linux: python3.12 -m venv .venv && source .venv/bin/activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Configure: copy .env.example to .env (Windows: copy, macOS/Linux: cp), then set
#    DATABASE_URL (Neon), GEMINI_API_KEY, HF_TOKEN (optional), JWT_SECRET
copy .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(48))"   # use the output as JWT_SECRET

# 4. Run the backend (creates tables in Neon) → http://localhost:8000/docs
uvicorn backend.app.main:app --reload --reload-dir backend --port 8000

# 5. Run the UI (in a second terminal) → http://localhost:8501
streamlit run frontend/streamlit_app.py

# 6. Run the evaluation (once a repo is ingested)
python eval/run_eval.py --email <email> --password <pw> --repo-id <repo_id>
```
