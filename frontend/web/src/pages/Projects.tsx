import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import type { StatusOut } from "../api/types";
import { ErrorBanner, PageHead, StatusChip, SkeletonCards } from "../components/common";
import { IconGrid, IconList, IconPlus, IconUpload, IconX } from "../components/Icons";
import { Seg } from "../components/Seg";
import { fmtInt, isReady, projectName, RUNNING, shortSha } from "../lib/format";
import { useProjects } from "../state/projects";

const STAGES: Array<[string, string]> = [
  ["fetching", "Fetch"], ["detecting", "Scan"], ["parsing", "Parse"], ["vision", "Images"],
  ["embedding", "Embed + store"], ["graphing", "Graph"],
];
const VIEW_KEY = "cs-projects-view";
const GH_RE = /^https:\/\/github\.com\/[\w.-]+\/[\w.-]+\/?$/;

function NewProject({ onCreated, onClose }: { onCreated: (id: string) => void; onClose: () => void }) {
  const { upsert } = useProjects();
  const [src, setSrc] = useState<"github" | "zip">("github");
  const [url, setUrl] = useState("");
  const [ref, setRef] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  const urlBad = src === "github" && url.trim() !== "" && !GH_RE.test(url.trim());
  const canSubmit = !busy && (src === "github" ? GH_RE.test(url.trim()) : !!file);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!canSubmit) return;
    setBusy(true);
    setError(null);
    try {
      const out = src === "github" ? await api.ingestUrl(url.trim(), ref.trim() || undefined) : await api.ingestZip(file!);
      try { upsert(await api.status(out.repo_id)); } catch { /* the poller will pick it up */ }
      setUrl(""); setRef(""); setFile(null);
      if (fileRef.current) fileRef.current.value = "";
      onCreated(out.repo_id);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  return (
    <form className="card np-form" onSubmit={submit}>
      <div className="spread">
        <h2 id="np-title">New project</h2>
        <button type="button" className="icon-btn" onClick={onClose} aria-label="Close" title="Close"><IconX /></button>
      </div>
      <Seg role="tablist" aria-label="Source">
        <button type="button" role="tab" aria-selected={src === "github"} onClick={() => setSrc("github")}>GitHub URL</button>
        <button type="button" role="tab" aria-selected={src === "zip"} onClick={() => setSrc("zip")}>ZIP file</button>
      </Seg>
      {src === "github" ? (
        <div key="github" className="stack swap-in" style={{ gap: 16 }}>
          <div className="fld">
            <label htmlFor="gh">Public repository URL</label>
            <input id="gh" className={`inp${urlBad ? " err" : ""}`} placeholder="https://github.com/owner/repo" value={url}
              onChange={(e) => setUrl(e.target.value)} aria-invalid={urlBad} />
            {urlBad && <span className="hint" style={{ color: "var(--bad)" }}>Use https://github.com/owner/repo.</span>}
          </div>
          <div className="fld">
            <label htmlFor="ref">Branch, tag or commit (optional)</label>
            <input id="ref" placeholder="default branch" value={ref} onChange={(e) => setRef(e.target.value)} />
          </div>
          <p className="hint">Public repositories only. One branch is cloned at depth 1 without submodules; the clone times out after 180 seconds.</p>
        </div>
      ) : (
        <div key="zip" className="stack swap-in" style={{ gap: 16 }}>
          <div className="fld">
            <label htmlFor="zip">Repository archive</label>
            <label htmlFor="zip" className="drop">
              <IconUpload />
              <span>{file ? `${file.name} · ${(file.size / 1048576).toFixed(1)} MB` : "Choose a .zip file"}</span>
            </label>
            <input ref={fileRef} id="zip" type="file" accept=".zip,application/zip" className="sr-only"
              onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
          </div>
          <p className="hint">Up to 200 MB, 1 GB uncompressed and 20,000 files. Encrypted archives, absolute paths and ../ traversal are rejected before indexing starts.</p>
        </div>
      )}
      <ErrorBanner error={error} />
      <div className="row" style={{ gap: 10, justifyContent: "flex-end" }}>
        <button type="button" className="btn btn-s" onClick={onClose}>Cancel</button>
        <button type="submit" className="btn btn-p" disabled={!canSubmit}>
          {busy && <span className="spinner" />}Create project
        </button>
      </div>
    </form>
  );
}

/** The new-project form in a modal dialog (Esc, backdrop click or Cancel closes it). */
function NewProjectDialog({ open, onClose, onCreated }: { open: boolean; onClose: () => void; onCreated: (id: string) => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) { d.showModal(); d.querySelector<HTMLElement>("#gh")?.focus(); }
    if (!open && d.open) d.close();
  }, [open]);
  return (
    <dialog ref={ref} className="np-dialog" aria-labelledby="np-title" onClose={onClose}
      onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      {open && <NewProject onClose={onClose} onCreated={(id) => { onClose(); onCreated(id); }} />}
    </dialog>
  );
}

