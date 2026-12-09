import { useEffect, useState } from "react";
import { Link, Outlet, useLocation, useNavigate, useParams } from "react-router-dom";
import { useAuth } from "../state/auth";
import { useLlm } from "../state/llm";
import { useProjects } from "../state/projects";
import { isReady, projectName, RUNNING, shortSha } from "../lib/format";
import {
  IconChart, IconChat, IconFolder, IconKey, IconLock, IconLogout, IconSideClose, IconSideOpen, IconTests, IconWarn, Logo, Wordmark,
} from "./Icons";
import { ThemeToggle } from "./ThemeToggle";
import { AccountMenu } from "./AccountMenu";
import { ChatHistory } from "./ChatHistory";
import { ConversationsProvider } from "../state/conversations";

type Item = { key: string; label: string; icon: JSX.Element; gated: boolean };
const WORKSPACE: Item[] = [
  { key: "projects", label: "Projects", icon: <IconFolder />, gated: false },
  { key: "chat", label: "Chat", icon: <IconChat />, gated: true },
];
const TOOLS: Item[] = [
  { key: "analyze", label: "Analyze", icon: <IconChart />, gated: true },
  { key: "tests", label: "Generate tests", icon: <IconTests />, gated: true },
];
const ACCOUNT: Item[] = [
  { key: "settings", label: "Settings", icon: <IconKey />, gated: false },
];

/** Layout from the template's dashboard shell: dark pill sidebar, sticky top bar, drawer below 1100px. */
export function AppShell() {
  const { logout } = useAuth();
  const { get, lastId, projects, loaded } = useProjects();
  const llm = useLlm();
  const { repoId, convId } = useParams();
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const [open, setOpen] = useState(false);
  const [collapsed, setCollapsed] = useState(() => {
    try { return localStorage.getItem("cs-sidebar") === "collapsed"; } catch { return false; }
  });
  const toggleSidebar = () => {
    if (window.matchMedia("(max-width: 1100px)").matches) { setOpen(true); return; }
    setCollapsed((c) => {
      try { localStorage.setItem("cs-sidebar", c ? "open" : "collapsed"); } catch { /* ignore */ }
      return !c;
    });
  };
  const current = get(repoId) ?? get(lastId) ?? projects[0];
  const locked = loaded && (!current || !isReady(current));
  const activeKey = pathname.startsWith("/projects") ? "projects" : pathname.startsWith("/settings") ? "settings"
    : pathname.split("/")[3] ?? "";
  const needsKey = llm.loaded && !llm.ready;

  useEffect(() => { setOpen(false); }, [pathname]);
  useEffect(() => {
    document.body.style.overflow = open ? "hidden" : "";
    return () => { document.body.style.overflow = ""; };
  }, [open]);

  const href = (key: string) =>
    key === "projects" || key === "settings" ? `/${key}` : current ? `/p/${current.repo_id}/${key}` : "/projects";

  // Leave the signed-in tree first (/welcome is public), so clearing the token can't bounce to /login; then settle on "/".
  const onLogout = async () => {
    navigate("/welcome", { replace: true });
    await logout();
    navigate("/", { replace: true });
  };

  const statusLine = !loaded ? "Loading…" : !current ? "No project yet"
    : RUNNING.has(current.status) ? `Indexing · ${current.stage} ${Math.round(current.progress * 100)}%`
    : current.status === "failed" ? "Indexing failed"
    : `${current.status === "ready" ? "Ready" : "Ready, partial"}${current.commit_sha ? ` · @${shortSha(current.commit_sha)}` : ""}`;
  const dotColor = !current ? "var(--line-3)" : RUNNING.has(current.status) ? "var(--amber)"
    : current.status === "failed" ? "var(--bad)" : "#22C55E";

  const navItem = (it: Item) => {
    const isLocked = (it.gated && locked && !!current) || (loaded && !current && it.gated);
    return (
      <Link key={it.key} to={href(it.key)} className={`${activeKey === it.key ? "active" : ""} ${isLocked ? "locked" : ""}`}
        aria-current={activeKey === it.key ? "page" : undefined} title={collapsed ? it.label : undefined}>
        {it.icon}<span className="grow">{it.label}</span>
        {it.gated && locked && current && <IconLock role="img" aria-label="Locked until indexing finishes" />}
      </Link>
    );
  };

  return (
    <ConversationsProvider repoId={current?.repo_id ?? ""} enabled={!!current && isReady(current)}>
    <div className={`shell ${collapsed ? "collapsed" : ""}`}>
      <aside className={`sidebar ${open ? "is-open" : ""}`} aria-label="Primary">
        <Link to="/projects" className="brand" title="CodeSense"><Logo size={28} /> <Wordmark className="brand-text" height={17} /></Link>
        <nav className="nav">
          <span className="nav-label">Workspace</span>
          {WORKSPACE.map(navItem)}
          {activeKey === "chat" && current && isReady(current) && !collapsed && (
            <ChatHistory projectLabel={projectName(current)} convId={convId} />
          )}
          <span className="nav-label">Tools</span>
          {TOOLS.map(navItem)}
          <span className="nav-label">Account</span>
          {ACCOUNT.map(navItem)}
        </nav>
        <div className="side-foot">
          <AccountMenu collapsed={collapsed} />
        </div>
      </aside>
      {open && <div className="scrim" onClick={() => setOpen(false)} />}

      <div className="ui-main">
        <header className="topbar">
          <button type="button" className="icon-btn" onClick={toggleSidebar} aria-expanded={!collapsed}
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"} title={collapsed ? "Expand sidebar" : "Collapse sidebar"}>
            {collapsed ? <IconSideOpen /> : <IconSideClose />}
          </button>
          <Link to={current ? `/projects?open=${current.repo_id}` : "/projects"} className="top-proj" title="Open project">
            <span className="tp-mark"><span className="dot" style={{ background: dotColor, width: 10, height: 10 }} /></span>
            <span className="tp-text">
              <strong>{current ? projectName(current) : loaded ? "No project" : "Loading…"}</strong>
              <span>{statusLine}</span>
            </span>
          </Link>
          <div className="top-right">
            {llm.loaded && (
              <Link to="/settings" className={`chip ${llm.settings?.configured ? "ok" : llm.ready ? "" : "bad"}`}
                title={llm.settings?.configured ? `Gemini key ••••${llm.settings.key_hint} · ${llm.settings.model}` : "Add your Gemini API key"}>
                <IconKey size={14} />
                {llm.settings?.configured ? (llm.settings.model ?? "Gemini") : llm.ready ? "Server key" : "Add Gemini key"}
              </Link>
            )}
            <ThemeToggle variant="icon" />
            <button type="button" className="icon-btn" onClick={onLogout} aria-label="Log out" title="Log out"><IconLogout /></button>
          </div>
        </header>
        <main className="main" id="main">
          {needsKey && activeKey !== "settings" && (
            <div className="banner warn" role="status"><IconWarn />
              <span>AI features need your own Gemini API key. <Link to="/settings">Add it in Settings</Link>. Indexing works without it, but diagrams are only read with a key.</span>
            </div>
          )}
          <Outlet />
        </main>
      </div>
    </div>
    </ConversationsProvider>
  );
}
