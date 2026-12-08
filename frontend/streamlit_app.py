"""Minimal CodeSense UI: login, ingest, status, chat with evidence + agent trace, analyze, tests."""
import json
import os
import re

import requests
import streamlit as st

API = os.getenv("API_BASE_URL", "http://localhost:8000")
st.set_page_config(page_title="CodeSense", page_icon="🧠", layout="wide", initial_sidebar_state="collapsed")

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=JetBrains+Mono:wght@400;500&display=swap');
html, body, [class*="css"], .stMarkdown, .stTextInput input, .stTextArea textarea, .stSelectbox, button {
    font-family: 'Inter', sans-serif !important;
}
code, pre, .stCode { font-family: 'JetBrains Mono', monospace !important; }
[data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"], [data-testid="collapsedControl"] { display: none !important; }
header[data-testid="stHeader"] { background: transparent; }
#MainMenu, footer { visibility: hidden; }
.stApp {
    background: radial-gradient(1200px 500px at 10% -10%, rgba(124,92,255,0.18), transparent 60%),
                radial-gradient(900px 400px at 100% 0%, rgba(0,200,255,0.10), transparent 60%), #0E1117;
}
.block-container { max-width: 1200px; padding-top: 1.5rem; }
.cs-hero { text-align: center; margin: 0.5rem 0 1.2rem 0; }
.cs-hero h1 {
    font-size: 3rem; font-weight: 800; letter-spacing: -0.03em; margin: 0; padding: 0;
    background: linear-gradient(90deg, #A78BFA 0%, #7C5CFF 45%, #22D3EE 100%);
    -webkit-background-clip: text; -webkit-text-fill-color: transparent;
}
.cs-hero p { color: #9AA3B5; font-size: 1.05rem; margin-top: 0.2rem; }
.stTabs [data-baseweb="tab-list"] { gap: 0.5rem; justify-content: center; }
.stTabs [data-baseweb="tab"] { font-weight: 600; padding: 0.4rem 1rem; border-radius: 8px; }
div[data-testid="stExpander"], div[data-testid="stForm"] {
    border-radius: 12px; border: 1px solid rgba(124,92,255,0.25); background: rgba(23,27,38,0.6);
}
.stButton button { border-radius: 10px; font-weight: 600; }
[data-testid="stMetric"] { background: rgba(23,27,38,0.7); border-radius: 12px; padding: 0.8rem 1rem;
                           border: 1px solid rgba(124,92,255,0.2); }
</style>
<div class="cs-hero">
  <h1>🧠 CodeSense</h1>
  <p>Ask your codebase anything: evidence-backed answers, analysis and test generation</p>
</div>
""", unsafe_allow_html=True)


def api(method: str, path: str, **kw):
    headers = kw.pop("headers", {})
    if st.session_state.get("token"):
        headers["Authorization"] = f"Bearer {st.session_state.token}"
    try:
        return requests.request(method, f"{API}{path}", headers=headers, timeout=180, **kw)
    except requests.RequestException as e:
        st.error(f"API unreachable: {e}")
        return None


# ---------------- Survive browser refresh ----------------
# Streamlit drops session_state on refresh; the token (and open project/chat) live in the URL and are restored here.
_qp = st.query_params
if not st.session_state.get("token") and _qp.get("session"):
    st.session_state.token = _qp["session"]
    if _qp.get("project"):
        st.session_state.repo_id = st.session_state.project_select = _qp["project"]
    if _qp.get("chat"):
        st.session_state.conv_id = _qp["chat"]


def sign_out() -> None:
    st.query_params.clear()
    st.session_state.clear()
    st.rerun()


# ---------------- Login (centered) ----------------
if not st.session_state.get("token"):
    _, mid, _ = st.columns([1, 1.2, 1])
    with mid:
        with st.container(border=True):
            st.markdown("#### Sign in")
            name = st.text_input("Name (for registration)")
            email = st.text_input("Email")
            pw = st.text_input("Password (8+ characters, one uppercase, one special)", type="password")
            c1, c2 = st.columns(2)
            if c1.button("Login", type="primary", width="stretch"):
                r = api("POST", "/api/auth/login", data={"username": email, "password": pw})
                if r is not None and r.ok:
                    st.session_state.token = r.json()["access_token"]
                    st.query_params["session"] = st.session_state.token
                    st.rerun()
                elif r is not None:
                    st.error(r.json().get("detail"))
            if c2.button("Register", width="stretch"):
                r = api("POST", "/api/auth/register", json={"name": name, "email": email, "password": pw})
                if r is not None and r.ok:
                    st.success("Registered, now log in")
                elif r is not None:
                    st.error(r.json().get("detail"))
    st.stop()

# ---------------- Top bar: project picker + new project + logout ----------------
r = api("GET", "/api/repository")
if r is not None and r.status_code == 401:      # token expired / revoked: back to login
    sign_out()
repos = r.json() if r is not None and r.ok else []
repo = None
convs = []

with st.container(border=True):
    col_proj, col_new, col_ren, col_out = st.columns([4, 1.4, 1.4, 1], vertical_alignment="bottom")

    with col_new.popover("➕ New project", width="stretch"):
        url = st.text_input("Public GitHub URL", placeholder="https://github.com/owner/repo")
        branch = st.text_input("Branch / tag (optional)", placeholder="default branch if empty")
        up = st.file_uploader("…or upload a ZIP", type=["zip"])
        if st.button("Create project", type="primary"):
            if up is not None:
                rr = api("POST", "/api/repository/ingest", files={"file": (up.name, up.getvalue(), "application/zip")})
            elif not url.strip():
                st.warning("Enter a GitHub URL or upload a ZIP")
                rr = None
            else:
                body = {"github_url": url.strip()}
                if branch.strip():
                    body["ref"] = branch.strip()
                rr = api("POST", "/api/repository/ingest", json=body)
            if rr is not None and rr.ok:
                st.session_state.repo_id = rr.json()["repo_id"]      # open the new project
                st.session_state.project_select = st.session_state.repo_id
                st.session_state.conv_id = None
                st.rerun()
            elif rr is not None:
                st.error(rr.json().get("detail"))

    if col_out.button("Logout", width="stretch"):
        api("POST", "/api/auth/logout")
        sign_out()

    if repos:
        ids = [x["repo_id"] for x in repos]
        by_id = {x["repo_id"]: x for x in repos}
        icon = {"ready": "✅", "ready_partial": "⚠️", "failed": "❌"}
        cur = st.session_state.get("repo_id")
        # Keyed widget: keeps one identity across switches; code that opens a project sets "project_select" too.
        if st.session_state.get("project_select") not in ids:
            st.session_state.project_select = cur if cur in ids else ids[0]
        chosen = col_proj.selectbox("📁 Project", ids, key="project_select",
                                    format_func=lambda i: f"{icon.get(by_id[i]['status'], '⏳')} {by_id[i].get('name') or i[:8]}")
        if chosen != cur:
            st.session_state.repo_id, st.session_state.conv_id = chosen, None
        repo = by_id[chosen]
        with col_ren.popover("✏️ Rename", width="stretch"):
            new_name = st.text_input("Project name", value=repo.get("name") or "", key=f"pname_{chosen}")
            if st.button("Save name") and new_name.strip():
                rr = api("PATCH", f"/api/repository/{chosen}", json={"name": new_name.strip()})
                if rr is not None and rr.ok:
                    st.rerun()
        st.caption(f"{repo['source_ref']} · {repo['status']} · {repo['chunks_indexed']} chunks")
        if repo["status"] in {"ready", "ready_partial"}:
            rc = api("GET", f"/api/repository/{chosen}/conversations")
            convs = rc.json() if rc is not None and rc.ok else []
    else:
        col_proj.markdown("**No projects yet**")

if not repo:
    st.info("Create a project with **➕ New project** above: paste a public GitHub URL or upload a ZIP.")
    st.stop()

# keep the open project / chat in the URL so a refresh lands in the same place
st.query_params["project"] = repo["repo_id"]
if st.session_state.get("conv_id"):
    st.query_params["chat"] = st.session_state.conv_id
elif "chat" in st.query_params:
    del st.query_params["chat"]

STAGES = ["fetching", "detecting", "parsing", "vision", "embedding", "graphing"]
STAGE_LABEL = {"fetching": "Fetch", "detecting": "Scan", "parsing": "Parse", "vision": "Images",
               "embedding": "Embed + store", "graphing": "Graph"}
RUNNING = {"queued", "running"}


def render_status(x: dict) -> None:
    name = x.get("name") or x["source_ref"].rstrip("/").split("/")[-1]
    icon = {"ready": "✅", "ready_partial": "⚠️", "failed": "❌"}.get(x["status"], "⏳")
    st.markdown(f"#### {icon} {name} · `{x['status']}`")
    pct = min(1.0, max(0.0, x["progress"]))
    st.progress(pct, text=f"{pct:.0%} · {x['stage']}")
    cur = STAGES.index(x["stage"]) if x["stage"] in STAGES else (len(STAGES) if x["status"] in {"ready", "ready_partial"} else -1)
    cols = st.columns(len(STAGES))
    for i, stg in enumerate(STAGES):
        mark = "✅" if i < cur else ("🔄" if i == cur and x["status"] in RUNNING else ("❌" if i == cur else "⬜"))
        cols[i].markdown(f"{mark} {STAGE_LABEL[stg]}")
    if x.get("detail"):
        (st.error if x["status"] == "failed" else st.caption)(x["detail"])
    c1, c2, c3 = st.columns(3)
    c1.metric("Files", sum(x["counts_by_type"].values()))
    c2.metric("Chunks stored", x["chunks_indexed"])
    c3.metric("Warnings", len(x["errors"]))
    with st.expander("Details: files by type / skipped / warnings"):
        st.json({"commit": x["commit_sha"], "files_by_type": x["counts_by_type"], "skipped": x["skipped"],
                 "warnings": x["errors"][:50]})


@st.fragment(run_every=3)
def live_status(repo_id: str) -> None:
    """Redraws ONLY this card every 3 s. Short timeout + no error popups, so a busy backend (indexing in the same
    process) can't make polls pile up and freeze the page; the whole app reruns once, when the job finishes."""
    last = st.session_state.get(f"last_status_{repo_id}")
    try:
        r = requests.get(f"{API}/api/repository/{repo_id}/status", timeout=4,
                         headers={"Authorization": f"Bearer {st.session_state.token}"})
        if r.ok:
            last = st.session_state[f"last_status_{repo_id}"] = r.json()
    except requests.RequestException:
        pass                                        # keep showing the last known status; try again next tick
    if last is None:
        st.caption("⏳ Waiting for the indexing status…")
        return
    render_status(last)
    if last["status"] not in RUNNING:
        st.session_state.pop(f"last_status_{repo_id}", None)
        st.rerun(scope="app")                       # job finished: reload once (project label, tabs)


if repo["status"] in RUNNING:
    with st.container(border=True):
        live_status(repo["repo_id"])
    st.info("Chat, Analyze and Generate tests unlock automatically when indexing finishes. "
            "You can switch projects or start another one meanwhile.")
    st.stop()
with st.expander("Ingestion status", expanded=repo["status"] == "failed"):
    render_status(repo)


IMG_EXT = (".png", ".jpg", ".jpeg", ".webp")


@st.cache_data(ttl=600, show_spinner=False)
def image_bytes(repo_id: str, path: str, token: str) -> bytes | None:
    try:
        r = requests.get(f"{API}/api/repository/{repo_id}/image", params={"path": path},
                         headers={"Authorization": f"Bearer {token}"}, timeout=30)
    except requests.RequestException:
        return None
    return r.content if r.ok else None


def show_image(path: str, width: int = 360) -> None:
    if path.lower().endswith(IMG_EXT):
        data = image_bytes(repo["repo_id"], path, st.session_state.token)
        if data:
            st.image(data, caption=path, width=width)


def cite_label(c: dict) -> str:
    if c.get("modality") == "image":
        return f"img:{c.get('image_ref') or c['path']}"
    if c.get("page"):
        return f"{c['path']}#p{c['page']}"
    if c.get("start_line"):
        return f"{c['path']}:L{c['start_line']}-L{c['end_line']}"
    return c["path"]


def show_evidence(evidence):
    with st.expander(f"Evidence ({len(evidence)})", expanded=False):
        for e in evidence:
            c = e["citation"]
            flag = " ⚠️ flagged: possible prompt injection (treated as data)" if e.get("injection_flag") else ""
            st.markdown(f"**[{e['id']}] `{cite_label(c)}`** · {e['source_tool']}{flag}")
            if c.get("modality") == "image":
                show_image(c.get("image_ref") or c["path"], width=300)
                st.text(e["snippet"][:1500])
            else:
                st.code(e["snippet"][:3000])


def show_trace(trace):
    with st.expander(f"Agent trace ({len(trace)} steps)"):
        rows = [{"step": t.get("step"), "tool": t.get("tool"),
                 "args": ", ".join(map(str, t.get("args", []))) if t.get("args") else "",
                 "results": str(t.get("results", "")), "ms": str(t.get("ms", "")),  # one type per column (Arrow)
                 "note": t.get("error") or t.get("intent") or t.get("note") or ""} for t in trace]
        st.dataframe(rows, width="stretch", hide_index=True)
        st.json(trace, expanded=False)


# Analyze / Generate tests / Evaluation are hidden for now (code kept): set True to show them again.
SHOW_ADVANCED_TABS = False
if SHOW_ADVANCED_TABS:
    tab_chat, tab_an, tab_tests, tab_eval = st.tabs(["Chat", "Analyze", "Generate tests", "Evaluation"])
else:
    tab_chat = st.container()

def render_answer(content: str, payload: dict, key: str) -> None:
    if payload.get("abstained"):
        st.warning("Abstained: not enough evidence")
    st.markdown(content)  # markdown only, unsafe HTML disabled (P6)
    cits = payload.get("citations") or []
    st.caption(f"intent: `{payload.get('intent')}`"
               + (" · Citations: " + " · ".join(f"[{c['id']}] `{cite_label(c)}`" for c in cits) if cits else ""))
    if payload.get("evidence"):
        show_evidence(payload["evidence"])
    if payload.get("trace"):
        show_trace(payload["trace"])


def stream_answer(body: dict) -> tuple[dict | None, str | None]:
    """POST /api/chat/stream and render progress + the draft live. Returns (final result, error message)."""
    status = st.status("Investigating…", expanded=False)
    draft = st.empty()
    try:
        with requests.post(f"{API}/api/chat/stream", json=body, stream=True, timeout=(10, 300),
                           headers={"Authorization": f"Bearer {st.session_state.token}"}) as r:
            if not r.ok:
                try:
                    detail = r.json().get("detail")
                except ValueError:
                    detail = r.text[:300]
                status.update(label="Failed", state="error")
                return None, f"{r.status_code}: {detail}"
            for raw in r.iter_lines(decode_unicode=True):
                if not raw:
                    continue
                ev = json.loads(raw)
                kind = ev.get("type")
                if kind == "status":
                    status.update(label=ev["text"] + "…")
                    status.write("• " + ev["text"])
                elif kind == "partial":
                    draft.markdown(ev["text"] + " ▌")
                elif kind == "final":
                    status.update(label="Done", state="complete")
                    draft.markdown(ev["result"]["answer"])
                    return ev["result"], None
                elif kind == "error":
                    status.update(label="Failed", state="error")
                    return None, f"{ev.get('status')}: {ev.get('detail')}"
    except requests.RequestException as e:
        status.update(label="Failed", state="error")
        return None, f"API unreachable: {e}"
    status.update(label="Failed", state="error")
    return None, "the stream ended without an answer"


with tab_chat:
    # ---------- Saved chats of this project (was in the sidebar) ----------
    c_pick, c_new, c_manage = st.columns([4, 1.2, 1.2], vertical_alignment="bottom")
    conv_ids = [None] + [c["id"] for c in convs]
    conv_by_id = {c["id"]: c for c in convs}
    if st.session_state.get("conv_id") not in conv_ids:
        st.session_state.conv_id = None
    picked = c_pick.selectbox(
        "🗂️ Saved chats", conv_ids, index=conv_ids.index(st.session_state.get("conv_id")),
        key=f"conv_pick_{repo['repo_id']}_{st.session_state.get('conv_id')}",
        format_func=lambda i: "✨ New chat" if i is None
        else f"{conv_by_id[i]['title'][:60]}  ({conv_by_id[i]['message_count'] // 2})")
    if picked != st.session_state.get("conv_id"):
        st.session_state.conv_id = picked
        st.rerun()
    if c_new.button("➕ New chat", width="stretch"):
        st.session_state.conv_id = None
        st.rerun()
    active = conv_by_id.get(st.session_state.get("conv_id"))
    if active:
        with c_manage.popover("⚙️ Manage", width="stretch"):
            title = st.text_input("Title", value=active["title"], key=f"ctitle_{active['id']}")
            if st.button("Rename") and title.strip():
                api("PATCH", f"/api/conversations/{active['id']}", json={"title": title.strip()})
                st.rerun()
            if st.button("Delete chat"):
                api("DELETE", f"/api/conversations/{active['id']}")
                st.session_state.conv_id = None
                st.rerun()
    st.divider()

    conv_id = st.session_state.get("conv_id")
    messages = []
    if conv_id:
        rc = api("GET", f"/api/conversations/{conv_id}")
        if rc is not None and rc.ok:
            conv = rc.json()
            messages = conv["messages"]
            st.markdown(f"##### 💬 {conv['title']}")
        else:                                   # deleted / not yours: start fresh
            st.session_state.conv_id = conv_id = None
    if not conv_id:
        st.markdown("##### 💬 New chat")
        st.caption("Examples: How does X flow from the API to storage? · What breaks if I change `foo`? · "
                   "Does the login screenshot match the code? Follow-ups like “why does it do that?” use this chat's history.")
    thread = st.container()
    with thread:
        for m in messages:
            with st.chat_message(m["role"]):
                if m["role"] == "user":
                    st.markdown(m["content"])
                else:
                    render_answer(m["content"], m.get("payload") or {}, key=str(m["id"]))
    q = st.chat_input("Ask about this project…")
    if q:
        with thread:
            with st.chat_message("user"):
                st.markdown(q)
            with st.chat_message("assistant"):
                body = {"repo_id": repo["repo_id"], "question": q}
                if conv_id:
                    body["conversation_id"] = conv_id
                final, error = stream_answer(body)
                if final:
                    st.session_state.conv_id = final["conversation_id"]
                    st.rerun()                  # reload: the thread shows the verified answer with citations
                elif error:
                    st.error(f"{error} (not saved: ask again)")

STATUS_ICON = {"confirmed": "✅", "mapped": "🔗", "not_found": "❌", "undocumented": "📝", "unmapped": "❔"}
SEV_ICON = {"high": "🔴", "medium": "🟠", "low": "🟡", "info": "🔵"}

if SHOW_ADVANCED_TABS:
    with tab_an:
        mode = st.selectbox("Mode", ["architecture_consistency", "log_rca", "security", "impact"],
                            format_func={"architecture_consistency": "Diagram / screenshot ↔ code",
                                         "log_rca": "Log / stack trace root cause", "security": "Security scan (static)",
                                         "impact": "Change impact"}.get)
        payload = {"repo_id": repo["repo_id"], "mode": mode}
        if mode == "architecture_consistency":
            r = api("GET", f"/api/repository/{repo['repo_id']}/images")
            imgs = r.json() if r is not None and r.ok else []
            if imgs:
                opts = {f"{i['path']}" + (f"  ·  {i['kind']}" if i.get("kind") else "  ·  (no facts yet)"): i for i in imgs}
                pick = opts[st.selectbox("Image in the repository", list(opts))]
                payload["artefact_ref"] = pick["path"]
                c1, c2 = st.columns([1, 1])
                with c1:
                    show_image(pick["path"])
                with c2:
                    if pick.get("summary"):
                        st.caption(pick["summary"])
                    st.caption(f"{pick['components']} components · {pick['edges']} edges"
                               if pick.get("has_facts") else "Facts will be extracted with the vision model on first run.")
            else:
                st.info("No images were indexed for this repository.")
                payload["artefact_ref"] = st.text_input("Image path in repo")
        elif mode == "log_rca":
            payload["log_text"] = st.text_area("Paste a log / stack trace / failing test output", height=220)
        elif mode == "impact":
            payload["target"] = st.text_input("Target (path::symbol or symbol)", placeholder="src/app/service.py::Service.run")
        elif mode == "security":
            payload["target"] = st.text_input("Limit to path prefix (optional)", placeholder="src/") or None
        if st.button("Run analysis"):
            with st.spinner("Analysing…"):
                r = api("POST", "/api/analyze", json=payload)
            if r is not None and r.ok:
                out = r.json()
                st.markdown(out["summary"])
                st.markdown(f"#### Findings ({len(out['findings'])})")
                for f in out["findings"]:
                    icon = STATUS_ICON.get(f.get("status") or "", SEV_ICON.get(f.get("severity") or "", "•"))
                    sev = f" · `{f['severity']}`" if f.get("severity") and not f.get("status") else ""
                    with st.expander(f"{icon} {f['title']}{sev}"):
                        st.markdown(f["detail"])
                        if f["citations"]:
                            st.caption("Evidence: " + " · ".join(f"[{c['id']}] `{cite_label(c)}`" for c in f["citations"]))
                show_trace(out["trace"])
            elif r is not None:
                st.error(f"{r.status_code}: {r.json().get('detail')}")

if SHOW_ADVANCED_TABS:
    with tab_tests:
        target = st.text_input("Function / method (path::symbol or symbol)")
        if st.button("Generate", disabled=not target):
            with st.spinner("Writing tests…"):
                r = api("POST", "/api/generate-tests", json={"repo_id": repo["repo_id"], "target": target})
            if r is not None and r.ok:
                out = r.json()
                st.warning("Review required: these tests were NOT executed.")
                (st.success if out["syntax_valid"] else st.error)(
                    "Syntax check (ast.parse): " + ("valid" if out["syntax_valid"] else "INVALID, fix before use"))
                st.markdown(out["target_behaviour"])
                st.code(out["test_code"], language="python")
                if out.get("cases"):
                    st.dataframe([{k: v if isinstance(v, str) else str(v) for k, v in c.items()} if isinstance(c, dict)
                                  else {"case": str(c)} for c in out["cases"]], width="stretch", hide_index=True)
                if out.get("removed_unsafe"):
                    st.info("Removed for safety: " + "; ".join(out["removed_unsafe"]))
                if out["assumptions"]:
                    st.markdown("**Assumptions**\n" + "\n".join(f"- {a}" for a in out["assumptions"]))
                st.caption("Context: " + " · ".join(f"`{cite_label(c)}`" for c in out["citations"]))
            elif r is not None:
                st.error(f"{r.status_code}: {r.json().get('detail')}")

def eval_report_path(repo_id: str) -> str | None:
    """Only the selected repo's own report (eval/results/report_<repo_id>.md), never the shared report.md."""
    if not re.fullmatch(r"[A-Za-z0-9-]{1,64}", repo_id or ""):    # ids come from the API; refuse anything path-like
        return None
    return os.path.join(os.path.dirname(__file__), "..", "eval", "results", f"report_{repo_id}.md")


if SHOW_ADVANCED_TABS:
    with tab_eval:
        rid = repo["repo_id"]
        report = eval_report_path(rid)
        if report and os.path.exists(report):
            st.caption(f"Latest evaluation for this project (`{rid}`)")
            with open(report, encoding="utf-8") as fh:
                st.markdown(fh.read())
        else:
            st.info("No evaluation report found for this repository yet.")
            st.markdown("**Run Evaluation for This Repo** from the project root (API running, repo ingested). "
                        "The report appears here when it finishes:")
            st.code(f"python eval/run_eval.py --email <email> --password <password> --repo-id {rid} "
                    f"--k 5 --sleep 8 --questions <questions.yaml for this repo>", language="bash")
            st.caption("eval/questions.yaml holds gold evidence for pallets/itsdangerous only. For any other repository, "
                       "write a question file with gold evidence from that repo and pass it with --questions.")
