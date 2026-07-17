import React, { useEffect, useState } from "react";
import { api } from "../api.js";

const PAGE_SIZE = 50;

const TABS = {
  logins: {
    path: "/admin/logs/logins",
    columns: ["ts", "email", "success", "reason", "ip", "device_name", "app_version"],
  },
  "ai-requests": {
    path: "/admin/logs/ai-requests",
    columns: ["ts", "user_id", "question", "provider", "cache_hit", "answer_value", "confidence", "latency_ms", "error"],
  },
  applications: {
    path: "/admin/logs/applications",
    columns: ["ts", "user_id", "company", "title", "status", "job_link"],
  },
  audit: {
    path: "/admin/logs/audit",
    columns: ["ts", "admin_user_id", "action", "target_type", "target_id", "detail"],
  },
  client: {
    path: "/admin/logs/client",
    columns: ["ts", "user_id", "level", "logger", "message"],
  },
};

function renderCell(col, value) {
  if (value === null || value === undefined) return "";
  if (col === "ts") return new Date(value).toLocaleString();
  if (col === "success" || col === "cache_hit")
    return value ? <span className="badge ok">yes</span> : <span className="badge bad">no</span>;
  if (col === "detail") return <code style={{ fontSize: 12 }}>{JSON.stringify(value)}</code>;
  if (col === "job_link") return <a href={value} target="_blank" rel="noreferrer">link</a>;
  const text = String(value);
  return text.length > 80 ? text.slice(0, 80) + "…" : text;
}

function exportCsv(tab, rows) {
  const columns = TABS[tab].columns;
  const escape = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
  const csv = [columns.join(",")]
    .concat(rows.map((r) => columns.map((c) => escape(typeof r[c] === "object" ? JSON.stringify(r[c]) : r[c])).join(",")))
    .join("\n");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
  a.download = `${tab}-logs.csv`;
  a.click();
}

export default function Logs() {
  const [tab, setTab] = useState("logins");
  const [data, setData] = useState({ total: 0, logs: [] });
  const [page, setPage] = useState(0);
  const [userId, setUserId] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    const params = new URLSearchParams({ limit: PAGE_SIZE, offset: page * PAGE_SIZE });
    if (userId) params.set("user_id", userId);
    api("GET", `${TABS[tab].path}?${params}`).then(setData).catch((e) => setError(e.message));
  }, [tab, page, userId]);

  const pages = Math.max(1, Math.ceil(data.total / PAGE_SIZE));
  const columns = TABS[tab].columns;

  return (
    <div>
      <h1>Logs</h1>
      <div className="tabs">
        {Object.keys(TABS).map((name) => (
          <button key={name} className={tab === name ? "active" : ""}
                  onClick={() => { setTab(name); setPage(0); setError(""); }}>
            {name}
          </button>
        ))}
      </div>
      <div className="row" style={{ marginBottom: 12 }}>
        <input placeholder="Filter by user id..." value={userId} type="number"
               onChange={(e) => { setPage(0); setUserId(e.target.value); }} style={{ width: 180 }} />
        <div style={{ flex: 1 }} />
        <button className="secondary" onClick={() => exportCsv(tab, data.logs)}>Export CSV (page)</button>
      </div>
      {error && <div className="error">{error}</div>}
      <div className="card">
        <div className="table-wrap">
          <table>
            <thead><tr>{columns.map((c) => <th key={c}>{c}</th>)}</tr></thead>
            <tbody>
              {data.logs.length === 0 && <tr><td colSpan={columns.length} className="muted">No entries.</td></tr>}
              {data.logs.map((row) => (
                <tr key={row.id}>{columns.map((c) => <td key={c}>{renderCell(c, row[c])}</td>)}</tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="pager">
          <button className="secondary" disabled={page === 0} onClick={() => setPage(page - 1)}>Prev</button>
          <span className="muted">Page {page + 1} of {pages} ({data.total} entries)</span>
          <button className="secondary" disabled={page + 1 >= pages} onClick={() => setPage(page + 1)}>Next</button>
        </div>
      </div>
    </div>
  );
}
