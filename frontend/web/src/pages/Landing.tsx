import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { IconArrow, IconChart, IconChat, IconCheck, IconFolder, IconGauge, IconLock, IconSpark, IconTests, IconWarn, Logo, Wordmark } from "../components/Icons";
import { Seg } from "../components/Seg";
import { ThemeToggle } from "../components/ThemeToggle";
import { useAuth } from "../state/auth";

/* Everything stated here is checked against the code and the eval report (eval/results, pallets/itsdangerous, 15 questions, K=5). */

const SOURCES = ["Python", "TypeScript", "JavaScript", "Markdown", "YAML", "TOML", "JSON", "OpenAPI", "SQL", "PDF", "PNG", "JPEG", "Logs", "Test reports"];

const FLOATERS: Array<{ label: string; tone: string; x: string; y: string; d: string }> = [
  { label: ".py", tone: "lime", x: "8%", y: "14%", d: "0s" },
  { label: ".ts", tone: "sky", x: "86%", y: "10%", d: "1.2s" },
  { label: ".md", tone: "ink", x: "16%", y: "70%", d: ".6s" },
  { label: ".pdf", tone: "coral", x: "80%", y: "64%", d: "1.8s" },
  { label: ".png", tone: "pink", x: "4%", y: "42%", d: "2.4s" },
  { label: ".sql", tone: "slate", x: "92%", y: "38%", d: ".9s" },
  { label: ".yaml", tone: "aqua", x: "68%", y: "86%", d: "1.5s" },
  { label: "openapi", tone: "amber", x: "26%", y: "90%", d: "2.1s" },
];

const STATS = [
  { value: "0.923", label: "MRR", note: "first relevant result, on average near rank 1" },
  { value: "0.859", label: "Recall@5", note: "of gold evidence found in the top 5" },
  { value: "0.875", label: "Groundedness", note: "of answer sentences supported by evidence" },
];

const ASK: Array<{ key: string; label: string; q: string; kinds: string[]; cites: string[] }> = [
  { key: "flow", label: "Explain a flow", q: "Walk me through what happens when the main entry point runs.", kinds: ["code", "doc"], cites: ["app/main.py:L12-L48", "README.md:L30-L52"] },
  { key: "auth", label: "Find auth", q: "Where is authentication handled?", kinds: ["code", "config"], cites: ["auth/routes.py:L20-L64", ".env.example:L4-L9"] },
  { key: "diagram", label: "Diagram vs code", q: "What does the architecture diagram show, and does the code match it?", kinds: ["image", "code"], cites: ["docs/architecture.png", "services/api.py:L1-L40"] },
  { key: "writes", label: "What writes data", q: "Which endpoints write to the database?", kinds: ["openapi", "sql"], cites: ["openapi.yaml:L80-L131", "migrations/001.sql:L1-L22"] },
];
const KIND_CHIP: Record<string, string> = { code: "info", doc: "olive", config: "", image: "pink", openapi: "aqua", sql: "slate" };

const PIPELINE = ["Fetch", "Scan", "Parse", "Images", "Embed + store", "Graph"];
const AGENT = [
  ["Guard", "Flags prompt injection, refuses requests for secrets"],
  ["Route", "Rule-based intent, no model call"],
  ["Act", "Runs the search tools and collects evidence"],
  ["Reflect", "At most one extra step if evidence is thin"],
  ["Synthesize", "One Gemini request per question"],
  ["Verify", "Every citation checked against evidence"],
];

const TOOLS: Array<{ icon: ReactNode; title: string; text: string; tone: string; body: ReactNode }> = [
  {
    icon: <IconChart size={20} />, title: "Analyze", tone: "sky",
    text: "Architecture check, log root cause, security review and change impact, all grounded in the indexed code.",
    body: <div className="lp-tags"><span className="ok">Confirmed</span><span className="info">Mapped</span><span className="warn">Missing</span><span>Undocumented</span></div>,
  },
  {
    icon: <IconTests size={20} />, title: "Generate tests", tone: "mint",
    text: "Drafts pytest tests from the code and its documentation, ready to review and copy.",
    body: <pre className="lp-code">{`def test_escape_amp():\n    assert escape("&") == Markup("&amp;")`}</pre>,
  },
  {
    icon: <IconGauge size={20} />, title: "Evaluate", tone: "lime",
    text: "An offline runner scores retrieval and answers: recall, precision, MRR, citation accuracy, groundedness.",
    body: <div className="lp-mini-bars">{[0.859, 0.573, 0.923, 0.794, 0.875].map((v, i) => <i key={i} style={{ height: `${v * 100}%` }} />)}</div>,
  },
];

