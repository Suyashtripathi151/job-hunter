import React, { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api.js";

const PAGE_SIZE = 25;

export default function Users() {
  const [data, setData] = useState({ total: 0, users: [] });
  const [q, setQ] = useState("");
  const [active, setActive] = useState("");
  const [page, setPage] = useState(0);
  const [error, setError] = useState("");
  const [showCreate, setShowCreate] = useState(false);
  const [plans, setPlans] = useState([]);
  const navigate = useNavigate();

  const load = () => {
    const params = new URLSearchParams({ q, limit: PAGE_SIZE, offset: page * PAGE_SIZE });
    if (active !== "") params.set("active", active);
    api("GET", `/admin/users?${params}`).then(setData).catch((e) => setError(e.message));
  };

  useEffect(load, [q, active, page]);
  useEffect(() => {
    api("GET", "/admin/plans").then((r) => setPlans(r.plans)).catch(() => {});
  }, []);

  const pages = Math.max(1, Math.ceil(data.total / PAGE_SIZE));

  return (
    <div>
      <h1>Users</h1>
      <div className="row" style={{ marginBottom: 14 }}>
        <input placeholder="Search email or name..." value={q}
               onChange={(e) => { setPage(0); setQ(e.target.value); }} style={{ width: 260 }} />
        <select value={active} onChange={(e) => { setPage(0); setActive(e.target.value); }}>
          <option value="">All</option>
          <option value="true">Active</option>
          <option value="false">Disabled</option>
        </select>
        <div style={{ flex: 1 }} />
        <button onClick={() => setShowCreate(!showCreate)}>{showCreate ? "Cancel" : "+ New User"}</button>
      </div>

      {showCreate && <CreateUser plans={plans} onCreated={() => { setShowCreate(false); load(); }} />}
      {error && <div className="error">{error}</div>}

      <div className="card">
        <div className="table-wrap">
          <table>
            <thead>
              <tr><th>Email</th><th>Name</th><th>Plan</th><th>Status</th><th>Apps today</th><th>AI today</th><th>Last login</th></tr>
            </thead>
            <tbody>
              {data.users.map((u) => (
                <tr key={u.id} className="clickable" onClick={() => navigate(`/users/${u.id}`)}>
                  <td>{u.email} {u.role === "admin" && <span className="badge warn">admin</span>}</td>
                  <td>{u.full_name}</td>
                  <td>{u.plan || "-"}</td>
                  <td>{u.license_status === "ok"
                    ? <span className="badge ok">ok</span>
                    : <span className="badge bad">{u.license_status}</span>}</td>
                  <td>{u.applications_today}</td>
                  <td>{u.ai_today}</td>
                  <td className="muted">{u.last_login_at ? new Date(u.last_login_at).toLocaleString() : "never"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="pager">
          <button className="secondary" disabled={page === 0} onClick={() => setPage(page - 1)}>Prev</button>
          <span className="muted">Page {page + 1} of {pages} ({data.total} users)</span>
          <button className="secondary" disabled={page + 1 >= pages} onClick={() => setPage(page + 1)}>Next</button>
        </div>
      </div>
    </div>
  );
}

function CreateUser({ plans, onCreated }) {
  const [form, setForm] = useState({ email: "", password: "", full_name: "", role: "user", plan_id: "", expires_at: "" });
  const [error, setError] = useState("");
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });

  const submit = async (e) => {
    e.preventDefault();
    setError("");
    try {
      await api("POST", "/admin/users", {
        ...form,
        plan_id: form.plan_id ? Number(form.plan_id) : null,
        expires_at: form.expires_at ? new Date(form.expires_at).toISOString() : null,
      });
      onCreated();
    } catch (err) {
      setError(err.detail?.error === "email_exists" ? "A user with this email already exists." : err.message);
    }
  };

  return (
    <form className="card" onSubmit={submit}>
      <h2 style={{ marginTop: 0 }}>Create user</h2>
      <div className="grid-2">
        <div>
          <label>Email</label>
          <input type="email" required value={form.email} onChange={set("email")} style={{ width: "100%" }} />
          <label>Password (min 8 chars)</label>
          <input type="text" required minLength={8} value={form.password} onChange={set("password")} style={{ width: "100%" }} />
          <label>Full name</label>
          <input value={form.full_name} onChange={set("full_name")} style={{ width: "100%" }} />
        </div>
        <div>
          <label>Role</label>
          <select value={form.role} onChange={set("role")} style={{ width: "100%" }}>
            <option value="user">user</option>
            <option value="admin">admin</option>
          </select>
          <label>Plan</label>
          <select value={form.plan_id} onChange={set("plan_id")} style={{ width: "100%" }}>
            <option value="">(first available plan)</option>
            {plans.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
          <label>Subscription expires (optional)</label>
          <input type="date" value={form.expires_at} onChange={set("expires_at")} style={{ width: "100%" }} />
        </div>
      </div>
      {error && <div className="error">{error}</div>}
      <button style={{ marginTop: 14 }}>Create</button>
    </form>
  );
}
