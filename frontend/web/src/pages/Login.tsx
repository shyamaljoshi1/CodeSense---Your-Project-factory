import { useCallback, useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { api, ApiError } from "../api/client";
import { IconChart, IconChat, IconCheck, IconEye, IconEyeOff, IconKey, IconLock, IconMail, IconTests, IconWarn, Logo, Wordmark } from "../components/Icons";
import { Seg } from "../components/Seg";
import { ThemeToggle } from "../components/ThemeToggle";
import { useAuth } from "../state/auth";

type Mode = "login" | "register";

function friendly(e: unknown, mode: Mode): string {
  if (e instanceof ApiError) {
    if (e.status === 401) return "Invalid email or password.";
    if (e.status === 409) return "This email is already registered. Sign in instead.";
    return e.message;
  }
  return mode === "login" ? "Sign in failed." : "Registration failed.";
}

const STAGES = ["Fetch", "Scan", "Parse", "Images", "Embed", "Graph"];

interface Slide { key: string; tone: string; icon: ReactNode; title: string; sub: string; chip: ReactNode; body: ReactNode }

// Example cards for the sign-in carousel. markupsafe facts were checked against the indexed repository.
const SLIDES: Slide[] = [
  {
    key: "index", tone: "violet", icon: <Logo size={24} />, title: "pallets/markupsafe", sub: "Example · indexing pipeline",
    chip: <span className="chip ok">Ready</span>,
    body: (
      <>
        <div className="si-track">
          {STAGES.map((s, i) => <div key={s} className={i < 5 ? "done" : "now"}><i /><span>{s}</span></div>)}
        </div>
        <div className="si-answer"><span className="cite">1</span><span className="mono">src/markupsafe/__init__.py:L24-L45</span></div>
      </>
    ),
  },
  {
    key: "ask", tone: "lime", icon: <IconChat size={20} />, title: "What does escape() do?", sub: "Example · cited answer",
    chip: <span className="chip ok">4 citations verified</span>,
    body: (
      <p className="si-snippet">
        Replaces <code>&amp;</code> <code>&lt;</code> <code>&gt;</code> <code>'</code> <code>"</code> with HTML-safe
        sequences <span className="cite">1</span> and returns a <code>Markup</code> object <span className="cite">2</span>.
      </p>
    ),
  },
  {
    key: "security", tone: "amber", icon: <IconLock size={20} strokeWidth={1.8} />, title: "Security review", sub: "Example · Bandit + regex rules",
    chip: <span className="chip warn">Potential</span>,
    body: (
      <div className="si-tags">
        <span>Hardcoded secrets</span><span>SQL injection</span><span>Unsafe calls</span><span>Repository code never runs</span>
      </div>
    ),
  },
  {
    key: "diagram", tone: "sky", icon: <IconChart size={20} />, title: "Architecture check", sub: "Example · diagram vs code",
    chip: <span className="chip info">Multimodal</span>,
    body: (
      <div className="si-tags">
        <span className="ok">Confirmed</span><span className="info">Mapped</span><span className="warn">Missing</span><span>Undocumented</span>
      </div>
    ),
  },
  {
    key: "tests", tone: "mint", icon: <IconTests size={20} />, title: "Generate tests", sub: "Example · pytest draft",
    chip: <span className="chip ok">pytest</span>,
    body: <pre className="si-code">{`def test_escape_amp():
    assert escape("&") == Markup("&amp;")`}</pre>,
  },
];

const AUTO_MS = 4200;

/** Auto-advancing, swipeable stack of example cards. Pauses on hover, focus, or reduced motion. */
function ExampleCarousel() {
  const [idx, setIdx] = useState(0);
  const [paused, setPaused] = useState(false);
  const drag = useRef<{ x: number; id: number } | null>(null);
  const reduce = typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  const go = useCallback((n: number) => setIdx((n + SLIDES.length) % SLIDES.length), []);

  useEffect(() => {
    if (paused || reduce) return;
    const t = window.setTimeout(() => go(idx + 1), AUTO_MS);
    return () => window.clearTimeout(t);
  }, [idx, paused, reduce, go]);

  return (
    <div className="si-carousel" aria-roledescription="carousel" aria-label="What CodeSense does"
      onMouseEnter={() => setPaused(true)} onMouseLeave={() => setPaused(false)}
      onFocus={() => setPaused(true)} onBlur={() => setPaused(false)}
      onPointerDown={(e) => { drag.current = { x: e.clientX, id: e.pointerId }; }}
      onPointerUp={(e) => {
        const d = drag.current; drag.current = null;
        if (!d || d.id !== e.pointerId) return;
        const dx = e.clientX - d.x;
        if (Math.abs(dx) > 40) go(idx + (dx < 0 ? 1 : -1));
      }}>
      <div className="si-viewport">
        <div className="si-rail" style={{ transform: `translateX(-${idx * 100}%)` }}>
          {SLIDES.map((sl, i) => (
            <div key={sl.key} className={`si-card tone-${sl.tone}`} role="group" aria-roledescription="slide"
              aria-label={`${i + 1} of ${SLIDES.length}: ${sl.title}`} aria-hidden={i !== idx}>
              <div className="si-card-head">
                <span className="si-thumb">{sl.icon}</span>
                <div><strong>{sl.title}</strong><span>{sl.sub}</span></div>
                {sl.chip}
              </div>
              <div className="si-card-body">{sl.body}</div>
            </div>
          ))}
        </div>
      </div>
      <div className="si-dots" role="tablist" aria-label="Choose example">
        {SLIDES.map((sl, i) => (
          <button key={sl.key} type="button" role="tab" aria-selected={i === idx} aria-label={sl.title}
            className={i === idx ? `on ${paused || reduce ? "" : "run"}` : ""} onClick={() => go(i)}
            style={{ ["--dur" as string]: `${AUTO_MS}ms` }}><i /></button>
        ))}
      </div>
    </div>
  );
}
// From eval/results/report.md, section 2 (pallets/itsdangerous, 15 questions, K=5). Methods quoted from the report.
const METRICS: Array<{ short: string; name: string; value: number; method: string }> = [
  { short: "Recall", name: "Recall@5", value: 0.859, method: "Share of gold evidence found in the top 5 retrieved items." },
  { short: "Prec.", name: "Precision@5", value: 0.573, method: "Share of the top 5 retrieved items that match a gold item." },
  { short: "MRR", name: "MRR", value: 0.923, method: "1 / rank of the first retrieved item that matches gold." },
  { short: "Cite", name: "Citation accuracy", value: 0.794, method: "Share of cited items that match gold (a lower bound)." },
  { short: "Ground", name: "Groundedness", value: 0.875, method: "LLM judge: share of answer sentences supported by the evidence." },
];

export function LoginPage() {
  const { login, expired } = useAuth();
  const [mode, setMode] = useState<Mode>(() => (new URLSearchParams(window.location.search).get("mode") === "register" ? "register" : "login"));
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [fieldErr, setFieldErr] = useState<{ email?: string; password?: string }>({});
  const [notice, setNotice] = useState<string | null>(expired ? "Your session ended. Sign in again." : null);
  const [metric, setMetric] = useState(2);
  const m = METRICS[metric];
  const isLogin = mode === "login";

  const switchMode = (m: Mode) => { setMode(m); setError(null); setNotice(null); setFieldErr({}); };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    const fe: typeof fieldErr = {};
    if (!email.trim()) fe.email = "Enter your email address";
    else if (!/^\S+@\S+\.\S+$/.test(email.trim())) fe.email = "That email doesn't look right";
    if (!password) fe.password = "Enter your password";
    else if (!isLogin && (password.length < 10 || password.length > 128)) fe.password = "Use 10 to 128 characters";
    setFieldErr(fe);
    if (Object.keys(fe).length) return;
    setBusy(true);
    try {
      if (isLogin) {
        await login(email, password);
      } else {
        await api.register(email.trim(), password);
        // The API returns no token on register: switch to Sign in with the same email.
        setMode("login");
        setPassword("");
        setNotice("Account created. Sign in to continue.");
      }
    } catch (err) {
      setError(friendly(err, mode));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="si">
      <div className="si-frame">
        <div className="si-main">
          <div className="si-top">
            <span className="si-logo"><Logo size={36} /> <Wordmark /></span>
            <ThemeToggle />
          </div>

          <form className="si-form" onSubmit={submit} noValidate>
            <Seg role="tablist" aria-label="Account" style={{ alignSelf: "flex-start" }}>
              <button type="button" role="tab" aria-selected={isLogin} onClick={() => switchMode("login")}>Sign in</button>
              <button type="button" role="tab" aria-selected={!isLogin} onClick={() => switchMode("register")}>Create account</button>
            </Seg>
            <div className="si-heading swap-in" key={mode}>
              <h1>{isLogin ? "Welcome back" : "Create your account"}</h1>
              <p>{isLogin ? "Sign in to open your projects and saved chats."
                : "Register to index repositories and ask questions with cited answers."}</p>
            </div>

            {error && <div className="banner bad" role="alert"><IconWarn size={18} /> {error}</div>}
            {notice && <div className="banner ok" role="status"><IconCheck size={16} /> {notice}</div>}

            <div className={`si-field ${fieldErr.email ? "invalid" : ""}`}>
              <label htmlFor="em">Email address</label>
              <div className="si-input">
                <IconMail />
                <input id="em" type="email" autoComplete="email" placeholder="you@example.com" value={email}
                  onChange={(e) => { setEmail(e.target.value); setFieldErr((f) => ({ ...f, email: undefined })); }}
                  aria-invalid={!!fieldErr.email} aria-describedby={fieldErr.email ? "em-err" : undefined} />
              </div>
              {fieldErr.email && <span className="si-error" id="em-err">{fieldErr.email}</span>}
            </div>

            <div className={`si-field ${fieldErr.password ? "invalid" : ""}`}>
              <label htmlFor="pw">Password</label>
              <div className="si-input">
                <IconKey />
                <input id="pw" type={show ? "text" : "password"} maxLength={128}
                  autoComplete={isLogin ? "current-password" : "new-password"}
                  placeholder={isLogin ? "Enter your password" : "10 to 128 characters"} value={password}
                  onChange={(e) => { setPassword(e.target.value); setFieldErr((f) => ({ ...f, password: undefined })); }}
                  aria-invalid={!!fieldErr.password} aria-describedby={fieldErr.password ? "pw-err" : undefined} />
                <button type="button" className="si-eye" onClick={() => setShow((s) => !s)} aria-pressed={show}
                  aria-label={show ? "Hide password" : "Show password"}>{show ? <IconEyeOff /> : <IconEye />}</button>
              </div>
              {fieldErr.password && <span className="si-error" id="pw-err">{fieldErr.password}</span>}
            </div>

            {!isLogin && <p className="hint">Passwords are salted and hashed with Argon2id. Emails are stored in lower case.</p>}

            <button type="submit" className="btn btn-p si-submit" disabled={busy}>
              {busy && <span className="spinner" />}
              {busy ? (isLogin ? "Signing in…" : "Creating account…") : isLogin ? "Sign in" : "Create account"}
            </button>

            <p className="si-switch">
              {isLogin ? "New to CodeSense? " : "Already registered? "}
              <button type="button" onClick={() => switchMode(isLogin ? "register" : "login")}>
                {isLogin ? "Create an account" : "Sign in"}</button>
            </p>
          </form>

          <p className="si-legal">Sessions last 30 minutes and survive a page refresh. Logging out revokes the token on the server.</p>
        </div>

        <aside className="si-aside" aria-label="About CodeSense">
          <span className="chip lime">Repository RAG</span>
          <h2>Ask any repository. Get answers you can verify.</h2>
          <p className="si-aside-sub">Code, docs, configs, PDFs and diagrams in one index. Every claim links to a file, line, page or image.</p>

          <div className="si-cards">
            <ExampleCarousel />

            <div className="si-metrics">
              <div className="si-metrics-head">
                <div>
                  <span>Evaluation run · 15 questions</span>
                  <strong key={m.name} className="swap-in">{m.value.toFixed(3)} {m.name}</strong>
                  <p key={`${m.name}-m`} className="si-method swap-in">{m.method}</p>
                </div>
                <span className="chip dark-chip">K = 5</span>
              </div>
              <div className="si-bars" role="radiogroup" aria-label="Evaluation metric">
                {METRICS.map((x, i) => (
                  <button key={x.name} type="button" role="radio" aria-checked={i === metric}
                    aria-label={`${x.name}: ${x.value.toFixed(3)}`} className={i === metric ? "current" : ""} onClick={() => setMetric(i)}>
                    <i style={{ height: `${Math.round(x.value * 100)}%` }} />
                    <span>{x.short}</span>
                  </button>
                ))}
              </div>
            </div>
          </div>

        </aside>
      </div>
    </div>
  );
}
