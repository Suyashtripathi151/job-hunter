import React, { useEffect, useState } from "react";
import { api } from "../api.js";

function Tile({ label, value }) {
  return (
    <div className="tile">
      <div className="label">{label}</div>
      <div className="value">{value}</div>
    </div>
  );
}

export default function Dashboard() {
  const [stats, setStats] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api("GET", "/admin/stats/overview").then(setStats).catch((e) => setError(e.message));
  }, []);

  if (error) return <div className="error">{error}</div>;
  if (!stats) return <div className="muted">Loading...</div>;

  return (
    <div>
      <h1>Dashboard</h1>
      <div className="tiles">
        <Tile label="Total users" value={stats.total_users} />
        <Tile label="Active accounts" value={stats.active_users} />
        <Tile label="Active today" value={stats.active_today} />
        <Tile label="Applications today" value={stats.applications_today} />
        <Tile label="AI requests today" value={stats.ai_requests_today} />
        <Tile label="Errors (24h)" value={stats.errors_24h} />
        <Tile label="Failed logins (24h)" value={stats.failed_logins_24h} />
      </div>

      <div className="card">
        <h2 style={{ marginTop: 0 }}>Top users today</h2>
        <div className="table-wrap">
          <table>
            <thead><tr><th>Email</th><th>Applications</th><th>AI requests</th></tr></thead>
            <tbody>
              {stats.top_users_today.length === 0 && (
                <tr><td colSpan={3} className="muted">No activity yet today.</td></tr>
              )}
              {stats.top_users_today.map((u) => (
                <tr key={u.user_id}>
                  <td>{u.email || `user #${u.user_id}`}</td>
                  <td>{u.applications}</td>
                  <td>{u.ai_requests}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="card">
        <h2 style={{ marginTop: 0 }}>Recent logins</h2>
        <div className="table-wrap">
          <table>
            <thead><tr><th>Time</th><th>Email</th><th>Result</th><th>Device</th><th>IP</th></tr></thead>
            <tbody>
              {stats.recent_logins.map((l, i) => (
                <tr key={i}>
                  <td>{new Date(l.ts).toLocaleString()}</td>
                  <td>{l.email}</td>
                  <td>{l.success ? <span className="badge ok">success</span> : <span className="badge bad">{l.reason || "failed"}</span>}</td>
                  <td>{l.device_name}</td>
                  <td>{l.ip}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
