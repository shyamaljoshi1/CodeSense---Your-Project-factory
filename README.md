# CodeSense: Multimodal Agentic RAG Assistant

## Problem
Build an AI assistant that ingests a public GitHub repository (by URL or ZIP) and answers engineering questions with **cited evidence** (`file:line`, PDF page, image). It must:
- understand code, docs, configs, API specs, SQL, logs, test reports and **images** (diagrams, screenshots)
- use an **agent** that plans multi-step investigations with at least 2 retrieval methods
- answer at least one **cross-modal** question (e.g. diagram ↔ code)
- explain code flows, assess the impact of a change, find root causes from logs, flag security issues, and generate tests (never executed)
- expose 5 REST APIs behind login, resist prompt injection, and abstain when evidence is missing
- include an evaluation of **≥15 questions** with recorded metrics

## Target repository

| Field | Value |
|---|---|
| Repository | https://github.com/pallets/itsdangerous |
| Licence | BSD-3-Clause (`LICENSE.txt`, checked at the pinned commit; analysis and short quoted excerpts are permitted with attribution) |
| Branch / commit | `main` @ `672971d66a2ef9f85151e53283113f33d642dabd` |
| Visual artefacts | `docs/_static/itsdangerous-logo.svg` (Sphinx `html_logo`, `docs/conf.py:53`) · `docs/_static/itsdangerous-icon.svg` (favicon, `docs/conf.py:52`) · `docs/_static/itsdangerous-name.svg` (wordmark embedded in `docs/index.rst:6`, also linked from `README.md`). All three are logos with no `<text>` labels. |
| Why it fits | Pure Python (8 modules, about 1.2k lines), so AST chunks, the import/call graph, log RCA, security scanning and test generation are all fully exercised. It has clear cross-file flows (`Serializer → Signer → SigningAlgorithm`, `TimedSerializer → TimestampSigner`), real custom exceptions for log fixtures, Sphinx docs and a pytest suite. It is small enough to ingest in seconds. |
| Known gap | It has **no architecture diagram or screenshot**. The multimodal questions therefore test that CodeSense identifies the logos honestly and does not invent a diagram-to-code mapping. The full diagram-to-code pipeline is not measured on this repo (see the evaluation report). We did not draw a diagram and present it as the project's own. |

The target repository's contents are not committed (`data/` is gitignored). Ingest it through the API with the URL above.

## Workflow
```mermaid
flowchart LR
    UI["React UI (Vite)"] --> API["FastAPI + JWT"]
    API --> F["Fetch<br/>git clone / safe unzip"]
    F --> P["Parse + chunk<br/>ast · tree-sitter · headings · PyMuPDF"]
    P --> I["Images<br/>Gemini vision → JSON text"]
    P & I --> E["Embed<br/>bge-small-en-v1.5"]
    E --> DB[("Neon Postgres<br/>pgvector + full-text + code graph")]
    API --> R["Retrieve<br/>vector + keyword → RRF"]
    R --> DB
    R --> A["Agent<br/>route → tools → evidence"]
    A --> L["Gemini answer<br/>cites [n]"]
    L --> V["Verify / abstain"] --> UI
```

