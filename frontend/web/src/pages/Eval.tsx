import { useEffect, useState } from "react";
import { api } from "../api/client";
import { Markdown } from "../components/Answer";
import { ErrorBanner, NoProject, PageHead, PageSkeleton, SkeletonCards } from "../components/common";
import { projectName } from "../lib/format";
import { useRouteProject } from "../state/useProject";

/** Reads the first Markdown table under a "Summary" heading as metric/value pairs. */
function summaryMetrics(md: string): Array<[string, string]> {
  const lines = md.split(/\r?\n/);
  const start = lines.findIndex((l) => /^#+\s*(\d+\.\s*)?summary\b/i.test(l.trim()));
  if (start < 0) return [];
  const out: Array<[string, string]> = [];
  let inTable = false;
  let valueCol = -1;
  for (const raw of lines.slice(start + 1)) {
    const l = raw.trim();
    if (/^#+\s/.test(l)) break;
    if (!l.startsWith("|")) { if (inTable) break; continue; }
    inTable = true;
    const cells = l.split("|").slice(1, -1).map((c) => c.trim().replace(/\*\*/g, ""));
    if (cells.length < 2 || cells.every((c) => /^:?-+:?$/.test(c))) continue;
    if (valueCol < 0) { // header row: use the "Value" column, else the second one
      const i = cells.findIndex((c) => /^value$/i.test(c));
      valueCol = i > 0 ? i : 1;
      continue;
    }
    out.push([cells[0], cells[valueCol] ?? ""]);
  }
  return out;
}

export function EvalPage() {
  const { repoId, project, loaded } = useRouteProject();
  const [report, setReport] = useState<string | null | undefined>(undefined);
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    if (!repoId) return;
    setReport(undefined); setError(null);
    api.evalReport(repoId).then(setReport).catch((e) => { setError(e); setReport(null); });
  }, [repoId]);

  if (!project) return loaded ? <><PageHead title="Evaluation" /><NoProject /></> : <PageSkeleton />;
  const metrics = report ? summaryMetrics(report) : [];

  return (
    <>
      <PageHead title="Evaluation" sub={<>Project: <b>{projectName(project)}</b>. Retrieval and answer quality from the offline evaluation run.</>} />
      <ErrorBanner error={error} />
      {report === undefined && <SkeletonCards count={3} />}
      {report === null && !error && (
        <div className="card" style={{ maxWidth: 760 }}>
          <h2>No evaluation report yet</h2>
          <p className="muted">Reports are produced by the evaluation runner and read from <span className="mono">eval/results/report_{repoId}.md</span>. Run it from the repository root:</p>
          <pre className="code" style={{ whiteSpace: "pre-wrap" }}>{`python eval/run_eval.py --email <email> --password <pw> --repo-id ${repoId} --k 5`}</pre>
          <p className="hint">Add <span className="mono">--resume eval/results/run_&lt;ts&gt;.jsonl</span> to continue an interrupted run. Refresh this page when the report has been written.</p>
        </div>
      )}
      {report && (
        <>
          {metrics.length > 0 && (
            <div className="tiles">
              {metrics.map(([k, v]) => <div key={k} className="tile"><b>{v}</b><span>{k}</span></div>)}
            </div>
          )}
          <div className="card"><Markdown text={report} /></div>
        </>
      )}
    </>
  );
}
