import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { ApiError, isLlmKeyError } from "../api/client";
import type { StatusOut } from "../api/types";
import { projectName, RUNNING, statusChip } from "../lib/format";

export function StatusChip({ status, stage }: { status: string; stage?: string }) {
  const s = statusChip(status);
  return <span className={`chip ${s.cls}`}>{s.label}{status === "running" && stage ? ` · ${stage}` : ""}</span>;
}

export function ErrorBanner({ error, suffix }: { error: unknown; suffix?: string }) {
  if (!error) return null;
  const e = error as ApiError;
  const code = e instanceof ApiError && e.status ? `${e.status}: ` : "";
  return (
    <div role="alert" className="banner bad">
      <span>{code}{e.message}{e instanceof ApiError && e.requestId ? ` (request ${e.requestId})` : ""}{suffix ? ` ${suffix}` : ""}
        {isLlmKeyError(error) && <> <Link to="/settings">Open Settings</Link></>}</span>
    </div>
  );
}

export function PageHead({ title, sub, children }: { title: string; sub?: ReactNode; children?: ReactNode }) {
  return (
    <header className="spread" style={{ alignItems: "flex-end" }}>
      <div className="page-head">
        <h1>{title}</h1>
        {sub && <p>{sub}</p>}
      </div>
      {children}
    </header>
  );
}

/** Shown on Chat / Analyze / Tests while the project is not ready (the API would answer 409). */
export function NotReady({ project }: { project: StatusOut }) {
  const failed = project.status === "failed";
  return (
    <div className="card" style={{ maxWidth: 720 }}>
      <div className="row"><h2>{projectName(project)}</h2><StatusChip status={project.status} stage={project.stage} /></div>
      {failed ? (
        <div className="banner bad"><span>{project.detail || "Indexing failed."} Create the project again from Projects.</span></div>
      ) : (
        <>
          <div className="progress live" role="progressbar" aria-valuenow={Math.round(project.progress * 100)} aria-valuemin={0}
            aria-valuemax={100} aria-label="Indexing progress"><div style={{ width: `${Math.round(project.progress * 100)}%` }} /></div>
          <span className="mono xs" style={{ color: "var(--text-2)" }}>{project.detail || project.stage}</span>
          <div className="banner info"><span>Chat, Analyze and Generate tests unlock automatically when indexing finishes.
            You can switch projects or start another one meanwhile.</span></div>
        </>
      )}
      <Link to={`/projects?open=${project.repo_id}`} className="btn btn-s" style={{ alignSelf: "flex-start" }}>
        {RUNNING.has(project.status) ? "See indexing status" : "Go to Projects"}
      </Link>
    </div>
  );
}

export function NoProject() {
  return (
    <div className="card" style={{ maxWidth: 640 }}>
      <h2>No project yet</h2>
      <p className="muted">Create a project from a public GitHub URL or a ZIP file, then come back here.</p>
      <Link to="/projects" className="btn btn-p" style={{ alignSelf: "flex-start" }}>Go to Projects</Link>
    </div>
  );
}

/** Shimmering placeholder rows shown while data loads. */
export function SkeletonCards({ count = 3, height = 74 }: { count?: number; height?: number }) {
  return (
    <div className="stack" style={{ gap: 12 }} aria-busy="true" aria-label="Loading">
      {Array.from({ length: count }, (_, i) => (
        <div key={i} className="card row" style={{ gap: 14, minHeight: height }}>
          <span className="skel" style={{ width: 40, height: 40, borderRadius: 12, flex: "none" }} />
          <div className="skel-stack" style={{ flex: 1 }}>
            <span className="skel skel-line" style={{ width: `${60 - i * 8}%`, height: 14 }} />
            <span className="skel skel-line" style={{ width: "38%", height: 10 }} />
          </div>
          <span className="skel" style={{ width: 70, height: 26, borderRadius: 999 }} />
        </div>
      ))}
    </div>
  );
}

/** Page-level placeholder: heading plus cards, while the project list loads. */
export function PageSkeleton() {
  return (
    <div className="stack" style={{ gap: 18 }} aria-busy="true" aria-label="Loading">
      <div className="skel-stack" style={{ gap: 12 }}>
        <span className="skel" style={{ width: 240, height: 34, borderRadius: 12 }} />
        <span className="skel skel-line" style={{ width: 420, maxWidth: "80%" }} />
      </div>
      <div className="card skel-stack" style={{ gap: 14 }}>
        <span className="skel skel-line" style={{ width: "30%", height: 16 }} />
        <span className="skel skel-line" style={{ width: "92%" }} />
        <span className="skel skel-line" style={{ width: "84%" }} />
        <span className="skel" style={{ width: "100%", height: 120, borderRadius: 16 }} />
      </div>
      <SkeletonCards count={2} />
    </div>
  );
}
