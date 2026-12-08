import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api/client";
import type { ConversationOut } from "../api/types";
import { timeAgo } from "../lib/format";
import { useConversations } from "../state/conversations";
import { ErrorBanner } from "./common";
import { IconPlus } from "./Icons";

function HistorySkeleton({ rows = 4 }: { rows?: number }) {
  return (
    <div className="sc-skel" aria-busy="true" aria-label="Loading saved chats">
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="sc-skel-row">
          <span className="skel" style={{ width: 7, height: 7, borderRadius: 999, flex: "none", marginTop: 3 }} />
          <div className="skel-stack" style={{ gap: 7, flex: 1 }}>
            <span className="skel skel-line" style={{ width: `${84 - i * 10}%`, height: 11 }} />
            <span className="skel skel-line" style={{ width: "46%", height: 8 }} />
          </div>
        </div>
      ))}
    </div>
  );
}

/** Saved chats of the open project, nested under "Chat" in the sidebar. */
export function ChatHistory({ projectLabel, convId }: { projectLabel: string; convId?: string }) {
  const nav = useNavigate();
  const { repoId, items, reload } = useConversations();
  const [editing, setEditing] = useState<string | null>(null);
  const [title, setTitle] = useState("");
  const [error, setError] = useState<unknown>(null);

  const rename = async (id: string) => {
    const t = title.trim();
    setEditing(null);
    if (!t) return;
    try { await api.renameConversation(id, t); reload(); } catch (e) { setError(e); }
  };
  const remove = async (c: ConversationOut) => {
    if (!window.confirm(`Delete "${c.title}"? This removes all its messages.`)) return;
    try {
      await api.deleteConversation(c.id);
      if (c.id === convId) nav(`/p/${repoId}/chat`);
      reload();
    } catch (e) { setError(e); }
  };

  return (
    <div className="side-chats" aria-label="Saved chats">
      <div className="sc-head">
        <span className="sc-proj" title={projectLabel}>{projectLabel}</span>
        <button type="button" className="sc-new" onClick={() => nav(`/p/${repoId}/chat`)} title="New chat" aria-label="New chat">
          <IconPlus size={16} />
        </button>
      </div>
      <ErrorBanner error={error} />
      {items === null && <HistorySkeleton />}
      {items?.length === 0 && <p className="sc-empty">No saved chats yet. Each answered question is saved here.</p>}
      {items?.map((c) => (
        <div key={c.id} className={`sc-item ${c.id === convId ? "active" : ""}`}>
          {editing === c.id ? (
            <input className="inp" autoFocus value={title} maxLength={200} aria-label="Chat title" style={{ minHeight: 34 }}
              onChange={(e) => setTitle(e.target.value)} onBlur={() => void rename(c.id)}
              onKeyDown={(e) => { if (e.key === "Enter") void rename(c.id); if (e.key === "Escape") setEditing(null); }} />
          ) : (
            <button type="button" className="sc-open" onClick={() => nav(`/p/${repoId}/chat/${c.id}`)} title={c.title}
              aria-current={c.id === convId ? "page" : undefined}>
              <i className="sc-dot" aria-hidden="true" /><span>{c.title}</span>
            </button>
          )}
          <div className="sc-meta">
            <span>{c.message_count} msgs · {timeAgo(c.updated_at)}</span>
            <span className="sc-actions">
              <button type="button" className="link-btn" onClick={() => { setEditing(c.id); setTitle(c.title); }}>Rename</button>
              <button type="button" className="link-btn" style={{ color: "var(--bad)" }} onClick={() => void remove(c)}>Delete</button>
            </span>
          </div>
        </div>
      ))}
    </div>
  );
}
