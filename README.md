<div align="center">

<img src=".github/readme-assets/codesense-logo.svg" alt="CodeSense" height="64">

**Ask any GitHub repository a question. Get answers you can verify.**

CodeSense indexes a repository (code, docs, configs, PDFs and diagrams) and answers engineering questions.
Every claim links to the exact file and line, PDF page or image it came from.

![Visitors](https://visitor-badge.laobi.icu/badge?page_id=shyamaljoshi1.hcl-tech-hackathon&left_text=visitors)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
![Python](https://img.shields.io/badge/python-3.12-blue)
![Node](https://img.shields.io/badge/node-18%2B-339933)
[![Stars](https://img.shields.io/github/stars/shyamaljoshi1/hcl-tech-hackathon?style=social)](https://github.com/shyamaljoshi1/hcl-tech-hackathon/stargazers)
[![Forks](https://img.shields.io/github/forks/shyamaljoshi1/hcl-tech-hackathon?style=social)](https://github.com/shyamaljoshi1/hcl-tech-hackathon/network/members)

<img src=".github/readme-assets/screenshots/landing-hero.png" alt="CodeSense landing page" width="900">

</div>

---

## Contents
- [What it does](#what-it-does)
- [Quick start (about 10 minutes)](#quick-start-about-10-minutes)
- [How to use it](#how-to-use-it)
- [Troubleshooting](#troubleshooting)
- [How it works](#how-it-works)
- [Configuration](#configuration)
- [Running your own server](#running-your-own-server)
- [Evaluation](#evaluation)
- [Contributing](#contributing)
- [License](#license)

## What it does

| Feature | |
|---|---|
| **Chat with a repo** | Ask "How does X work?" and get an answer with numbered citations you can open. |
| **Analyze** | Architecture check (diagram vs code), log root cause, security review, change impact. |
| **Generate tests** | Writes pytest tests for a function. They are shown for review and never run. |
| **Multimodal** | Reads diagrams and screenshots with Gemini vision and links them to the code. |
| **Safe by design** | Refuses prompt injection, says so when there is no evidence, and never runs repository code. |
| **Bring your own key** | Each user adds their own free Gemini API key. The server needs no AI key. |

It understands Python and about 26 other languages (TypeScript, JavaScript, Java, Go, Rust, C/C++, C#, Ruby, PHP, Kotlin, Swift, ...), plus Markdown, PDFs, OpenAPI, SQL, configs and logs.

---

## Quick start (about 10 minutes)

### What you need
| Tool | Version | Get it |
|---|---|---|
| Python | 3.12 | [python.org](https://www.python.org/downloads/) |
| Node.js | 18 or newer | [nodejs.org](https://nodejs.org/) |
| Git | any | [git-scm.com](https://git-scm.com/) |
| Postgres with pgvector | – | A free [Neon](https://neon.tech) account **or** Docker (step 3) |
| Gemini API key | free | [Google AI Studio](https://aistudio.google.com/apikey) (added later, inside the app) |

### 1. Clone the repository
```bash
git clone https://github.com/shyamaljoshi1/hcl-tech-hackathon.git codesense
cd codesense
```

### 2. Install the backend
```bash
# Windows
py -3.12 -m venv .venv
.venv\Scripts\activate

# macOS / Linux
python3.12 -m venv .venv
source .venv/bin/activate

# both
pip install -r requirements.txt
```
The first install downloads PyTorch, so it takes a few minutes.

### 3. Get a database (pick one)

**Option A: Neon (free, nothing to install).**
Create a project at [neon.tech](https://neon.tech) and copy the connection string from **Connection Details**. It looks like `postgresql://user:password@ep-xxxx.region.aws.neon.tech/neondb?sslmode=require`.

**Option B: Docker on your own machine.**
```bash
docker run -d --name codesense-db -p 5432:5432 -e POSTGRES_PASSWORD=codesense pgvector/pgvector:pg16
```
Your connection string is `postgresql://postgres:codesense@localhost:5432/postgres`.

### 4. Configure the backend
Copy the example file:
```bash
# Windows
copy backend\.env.example backend\.env
# macOS / Linux
cp backend/.env.example backend/.env
```
Open `backend/.env` and fill in three values:

| Variable | What to put |
|---|---|
| `DATABASE_URL` | The connection string from step 3 |
| `JWT_SECRET` | A random string (command below) |
| `KEY_ENCRYPTION_SECRET` | A **different** random string (run the command again) |

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```
Leave everything else as it is.

### 5. Start the backend
From the repository root, with the virtual environment active:
```bash
uvicorn backend.app.main:app --reload --reload-dir backend --port 8000
```
The first start downloads the embedding model (about 130 MB) and creates the database tables.
When you see `Application startup complete`, open http://localhost:8000/health. It should show `{"status":"ok"}`.

### 6. Start the web app
In a **second terminal**:
```bash
cd frontend/web
cp .env.example .env        # Windows: copy .env.example .env
npm install
npm run dev
```
Open **http://localhost:5173**. That's it.

---

## How to use it

### 1. Create an account
Click **Get started**, then enter your name, email and a password. Each account gets a random avatar and nickname. You can change the avatar from the account button at the bottom of the sidebar.

<img src=".github/readme-assets/screenshots/register-strong.png" alt="Create account screen" width="800">

### 2. Add your Gemini API key
AI features use **your own** Gemini key. Until you add one, CodeSense shows a red **Add Gemini key** button at the top and a yellow reminder:

<img src=".github/readme-assets/screenshots/gemini-key-banner.png" alt="Add Gemini key reminder" width="800">

1. Get a free key at **[aistudio.google.com/apikey](https://aistudio.google.com/apikey)**: click **Create API key** and copy it.
2. In CodeSense, click **Add Gemini key** (or **Settings** in the sidebar).
3. Paste the key into **API key**. Use the eye button to check that the whole key was pasted.
4. Choose a **Model** if you want something other than the default.
5. Click **Verify & save key**. CodeSense makes one small test call to Google and shows **Key verified and saved.** The red button disappears.

About your key:
- It is encrypted before it is stored, and the app only ever shows its last 4 characters.
- It is used only for your own requests, on your own Google quota.
- **Remove key** in Settings deletes it from the database. You can also revoke it in Google AI Studio.

### 3. Add a project
Go to **Projects → Add new project**. Paste a public GitHub URL (optionally with a branch, tag or commit) or upload a ZIP, then click **Create project**.

<img src=".github/readme-assets/screenshots/new-project-filled.png" alt="New project dialog" width="800">

You can watch each indexing stage: Fetch, Scan, Parse, Images, Embed + store, Graph. A small repository is ready in under a minute.

<img src=".github/readme-assets/screenshots/projects-grid.png" alt="Projects screen with indexing progress" width="800">

Each project card has **Rename** and **Delete**. Delete permanently removes that project and all of its indexed data. Other projects made from the same repository are kept.

### 4. Chat
Click **Open chat** and ask a question, such as *"What does escape() do?"* or *"What breaks if I change Signer?"*.
Each answer has numbered citations, and the **Evidence** panel shows the code behind each one.

<img src=".github/readme-assets/screenshots/chat-answer.png" alt="Chat answer with citations" width="800">

The **Trace** tab shows every step the agent took: routing, searches and verification.

<img src=".github/readme-assets/screenshots/chat-trace.png" alt="Agent trace" width="800">

Follow-up questions use the earlier turns of the chat. Chats are saved per project in the sidebar.

### 5. Analyze
Pick one of four analyses and click **Run analysis**:
- **Architecture check:** compares a diagram or screenshot from the repository with the code.
- **Log root cause:** paste a log or stack trace. Frames are matched to the code and the likely cause is explained.
- **Security review:** a static scan for secrets, injection and unsafe calls. Repository code is never run.
- **Change impact:** name a file or symbol to see its callers and the files that import it.

<img src=".github/readme-assets/screenshots/analyze.png" alt="Analyze screen" width="800">

### 6. Generate tests
Open **Generate tests** and type a function, class or file, for example `app/services/auth.py:verify_token`. You get pytest tests built from the code, its callees and the existing tests. They are checked for syntax only and are **never run**, so review them before you use them.

### Dark mode
Use the moon button to switch. Until you choose, it follows your system setting.

<img src=".github/readme-assets/screenshots/chat-answer-dark.png" alt="Dark mode" width="800">

---

## Troubleshooting

| Problem | Fix |
|---|---|
| `API unreachable: is the backend running?` | Start the backend (step 5). Check that `frontend/web/.env` has `VITE_API_BASE_URL=http://localhost:8000`, then restart `npm run dev`. |
| `npm run dev` stops with an error about `VITE_API_BASE_URL` | Create `frontend/web/.env` from `.env.example` (step 6). |
| CORS error in the browser console | The web app's address must be listed in `CORS_ORIGINS` in `backend/.env` (default: `http://localhost:5173,http://localhost:4173`). Restart the backend after changing it. |
| Backend can't connect to the database | Check `DATABASE_URL`. For Neon, keep `?sslmode=require` at the end. For Docker, check that the container is running (`docker ps`). |
| "That doesn't look like a complete Gemini API key" | Copy the key again from AI Studio; part of it was cut off. |
| AI requests fail with `428 llm_key_missing` | Add your Gemini key in **Settings**. |
| `429` or "quota exceeded" | Your Gemini free-tier quota is used up. Wait a while, or choose a lighter model in Settings. |
| `pip install` fails | Check that you are on Python **3.12** (`python --version`). |
| A GitHub URL fails to index | Only public repositories are supported. Very large repositories can hit the 180-second clone limit; upload a ZIP instead. |

---

## How it works

```mermaid
flowchart TB
    UI["React web app<br/>Vite + TypeScript"] -->|"HTTPS + JWT"| API["FastAPI backend<br/>auth · projects · chat · analyze · tests · settings"]
    API -.->|"decrypts per request"| KEY{{"Your own Gemini key<br/>(BYOT)"}}

    API -->|"add project"| IDX
    API -->|"chat"| ASK
    API -->|"analyze · generate tests"| AN

    subgraph IDX["Indexing: background job per project"]
        direction TB
        F["Fetch<br/>git clone or safe unzip"] --> P["Parse + chunk<br/>ast · tree-sitter · Markdown · PDF"]
        P --> V["Diagrams<br/>Gemini vision → facts"]
        P --> G["Code graph<br/>imports · calls"]
        P --> E["Embed locally<br/>bge-small-en-v1.5"]
    end

    subgraph ASK["Chat: LangGraph agent"]
        direction TB
        GI["guard_input<br/>injection check"] --> RT["route<br/>question type"] --> ACT["act<br/>hybrid search · graph<br/>image facts · logs"] --> RF["reflect<br/>enough evidence?"] --> SY["synthesize<br/>Gemini cites [n]"] --> VF["verify<br/>citations or abstain"]
    end

    subgraph AN["Analyze + Generate tests"]
        direction TB
        A1["architecture check<br/>log root cause<br/>security · change impact"]
        A2["pytest generation<br/>(never run)"]
    end

    KEY -.-> IDX
    KEY -.-> ASK
    KEY -.-> AN

    IDX -->|"writes chunks, embeddings,<br/>code graph, image facts"| DB[("Postgres + pgvector<br/>users + encrypted keys · projects · chunks<br/>code graph · image facts · chats")]
    ASK -->|"vector + full-text search → RRF"| DB
    AN -->|"reads the same index"| DB
```

1. **Add a project:** the repository is fetched in a background job, with secrets and junk skipped. Each file is split into chunks: one per function, method or class for code, one per heading section for Markdown, one per page for PDFs. Imports, calls and base classes go into a code graph.
2. **Images:** Gemini, using your own key, turns diagrams and screenshots into structured facts (components, edges, visible labels) so they can be searched and linked to code.
3. **Index:** chunks are embedded locally with `bge-small-en-v1.5`; no data leaves your server for this step. They are stored in Postgres with pgvector, full-text search and the code graph.
4. **Chat:** a LangGraph agent checks the question for prompt injection, routes it by type (flow, impact, logs, security, diagrams), and runs the matching tools: hybrid search, callers and callees, image facts, log mapping. Gemini answers only from the evidence, and a verifier checks every citation or abstains.
5. **Analyze and Generate tests:** fixed tool sequences over the same index, with one Gemini call for the narrative or the tests. Generated tests are never run.
6. **Accounts and keys:** passwords are hashed with Argon2, sessions use JWT, and each user's Gemini key is encrypted in Postgres. The server has no Gemini key of its own. Deleting a project removes all of its rows and files.

**Stack:** FastAPI · React 18 + Vite + TypeScript · Postgres + pgvector (Neon) · Google Gemini · sentence-transformers · tree-sitter · LangGraph.

### Project layout
```
backend/app/              FastAPI app: api/, agent/, ingestion/, indexing/, auth/
frontend/web/             React web app
eval/                     evaluation questions, fixtures, runner and reports
tests/                    pytest suite
scripts/                  helper scripts (fixture builder)
.github/readme-assets/    README logo and screenshots
```

### REST API
Interactive docs are at http://localhost:8000/docs. Every endpoint except the auth ones needs a login token.

| Endpoint | Purpose |
|---|---|
| `POST /api/auth/register` · `/login` · `/logout` | Accounts |
| `POST /api/repository/ingest` | Index a GitHub URL or ZIP |
| `GET /api/repository/{id}/status` | Indexing progress |
| `DELETE /api/repository/{id}` | Delete a project and all its data |
| `POST /api/chat` | Ask a question |
| `POST /api/analyze` | Architecture, log RCA, security, impact |
| `POST /api/generate-tests` | Generate pytest tests (never run) |
| `GET/PUT/DELETE /api/settings/llm` | Your Gemini key and model |

---

## Configuration
The backend and the web app each have their own settings file, and each example file lists every option.

| Part | File | Required |
|---|---|---|
| Backend | `backend/.env` (from [`backend/.env.example`](backend/.env.example)) | `DATABASE_URL`, `JWT_SECRET`, `KEY_ENCRYPTION_SECRET`, `CORS_ORIGINS` |
| Web app | `frontend/web/.env` (from [`frontend/web/.env.example`](frontend/web/.env.example)) | `VITE_API_BASE_URL` |

- Optional backend settings include `DATA_DIR`, `HF_TOKEN` (faster model download), default models, and ingestion and vision limits.
- Gemini keys are **not** in any `.env` file: each user adds their own in Settings.
- `VITE_*` values are built into the web app and are public, so never put secrets there.
- Don't change `KEY_ENCRYPTION_SECRET` once users have saved keys, or those keys can no longer be read.

---

## Running your own server
1. **Backend:** use a machine with about 2 GB of free RAM (the embedding model runs in memory). Run this from the repository root:
   ```bash
   uvicorn backend.app.main:app --host 0.0.0.0 --port 8000 --workers 1
   ```
   Set the backend variables, point `DATA_DIR` at a persistent disk, and serve it over HTTPS (for example behind nginx, Caddy or a tunnel).
2. **Web app:** in `frontend/web`, run `npm run build` with `VITE_API_BASE_URL=https://<your-backend>`. Host the `dist` folder on any static host (Vercel, Netlify, Cloudflare Pages). Page refreshes on routes like `/projects` already work there, through `vercel.json` and `public/_redirects`.
3. Add the web app's URL to the backend's `CORS_ORIGINS` (no trailing slash) and restart the backend.

---

## Evaluation
CodeSense was evaluated with 15 questions about [pallets/itsdangerous](https://github.com/pallets/itsdangerous) at a pinned commit. They cover code, cross-file dependencies, multimodal questions, log root cause, security, abstention and prompt injection. The full report is in [eval/results/report.md](eval/results/report.md), including the method, per-question results, failures and limitations.

| Recall@5 | MRR | Citation accuracy | Groundedness | Abstention | Injection | p50 latency |
|---|---|---|---|---|---|---|
| 0.86 | 0.92 | 0.79 | 0.88 | 14/15 | pass | 8.8 s |

```bash
pytest -q                                   # unit tests
python scripts/make_fixtures.py             # builds the prompt-injection fixture zip
python eval/run_eval.py --email <email> --password <pw> --repo-id <id> --injection-repo-id <id> --k 5
```

---

## Contributing
Contributions are welcome.
1. Fork the repository and create a branch: `git checkout -b my-change`.
2. Make your change, then run `pytest -q` (plus `npm run typecheck` in `frontend/web` for UI changes).
3. Open a pull request that explains what changed and why.

Found a bug or have an idea? [Open an issue](https://github.com/shyamaljoshi1/hcl-tech-hackathon/issues).
Never commit `.env` files or API keys.

## License
CodeSense is released under the [MIT License](LICENSE). Repositories you index keep their own licenses.

If CodeSense helps you, consider giving it a ⭐.