const TRUST: Array<{ icon: ReactNode; title: string; text: string }> = [
  { icon: <IconCheck size={18} />, title: "Citations are verified", text: "Each [n] in an answer must point at evidence that was actually retrieved, down to the file and line range." },
  { icon: <IconWarn size={18} />, title: "It says when it doesn't know", text: "If the evidence is not enough, the answer is marked “Not enough evidence” instead of guessing." },
  { icon: <IconLock size={18} strokeWidth={1.8} />, title: "Repository code never runs", text: "Indexing parses and embeds files. Security findings come from Bandit and regex rules, and every one is labelled potential." },
  { icon: <IconFolder size={18} />, title: "Safe uploads", text: "ZIPs up to 200 MB, 1 GB uncompressed and 20,000 files. Encrypted archives, absolute paths and ../ traversal are rejected." },
  { icon: <IconKey18 />, title: "Accounts done properly", text: "Passwords hashed with Argon2id. Sessions use 30-minute JWTs, and logging out revokes the token on the server." },
  { icon: <IconChat size={18} />, title: "Chats you can return to", text: "Every answered question is saved per project, with its evidence and trace, and follow-ups keep the context." },
];

function IconKey18() {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <circle cx="8" cy="15" r="4" /><path d="M10.8 12.2L19 4M16 7l2 2M14 9l2 2" />
    </svg>
  );
}

/** Adds .in to elements as they scroll into view (once). */
function useReveal() {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const root = ref.current;
    if (!root) return;
    const els = root.querySelectorAll<HTMLElement>(".reveal");
    if (!("IntersectionObserver" in window)) { els.forEach((e) => e.classList.add("in")); return; }
    const io = new IntersectionObserver((entries) => {
      for (const en of entries) if (en.isIntersecting) { en.target.classList.add("in"); io.unobserve(en.target); }
    }, { rootMargin: "0px 0px -8% 0px", threshold: 0.12 });
    els.forEach((e) => io.observe(e));
    return () => io.disconnect();
  }, []);
  return ref;
}

function ProductMock() {
  return (
    <div className="lp-mock" aria-hidden="true">
      <div className="lp-mock-bar"><i /><i /><i /><span>codesense · markupsafe · What does escape() do?</span></div>
      <div className="lp-mock-body">
        <aside className="lp-mock-side">
          <div className="lp-mock-brand"><Logo size={18} /><b>CodeSense</b></div>
          <span className="on"><IconChat size={14} /> Chat</span>
          <span><IconFolder size={14} /> Projects</span>
          <span><IconChart size={14} /> Analyze</span>
          <span><IconTests size={14} /> Generate tests</span>
          <em>MARKUPSAFE</em>
          <span className="sub on">What does escape() do?</span>
        </aside>
        <div className="lp-mock-main">
          <div className="lp-mock-q">What does escape() do?</div>
          <div className="lp-mock-a">
            <div className="lp-mock-chips"><span className="chip">code_lookup</span><span className="chip ok">4 citations verified</span><span className="chip">6 trace steps</span></div>
            <p>
              <code>escape()</code> replaces the characters <code>&amp;</code> <code>&lt;</code> <code>&gt;</code> <code>'</code> <code>"</code> with
              HTML-safe sequences <span className="cite">1</span> and returns a <code>Markup</code> object <span className="cite">2</span>.
            </p>
            <div className="lp-mock-lines"><i style={{ width: "92%" }} /><i style={{ width: "78%" }} /><i style={{ width: "64%" }} /></div>
          </div>
        </div>
        <div className="lp-mock-ctx">
          <div className="lp-mock-ctx-head"><b>Answer context</b><span>Evidence · Trace</span></div>
          <div className="lp-mock-ev">
            <div className="lp-mock-ev-top"><span className="cite">1</span><span className="chip info">code</span><span className="mono">__init__.py:L24-L45</span></div>
            <pre>{`def escape(s):\n    if hasattr(s, "__html__"):\n        return Markup(s.__html__())\n    ...`}</pre>
          </div>
          <div className="lp-mock-ev">
            <div className="lp-mock-ev-top"><span className="cite">2</span><span className="chip info">code</span><span className="mono">_speedups.c</span></div>
            <div className="lp-mock-lines"><i style={{ width: "84%" }} /><i style={{ width: "58%" }} /></div>
          </div>
        </div>
      </div>
    </div>
  );
}