function ProjectRow({ p, selected, onSelect }: { p: StatusOut; selected: boolean; onSelect: () => void }) {
  const { upsert, remove } = useProjects();
  const [editing, setEditing] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [name, setName] = useState(projectName(p));
  const [error, setError] = useState<unknown>(null);

  const doDelete = async () => {
    setDeleting(true); setError(null);
    try { await remove(p.repo_id); }   // the row unmounts on success
    catch (e) { setError(e); setDeleting(false); setConfirming(false); }
  };

  const save = async () => {
    const n = name.trim();
    if (!n || n === projectName(p)) { setEditing(false); return; }
    try { upsert(await api.renameRepo(p.repo_id, n)); setEditing(false); setError(null); }
    catch (e) { setError(e); }
  };

  return (
    <div className={`card tight select-card ${selected ? "selected" : ""}`}
      onClick={onSelect} role="button" tabIndex={0} onKeyDown={(e) => { if (e.key === "Enter" && !editing) onSelect(); }}
      aria-pressed={selected}>
      <div className="spread">
        {editing ? (
          <div className="row" onClick={(e) => e.stopPropagation()} style={{ flex: 1 }}>
            <input className="inp" autoFocus value={name} maxLength={120} aria-label="Project name" style={{ flex: 1, minWidth: 160 }}
              onChange={(e) => setName(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter") void save(); if (e.key === "Escape") setEditing(false); }} />
            <button type="button" className="btn btn-p btn-sm" onClick={() => void save()}>Save</button>
            <button type="button" className="btn btn-s btn-sm" onClick={() => { setEditing(false); setName(projectName(p)); }}>Cancel</button>
          </div>
        ) : (
          <div className="proj-id">
            <span className="proj-initial" aria-hidden="true">{projectName(p).charAt(0).toUpperCase()}</span>
            <div className="stack" style={{ gap: 2, minWidth: 0 }}>
            <b className="proj-name">{projectName(p)}</b>
            <span className="mono xs muted proj-src" title={`${p.source_ref}${p.branch ? ` @ ${p.branch}` : ""}`}>{p.source_ref}{p.branch ? ` @ ${p.branch}` : ""}</span>
            </div>
          </div>
        )}
        {!editing && (
          <div className="row proj-actions" onClick={(e) => e.stopPropagation()}>
            <StatusChip status={p.status} stage={p.stage} />
            <button type="button" className="btn btn-s btn-sm" onClick={() => setEditing(true)} disabled={deleting}>Rename</button>
            <button type="button" className="btn btn-s btn-sm btn-danger" onClick={() => setConfirming(true)}
              disabled={deleting || confirming} title="Delete this project">Delete</button>
            {isReady(p) && <Link className="btn btn-p btn-sm" to={`/p/${p.repo_id}/chat`}>Open</Link>}
          </div>
        )}
      </div>
      {confirming && (
        <div className="banner bad proj-confirm" role="alertdialog" aria-label={`Delete ${projectName(p)}`}
          onClick={(e) => e.stopPropagation()} onKeyDown={(e) => { if (e.key === "Escape" && !deleting) setConfirming(false); }}>
          <span>
            Delete <b>{projectName(p)}</b> <span className="mono xs">({p.repo_id.slice(0, 8)})</span> permanently?
            Only this project is deleted, other projects from the same repository are kept. This removes its index (chunks, embeddings, code graph, image facts),
            all its chats and the downloaded files.{RUNNING.has(p.status) ? " Indexing in progress is stopped." : ""} This cannot be undone.
          </span>
          <div className="row">
            <button type="button" className="btn btn-sm btn-danger-solid" autoFocus onClick={() => void doDelete()} disabled={deleting}>
              {deleting ? "Deleting…" : "Delete permanently"}
            </button>
            <button type="button" className="btn btn-s btn-sm" onClick={() => setConfirming(false)} disabled={deleting}>Cancel</button>
          </div>
        </div>
      )}
      {RUNNING.has(p.status) && (
        <div className="progress live" aria-label="Indexing progress"><div style={{ width: `${Math.round(p.progress * 100)}%` }} /></div>
      )}
      <ErrorBanner error={error} />
    </div>
  );
}

function StatusPanel({ p }: { p: StatusOut }) {
  const failedAt = p.status === "failed" ? /failed at (\w+)/.exec(p.detail ?? "")?.[1] : undefined;
  const stageIdx = STAGES.findIndex(([k]) => k === (failedAt ?? p.stage));
  const done = p.stage === "done" || isReady(p);
  const skipped = Object.values(p.skipped).reduce((a, b) => a + b, 0);
  const files = Object.values(p.counts_by_type).reduce((a, b) => a + b, 0);
  const pct = Math.round(p.progress * 100);
  return (
    <div className="card">
      <div className="spread">
        <h2>{projectName(p)}</h2>
        <StatusChip status={p.status} stage={p.stage} />
      </div>
      <div className="stack" style={{ gap: 6 }}>
        <div className={`progress ${RUNNING.has(p.status) ? "live" : ""}`} role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100} aria-label="Indexing progress">
          <div style={{ width: `${pct}%` }} />
        </div>
        <span className="mono xs muted">{pct}% · {p.detail || p.stage}</span>
      </div>
      <ol className="track" aria-label="Stages">
        {STAGES.map(([k, label], i) => {
          const state = p.status === "failed" && i === stageIdx ? "bad" : done || i < stageIdx ? "ok" : i === stageIdx ? "info" : "";
          const cls = state === "ok" ? "done" : state === "info" ? "now" : state === "bad" ? "fail" : "";
          return <li key={k} className={cls} aria-current={cls === "now" ? "step" : undefined}><i /><span>{label}</span></li>;
        })}
      </ol>
      <div className="tiles">
        <div className="tile"><b>{fmtInt(files)}</b><span>Files</span></div>
        <div className="tile"><b>{fmtInt(p.chunks_indexed)}</b><span>Chunks</span></div>
        <div className="tile"><b>{fmtInt(skipped)}</b><span>Skipped files</span></div>
        {p.errors.length > 0 && <div className="tile"><b style={{ color: "var(--warn)" }}>{fmtInt(p.errors.length)}</b><span>Errors</span></div>}
      </div>
      {p.status === "failed" && <div className="banner bad"><span>{p.detail || "Indexing failed."} Create the project again.</span></div>}
      {isReady(p) && (
        <div className={`banner ${p.status === "ready" ? "ok" : "warn"}`}>
          <span>{p.status === "ready" ? "Chat, Analyze and Generate tests are unlocked." :
            "Ready with warnings: some files were skipped or failed. Chat, Analyze and Generate tests are unlocked."}</span>
        </div>
      )}
      {RUNNING.has(p.status) && <div className="banner info"><span>Chat, Analyze and Generate tests unlock when indexing finishes. Status refreshes every 3 seconds.</span></div>}
      <details>
        <summary style={{ cursor: "pointer", fontWeight: 600 }}>Details</summary>
        <div className="stack small" style={{ gap: 8, marginTop: 10 }}>
          <div><span className="muted">Source: </span><span className="mono">{p.source_type} · {p.source_ref}</span></div>
          {p.branch && <div><span className="muted">Branch: </span><span className="mono">{p.branch}</span></div>}
          {p.commit_sha && <div><span className="muted">Commit: </span><span className="mono" title={p.commit_sha}>{shortSha(p.commit_sha)}</span></div>}
          <div><span className="muted">Project id: </span><span className="mono">{p.repo_id}</span></div>
          {Object.keys(p.counts_by_type).length > 0 && (
            <div className="row" style={{ gap: 6 }}>
              <span className="muted">Indexed by type:</span>
              {Object.entries(p.counts_by_type).map(([k, v]) => <span key={k} className="chip">{k} {v}</span>)}
            </div>
          )}
          {Object.keys(p.skipped).length > 0 && (
            <div className="row" style={{ gap: 6 }}>
              <span className="muted">Skipped:</span>
              {Object.entries(p.skipped).map(([k, v]) => <span key={k} className="chip warn">{k} {v}</span>)}
            </div>
          )}
          {p.errors.length > 0 && <pre className="code" style={{ maxHeight: 220, overflow: "auto" }}>{JSON.stringify(p.errors, null, 2)}</pre>}
        </div>
      </details>
      {isReady(p) && (
        <div className="row">
          <Link className="btn btn-p" to={`/p/${p.repo_id}/chat`}>Open chat</Link>
          <Link className="btn btn-s" to={`/p/${p.repo_id}/analyze`}>Analyze</Link>
          <Link className="btn btn-s" to={`/p/${p.repo_id}/tests`}>Generate tests</Link>
        </div>
      )}
    </div>
  );
}

export function ProjectsPage() {
  const { projects, loaded, error, get, remember, lastId } = useProjects();
  const [params, setParams] = useSearchParams();
  const openId = params.get("open");
  const selected = get(openId) ?? get(lastId) ?? projects[0];

  useEffect(() => { if (openId && get(openId)) remember(openId); }, [openId, get, remember]);

  const select = (id: string) => { remember(id); setParams({ open: id }, { replace: true }); };
  const [adding, setAdding] = useState(false);
  const [view, setView] = useState<"list" | "grid">(() => {
    try { return localStorage.getItem(VIEW_KEY) === "grid" ? "grid" : "list"; } catch { return "list"; }
  });
  const chooseView = (v: "list" | "grid") => {
    setView(v);
    try { localStorage.setItem(VIEW_KEY, v); } catch { /* ignore */ }
  };

  return (
    <>
      <PageHead title="Projects" sub="Each project is one indexed repository. Chats, analyses and tests run against the open project.">
        <button type="button" className="btn btn-p" onClick={() => setAdding(true)}><IconPlus /> Add new project</button>
      </PageHead>
      <NewProjectDialog open={adding} onClose={() => setAdding(false)} onCreated={select} />
      {error && <div className="banner bad" role="alert"><span>{error}</span></div>}
      <div className="grid-2">
        <div className="stack" style={{ gap: 16 }}>
          <div className="spread">
            <h2>Your projects</h2>
            <div className="view-toggle" role="radiogroup" aria-label="Project view">
              <button type="button" role="radio" aria-checked={view === "list"} title="List view" aria-label="List view"
                onClick={() => chooseView("list")}><IconList /></button>
              <button type="button" role="radio" aria-checked={view === "grid"} title="Grid view" aria-label="Grid view"
                onClick={() => chooseView("grid")}><IconGrid /></button>
            </div>
          </div>
          {!loaded && <SkeletonCards count={3} />}
          {loaded && projects.length === 0 && (
            <div className="card np-empty">
              <p className="muted">No projects yet. Index a public GitHub repository or upload a ZIP to start asking questions.</p>
              <button type="button" className="btn btn-p" onClick={() => setAdding(true)}><IconPlus /> Add new project</button>
            </div>
          )}
          {projects.length > 0 && (
            <div key={view} className={`proj-list ${view} swap-in`}>
              {projects.map((p) => (
                <ProjectRow key={p.repo_id} p={p} selected={selected?.repo_id === p.repo_id} onSelect={() => select(p.repo_id)} />
              ))}
            </div>
          )}
        </div>
        <div className="stack" style={{ gap: 16, position: "sticky", top: 24 }}>
          {!loaded && (
            <div className="card skel-stack" style={{ gap: 14 }} aria-busy="true" aria-label="Loading">
              <span className="skel skel-line" style={{ width: "40%", height: 18 }} />
              <span className="skel" style={{ width: "100%", height: 10, borderRadius: 999 }} />
              <div className="row" style={{ gap: 10 }}>{[0, 1, 2, 3].map((i) => <span key={i} className="skel" style={{ flex: 1, height: 70, borderRadius: 16 }} />)}</div>
            </div>
          )}
          {selected ? <StatusPanel p={selected} /> : loaded && (
            <div className="card"><h2>Indexing status</h2><p className="muted">Add a project to see its indexing progress here.</p></div>
          )}
        </div>
      </div>
    </>
  );
}
