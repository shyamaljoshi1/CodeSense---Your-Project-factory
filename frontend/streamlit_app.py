"""Minimal CodeSense UI: login, ingest, status, chat with evidence + agent trace, analyze, tests."""
import os
import time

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
        pw = st.text_input("Password", type="password")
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
            if r is not None:
                st.success("Registered, now log in") if r.ok else st.error(r.json().get("detail"))
        st.stop()

    if st.button("Logout"):
        api("POST", "/api/auth/logout")
        st.session_state.clear()
        st.rerun()

    st.subheader("Ingest repository")
    url = st.text_input("Public GitHub URL")
    up = st.file_uploader("…or upload a ZIP", type=["zip"])
    if st.button("Ingest"):
        if up is not None:
            r = api("POST", "/api/repository/ingest", files={"file": (up.name, up.getvalue(), "application/zip")})
        else:
            r = api("POST", "/api/repository/ingest", json={"github_url": url})
        if r is not None:
            st.success(r.json()) if r.ok else st.error(r.json().get("detail"))

    r = api("GET", "/api/repository")
    repos = r.json() if r is not None and r.ok else []
    labels = {f"{x['source_ref'].split('/')[-1]} · {x['status']} · {x['repo_id'][:8]}": x for x in repos}
    choice = st.selectbox("Repository", list(labels)) if labels else None
    repo = labels.get(choice) if choice else None
    if repo:
        st.progress(min(1.0, repo["progress"]), text=f"{repo['stage']} ({repo['status']})")
        st.caption(f"commit: {repo['commit_sha']}")
        with st.expander("Counts / skipped / errors"):
            st.json({"counts": repo["counts_by_type"], "skipped": repo["skipped"], "errors": repo["errors"][:20]})
        if repo["status"] in {"queued", "running"} and st.button("Refresh"):
            time.sleep(0.5)
            st.rerun()

if not repo:
    st.info("Ingest or select a repository in the sidebar.")
    st.stop()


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
