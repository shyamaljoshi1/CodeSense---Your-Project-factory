import { useEffect, useState, type FormEvent } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import { ErrorBanner, PageHead } from "../components/common";
import { IconCheck, IconEye, IconEyeOff, IconKey, IconWarn } from "../components/Icons";
import { useLlm } from "../state/llm";

// Classic keys are "AIza..."; newer Google keys look like "AQ.Ab8..." (with dots). The server verifies the key itself.
const KEY_FORMAT = /^[A-Za-z0-9._~+/=-]{20,300}$/;
/** Drop spaces, line breaks, invisible characters and wrapping quotes a copy-paste can add. */
const cleanKey = (v: string) => v.replace(/[\s\u200b-\u200d\u2060\ufeff\u00a0]+/g, "").replace(/^["'`]+|["'`]+$/g, "");

function when(iso: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "" : d.toLocaleString();
}

/** BYOT: each user brings their own Gemini API key. It is verified, stored encrypted and never shown again. */
export function SettingsPage() {
  const { settings, loaded, set, refresh } = useLlm();
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const onboarding = params.get("first") === "1";

  const [key, setKey] = useState("");
  const [show, setShow] = useState(false);
  const [model, setModel] = useState("");
  const [models, setModels] = useState<string[]>([]);
  const [busy, setBusy] = useState<"" | "save" | "models" | "remove">("");
  const [error, setError] = useState<unknown>(null);
  const [saved, setSaved] = useState("");

  const configured = !!settings?.configured;

  useEffect(() => { if (settings?.model) setModel(settings.model); }, [settings?.model]);
  useEffect(() => { if (settings?.models?.length) setModels(settings.models); }, [settings?.models]);

  // With a saved key, load the models it can use for the dropdown.
  useEffect(() => {
    if (!configured || models.length) return;
    let alive = true;
    setBusy("models");
    api.llmModels().then((m) => { if (alive) setModels(m); }).catch(() => { /* dropdown keeps the current model */ })
      .finally(() => { if (alive) setBusy(""); });
    return () => { alive = false; };
  }, [configured, models.length]);

  const cleaned = cleanKey(key);
  const keyProblem = key && !KEY_FORMAT.test(cleaned) ? "That doesn't look like a complete Gemini API key. Copy it again from Google AI Studio." : "";

  const save = async (e: FormEvent) => {
    e.preventDefault();
    if (busy || keyProblem) return;
    const body: { api_key?: string; model?: string } = {};
    if (cleaned) body.api_key = cleaned;
    if (model && (configured || models.includes(model))) body.model = model;
    if (!body.api_key && !configured) return;
    setBusy("save"); setError(null); setSaved("");
    try {
      const out = await api.saveLlmSettings(body);
      set(out);
      setModels(out.models);
      setModel(out.model ?? "");
      setKey(""); setShow(false);
      setSaved(body.api_key ? "Key verified and saved." : "Model updated.");
      if (onboarding && body.api_key) setTimeout(() => navigate("/", { replace: true }), 900);
    } catch (err) {
      setError(err);
    } finally {
      setBusy("");
    }
  };

  const remove = async () => {
    if (busy || !window.confirm("Remove your Gemini API key? AI features stop working until you add a key again.")) return;
    setBusy("remove"); setError(null); setSaved("");
    try {
      await api.deleteLlmSettings();
      setModels([]); setModel("");
      await refresh();
    } catch (err) {
      setError(err);
    } finally {
      setBusy("");
    }
  };

  return (
    <>
      <PageHead title="Settings" sub="CodeSense uses your own Google Gemini API key for chat, analysis, test generation and reading diagrams." />

      {onboarding && !configured && (
        <div className="banner info"><IconKey /><span>Add your Gemini API key to start. It takes a minute and is free on Google AI Studio.</span></div>
      )}
      {settings?.needs_reentry && (
        <div className="banner warn"><IconWarn /><span>Your saved key can no longer be read by the server. Please enter it again.</span></div>
      )}

      <div className="grid-2">
        <form className="card" onSubmit={save}>
          <div className="spread">
            <h2>Gemini API key</h2>
            {!loaded ? <span className="chip">Loading…</span>
              : configured ? <span className="chip ok"><IconCheck /> Connected</span>
              : <span className="chip bad">Not set</span>}
          </div>

          {configured && settings && (
            <p className="muted small">
              Key <span className="mono">••••{settings.key_hint}</span>
              {settings.verified_at ? ` · verified ${when(settings.verified_at)}` : ""}
            </p>
          )}

          <div className="fld">
            <label htmlFor="gk">{configured ? "Replace key (optional)" : "API key"}</label>
            <div className="row" style={{ flexWrap: "nowrap" }}>
              <input id="gk" className="inp" style={{ flex: 1 }} type={show ? "text" : "password"} autoComplete="off"
                spellCheck={false} placeholder={configured ? "Leave empty to keep the saved key" : "AIza…"}
                value={key} onChange={(e) => setKey(e.target.value)} aria-invalid={!!keyProblem} maxLength={200} />
              <button type="button" className="btn btn-s btn-sm" onClick={() => setShow((s) => !s)}
                aria-label={show ? "Hide key" : "Show key"} aria-pressed={show}>{show ? <IconEyeOff /> : <IconEye />}</button>
            </div>
            {keyProblem && <span className="small" style={{ color: "var(--bad)" }}>{keyProblem}</span>}
          </div>

          <div className="fld">
            <label htmlFor="gm">Model</label>
            {models.length > 0 ? (
              <select id="gm" value={model} onChange={(e) => setModel(e.target.value)}>
                {models.map((m) => <option key={m} value={m}>{m}</option>)}
              </select>
            ) : (
              <input id="gm" className="inp" disabled
                value={busy === "models" ? "Loading models…" : model || "Chosen automatically after the key is verified"} />
            )}
            {settings?.fast_model && configured && (
              <span className="hint">Quick steps use <span className="mono">{settings.fast_model}</span>.</span>
            )}
          </div>

          <ErrorBanner error={error} />
          {saved && <div className="banner ok"><IconCheck /><span>{saved}</span></div>}

          <div className="row">
            <button type="submit" className="btn btn-p" disabled={!!busy || !!keyProblem || (!key.trim() && (!configured || model === settings?.model))}>
              {busy === "save" && <span className="spinner" />}
              {busy === "save" ? "Verifying…" : key.trim() ? "Verify & save key" : "Save model"}
            </button>
            {configured && (
              <button type="button" className="btn btn-s btn-danger" onClick={() => void remove()} disabled={!!busy}>
                {busy === "remove" ? "Removing…" : "Remove key"}
              </button>
            )}
          </div>
        </form>

        <div className="card">
          <h2>How it works</h2>
          <ol className="stack" style={{ gap: 8, paddingLeft: 18, margin: 0 }}>
            <li>Create a free key at{" "}
              <a href="https://aistudio.google.com/apikey" target="_blank" rel="noreferrer noopener">aistudio.google.com/apikey</a>.</li>
            <li>Paste it here. CodeSense checks it with one small request to Google before saving.</li>
            <li>Every AI step you run (chat, analysis, tests, diagram reading during indexing) uses your key and your quota.</li>
          </ol>
          <h2 style={{ marginTop: 8 }}>Privacy</h2>
          <ul className="stack" style={{ gap: 8, paddingLeft: 18, margin: 0 }}>
            <li>The key is encrypted before it is stored and is never shown again, only its last 4 characters.</li>
            <li>It is used only for your own requests and is never shared with other users.</li>
            <li>Remove it at any time; you can also revoke it in Google AI Studio.</li>
          </ul>
          <p className="hint">Free-tier keys have per-minute limits. If you see "rate limit", wait a minute and try again.</p>
        </div>
      </div>
    </>
  );
}
