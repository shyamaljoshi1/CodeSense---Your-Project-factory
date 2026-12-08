import { useState, type FormEvent } from "react";
import { api } from "../api/client";
import type { GenerateTestsOut } from "../api/types";
import { ErrorBanner, NoProject, NotReady, PageHead, PageSkeleton } from "../components/common";
import { CitationChips } from "../components/Evidence";
import { IconCheck, IconWarn } from "../components/Icons";
import { isReady, projectName } from "../lib/format";
import { useRouteProject } from "../state/useProject";

function fileName(target: string): string {
  const sym = target.split(/[/.:]/).filter(Boolean).pop() ?? "target";
  return `test_${sym.replace(/[^A-Za-z0-9_]/g, "_")}.py`;
}

export function TestsPage() {
  const { repoId, project, loaded } = useRouteProject();
  const [target, setTarget] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [out, setOut] = useState<GenerateTestsOut | null>(null);
  const [usedTarget, setUsedTarget] = useState("");
  const [copied, setCopied] = useState(false);

  if (!project) return loaded ? <><PageHead title="Generate tests" /><NoProject /></> : <PageSkeleton />;
  if (!isReady(project)) return <><PageHead title="Generate tests" sub={projectName(project)} /><NotReady project={project} /></>;

  const run = async (e: FormEvent) => {
    e.preventDefault();
    const t = target.trim();
    if (!t || busy) return;
    setBusy(true); setError(null); setOut(null);
    try { setOut(await api.generateTests(repoId, t)); setUsedTarget(t); } catch (err) { setError(err); } finally { setBusy(false); }
  };

  const copy = async () => {
    if (!out) return;
    try { await navigator.clipboard.writeText(out.test_code); setCopied(true); setTimeout(() => setCopied(false), 1500); } catch { /* blocked */ }
  };
  const download = () => {
    if (!out) return;
    const url = URL.createObjectURL(new Blob([out.test_code], { type: "text/x-python" }));
    const a = document.createElement("a");
    a.href = url; a.download = fileName(usedTarget); a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <>
      <PageHead title="Generate tests" sub={<>Project: <b>{projectName(project)}</b>. Drafts pytest tests from the code and its documentation.</>} />
      <form className="card" onSubmit={run}>
        <div className="fld">
          <label htmlFor="t">Function, class or file</label>
          <div className="row" style={{ flexWrap: "nowrap" }}>
            <input id="t" className="inp" style={{ flex: 1 }} placeholder="for example app/services/auth.py:verify_token"
              value={target} onChange={(e) => setTarget(e.target.value)} />
            <span className="chip teal">pytest</span>
          </div>
        </div>
        <p className="hint">Generated tests are not executed. Unsafe calls (network, subprocess, file deletion) are removed before you see the code.</p>
        <ErrorBanner error={error} />
        <button type="submit" className="btn btn-p" disabled={busy || !target.trim()} style={{ alignSelf: "flex-start" }}>
          {busy && <span className="spinner" />}{busy ? "Generating…" : "Generate"}
        </button>
      </form>

      {out && (
        <div className="grid-2">
          <div className="stack" style={{ gap: 16 }}>
            {out.review_required && (
              <div className="banner warn"><IconWarn /><span>Review required before use: these tests were generated and have not been run.</span></div>
            )}
            <div className="card">
              <div className="row">
                <h2 style={{ flex: 1 }}>Target behaviour</h2>
                <span className={`chip ${out.syntax_valid ? "ok" : "bad"}`}>
                  {out.syntax_valid ? <><IconCheck /> Syntax valid</> : "Syntax invalid"}</span>
                <span className="chip">{out.executed ? "Executed" : "Not executed"}</span>
              </div>
              <p>{out.target_behaviour}</p>
            </div>
            {out.cases.length > 0 && (
              <div className="card">
                <h2>Cases ({out.cases.length})</h2>
                <ul className="stack" style={{ gap: 8, paddingLeft: 18, margin: 0 }}>
                  {out.cases.map((c, i) => (
                    <li key={i}><span className="mono small">{String(c.name ?? `case ${i + 1}`)}</span>
                      {c.intent ? <span className="muted"> · {String(c.intent)}</span> : null}</li>
                  ))}
                </ul>
              </div>
            )}
            {out.removed_unsafe.length > 0 && (
              <div className="card">
                <h2>Removed as unsafe</h2>
                <ul style={{ margin: 0, paddingLeft: 18 }}>{out.removed_unsafe.map((x, i) => <li key={i} className="mono small">{x}</li>)}</ul>
              </div>
            )}
            {out.assumptions.length > 0 && (
              <div className="card">
                <h2>Assumptions</h2>
                <ul style={{ margin: 0, paddingLeft: 18 }}>{out.assumptions.map((x, i) => <li key={i}>{x}</li>)}</ul>
              </div>
            )}
            {out.citations.length > 0 && (
              <div className="card"><h2>Context used</h2><CitationChips citations={out.citations} /></div>
            )}
          </div>
          <div className="card" style={{ position: "sticky", top: 24 }}>
            <div className="spread">
              <span className="mono small">{fileName(usedTarget)}</span>
              <div className="row">
                <button type="button" className="btn btn-s btn-sm" onClick={() => void copy()}>{copied ? "Copied" : "Copy"}</button>
                <button type="button" className="btn btn-s btn-sm" onClick={download}>Download</button>
              </div>
            </div>
            <pre className="code" style={{ maxHeight: "70vh", overflow: "auto" }}><code>{out.test_code}</code></pre>
          </div>
        </div>
      )}
    </>
  );
}