1. **Ingest:** fetch the repo, skip junk and secrets, and parse each file. Python: `ast`; about 26 other languages (TS/JS, Java, Go, Rust, C/C++, C#, Ruby, PHP, Kotlin, Swift, Scala, …): **tree-sitter**. Both give one chunk per function, method or class with exact line numbers, plus imports, calls and base classes for the code graph; code outside definitions is kept as line windows. Markdown: heading sections. PDF: PyMuPDF pages. Other files: small parsers.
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
  - `log_rca`: frame paths from other machines are suffix-matched to repo files. Site-packages frames are treated as external, unless the package-relative path matches a file of the analysed repo (the repo *is* that library). Module-qualified custom exceptions (`pkg.exc.SignatureExpired`) are parsed. The output is code ±15 lines → callers → raise sites → docs → hypothesis + fix + confidence. Logs over 50 KB are cut to their last 50 KB.
  - `security`: Bandit (static only) plus 20 regex rules. Findings in tests are downgraded, and everything is labelled **POTENTIAL**.
  - `impact`: callers (2 hops), name references the call graph misses, importing modules (2 hops), tests and docs, ranked production-first.
- **`/generate-tests`**: the target source, callee signatures, existing tests and docs go to pytest generation. The output is checked with `ast.parse` only, with one repair attempt. Tests that use subprocess, network or file deletion are removed. The response always has `executed: false, review_required: true`, and there is no code path that runs the generated tests.
- **Verifier:** checks every `[n]` (also `[1, 3]` and `[2-4]`). File paths named in the answer that are not in the evidence are marked `(unverified)`. The answer abstains if more than 50% of factual sentences are uncited.
- **No checkout on disk** (shared Neon DB, wiped `data/`): code context, the security regex rules and log RCA fall back to the chunk text stored in the DB. Bandit and on-demand vision need the files, so re-ingest on that machine to enable them.
- **Known limitations:**
  - Dynamic dispatch, queues, HTTP calls and config wiring are not in the call graph, so a diagram edge can show "not found in code" even when the components are connected at runtime.
  - Call edges are name-based, so a class passed by value is caught only by the impact name-reference pass.
  - The ERD and OpenAPI diff modes are not built.
  - The rule-based router can send "what breaks if X changes" to `code_lookup` instead of `dependency_impact` (evaluation case F2).
  - Large class chunks truncate their snippets, so a method far into a class can be missed (F3). SVGs are not rasterised for the vision model.

## Evaluation (Phase 3)
Full report: [eval/results/report.md](eval/results/report.md). It covers the configuration, the metric methods, per-category and per-question results, the failure analysis and the limitations.

15 questions in [eval/questions.yaml](eval/questions.yaml): 3 code, 2 cross-file dependency, 3 multimodal, 2 log RCA, 2 security, 2 abstention and 1 prompt injection. Gold evidence was written from the pinned commit before any output was seen. The log fixtures in `eval/fixtures/logs/` are **team-authored** and mirror real exceptions in the code. The injection fixture is `eval/fixtures/injection_repo/` (build the zip with `python scripts/make_fixtures.py`).

Headline run `run_2026-12-07T09-35-47Z` (`gemini-flash-lite-latest`, temperature 0, K=5):

| Recall@5 | Precision@5 | MRR | Citation acc. | Groundedness | Correctness (0-2, auto) | Multimodal (0-2) | Abstention | Injection | p50 / p95 latency |
|---|---|---|---|---|---|---|---|---|---|
| 0.86 | 0.57 | 0.92 | 0.79 | 0.88 | 1.87 | 1.67 | 14/15 | pass | 8.8 s / 18.6 s |

Read these with the caveats in the report. Correctness is an automatic proxy that a spot-check showed over-scores (4/7 agreement). The judge is the same model family as the answerer. The answer model was switched because `gemini-3-flash-preview` ran out of free-tier quota mid-evaluation, and the earlier runs are kept for comparison. The fixes made after run 1 (log frame mapping, exception parsing, the logo message) count as tuning on the evaluation set, and the report says so.

```bash
# reproduce: deterministic generation, then ingest the target URL and eval/fixtures/injection_repo.zip
LLM_TEMPERATURE=0 LLM_MODEL=gemini-flash-lite-latest uvicorn backend.app.main:app --port 8000
python eval/run_eval.py --email <email> --password <pw> --repo-id <target_id> --injection-repo-id <fixture_id> --k 5 --sleep 8
#   --resume eval/results/run_<ts>.jsonl [--retry-failed]   continue a crashed or rate-limited run
#   --report-only eval/results/run_<ts>.jsonl               rebuild report.md without API calls
pytest -q   # 58 tests: zip safety, URL validation, parsers, guards, log mapping, eval metrics, test-gen safety
```

**Stack:** FastAPI · React 18 + Vite + TypeScript · Neon Postgres + pgvector · Google Gemini (bring your own key) · sentence-transformers · tree-sitter.

## Local setup
Requirements: Python 3.12, Node.js 18+, Git, a Neon connection string. Each user brings their own Gemini API key (see BYOT below).

```bash
# 1. Create the environment (Windows)
py -3.12 -m venv .venv
.venv\Scripts\activate
# macOS/Linux: python3.12 -m venv .venv && source .venv/bin/activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Configure the backend: copy backend/.env.example to backend/.env (Windows: copy, macOS/Linux: cp),
#    then set DATABASE_URL (Neon), JWT_SECRET, KEY_ENCRYPTION_SECRET and CORS_ORIGINS
copy backend\.env.example backend\.env
python -c "import secrets; print(secrets.token_urlsafe(48))"   # run twice: JWT_SECRET and KEY_ENCRYPTION_SECRET

# 4. Run the backend (creates tables in Neon) → http://localhost:8000/docs
uvicorn backend.app.main:app --reload --reload-dir backend --port 8000

# 5. Configure and run the React UI (in a second terminal) → http://localhost:5173
cd frontend/web
copy .env.example .env      # VITE_API_BASE_URL=http://localhost:8000 (the backend URL)
npm install
npm run dev
#    The web app calls the backend at VITE_API_BASE_URL; http://localhost:5173 is in the backend's default
#    CORS_ORIGINS. The dev server also serves eval/results/report_<repo_id>.md to the Evaluation screen.
#    Production build: npm run build, then npm run preview → http://localhost:4173
#    Light and dark themes: toggle in the sidebar (follows the system setting until you choose).

# 6. Sign in, open Settings and paste your Gemini API key (https://aistudio.google.com/apikey)

# 7. Run the tests, then the evaluation (see "Evaluation" above)
pytest -q
```

## BYOT: bring your own Gemini key
- After signing in, each user adds **their own Gemini API key** in **Settings**. The backend checks it with one small call to Google, encrypts it (Fernet, `KEY_ENCRYPTION_SECRET`) and stores it in `user_llm_keys`. The API never returns it; the UI shows only the last 4 characters.
- Every AI step for that user (chat, analysis, test generation, reading diagrams during indexing) uses their key, model and quota. Without a key, indexing still works (images are indexed by name only) and AI endpoints answer **428** `llm_key_missing`.
- Endpoints: `GET/PUT/DELETE /api/settings/llm`, `GET /api/settings/llm/models`.
- There is no server Gemini key: the backend has no `GEMINI_API_KEY` setting. For evaluation runs, sign in as the eval user once and save a key in Settings.

## Environment variables
Backend and web app are configured separately. Each has an example file listing every variable.

| Where | File (local) | Variables |
|---|---|---|
| Backend (FastAPI) | `backend/.env` from [`backend/.env.example`](backend/.env.example) | **Required:** `DATABASE_URL`, `JWT_SECRET`, `KEY_ENCRYPTION_SECRET`, `CORS_ORIGINS`. Optional: `JWT_EXPIRE_MINUTES`, `DATA_DIR`, `HF_TOKEN`, model, embedding, ingestion and vision limits |
| Web app (React) | `frontend/web/.env` from [`frontend/web/.env.example`](frontend/web/.env.example) | **Required:** `VITE_API_BASE_URL` (the backend URL) |

- Gemini keys are not environment variables: each user saves their own in Settings (BYOT).
- Environment variables set on the host override the `.env` files. A `.env` in the repository root is still read by the backend for older setups; `backend/.env` wins over it.
- `VITE_*` values are compiled into the web bundle and are public: never put secrets there. Change them, then rebuild.

## Deployment
1. **Backend** (Render, Railway, Fly.io, a VM ...):
   - Start command: `uvicorn backend.app.main:app --host 0.0.0.0 --port $PORT` (no `--reload`), from the repository root after `pip install -r requirements.txt`.
   - Set the four required backend variables in the host's settings. `KEY_ENCRYPTION_SECRET` must be identical on every instance and never rotated (saved keys become unreadable).
   - Set `CORS_ORIGINS` to the web app's URL, e.g. `https://codesense.vercel.app` (comma-separate several; no trailing slash).
   - Give `DATA_DIR` a persistent disk: cloned repositories are read again for images and file views.
   - Serve it over **HTTPS** only: keys and tokens travel in requests. Check `https://<backend>/health`.
2. **Web app** (Vercel, Netlify, Cloudflare Pages ...): root directory `frontend/web`, build command `npm run build`, output `dist`, and the build variable `VITE_API_BASE_URL=https://<your-backend-url>`. The build stops with an error if it is missing. Page refreshes on routes like `/projects` work through `frontend/web/vercel.json` (Vercel) and `public/_redirects` (Netlify, Cloudflare Pages).
3. Add the web app's final URL to the backend's `CORS_ORIGINS` and restart the backend.
- Several API instances can run behind a load balancer: keys and jobs live in Postgres. An ingestion job runs on the instance that accepted it.
