import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api, LLM_KEY_EVENT } from "../api/client";
import type { LLMSettings } from "../api/types";

interface LlmCtx {
  settings: LLMSettings | null;
  loaded: boolean;
  /** true when AI features can run: the user's own key, or the server fallback (local development only) */
  ready: boolean;
  refresh: () => Promise<void>;
  set: (s: LLMSettings | null) => void;
}

const Ctx = createContext<LlmCtx>(null as unknown as LlmCtx);

/** BYOT key status for the signed-in user. Re-checked whenever an AI call fails because of the key. */
export function LlmProvider({ children }: { children: ReactNode }) {
  const [settings, setSettings] = useState<LLMSettings | null>(null);
  const [loaded, setLoaded] = useState(false);

  const refresh = useCallback(async () => {
    try { setSettings(await api.llmSettings()); } catch { /* 401 handled globally; keep last value */ }
    setLoaded(true);
  }, []);

  useEffect(() => { void refresh(); }, [refresh]);
  useEffect(() => {
    const onKeyError = () => { void refresh(); };
    window.addEventListener(LLM_KEY_EVENT, onKeyError);
    return () => window.removeEventListener(LLM_KEY_EVENT, onKeyError);
  }, [refresh]);

  const ready = !!settings?.configured;   // BYOT: AI features need the user's own saved key
  return <Ctx.Provider value={{ settings, loaded, ready, refresh, set: setSettings }}>{children}</Ctx.Provider>;
}

export const useLlm = () => useContext(Ctx);