export function LandingPage() {
  const { token } = useAuth();
  const root = useReveal();
  const [ask, setAsk] = useState(0);
  const a = ASK[ask];
  const primary = token ? { to: "/", label: "Open the app" } : { to: "/login?mode=register", label: "Get started" };

  return (
    <div className="lp" ref={root}>
      <header className="lp-nav">
        <Link to="/welcome" className="lp-brand" aria-label="CodeSense home"><Logo size={28} /><Wordmark height={17} /></Link>
        <nav className="lp-links" aria-label="Sections">
          <a href="#ask">Ask</a><a href="#pipeline">How it works</a><a href="#tools">Tools</a><a href="#trust">Trust</a>
        </nav>
        <div className="lp-nav-right">
          <ThemeToggle variant="icon" />
          {!token && <Link to="/login" className="btn btn-s btn-sm">Sign in</Link>}
          <Link to={primary.to} className="btn btn-p btn-sm">{primary.label}</Link>
        </div>
      </header>

      <main>
        {/* Hero */}
        <section className="lp-hero">
          <span className="chip lime lp-eyebrow"><IconSpark size={14} /> Repository RAG with verified citations</span>
          <h1>Understand any repository.<br />Verify every answer.</h1>
          <p>Index a GitHub repo or a ZIP. Code, docs, configs, PDFs and diagrams are searched together, and every claim links to the file, line, page or image it came from.</p>
          <div className="lp-cta">
            <Link to={primary.to} className="btn btn-p">{primary.label} <IconArrow /></Link>
            <a href="#pipeline" className="btn btn-s">See how it works</a>
          </div>
          <div className="lp-sources" aria-label="Supported sources">
            <span>Indexes</span>
            {["Code", "Docs", "Configs", "OpenAPI", "SQL", "PDFs", "Images", "Logs"].map((s) => <b key={s}>{s}</b>)}
          </div>
        </section>

        <section className="lp-shot reveal"><ProductMock /></section>

        {/* Stats with floating file types */}
        <section className="lp-stats reveal" aria-labelledby="lp-stats-h">
          {FLOATERS.map((f) => (
            <span key={f.label} className={`lp-float t-${f.tone}`} style={{ left: f.x, top: f.y, animationDelay: f.d }} aria-hidden="true">{f.label}</span>
          ))}
          <span className="lp-kicker" id="lp-stats-h">Measured, not claimed</span>
          <div className="lp-stat-lines">
            {STATS.map((s) => (
              <div key={s.label} className="lp-stat"><b>{s.value}</b> <span>{s.label}</span></div>
            ))}
          </div>
          <p className="lp-stat-note">Offline evaluation on pallets/itsdangerous, 15 questions, K = 5. Run it yourself with <code>eval/run_eval.py</code>.</p>
        </section>

        {/* Ask */}
        <section className="lp-sec reveal" id="ask">
          <h2>Find answers in seconds.</h2>
          <p className="lp-sub">Ask in plain language. The agent searches, reads and cites.</p>
          <div className="lp-tabs">
            <Seg role="tablist" aria-label="Example questions">
              {ASK.map((x, i) => (
                <button key={x.key} type="button" role="tab" aria-selected={i === ask} onClick={() => setAsk(i)}>{x.label}</button>
              ))}
            </Seg>
          </div>
          <div key={a.key} className="lp-ask swap-in">
            <div className="lp-ask-q"><span className="lp-ask-you">You</span>{a.q}</div>
            <div className="lp-ask-a">
              <div className="lp-mock-lines"><i style={{ width: "96%" }} /><i style={{ width: "88%" }} /><i style={{ width: "70%" }} /></div>
              <div className="lp-ask-cites">
                {a.cites.map((c, i) => (
                  <span key={c} className="lp-ask-cite"><span className="cite">{i + 1}</span><span className={`chip ${KIND_CHIP[a.kinds[i]] ?? ""}`}>{a.kinds[i]}</span><span className="mono">{c}</span></span>
                ))}
              </div>
            </div>
            <p className="lp-ask-note">Illustrative question and paths. Real answers cite your repository.</p>
          </div>
        </section>

        {/* Pipeline + agent */}
        <section className="lp-sec reveal" id="pipeline">
          <h2>See the whole investigation.</h2>
          <p className="lp-sub">From the first clone to the last verified citation, nothing is hidden.</p>
          <div className="lp-two">
            <article className="lp-card">
              <div className="lp-card-vis">
                <ol className="lp-pipe">
                  {PIPELINE.map((s, i) => <li key={s} className={i < 4 ? "done" : i === 4 ? "now" : ""}><i /><span>{s}</span></li>)}
                </ol>
                <div className="progress live"><div style={{ width: "72%" }} /></div>
              </div>
              <h3>Indexing pipeline</h3>
              <p>Watch each stage live. Code is parsed into symbols, diagrams and screenshots are read into searchable facts, everything is embedded, and a code graph links callers and imports.</p>
            </article>
            <article className="lp-card">
              <div className="lp-card-vis">
                <ol className="lp-agent">
                  {AGENT.map(([n, d], i) => <li key={n} style={{ animationDelay: `${i * 0.08}s` }}><b>{n}</b><span>{d}</span></li>)}
                </ol>
              </div>
              <h3>Agent trace</h3>
              <p>Every step the agent takes is recorded next to the answer, so you can check how it got there.</p>
            </article>
          </div>
        </section>

        {/* Tools */}
        <section className="lp-sec reveal" id="tools">
          <h2>From question to action.</h2>
          <p className="lp-sub">The same index powers analysis, tests and evaluation.</p>
          <div className="lp-three">
            {TOOLS.map((t) => (
              <article key={t.title} className={`lp-card lp-tool tone-${t.tone}`}>
                <div className="lp-card-vis">{t.body}</div>
                <h3><span className="lp-tool-ic">{t.icon}</span>{t.title}</h3>
                <p>{t.text}</p>
              </article>
            ))}
          </div>
        </section>

        {/* Trust (in place of testimonials) */}
        <section className="lp-sec reveal" id="trust">
          <h2>Built to be checked.</h2>
          <p className="lp-sub">What CodeSense does so you don't have to take its word for it.</p>
          <div className="lp-masonry">
            {TRUST.map((t, i) => (
              <article key={t.title} className="lp-quote" style={{ animationDelay: `${i * 0.05}s` }}>
                <span className="lp-quote-ic">{t.icon}</span>
                <h3>{t.title}</h3>
                <p>{t.text}</p>
              </article>
            ))}
          </div>
        </section>

        {/* Final CTA */}
        <section className="lp-final reveal">
          <h2>Never guess what the code does again.</h2>
          <p className="lp-sub">Point it at a repository and start asking.</p>
          <div className="lp-cta">
            <Link to={primary.to} className="btn btn-p">{primary.label} <IconArrow /></Link>
            {!token && <Link to="/login" className="btn btn-s">Sign in</Link>}
          </div>
        </section>

        <section className="lp-marquee" aria-label="File types it reads">
          {[0, 1].map((row) => (
            <div key={row} className={`lp-marquee-row ${row ? "rev" : ""}`}>
              {[...SOURCES, ...SOURCES].map((s, i) => <span key={i}>{s}</span>)}
            </div>
          ))}
        </section>
      </main>

      <footer className="lp-foot">
        <div className="lp-foot-top">
          <div className="lp-foot-brand">
            <Link to="/welcome" className="lp-brand" aria-label="CodeSense home"><Logo size={28} /><Wordmark height={17} /></Link>
            <p>Ask any repository. Get answers you can verify.</p>
          </div>
          <div className="lp-foot-cols">
            <div><b>Product</b><a href="#ask">Ask</a><a href="#pipeline">How it works</a><a href="#tools">Tools</a><a href="#trust">Trust</a></div>
            <div><b>Account</b><Link to="/login">Sign in</Link><Link to="/login?mode=register">Create account</Link>{token && <Link to="/projects">Projects</Link>}</div>
          </div>
        </div>
        <div className="lp-foot-bottom"><span>CodeSense · repository RAG</span><a href="#top" onClick={(e) => { e.preventDefault(); window.scrollTo({ top: 0, behavior: "smooth" }); }}>Back to top ↑</a></div>
      </footer>
    </div>
  );
}
