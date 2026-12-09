import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { api } from "../api/client";
import type { StatusOut } from "../api/types";
import { RUNNING } from "../lib/format";

const LAST_KEY = "cs-last-project";
const POLL_MS = 3000;

interface ProjectsCtx {
  projects: StatusOut[];
  loaded: boolean;
  error: string | null;
  refresh: () => Promise<void>;
  upsert: (s: StatusOut) => void;
  /** Delete on the server, then drop it from the list (and forget it as the last opened project). */
  remove: (id: string) => Promise<void>;
  get: (id?: string | null) => StatusOut | undefined;
  lastId: string | null;
  remember: (id: string) => void;
}

const Ctx = createContext<ProjectsCtx>(null as unknown as ProjectsCtx);

export function ProjectsProvider({ children }: { children: ReactNode }) {
  const [projects, setProjects] = useState<StatusOut[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [lastId, setLastId] = useState<string | null>(() => {
    try { return localStorage.getItem(LAST_KEY); } catch { return null; }
  });
  const projectsRef = useRef(projects);
  projectsRef.current = projects;

  const refresh = useCallback(async () => {
    try {
      setProjects(await api.listRepos());
      setError(null);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoaded(true);
    }
  }, []);

  const upsert = useCallback((s: StatusOut) => {
    setProjects((ps) => {
      const i = ps.findIndex((p) => p.repo_id === s.repo_id);
      if (i < 0) return [s, ...ps];
      const next = ps.slice();
      next[i] = s;
      return next;
    });
  }, []);

  const remove = useCallback(async (id: string) => {
    await api.deleteRepo(id);
    setProjects((ps) => ps.filter((p) => p.repo_id !== id));
    setLastId((cur) => {
      if (cur !== id) return cur;
      try { localStorage.removeItem(LAST_KEY); } catch { /* ignore */ }
      return null;
    });
  }, []);

  useEffect(() => { void refresh(); }, [refresh]);

  // Live status: every 3 s for each queued/running project. A failed poll keeps the last value.
  useEffect(() => {
    const ctrl = new AbortController();
    const tick = async () => {
      const running = projectsRef.current.filter((p) => RUNNING.has(p.status));
      await Promise.all(running.map(async (p) => {
        try { upsert(await api.status(p.repo_id, ctrl.signal)); } catch { /* try again next tick */ }
      }));
    };
    const t = setInterval(tick, POLL_MS);
    return () => { clearInterval(t); ctrl.abort(); };
  }, [upsert]);

  const get = useCallback((id?: string | null) => projects.find((p) => p.repo_id === id), [projects]);
  const remember = useCallback((id: string) => {
    setLastId(id);
    try { localStorage.setItem(LAST_KEY, id); } catch { /* ignore */ }
  }, []);

  return (
    <Ctx.Provider value={{ projects, loaded, error, refresh, upsert, remove, get, lastId, remember }}>
      {children}
    </Ctx.Provider>
  );
}

export const useProjects = () => useContext(Ctx);
