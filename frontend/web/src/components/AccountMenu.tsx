import { useEffect, useRef, useState, type CSSProperties } from "react";
import { useAuth } from "../state/auth";
import { IconCheck } from "./Icons";

export const AVATAR_COUNT = 9;   // public/avatars/1.webp .. 9.webp (backend: schemas.AVATAR_COUNT)
const AVATAR_IDS = Array.from({ length: AVATAR_COUNT }, (_, i) => i + 1);

export const avatarUrl = (n: number) => `${import.meta.env.BASE_URL}avatars/${n}.webp`;

/** The user's avatar picture, or their initials while the account is loading / has none yet. */
export function UserAvatar({ avatar, initials, size = 34 }: { avatar?: number | null; initials: string; size?: number }) {
  const ok = !!avatar && avatar >= 1 && avatar <= AVATAR_COUNT;
  return (
    <span className={`avatar ${ok ? "has-img" : ""}`} style={{ width: size, height: size }} aria-hidden="true">
      {ok ? <img src={avatarUrl(avatar!)} alt="" width={size} height={size} draggable={false} /> : initials}
    </span>
  );
}

/** Sidebar-bottom account chip (avatar + name). Clicking it opens a panel with the email and the avatar picker. */
export function AccountMenu({ collapsed = false }: { collapsed?: boolean }) {
  const { user, setAvatar } = useAuth();
  const [open, setOpen] = useState(false);
  const [pos, setPos] = useState<CSSProperties>({});
  const [saving, setSaving] = useState<number | null>(null);
  const [error, setError] = useState("");
  const root = useRef<HTMLDivElement>(null);
  const btn = useRef<HTMLButtonElement>(null);

  const email = user?.email ?? "";
  // The handle ("Prompt Whisperer", ...) is assigned by the server at random and cannot be changed.
  const label = user?.handle?.trim() || (user ? "Account" : "Loading…");
  const initials = user?.handle
    ? user.handle.split(/\s+/).slice(0, 2).map((w) => w[0]).join("").toUpperCase()
    : (email || "?").slice(0, 2).toUpperCase();

  // The sidebar scrolls (overflow), so the panel is fixed to the viewport, just above the chip.
  const toggle = () => {
    if (!open && btn.current) {
      const r = btn.current.getBoundingClientRect();
      setPos({ left: Math.max(8, r.left), bottom: Math.max(8, window.innerHeight - r.top + 8) });
    }
    setOpen((o) => !o);
  };

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => { if (!root.current?.contains(e.target as Node)) setOpen(false); };
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") { setOpen(false); btn.current?.focus(); } };
    const onResize = () => setOpen(false);
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    window.addEventListener("resize", onResize);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
      window.removeEventListener("resize", onResize);
    };
  }, [open]);

  const choose = async (n: number) => {
    if (n === user?.avatar || saving) return;
    setSaving(n); setError("");
    try { await setAvatar(n); }
    catch { setError("Could not save your avatar. Try again."); }
    finally { setSaving(null); }
  };

  return (
    <div className="me-wrap" ref={root}>
      <button ref={btn} type="button" className="me" onClick={toggle} aria-haspopup="dialog" aria-expanded={open}
        title={collapsed ? label : "Account and avatar"}>
        <UserAvatar avatar={user?.avatar} initials={initials} />
        <strong className="me-name">{label}</strong>
      </button>
      {open && (
        <div className="avatar-pop" role="dialog" aria-label="Account" style={pos}>
          <div className="avatar-pop-head">
            <UserAvatar avatar={user?.avatar} initials={initials} size={48} />
            <div className="stack" style={{ gap: 2, minWidth: 0 }}>
              <b className="avatar-pop-name">{label}</b>
              <span className="xs muted avatar-pop-mail" title={email}>{email}</span>
            </div>
          </div>
          <p className="xs muted" style={{ margin: "14px 0 8px" }}>Choose your avatar</p>
          <div className="avatar-grid" role="radiogroup" aria-label="Avatars">
            {AVATAR_IDS.map((n) => {
              const selected = user?.avatar === n;
              return (
                <button key={n} type="button" role="radio" aria-checked={selected} aria-label={`Avatar ${n}`}
                  className={`avatar-opt ${selected ? "selected" : ""} ${saving === n ? "saving" : ""}`}
                  onClick={() => void choose(n)} disabled={saving !== null}>
                  <img src={avatarUrl(n)} alt="" width={56} height={56} loading="lazy" draggable={false} />
                  {selected && <span className="avatar-tick"><IconCheck size={12} /></span>}
                </button>
              );
            })}
          </div>
          {error && <p className="xs" role="alert" style={{ color: "var(--bad)", margin: "8px 0 0" }}>{error}</p>}
        </div>
      )}
    </div>
  );
}
