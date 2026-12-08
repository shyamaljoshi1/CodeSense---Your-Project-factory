import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api, getToken, setToken, UNAUTHORIZED_EVENT } from "../api/client";
import type { UserOut } from "../api/types";

interface AuthCtx {
  token: string | null;
  user: UserOut | null;
  login: (email: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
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

  const login = useCallback(async (email: string, password: string) => {
    const out = await api.login(email.trim(), password);
    setToken(out.access_token);
    setExpired(false);
    setTok(out.access_token);
  }, []);

  const logout = useCallback(async () => {
    try { await api.logout(); } catch { /* token may already be invalid */ }
    clear();
  }, [clear]);

  return <Ctx.Provider value={{ token, user, login, logout, expired }}>{children}</Ctx.Provider>;
}

export const useAuth = () => useContext(Ctx);
