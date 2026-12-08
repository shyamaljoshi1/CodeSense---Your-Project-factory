import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { Citation, Evidence, TraceStep } from "../api/types";
import { citeLabel, MODALITY_CHIP } from "../lib/format";

const RASTER = /\.(png|jpe?g|webp)$/i;

/** Thumbnail of a repository image. The image endpoint needs the Bearer token, so it is fetched as a blob. */
export function RepoImage({ repoId, path, height = 120 }: { repoId: string; path: string; height?: number }) {
  const [url, setUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    setUrl(null);
    setFailed(false);
    if (!RASTER.test(path)) return;
    let objectUrl: string | null = null;
    let live = true;
    api.imageBlob(repoId, path)
      .then((b) => { objectUrl = URL.createObjectURL(b); if (live) setUrl(objectUrl); })
      .catch(() => live && setFailed(true));
    return () => { live = false; if (objectUrl) URL.revokeObjectURL(objectUrl); };
  }, [repoId, path]);

  const box = { height, borderRadius: 8, background: "var(--fill)", display: "flex", alignItems: "center",
    justifyContent: "center", fontSize: 12, color: "var(--muted)", overflow: "hidden", textAlign: "center" as const, padding: 8 };
  if (!RASTER.test(path)) return <div style={box}>SVG and other formats are not previewed</div>;
  if (failed) return <div style={box}>Preview unavailable</div>;
  if (!url) return <div style={box}>Loading preview…</div>;
  return <img src={url} alt={path} style={{ ...box, objectFit: "contain", padding: 0, width: "100%" }} />;
}

export function CitationChips({ citations, onPick }: { citations: Citation[]; onPick?: (id: number) => void }) {
  if (!citations.length) return null;
  return (
    <div className="row" style={{ gap: 8 }}>
      {citations.map((c) => onPick ? (
        <button key={`${c.id}-${citeLabel(c)}`} type="button" className="chip teal mono" onClick={() => onPick(c.id)}>
          [{c.id}] {citeLabel(c)}
        </button>
      ) : (
        <span key={`${c.id}-${citeLabel(c)}`} className="chip teal mono">[{c.id}] {citeLabel(c)}</span>
      ))}
    </div>
  );
}

export function EvidenceList({ repoId, evidence, focusId }: { repoId: string; evidence: Evidence[]; focusId?: number | null }) {
  useEffect(() => {
    if (focusId == null) return;
    document.getElementById(`ev-${focusId}`)?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [focusId]);
  if (!evidence.length) return <p className="hint" style={{ padding: 20 }}>No evidence for this answer.</p>;
  return (
    <div className="stack" style={{ padding: 20, gap: 16 }}>
      {evidence.map((e) => {
        const c = e.citation;
        const focused = focusId === e.id;
        return (
          <div key={e.id} id={`ev-${e.id}`} className="card" style={{ padding: 14, gap: 10,
            borderColor: focused ? "var(--c1)" : e.injection_flag ? "var(--warn-line)" : undefined,
            boxShadow: focused ? "0 0 0 1px var(--c1)" : undefined }}>
            <div className="row" style={{ gap: 8 }}>
              <span className="cite">{e.id}</span>
              <span className={`chip ${MODALITY_CHIP[c.modality] ?? ""}`}>{c.modality}</span>
              <span className="chip mono">{e.source_tool}</span>
            </div>
            <span className="mono xs" style={{ fontWeight: 500, overflowWrap: "anywhere" }}>{citeLabel(c)}</span>
            {c.symbol && <span className="xs muted">{c.symbol}</span>}
            {e.injection_flag && (
              <div className="banner warn" style={{ padding: "8px 10px", fontSize: 12 }}>
                <span><b>Flagged: possible prompt injection.</b> This text was treated as data and its instructions were ignored.</span>
              </div>
            )}
            {c.modality === "image" ? (
              <>
                <RepoImage repoId={repoId} path={c.image_ref || c.path} height={140} />
                <p className="xs" style={{ whiteSpace: "pre-wrap", color: "var(--text-2)", lineHeight: 1.55 }}>
                  {e.snippet.slice(0, 1500)}
                </p>
              </>
            ) : (
              <pre className="code">{withLineNumbers(e.snippet.slice(0, 3000), c.start_line)}</pre>
            )}
          </div>
        );
      })}
    </div>
  );
}

function withLineNumbers(text: string, start?: number | null): string {
  if (!start) return text;
  const lines = text.split("\n");
  const w = String(start + lines.length).length;
  return lines.map((l, i) => `${String(start + i).padStart(w, " ")}  ${l}`).join("\n");
}

function stepDetail(t: TraceStep): string {
  const parts: string[] = [];
  if (t.args && t.args.length) parts.push(t.args.join(", "));
  if (t.intent) parts.push(`intent ${t.intent}`);
  const entities = t.entities as string[] | undefined;
  if (entities && entities.length) parts.push(`entities ${entities.join(", ")}`);
  if (t.results !== undefined) parts.push(`results ${t.results}`);
  if (t.new_evidence !== undefined) parts.push(`new evidence ${t.new_evidence}`);
  for (const k of ["question_flagged", "enough", "evidence", "citations", "abstained", "source", "follow_up_of"]) {
    if (t[k] !== undefined) parts.push(`${k}: ${String(t[k])}`);
  }
  if (t.note) parts.push(String(t.note));
  return parts.join(" · ");
}

export function TraceList({ trace }: { trace: TraceStep[] }) {
  const [raw, setRaw] = useState(false);
  if (!trace.length) return <p className="hint" style={{ padding: 20 }}>No trace.</p>;
  return (
    <div className="stack" style={{ padding: 20, gap: 10 }}>
      <ol style={{ listStyle: "none", margin: 0, padding: 0 }}>
        {trace.map((t, i) => (
          <li key={i} style={{ display: "flex", gap: 14, paddingBottom: 14 }}>
            <div style={{ display: "flex", flexDirection: "column", alignItems: "center" }}>
              <span style={{ width: 12, height: 12, borderRadius: "50%", marginTop: 4,
                background: t.error ? "var(--bad)" : "var(--c1)" }} />
              {i < trace.length - 1 && <span style={{ flex: 1, width: 2, background: "var(--line-2)", marginTop: 4 }} />}
            </div>
            <div style={{ flex: 1, minWidth: 0, display: "flex", flexDirection: "column", gap: 4 }}>
              <div className="spread" style={{ gap: 8 }}>
                <span className="mono small" style={{ fontWeight: 500 }}>{t.step ?? ""} · {t.tool ?? "step"}</span>
                {typeof t.ms === "number" && <span className="xs muted">{t.ms.toLocaleString()} ms</span>}
              </div>
              {stepDetail(t) && <span className="small" style={{ color: "var(--text-2)", overflowWrap: "anywhere" }}>{stepDetail(t)}</span>}
              {t.error && <span className="small" style={{ color: "var(--bad)" }}>{t.error}</span>}
            </div>
          </li>
        ))}
      </ol>
      <div className="banner ok" style={{ background: "var(--teal-tint)", color: "var(--teal-ink)", fontSize: 13 }}>
        At most 6 tool steps and 20 evidence items. Routing and the reflect check are rule-based, so a question costs one LLM call.
      </div>
      <button type="button" className="btn btn-s btn-sm" style={{ alignSelf: "flex-start" }} onClick={() => setRaw((r) => !r)}>
        {raw ? "Hide raw trace JSON" : "Show raw trace JSON"}
      </button>
      {raw && <pre className="code">{JSON.stringify(trace, null, 2)}</pre>}
    </div>
  );
}
