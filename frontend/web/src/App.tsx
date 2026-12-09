import { Navigate, Route, Routes } from "react-router-dom";
import { AppShell } from "./components/AppShell";
import { PageSkeleton } from "./components/common";
import { AnalyzePage } from "./pages/Analyze";
import { ChatPage } from "./pages/Chat";
import { EvalPage } from "./pages/Eval";
import { LandingPage } from "./pages/Landing";
import { LoginPage } from "./pages/Login";
import { SettingsPage } from "./pages/Settings";
import { ProjectsPage } from "./pages/Projects";
import { TestsPage } from "./pages/Tests";
import { useAuth } from "./state/auth";
import { LlmProvider, useLlm } from "./state/llm";
import { ProjectsProvider, useProjects } from "./state/projects";
import { isReady } from "./lib/format";

function Home() {
  const { loaded, get, lastId, projects } = useProjects();
  const llm = useLlm();
  if (!loaded || !llm.loaded) return <PageSkeleton />;
  if (!llm.ready) return <Navigate to="/settings?first=1" replace />;   // BYOT: first visit asks for a Gemini key
  const p = get(lastId) ?? projects[0];
  return <Navigate to={p && isReady(p) ? `/p/${p.repo_id}/chat` : "/projects"} replace />;
}

function Authed() {
  return (
    <LlmProvider>
    <ProjectsProvider>
      <Routes>
        <Route element={<AppShell />}>
          <Route index element={<Home />} />
          <Route path="projects" element={<ProjectsPage />} />
          <Route path="p/:repoId/chat" element={<ChatPage />} />
          <Route path="p/:repoId/chat/:convId" element={<ChatPage />} />
          <Route path="p/:repoId/analyze" element={<AnalyzePage />} />
          <Route path="p/:repoId/tests" element={<TestsPage />} />
          <Route path="p/:repoId/eval" element={<EvalPage />} />
          <Route path="settings" element={<SettingsPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Routes>
    </ProjectsProvider>
    </LlmProvider>
  );
}

export function App() {
  const { token } = useAuth();
  return (
    <Routes>
      <Route path="/welcome" element={<LandingPage />} />
      <Route path="/login" element={token ? <Navigate to="/" replace /> : <LoginPage />} />
      {!token && <Route path="/" element={<LandingPage />} />}
      <Route path="/*" element={token ? <Authed /> : <Navigate to="/login" replace />} />
    </Routes>
  );
}
