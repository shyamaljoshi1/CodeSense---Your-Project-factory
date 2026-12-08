import { useEffect, useState, type FormEvent } from "react";
import { api } from "../api/client";
import type { AnalyzeMode, AnalyzeOut, RepoImage as RepoImageT } from "../api/types";
import { Markdown } from "../components/Answer";
import { ErrorBanner, NoProject, NotReady, PageHead, PageSkeleton } from "../components/common";
import { CitationChips, RepoImage, TraceList } from "../components/Evidence";
import { isReady, projectName, SEVERITY_CHIP, STATUS_CHIP } from "../lib/format";
import { useRouteProject } from "../state/useProject";

const MODES: Array<{ id: AnalyzeMode; title: string; desc: string }> = [
  { id: "architecture_consistency", title: "Architecture check", desc: "Compare a diagram or screenshot with the code: what is mapped, confirmed, missing or undocumented." },
  { id: "log_rca", title: "Log root cause", desc: "Paste a log or stack trace. Frames are matched to code and the likely cause is explained." },
  { id: "security", title: "Security review", desc: "Bandit plus regex rules for secrets, injection and unsafe calls. Repository code is never run; every finding is labelled potential." },
  { id: "impact", title: "Change impact", desc: "Name a file or symbol. Its callers and the files that import it are traced two levels through the code graph." },
];

