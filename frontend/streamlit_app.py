"""Minimal CodeSense UI: login, ingest, status, chat with evidence + agent trace, analyze, tests."""
import os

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

    st.subheader("Ingest repository")
    url = st.text_input("Public GitHub URL", placeholder="https://github.com/owner/repo")
    branch = st.text_input("Branch / tag (optional)", placeholder="default branch if empty")
    up = st.file_uploader("…or upload a ZIP", type=["zip"])
    if st.button("Ingest"):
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
            st.success(f"Queued: {r.json()['repo_id']}")
        elif r is not None:
            st.error(r.json().get("detail"))

    r = api("GET", "/api/repository")
    repos = r.json() if r is not None and r.ok else []
    labels = {f"{x['source_ref'].split('/')[-1]}{'@' + x['branch'] if x.get('branch') else ''} · {x['status']} · {x['repo_id'][:8]}": x
              for x in repos}
    choice = st.selectbox("Repository", list(labels)) if labels else None
    repo = labels.get(choice) if choice else None
    if repo:
        st.caption(f"{repo['status']} · {repo['chunks_indexed']} chunks stored")

if not repo:
    st.info("Ingest or select a repository in the sidebar.")
    st.stop()

STAGES = ["fetching", "detecting", "parsing", "vision", "embedding", "graphing"]
STAGE_LABEL = {"fetching": "Fetch", "detecting": "Scan", "parsing": "Parse", "vision": "Images",
               "embedding": "Embed + store", "graphing": "Graph"}
RUNNING = {"queued", "running"}


def render_status(x: dict) -> None:
    name = x["source_ref"].rstrip("/").split("/")[-1] + (f" @ {x['branch']}" if x.get("branch") else "")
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


def show_evidence(evidence, citations=None):
    with st.expander(f"Evidence ({len(evidence)})", expanded=False):
        for e in evidence:
            c = e["citation"]
            loc = c.get("image_ref") or (f"{c['path']}:L{c['start_line']}-L{c['end_line']}" if c.get("start_line") else c["path"])
            flag = " ⚠️ flagged" if e.get("injection_flag") else ""
            st.markdown(f"**[{e['id']}] {loc}** · `{e['source_tool']}`{flag}")
            st.code(e["snippet"][:3000])


tab_chat, tab_an, tab_tests = st.tabs(["Chat", "Analyze", "Generate tests"])

with tab_chat:
    q = st.text_area("Ask about the repository")
    if st.button("Ask", disabled=not q):
        with st.spinner("Investigating…"):
            r = api("POST", "/api/chat", json={"repo_id": repo["repo_id"], "question": q})
        if r is not None and r.ok:
            out = r.json()
            if out["abstained"]:
                st.warning("Abstained: not enough evidence")
            st.markdown(out["answer"])  # markdown only, unsafe HTML disabled (P6)
            show_evidence(out["evidence"])
            with st.expander("Agent trace"):
                st.json(out["trace"])
        elif r is not None:
            st.error(f"{r.status_code}: {r.json().get('detail')}")

with tab_an:
    mode = st.selectbox("Mode", ["architecture_consistency", "log_rca", "security", "impact"])
    payload = {"repo_id": repo["repo_id"], "mode": mode}
    if mode == "architecture_consistency":
        payload["artefact_ref"] = st.text_input("Image path in repo (e.g. docs/assets/architecture.png)")
    elif mode == "log_rca":
        payload["log_text"] = st.text_area("Paste log / stack trace", height=200)
    elif mode == "impact":
        payload["target"] = st.text_input("Target (path::symbol)")
    if st.button("Run analysis"):
        with st.spinner("Analysing…"):
            r = api("POST", "/api/analyze", json=payload)
        if r is not None and r.ok:
            out = r.json()
            st.markdown(out["summary"])
            for f in out["findings"]:
                st.markdown(f"- **{f['title']}** {('· ' + f['severity']) if f.get('severity') else ''}\n\n  {f['detail']}")
            with st.expander("Trace"):
                st.json(out["trace"])
        elif r is not None:
            st.error(f"{r.status_code}: {r.json().get('detail')}")

with tab_tests:
    target = st.text_input("Function / method (path::symbol)")
    if st.button("Generate", disabled=not target):
        r = api("POST", "/api/generate-tests", json={"repo_id": repo["repo_id"], "target": target})
        if r is not None and r.ok:
            out = r.json()
            st.warning("Review required: these tests were NOT executed.")
            st.markdown(out["target_behaviour"])
            st.code(out["test_code"], language="python")
            st.write(out["assumptions"])
        elif r is not None:
            st.error(f"{r.status_code}: {r.json().get('detail')}")
