import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api } from "../api/client";
import type { ConversationOut } from "../api/types";

interface ConversationsCtx {
  /** Project whose chats are loaded; empty when none. */
  repoId: string;
  /** Saved chats of that project, newest first; null while loading. */
  items: ConversationOut[] | null;
  reload: () => void;
}

const Ctx = createContext<ConversationsCtx>({ repoId: "", items: null, reload: () => undefined });

/** Saved chats of the open project, shared by the sidebar list and the chat page. */
export function ConversationsProvider({ repoId, enabled, children }: { repoId: string; enabled: boolean; children: ReactNode }) {
  const [items, setItems] = useState<ConversationOut[] | null>(null);

  const reload = useCallback(() => {
    if (!repoId || !enabled) return;
    api.conversations(repoId)
      .then((list) => setItems(list))
      .catch(() => setItems((c) => c ?? []));
  }, [repoId, enabled]);

  useEffect(() => { setItems(null); }, [repoId]);
  useEffect(() => { reload(); }, [reload]);

  return <Ctx.Provider value={{ repoId, items, reload }}>{children}</Ctx.Provider>;
}

export const useConversations = () => useContext(Ctx);