export function AnalyzePage() {
  const { repoId, project, loaded } = useRouteProject();
  const [mode, setMode] = useState<AnalyzeMode>("architecture_consistency");
  const [images, setImages] = useState<RepoImageT[] | null>(null);
  const [imgErr, setImgErr] = useState<unknown>(null);
  const [artefact, setArtefact] = useState("");
  const [logText, setLogText] = useState("");
  const [prefix, setPrefix] = useState("");
  const [target, setTarget] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [result, setResult] = useState<AnalyzeOut | null>(null);
  const ready = isReady(project);

  useEffect(() => {
    if (!ready) return;
    setImages(null);
    api.images(repoId).then((xs) => { setImages(xs); if (xs.length) setArtefact((a) => a || xs[0].path); }).catch(setImgErr);
  }, [repoId, ready]);

  if (!project) return loaded ? <><PageHead title="Analyze" /><NoProject /></> : <PageSkeleton />;
  if (!ready) return <><PageHead title="Analyze" sub={projectName(project)} /><NotReady project={project} /></>;

  const canRun = !busy && (mode === "architecture_consistency" ? !!artefact
    : mode === "log_rca" ? !!logText.trim() : mode === "impact" ? !!target.trim() : true);

  const run = async (e: FormEvent) => {
    e.preventDefault();
    if (!canRun) return;
    setBusy(true); setError(null); setResult(null);
    try {
      setResult(await api.analyze({
        repo_id: repoId, mode,
        artefact_ref: mode === "architecture_consistency" ? artefact : null,
        log_text: mode === "log_rca" ? logText : null,
        target: mode === "security" ? (prefix.trim() || null) : mode === "impact" ? target.trim() : null,
      }));
    } catch (err) { setError(err); } finally { setBusy(false); }
  };

  const img = images?.find((i) => i.path === artefact);
  const counts: Record<string, number> = {};
  for (const f of result?.findings ?? []) if (f.status) counts[f.status] = (counts[f.status] ?? 0) + 1;

  return (
    <>
      <PageHead title="Analyze" sub={<>Project: <b>{projectName(project)}</b>. Each finding cites the code it is based on.</>} />
      <form className="stack" style={{ gap: 20 }} onSubmit={run}>
        <div className="tiles" role="radiogroup" aria-label="Analysis mode" style={{ gridTemplateColumns: "repeat(auto-fit,minmax(220px,1fr))" }}>
          {MODES.map((m) => (
            <label key={m.id} className={`card tight select-card ${mode === m.id ? "selected" : ""}`}>
              <span className="row" style={{ gap: 8 }}>
                <input type="radio" name="mode" value={m.id} checked={mode === m.id} onChange={() => { setMode(m.id); setResult(null); setError(null); }} />
                <b>{m.title}</b>
              </span>
              <span className="small muted">{m.desc}</span>
            </label>
          ))}
        </div>

        <div className="card">
          {mode === "architecture_consistency" && (
            <>
              <ErrorBanner error={imgErr} />
              {images === null && !imgErr && <div className="row"><span className="spinner" /> Loading images…</div>}
              {images && images.length === 0 && (
                <div className="banner warn"><span>No diagrams or screenshots were found in this repository, so there is nothing to compare.</span></div>
              )}
              {images && images.length > 0 && (
                <div className="grid-2">
                  <div className="fld">
                    <label htmlFor="art">Diagram or screenshot</label>
                    <select id="art" value={artefact} onChange={(e) => setArtefact(e.target.value)}>
                      {images.map((i) => <option key={i.path} value={i.path}>{i.path}{i.kind ? ` (${i.kind})` : ""}</option>)}
                    </select>
                    {img && (
                      <div className="row xs" style={{ gap: 6, marginTop: 6 }}>
                        <span className={`chip ${img.has_facts ? "ok" : "warn"}`}>{img.has_facts ? "Facts extracted" : "No facts extracted"}</span>
                        <span className="chip">{img.components} components</span>
                        <span className="chip">{img.edges} edges</span>
                      </div>
                    )}
                    {img?.summary && <p className="small muted" style={{ marginTop: 6 }}>{img.summary}</p>}
                    {img && img.referenced_from.length > 0 && (
                      <p className="xs muted">Referenced from <span className="mono">{img.referenced_from.join(", ")}</span></p>
                    )}
                  </div>
                  {img && <RepoImage repoId={repoId} path={img.path} height={220} />}
                </div>
              )}
            </>
          )}
          {mode === "log_rca" && (
            <div className="fld">
              <label htmlFor="log">Log or stack trace</label>
              <textarea id="log" rows={10} className="mono" placeholder="Paste the error output here" value={logText}
                onChange={(e) => setLogText(e.target.value)} />
            </div>
          )}
          {mode === "security" && (
            <div className="fld">
              <label htmlFor="pfx">Path prefix (optional)</label>
              <input id="pfx" placeholder="for example backend/app/api" value={prefix} onChange={(e) => setPrefix(e.target.value)} />
              <span className="hint">Leave empty to review the whole repository.</span>
            </div>
          )}
          {mode === "impact" && (
            <div className="fld">
              <label htmlFor="tgt">File or symbol</label>
              <input id="tgt" placeholder="for example app/services/auth.py or verify_token" value={target}
                onChange={(e) => setTarget(e.target.value)} />
            </div>
          )}
          <ErrorBanner error={error} />
          <button type="submit" className="btn btn-p" disabled={!canRun} style={{ alignSelf: "flex-start" }}>
            {busy && <span className="spinner" />}{busy ? "Analyzing…" : "Run analysis"}
          </button>
        </div>
      </form>

      {result && (
        <section className="stack" style={{ gap: 16 }} aria-label="Results">
          <div className="card">
            <h2>Summary</h2>
            <Markdown text={result.summary} />
          </div>
          {result.mode === "architecture_consistency" && Object.keys(counts).length > 0 && (
            <div className="tiles">
              {Object.entries(STATUS_CHIP).filter(([k]) => counts[k]).map(([k, v]) => (
                <div key={k} className="tile"><b>{counts[k]}</b><span><span className={`chip ${v.cls}`}>{v.label}</span></span></div>
              ))}
            </div>
          )}
          <div className="card">
            <h2>Findings ({result.findings.length})</h2>
            {result.findings.length === 0 && <p className="muted">No findings.</p>}
            {result.findings.map((f, i) => (
              <details key={i} className="card tight" open={i < 3}>
                <summary style={{ cursor: "pointer", display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
                  <b style={{ flex: "1 1 200px" }}>{f.title}</b>
                  {f.severity && <span className={`chip ${SEVERITY_CHIP[f.severity] ?? ""}`}>{f.severity}</span>}
                  {f.status && <span className={`chip ${STATUS_CHIP[f.status]?.cls ?? ""}`}>{STATUS_CHIP[f.status]?.label ?? f.status}</span>}
                </summary>
                <Markdown text={f.detail} />
                {f.citations.length > 0 && <CitationChips citations={f.citations} />}
              </details>
            ))}
          </div>
          {result.trace.length > 0 && (
            <div className="card"><h2>Trace</h2><TraceList trace={result.trace} /></div>
          )}
        </section>
      )}
    </>
  );
}
