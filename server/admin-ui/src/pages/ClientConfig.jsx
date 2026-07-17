import React, { useEffect, useState } from "react";
import { api } from "../api.js";

export default function ClientConfig() {
  const [cfg, setCfg] = useState(null);
  const [message, setMessage] = useState(null);

  useEffect(() => {
    api("GET", "/admin/client-config").then(setCfg).catch((e) => setMessage({ kind: "error", text: e.message }));
  }, []);

  if (!cfg) return <div className="muted">Loading...</div>;

  const setFlag = (k, cast = Number) => (e) =>
    setCfg({ ...cfg, flags: { ...cfg.flags, [k]: e.target.type === "checkbox" ? e.target.checked : cast(e.target.value) } });

  const save = async () => {
    setMessage(null);
    try {
      setCfg(await api("PUT", "/admin/client-config", cfg));
      setMessage({ kind: "success", text: "Saved. Clients pick this up at next login / license refresh." });
    } catch (e) {
      setMessage({ kind: "error", text: e.message });
    }
  };

  return (
    <div>
      <h1>Client Configuration</h1>
      {message && <div className={message.kind}>{message.text}</div>}
      <div className="card" style={{ maxWidth: 620 }}>
        <label>Minimum client version</label>
        <input value={cfg.min_client_version} onChange={(e) => setCfg({ ...cfg, min_client_version: e.target.value })} style={{ width: "100%" }} />
        <label>Latest client version</label>
        <input value={cfg.latest_client_version} onChange={(e) => setCfg({ ...cfg, latest_client_version: e.target.value })} style={{ width: "100%" }} />
        <label>Message of the day (shown in the client)</label>
        <textarea rows={2} value={cfg.message_of_the_day} onChange={(e) => setCfg({ ...cfg, message_of_the_day: e.target.value })} style={{ width: "100%" }} />

        <h2>Offline-policy knobs</h2>
        <label>Offline grace hours (app may open without reaching the server)</label>
        <input type="number" min={0} value={cfg.flags.offline_grace_hours ?? 72} onChange={setFlag("offline_grace_hours")} style={{ width: "100%" }} />
        <label>Max unreported applications before the run pauses</label>
        <input type="number" min={1} value={cfg.flags.max_unreported_applications ?? 3} onChange={setFlag("max_unreported_applications")} style={{ width: "100%" }} />
        <label>Outbox give-up minutes (offline mid-run before stopping)</label>
        <input type="number" min={1} value={cfg.flags.outbox_give_up_minutes ?? 10} onChange={setFlag("outbox_give_up_minutes")} style={{ width: "100%" }} />
        <label style={{ display: "flex", gap: 8, alignItems: "center", marginTop: 12 }}>
          <input type="checkbox" checked={Boolean(cfg.flags.telemetry_logs_enabled)} onChange={setFlag("telemetry_logs_enabled", Boolean)} />
          Accept client telemetry logs
        </label>

        <button style={{ marginTop: 16 }} onClick={save}>Save</button>
      </div>
    </div>
  );
}
