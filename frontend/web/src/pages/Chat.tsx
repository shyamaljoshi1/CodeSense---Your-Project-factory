import { useEffect, useRef, useState, type FormEvent } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api, ApiError, chatStream } from "../api/client";
import type { ChatResult } from "../api/types";
import { Markdown } from "../components/Answer";
import { ErrorBanner, NoProject, NotReady, PageHead } from "../components/common";
import { CitationChips, EvidenceList, TraceList } from "../components/Evidence";
import { IconArrow, IconChart, IconChat, IconCheck, IconLock, IconSend, IconSideClose, IconSideOpen, IconSpark, IconTests, Logo } from "../components/Icons";
import { isReady, projectName } from "../lib/format";
import { Seg } from "../components/Seg";
import { useRouteProject } from "../state/useProject";
import { useConversations } from "../state/conversations";

interface Turn {
  key: string;
  question: string;
  result?: Partial<ChatResult>;
  error?: string;
}


const SUGGESTIONS: Array<{ icon: JSX.Element; title: string; sub: string; q: string }> = [
  { icon: <IconChat size={18} />, title: "Explain a flow", sub: "Trace a request or function end to end", q: "Walk me through what happens when the main entry point runs." },
  { icon: <IconLock size={18} strokeWidth={1.8} />, title: "Find auth and secrets", sub: "Where credentials are checked or stored", q: "Where is authentication handled?" },
  { icon: <IconChart size={18} />, title: "Diagram vs code", sub: "Does the architecture image match the code?", q: "What does the architecture diagram show, and does the code match it?" },
  { icon: <IconTests size={18} />, title: "What writes data", sub: "Endpoints and functions that persist state", q: "Which endpoints write to the database?" },
];

/** Placeholder turns while a saved chat's messages load. */
function ThreadSkeleton() {
  return (
    <div className="as-tskel" aria-busy="true" aria-label="Loading chat">
      {[0, 1].map((i) => (
        <div key={i} className="skel-stack" style={{ gap: 22 }}>
          <div className="as-msg as-user"><span className="skel" style={{ width: i ? "34%" : "46%", height: 44, borderRadius: "20px 20px 6px 20px" }} /></div>
          <div className="as-msg as-bot">
            <span className="skel" style={{ width: 32, height: 32, borderRadius: 10, flex: "none" }} />
            <div className="as-answer skel-stack" style={{ flex: 1 }}>
              <div className="row" style={{ gap: 6 }}>
                <span className="skel" style={{ width: 70, height: 24, borderRadius: 999 }} />
                <span className="skel" style={{ width: 130, height: 24, borderRadius: 999 }} />
              </div>
              <span className="skel skel-line" style={{ width: "94%" }} />
              <span className="skel skel-line" style={{ width: "88%" }} />
              <span className="skel skel-line" style={{ width: "72%" }} />
              {i === 0 && <span className="skel" style={{ width: "100%", height: 86, borderRadius: 14 }} />}
              <span className="skel skel-line" style={{ width: "56%" }} />
            </div>
          </div>
        </div>
      ))}
    </div>
  );
}

/** Whole chat layout while the project list itself is loading. */
function ChatSkeleton() {
  return (
    <div className="as no-ctx">
      <section className="as-main">
        <div className="as-head">
          <span className="skel" style={{ width: 42, height: 42, borderRadius: 14 }} />
          <div className="skel-stack" style={{ flex: 1 }}>
            <span className="skel skel-line" style={{ width: 220, height: 16 }} />
            <span className="skel skel-line" style={{ width: 320, height: 10 }} />
          </div>
        </div>
        <ThreadSkeleton />
      </section>
    </div>
  );
}

function TurnView({ turn, selected, ctxShown, onSelect, onCite, onShow }: {
  turn: Turn; selected: boolean; ctxShown: boolean; onSelect: () => void; onCite: (n: number) => void; onShow: () => void;
}) {
  const r = turn.result;
  return (
    <>
      <div className="as-msg as-user"><div className="as-bubble">{turn.question}</div></div>
      {(turn.error || r) && (
        <div className="as-msg as-bot">
          <span className="as-msg-avatar"><Logo size={32} /></span>
          <div className="as-msg-body">
            {turn.error ? (
              <div className="banner bad"><span>{turn.error} (not saved: ask again)</span></div>
            ) : r ? (
              <div className={`as-answer ${selected ? "selected" : ""}`} onClick={onSelect}>
                <div className="as-msg-tools">
                  {r.intent && <span className="chip">{r.intent}</span>}
                  {r.abstained ? <span className="chip warn">Not enough evidence</span>
                    : (r.citations?.length ?? 0) > 0 && <span className="chip ok">{r.citations!.length} citations verified</span>}
                  {(r.trace?.length ?? 0) > 0 && <span className="chip">{r.trace!.length} trace steps</span>}
                </div>
                <Markdown text={r.answer ?? ""} onCite={(n) => { onSelect(); onCite(n); }} />
                {(r.citations?.length ?? 0) > 0 && <CitationChips citations={r.citations!} onPick={(n) => { onSelect(); onCite(n); }} />}
                {(!selected || !ctxShown) && ((r.evidence?.length ?? 0) > 0 || (r.trace?.length ?? 0) > 0) && (
                  <button type="button" className="link-btn" style={{ justifySelf: "start" }} onClick={(e) => { e.stopPropagation(); onSelect(); onShow(); }}>Show evidence and trace</button>
                )}
              </div>
            ) : null}
          </div>
        </div>
      )}
    </>
  );
}

