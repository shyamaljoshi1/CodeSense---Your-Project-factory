"""Minimal CodeSense UI: login, ingest, status, chat with evidence + agent trace, analyze, tests."""
import os
import re

import requests
import streamlit as st

API = os.getenv("API_BASE_URL", "http://localhost:8000")
st.set_page_config(page_title="CodeSense", layout="wide")


def api(method: str, path: str, **kw):
    headers = kw.pop("headers", {})
    if st.session_state.get("token"):
        headers["Authorization"] = f"Bearer {st.session_state.token}"
    try:
        return requests.request(method, f"{API}{path}", headers=headers, timeout=180, **kw)
    except requests.RequestException as e:
        st.error(f"API unreachable: {e}")
        return None


# ---------------- Sidebar: auth + repos ----------------
with st.sidebar:
    st.title("CodeSense")
    if not st.session_state.get("token"):
        email = st.text_input("Email")
        pw = st.text_input("Password (min 10 characters)", type="password")
        c1, c2 = st.columns(2)
        if c1.button("Login"):
            r = api("POST", "/api/auth/login", data={"username": email, "password": pw})
            if r is not None and r.ok:
                st.session_state.token = r.json()["access_token"]
                st.rerun()
            elif r is not None:
                st.error(r.json().get("detail"))
        if c2.button("Register"):
            r = api("POST", "/api/auth/register", json={"email": email, "password": pw})
            if r is not None and r.ok:
                st.success("Registered, now log in")
            elif r is not None:
                st.error(r.json().get("detail"))
        st.stop()

    if st.button("Logout"):
        api("POST", "/api/auth/logout")
        st.session_state.clear()
        st.rerun()

    # ---------- Projects: one ingested repository (GitHub URL or ZIP) = one project ----------
    with st.expander("➕ New project (GitHub URL or ZIP)", expanded=not st.session_state.get("has_projects", True)):
        url = st.text_input("Public GitHub URL", placeholder="https://github.com/owner/repo")
        branch = st.text_input("Branch / tag (optional)", placeholder="default branch if empty")
        up = st.file_uploader("…or upload a ZIP", type=["zip"])
        if st.button("Create project", type="primary"):
            if up is not None:
                r = api("POST", "/api/repository/ingest", files={"file": (up.name, up.getvalue(), "application/zip")})
            elif not url.strip():
                st.warning("Enter a GitHub URL or upload a ZIP")
                r = None
            else:
                body = {"github_url": url.strip()}
                if branch.strip():
                    body["ref"] = branch.strip()
                r = api("POST", "/api/repository/ingest", json=body)
            if r is not None and r.ok:
                st.session_state.repo_id = r.json()["repo_id"]      # open the new project
                st.session_state.project_select = st.session_state.repo_id
                st.session_state.conv_id = None
                st.rerun()
            elif r is not None:
                st.error(r.json().get("detail"))

    r = api("GET", "/api/repository")
    repos = r.json() if r is not None and r.ok else []
    st.session_state.has_projects = bool(repos)
    repo = None
    if repos:
        st.subheader("Projects")
        ids = [x["repo_id"] for x in repos]
        by_id = {x["repo_id"]: x for x in repos}
        icon = {"ready": "✅", "ready_partial": "⚠️", "failed": "❌"}
        cur = st.session_state.get("repo_id")
        # Keyed widget: an unkeyed selectbox whose index= changes gets a new identity each switch, which discarded
        # every other pick. The key keeps one identity; code that opens a project sets "project_select" too.
        if st.session_state.get("project_select") not in ids:
            st.session_state.project_select = cur if cur in ids else ids[0]
        chosen = st.selectbox("Project", ids, key="project_select", label_visibility="collapsed",
                              format_func=lambda i: f"{icon.get(by_id[i]['status'], '⏳')} {by_id[i].get('name') or i[:8]}")
        if chosen != cur:
            st.session_state.repo_id, st.session_state.conv_id = chosen, None
        repo = by_id[chosen]
        st.caption(f"{repo['source_ref']} · {repo['status']} · {repo['chunks_indexed']} chunks")
        with st.expander("Rename project"):
            new_name = st.text_input("Project name", value=repo.get("name") or "", key=f"pname_{chosen}")
            if st.button("Save name") and new_name.strip():
                rr = api("PATCH", f"/api/repository/{chosen}", json={"name": new_name.strip()})
                if rr is not None and rr.ok:
                    st.rerun()

        # ---------- Chats of this project ----------
        if repo["status"] in {"ready", "ready_partial"}:
            st.subheader("Chats")
            if st.button("➕ New chat", width="stretch"):
                st.session_state.conv_id = None
                st.rerun()
            rc = api("GET", f"/api/repository/{chosen}/conversations")
            convs = rc.json() if rc is not None and rc.ok else []
            if not convs:
                st.caption("No saved chats yet: ask a question to start one.")
            for c in convs:
                active = c["id"] == st.session_state.get("conv_id")
                label = ("▶ " if active else "") + c["title"][:40] + f"  ({c['message_count'] // 2})"
                if st.button(label, key=f"conv_{c['id']}", width="stretch", type="primary" if active else "secondary"):
                    st.session_state.conv_id = c["id"]
                    st.rerun()
            active = next((c for c in convs if c["id"] == st.session_state.get("conv_id")), None)
            if active:
                with st.expander("Manage this chat"):
                    title = st.text_input("Title", value=active["title"], key=f"ctitle_{active['id']}")
                    c1, c2 = st.columns(2)
                    if c1.button("Rename") and title.strip():
                        api("PATCH", f"/api/conversations/{active['id']}", json={"title": title.strip()})
                        st.rerun()
                    if c2.button("Delete chat"):
                        api("DELETE", f"/api/conversations/{active['id']}")
                        st.session_state.conv_id = None
                        st.rerun()

if not repo:
    st.info("Create a project in the sidebar: paste a public GitHub URL or upload a ZIP.")
    st.stop()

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


@st.fragment(run_every=2)
def live_status(repo_id: str) -> None:
    r = api("GET", f"/api/repository/{repo_id}/status")
    if r is None or not r.ok:
        st.warning("Could not load status")
        return
    x = r.json()
    render_status(x)
    if x["status"] not in RUNNING:
        st.rerun(scope="app")  # job finished: reload the whole page (sidebar label, tabs)


if repo["status"] in RUNNING:
    live_status(repo["repo_id"])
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


tab_chat, tab_an, tab_tests, tab_eval = st.tabs(["Chat", "Analyze", "Generate tests", "Evaluation"])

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


with tab_chat:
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
                with st.spinner("Investigating…"):
                    body = {"repo_id": repo["repo_id"], "question": q}
                    if conv_id:
                        body["conversation_id"] = conv_id
                    r = api("POST", "/api/chat", json=body)
                if r is not None and r.ok:
                    out = r.json()
                    st.session_state.conv_id = out["conversation_id"]
                    st.rerun()                  # reload: the thread and the sidebar chat list show the new turn
                elif r is not None:
                    st.error(f"{r.status_code}: {r.json().get('detail')} (not saved: ask again)")

STATUS_ICON = {"confirmed": "✅", "mapped": "🔗", "not_found": "❌", "undocumented": "📝", "unmapped": "❔"}
SEV_ICON = {"high": "🔴", "medium": "🟠", "low": "🟡", "info": "🔵"}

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
