import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api, getToken, refreshTokenIfNeeded, setToken, UNAUTHORIZED_EVENT } from "../api/client";
import type { UserOut } from "../api/types";

interface AuthCtx {
  token: string | null;
  user: UserOut | null;
  login: (email: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  /** Pick an avatar (1..9): shown at once, saved to the account; reverted if the save fails. */
  setAvatar: (n: number) => Promise<void>;
  expired: boolean;
}

const Ctx = createContext<AuthCtx>(null as unknown as AuthCtx);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [token, setTok] = useState<string | null>(getToken);
  const [user, setUser] = useState<UserOut | null>(null);
  const [expired, setExpired] = useState(false);

  const clear = useCallback(() => {
    setToken(null);
    setTok(null);
    setUser(null);
  }, []);

  useEffect(() => {
    const onUnauth = () => { if (getToken()) setExpired(true); clear(); };
    window.addEventListener(UNAUTHORIZED_EVENT, onUnauth);
    return () => window.removeEventListener(UNAUTHORIZED_EVENT, onUnauth);
  }, [clear]);

  useEffect(() => {
    if (!token) return;
    api.me().then(setUser).catch(() => { /* 401 handled by the event */ });
  }, [token]);

  // Keep the session alive while the app is open (also when the user is only watching a page).
  useEffect(() => {
    if (!token) return;
    const id = window.setInterval(() => { void refreshTokenIfNeeded(); }, 60_000);
    return () => window.clearInterval(id);
  }, [token]);

  const login = useCallback(async (email: string, password: string) => {
    const out = await api.login(email.trim(), password);
    setToken(out.access_token, out.expires_in);
    setExpired(false);
    setTok(out.access_token);
  }, []);

  const logout = useCallback(async () => {
    try { await api.logout(); } catch { /* token may already be invalid */ }
    clear();
  }, [clear]);

  const setAvatar = useCallback(async (n: number) => {
    let before: number | null | undefined;
    setUser((u) => { before = u?.avatar; return u ? { ...u, avatar: n } : u; });
    try { setUser(await api.updateMe({ avatar: n })); }
    catch (e) { setUser((u) => (u ? { ...u, avatar: before } : u)); throw e; }
  }, []);

  return <Ctx.Provider value={{ token, user, login, logout, setAvatar, expired }}>{children}</Ctx.Provider>;
}

export const useAuth = () => useContext(Ctx);