export function ChatPage() {
  const { repoId, project, loaded } = useRouteProject();
  const { convId } = useParams();
  const nav = useNavigate();
  const { items: convs, reload: reloadConvs } = useConversations();
  const [threadLoading, setThreadLoading] = useState(() => !!convId);
  const [ctxOpen, setCtxOpen] = useState(true);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [loadErr, setLoadErr] = useState<unknown>(null);
  const [question, setQuestion] = useState("");
  const [topK, setTopK] = useState(8);
  const [busy, setBusy] = useState(false);
  const [statusLines, setStatusLines] = useState<string[]>([]);
  const [draft, setDraft] = useState("");
  const [selKey, setSelKey] = useState<string | null>(null);
  const [focusId, setFocusId] = useState<number | null>(null);
  const [panelTab, setPanelTab] = useState<"evidence" | "trace">("evidence");
  const abortRef = useRef<AbortController | null>(null);
  const skipLoadRef = useRef<string | null>(null);
  const endRef = useRef<HTMLDivElement>(null);
  const ready = isReady(project);

  // Load the thread of the saved chat in the URL.
  useEffect(() => {
    if (!convId) { setTurns([]); setSelKey(null); setThreadLoading(false); return; }
    if (skipLoadRef.current === convId) { skipLoadRef.current = null; return; }
    let live = true;
    setLoadErr(null);
    setThreadLoading(true);
    setTurns([]);
    setSelKey(null);
    api.conversation(convId).then((d) => {
      if (!live) return;
      setThreadLoading(false);
      const out: Turn[] = [];
      for (const m of d.messages) {
        if (m.role === "user") out.push({ key: `m${m.id}`, question: m.content });
        else if (out.length) out[out.length - 1].result = { ...m.payload, answer: m.payload.answer ?? m.content };
      }
      setTurns(out);
      const last = [...out].reverse().find((t) => t.result);
      setSelKey(last?.key ?? null);
    }).catch((e) => { if (live) { setThreadLoading(false); setLoadErr(e); } });
    return () => { live = false; };
  }, [convId]);

  useEffect(() => () => abortRef.current?.abort(), []);
  useEffect(() => { endRef.current?.scrollIntoView({ block: "end", behavior: "smooth" }); }, [turns.length, draft, statusLines.length]);

  const ask = async (e?: FormEvent) => {
    e?.preventDefault();
    const q = question.trim();
    if (!q || busy || !ready) return;
    const key = `t${Date.now()}`;
    setTurns((ts) => [...ts, { key, question: q }]);
    setQuestion("");
    setBusy(true);
    setStatusLines([]);
    setDraft("");
    const ctrl = new AbortController();
    abortRef.current = ctrl;
    try {
      for await (const ev of chatStream({ repo_id: repoId, question: q, top_k: topK, ...(convId ? { conversation_id: convId } : {}) }, ctrl.signal)) {
        if (ev.type === "status") setStatusLines((s) => [...s, ev.text.replace(/`/g, "")]);
        else if (ev.type === "partial") setDraft(ev.text);
        else if (ev.type === "final") {
          const r = ev.result;
          setTurns((ts) => ts.map((t) => (t.key === key ? { ...t, result: r } : t)));
          setSelKey(key);
          setFocusId(null);
          reloadConvs();
          if (r.conversation_id && r.conversation_id !== convId) {
            skipLoadRef.current = r.conversation_id;
            nav(`/p/${repoId}/chat/${r.conversation_id}`, { replace: !convId });
          }
        } else if (ev.type === "error") {
          setTurns((ts) => ts.map((t) => (t.key === key ? { ...t, error: `${ev.status ? `${ev.status}: ` : ""}${ev.detail}` } : t)));
        }
      }
    } catch (err) {
      if (!ctrl.signal.aborted) {
        const msg = err instanceof ApiError ? err.message : "The answer stream failed.";
        setTurns((ts) => ts.map((t) => (t.key === key ? { ...t, error: msg } : t)));
      }
    } finally {
      setBusy(false);
      setDraft("");
      setStatusLines([]);
    }
  };


  if (!project) return loaded ? <><PageHead title="Chat" /><NoProject /></> : <ChatSkeleton />;
  if (!ready) return <><PageHead title="Chat" sub={projectName(project)} /><NotReady project={project} /></>;

  const sel = turns.find((t) => t.key === selKey)?.result;
  const conv = convs?.find((c) => c.id === convId);
  const ctxAvail = !!sel && ((sel.evidence?.length ?? 0) > 0 || (sel.trace?.length ?? 0) > 0);
  const hasCtx = ctxAvail && ctxOpen;

  return (
    <div className={`as ${hasCtx ? "" : "no-ctx"}`}>

      <section className="as-main" aria-label="Conversation">
        <div className="as-head">
          <span className="as-bot-avatar"><IconSpark /></span>
          <div className="as-head-title">
            <strong>{convs === null && convId ? <span className="skel skel-line" style={{ width: 180, height: 16 }} /> : conv?.title ?? "New chat"}</strong>
            <span><i className="as-online" /> {projectName(project)} · answers cite files, lines, PDF pages and images</span>
          </div>
        </div>
        <ErrorBanner error={loadErr} />

        <div className="as-thread">
          {threadLoading && <ThreadSkeleton />}
          {turns.length === 0 && !loadErr && !threadLoading && (
            <div className="as-welcome">
              <span className="as-welcome-mark"><Logo size={60} /></span>
              <h2>Ask about {projectName(project)}</h2>
              <p>Code, docs, configs, PDFs and images are searched together. Every claim links to its evidence.</p>
              <div className="as-suggest">
                {SUGGESTIONS.map((x, i) => (
                  <button key={x.title} type="button" style={{ animationDelay: `${0.05 * i}s` }} onClick={() => setQuestion(x.q)}>
                    <span className="as-suggest-icon">{x.icon}</span>
                    <strong>{x.title}</strong>
                    <span className="sub">{x.sub}</span>
                    <span className="as-suggest-go"><IconArrow /></span>
                  </button>
                ))}
              </div>
            </div>
          )}
          {turns.map((t) => (
            <TurnView key={t.key} turn={t} selected={t.key === selKey} ctxShown={ctxOpen} onShow={() => setCtxOpen(true)}
              onSelect={() => { if (t.result) setSelKey(t.key); }}
              onCite={(n) => { setFocusId(n); setPanelTab("evidence"); setCtxOpen(true); }} />
          ))}
          {busy && (
            <div className="as-msg as-bot" aria-live="polite">
              <span className="as-msg-avatar"><Logo size={32} /></span>
              <div className="as-msg-body">
                <div className="as-steps">
                  {statusLines.map((s, i) => (
                    <div key={i} className={i < statusLines.length - 1 ? "done" : ""}>
                      {i < statusLines.length - 1 ? <IconCheck size={14} /> : <span className="spinner" />}{s}
                    </div>
                  ))}
                </div>
                {draft ? <div className="as-answer"><Markdown text={draft} /></div>
                  : <div className="as-typing"><i /><i /><i /></div>}
              </div>
            </div>
          )}
          <div ref={endRef} />
        </div>

        <form className="as-composer-wrap" onSubmit={ask}>
          <div className="as-composer">
            <label htmlFor="q" className="sr-only">Question</label>
            <textarea id="q" rows={2} maxLength={2000} placeholder="Ask anything about this repository…"
              value={question} onChange={(e) => setQuestion(e.target.value)} disabled={busy}
              onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); void ask(); } }} />
            <div className="as-composer-bar">
              <label className="as-chip-tool" title="Number of evidence chunks to retrieve (1 to 20)">
                Top K
                <input type="number" min={1} max={20} value={topK} aria-label="Top K"
                  onChange={(e) => setTopK(Math.min(20, Math.max(1, Number(e.target.value) || 8)))} />
              </label>
              <span className="as-count">{question.length}/2000</span>
              {ctxAvail && !ctxOpen && (
                <button type="button" className="as-ctx-open" onClick={() => setCtxOpen(true)} title="Show evidence and trace">
                  <IconSideOpen size={18} /> <span>Evidence {sel?.evidence?.length ?? 0} · Trace {sel?.trace?.length ?? 0}</span>
                </button>
              )}
              {busy && <button type="button" className="as-stop" onClick={() => abortRef.current?.abort()}>Stop</button>}
              <button type="submit" className="as-send" disabled={busy || !question.trim()} aria-label="Ask"><IconSend /></button>
            </div>
          </div>
          <p className="as-foot">{convId ? "Follow-up questions use the previous turns of this chat as context. " : ""}Enter to send, Shift+Enter for a new line.</p>
        </form>
      </section>

      {hasCtx && sel && (
        <aside className="as-context" aria-label="Evidence and trace">
          <div className="as-ctx-card">
            <div className="as-ctx-head">
              <h4>Answer context</h4>
              <Seg role="tablist">
                <button type="button" role="tab" aria-selected={panelTab === "evidence"} onClick={() => setPanelTab("evidence")}>
                  Evidence {sel.evidence?.length ?? 0}</button>
                <button type="button" role="tab" aria-selected={panelTab === "trace"} onClick={() => setPanelTab("trace")}>
                  Trace {sel.trace?.length ?? 0}</button>
              </Seg>
              <button type="button" className="as-ctx-close" onClick={() => setCtxOpen(false)}
                aria-label="Hide evidence and trace" title="Hide evidence and trace"><IconSideClose size={18} /></button>
            </div>
            <div className="as-ctx-body">
              {panelTab === "evidence"
                ? <EvidenceList repoId={repoId} evidence={sel.evidence ?? []} focusId={focusId} />
                : <TraceList trace={sel.trace ?? []} />}
            </div>
          </div>
        </aside>
      )}
    </div>
  );
}
