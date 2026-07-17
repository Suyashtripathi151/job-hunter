import React, { useEffect, useState } from "react";
import { api } from "../api.js";

const PROVIDER_LABELS = {
  none: "No AI (disabled)",
  openai: "OpenAI",
  claude: "Claude (Anthropic)",
  ollama: "Ollama (local)",
};

export default function AIConfig() {
  const [cfg, setCfg] = useState(null);
  const [form, setForm] = useState({});
  const [message, setMessage] = useState(null); // {kind, text}
  const [testResult, setTestResult] = useState(null);
  const [busy, setBusy] = useState(false);

  const load = () =>
    api("GET", "/admin/ai-config")
      .then((c) => {
        setCfg(c);
        setForm({
          provider: c.provider,
          openai_model: c.openai_model,
          claude_model: c.claude_model,
          ollama_base_url: c.ollama_base_url,
          ollama_model: c.ollama_model,
          openai_api_key: "",
          anthropic_api_key: "",
        });
      })
      .catch((e) => setMessage({ kind: "error", text: e.message }));

  useEffect(load, []);
  if (!cfg) return <div className="muted">Loading...</div>;

  const provider = form.provider;
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });

  const save = async () => {
    setBusy(true);
    setMessage(null);
    setTestResult(null);
    try {
      const body = { provider: form.provider };
      if (provider === "openai") {
        body.openai_model = form.openai_model;
        if (form.openai_api_key.trim()) body.openai_api_key = form.openai_api_key.trim();
      } else if (provider === "claude") {
        body.claude_model = form.claude_model;
        if (form.anthropic_api_key.trim()) body.anthropic_api_key = form.anthropic_api_key.trim();
      } else if (provider === "ollama") {
        body.ollama_base_url = form.ollama_base_url;
        body.ollama_model = form.ollama_model;
      }
      const updated = await api("PUT", "/admin/ai-config", body);
      setCfg(updated);
      setForm({ ...form, openai_api_key: "", anthropic_api_key: "" });
      setMessage({ kind: "success", text: "Saved. New questions now use this provider (cached answers are unaffected)." });
    } catch (e) {
      setMessage({ kind: "error", text: e.detail?.error === "invalid_provider" ? "Invalid provider." : e.message });
    } finally {
      setBusy(false);
    }
  };

  const clearKey = async (which) => {
    if (!confirm("Clear the stored API key for this provider?")) return;
    try {
      const updated = await api("PUT", "/admin/ai-config", {
        [which === "openai" ? "clear_openai_key" : "clear_anthropic_key"]: true,
      });
      setCfg(updated);
      setMessage({ kind: "success", text: "Key cleared." });
    } catch (e) {
      setMessage({ kind: "error", text: e.message });
    }
  };

  const runTest = async () => {
    setBusy(true);
    setTestResult(null);
    setMessage(null);
    try {
      setTestResult(await api("POST", "/admin/ai-config/test"));
    } catch (e) {
      setTestResult({ ok: false, error: e.message });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      <h1>AI Provider</h1>
      <p className="muted" style={{ maxWidth: 700 }}>
        The AI that answers screening questions runs here on the server - desktop clients never hold
        an API key. Whatever you set below overrides the server's <code>.env</code> defaults (currently
        sourced from <b>{cfg.source === "database" ? "this panel" : ".env"}</b>). Changes apply to new
        questions immediately; previously cached answers are unaffected. Per-plan availability and daily
        limits are set under <b>Plans</b>.
      </p>

      {message && <div className={message.kind}>{message.text}</div>}

      <div className="card" style={{ maxWidth: 700 }}>
        <label>Provider</label>
        <select value={provider} onChange={set("provider")} style={{ width: "100%" }}>
          {(cfg.available_providers || ["none", "openai", "claude", "ollama"]).map((p) => (
            <option key={p} value={p}>{PROVIDER_LABELS[p] || p}</option>
          ))}
        </select>

        {provider === "openai" && (
          <>
            <label>OpenAI API key {cfg.openai_key_set && <span className="badge ok">key set</span>}</label>
            <input type="password" placeholder={cfg.openai_key_set ? "•••••• (leave blank to keep)" : "sk-..."}
                   value={form.openai_api_key} onChange={set("openai_api_key")} style={{ width: "100%" }} />
            {cfg.openai_key_set && (
              <button className="secondary" style={{ marginTop: 6 }} onClick={() => clearKey("openai")}>Clear key</button>
            )}
            <label>Model</label>
            <input value={form.openai_model} onChange={set("openai_model")} placeholder="gpt-4o-mini" style={{ width: "100%" }} />
          </>
        )}

        {provider === "claude" && (
          <>
            <label>Anthropic API key {cfg.anthropic_key_set && <span className="badge ok">key set</span>}</label>
            <input type="password" placeholder={cfg.anthropic_key_set ? "•••••• (leave blank to keep)" : "sk-ant-..."}
                   value={form.anthropic_api_key} onChange={set("anthropic_api_key")} style={{ width: "100%" }} />
            {cfg.anthropic_key_set && (
              <button className="secondary" style={{ marginTop: 6 }} onClick={() => clearKey("anthropic")}>Clear key</button>
            )}
            <label>Model</label>
            <input value={form.claude_model} onChange={set("claude_model")} placeholder="claude-sonnet-5" style={{ width: "100%" }} />
          </>
        )}

        {provider === "ollama" && (
          <>
            <label>Ollama base URL</label>
            <input value={form.ollama_base_url} onChange={set("ollama_base_url")} placeholder="http://localhost:11434" style={{ width: "100%" }} />
            <label>Model</label>
            <input value={form.ollama_model} onChange={set("ollama_model")} placeholder="llama3" style={{ width: "100%" }} />
          </>
        )}

        {provider === "none" && (
          <p className="muted">AI is disabled. Unknown screening questions go straight to the user's manual prompt.</p>
        )}

        <div className="row" style={{ marginTop: 16 }}>
          <button disabled={busy} onClick={save}>Save</button>
          <button className="secondary" disabled={busy || provider === "none"} onClick={runTest}>Test connection</button>
        </div>

        {testResult && (
          <div className={testResult.ok ? "success" : "error"} style={{ marginTop: 12 }}>
            {testResult.ok
              ? `✓ ${testResult.provider}/${testResult.model} responded: "${testResult.sample_answer}" (confidence ${testResult.confidence?.toFixed?.(2) ?? "?"})`
              : `✗ ${testResult.error}`}
          </div>
        )}
      </div>
    </div>
  );
}
