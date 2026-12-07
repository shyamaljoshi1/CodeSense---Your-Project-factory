# CodeSense: Multimodal Agentic RAG Assistant

## Problem
Build an AI assistant that ingests a public GitHub repository (by URL or ZIP) and answers engineering questions with **cited evidence** (`file:line`, PDF page, image). It must:
- understand code, docs, configs, API specs, SQL, logs, test reports and **images** (diagrams, screenshots)
- use an **agent** that plans multi-step investigations with at least 2 retrieval methods
- answer at least one **cross-modal** question (e.g. diagram ↔ code)
- explain code flows, assess the impact of a change, find root causes from logs, flag security issues, and generate tests (never executed)
- expose 5 REST APIs behind login, resist prompt injection, and abstain when evidence is missing
- include an evaluation of **≥15 questions** with recorded metrics

## Architecture
```mermaid
flowchart TB
    subgraph CLIENT["Client"]
        UI["Streamlit UI<br/>login · ingest · chat · analyze · tests"]
        SW["Swagger UI<br/>/docs"]
        EVAL["Evaluation<br/>eval/run_eval.py · pytest"]
    end

    subgraph API["FastAPI backend · Uvicorn · Pydantic"]
        AUTH["Auth<br/>PyJWT tokens · pwdlib Argon2 hashes"]
        EP["REST API<br/>/ingest · /status · /chat · /analyze · /generate-tests"]
    end

    subgraph ING["Ingestion pipeline · background thread"]
        GH["GitHub fetch<br/>git clone --depth 1"]
        ZIP["ZIP upload<br/>zipfile · safe validate + extract"]
        DET["File detector<br/>extension + content rules · skip-list"]
        subgraph PARSE["Parsers"]
            PY["Python ast<br/>functions · classes · methods"]
            MD["Regex heading splitter<br/>Markdown · RST"]
            PDF["PyMuPDF<br/>one chunk per PDF page"]
            SP["PyYAML · xml.etree · regex<br/>OpenAPI · config · SQL · logs · test reports"]
            IMG["Pillow resize<br/>+ Gemini vision → JSON facts"]
        end
    end

    subgraph IDX["Indexing"]
        EMB["sentence-transformers<br/>bge-small-en-v1.5 · 384-d · local CPU"]
        TOK["Code-aware tokenizer<br/>camelCase · snake_case split"]
        GB["Code graph builder<br/>imports · calls · inherits"]
    end

    subgraph DB["Neon serverless Postgres · SQLAlchemy + psycopg"]
        CH[("chunks<br/>pgvector HNSW + tsvector GIN")]
        CE[("code_edges")]
        IF[("image_facts")]
        US[("users · repositories · token_denylist")]
    end

    subgraph AG["Agentic RAG · plain Python loop"]
        RT["Router<br/>classifies the question"]
        TL["Read-only tools<br/>hybrid_search · find_symbol · callers<br/>dependents · read_lines"]
        HY["Hybrid retrieval<br/>pgvector + full-text → RRF"]
        NX["Graph traversal<br/>NetworkX"]
        SY["Answer synthesis<br/>evidence-only, cites [n]"]
        VF["Verifier + guardrails<br/>citation check · abstain<br/>injection flag · secret scrub"]
    end

    GEM["Google Gemini API · openai SDK<br/>gemini-2.5-flash-lite router<br/>gemini-2.5-flash answers + vision"]

    UI & SW & EVAL -->|"HTTP + Bearer JWT"| AUTH
    AUTH --> EP
    AUTH --- US
    EP -->|"GitHub URL"| GH
    EP -->|".zip"| ZIP
    GH & ZIP --> DET
    DET --> PY & MD & PDF & SP & IMG
    IMG -.->|"image + prompt"| GEM
    PY & MD & PDF & SP & IMG --> EMB & TOK
    PY --> GB
    EMB & TOK --> CH
    GB --> CE
    IMG --> IF
    EP -->|"question"| RT
    RT --> TL
    TL --> HY
    TL --> NX
    HY --> CH
    NX --> CE
    TL -->|"numbered evidence"| SY
    SY --> VF
    VF -->|"answer · citations · trace"| EP
    RT & SY -.-> GEM
```

1. **Ingest:** fetch the repo, skip junk and secrets, and parse each file. Python: `ast` (one chunk per function or class, with line numbers). Markdown: heading sections. PDF: PyMuPDF pages. Other files: small parsers.
2. **Images:** Gemini turns each diagram or screenshot into JSON (components, edges, visible text), which is stored as searchable text.
3. **Index:** embed every chunk locally with `bge-small-en-v1.5` and store it in Neon (pgvector, full-text search, import/call edges).
4. **Ask:** combine vector and keyword search; the agent runs the tools for the question type; Gemini answers only from the evidence; the verifier checks citations or abstains.

**APIs:** `POST /api/repository/ingest` · `GET /api/repository/{id}/status` · `POST /api/chat` · `POST /api/analyze` · `POST /api/generate-tests` (plus `/api/auth/register|login|logout`).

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
#    DATABASE_URL (Neon), LLM_API_KEY (Gemini), JWT_SECRET
copy .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(48))"   # use the output as JWT_SECRET

# 4. Run the backend (creates tables in Neon) → http://localhost:8000/docs
uvicorn backend.app.main:app --reload --port 8000

# 5. Run the UI (in a second terminal) → http://localhost:8501
streamlit run frontend/streamlit_app.py

# 6. Run the tests
pytest -q

# 7. Run the evaluation (once a repo is ingested)
python eval/run_eval.py --email <email> --password <pw> --repo-id <repo_id>
```
