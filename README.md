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

**APIs:** `POST /api/repository/ingest` · `GET /api/repository/{id}/status` · `POST /api/chat` · `POST /api/analyze` · `POST /api/generate-tests` (plus `/api/auth/register|login|logout`).

**Stack:** FastAPI · Streamlit · Neon Postgres + pgvector · Google Gemini · sentence-transformers.

More detail: [docs/PROTOTYPE_FLOW.md](docs/PROTOTYPE_FLOW.md) · [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) · phase plans in [docs/](docs/).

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
