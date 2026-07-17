import React, { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api } from "../api.js";

export default function UserDetail() {
  const { id } = useParams();
  const navigate = useNavigate();
  const [user, setUser] = useState(null);
  const [plans, setPlans] = useState([]);
  const [usage, setUsage] = useState([]);
  const [sessions, setSessions] = useState([]);
  const [message, setMessage] = useState(null); // {kind, text}
  const [tempPassword, setTempPassword] = useState("");

  const load = () => {
    api("GET", `/admin/users/${id}`).then(setUser).catch((e) => setMessage({ kind: "error", text: e.message }));
    api("GET", `/admin/users/${id}/usage?days=30`).then((r) => setUsage(r.usage)).catch(() => {});
    api("GET", `/admin/users/${id}/sessions`).then((r) => setSessions(r.sessions)).catch(() => {});
  };
  useEffect(load, [id]);
  useEffect(() => { api("GET", "/admin/plans").then((r) => setPlans(r.plans)).catch(() => {}); }, []);

  if (!user) return <div className="muted">Loading...</div>;

  const flash = (kind, text) => setMessage({ kind, text });

  const patchUser = async (body) => {
    try { setUser(await api("PATCH", `/admin/users/${id}`, body)); flash("success", "Saved."); }
    catch (e) { flash("error", e.message); }
  };

  const resetPassword = async () => {
    if (!confirm("Reset this user's password? All their devices will be signed out.")) return;
    try {
      const r = await api("POST", `/admin/users/${id}/reset-password`);
      setTempPassword(r.temporary_password);
    } catch (e) { flash("error", e.message); }
  };

  const deleteUser = async () => {
    if (!confirm(`Permanently delete ${user.email}? Usage history is kept; the account is removed.`)) return;
    try { await api("DELETE", `/admin/users/${id}`); navigate("/users"); }
    catch (e) { flash("error", e.detail?.error === "cannot_delete_self" ? "You cannot delete your own account." : e.message); }
  };

  const revokeSessions = async () => {
    try { await api("DELETE", `/admin/users/${id}/sessions`); load(); flash("success", "All sessions revoked."); }
    catch (e) { flash("error", e.message); }
  };

  return (
    <div>
      <h1>{user.email} {user.role === "admin" && <span className="badge warn">admin</span>}{" "}
        {user.license_status === "ok"
          ? <span className="badge ok">ok</span>
          : <span className="badge bad">{user.license_status}</span>}
      </h1>
      {message && <div className={message.kind}>{message.text}</div>}
      {tempPassword && (
        <div className="card" style={{ borderColor: "var(--warn)" }}>
          Temporary password (shown once): <b>{tempPassword}</b>
        </div>
      )}

      <div className="card">
        <h2 style={{ marginTop: 0 }}>Account</h2>
        <AccountForm user={user} onSave={patchUser} />
        <div className="row" style={{ marginTop: 14 }}>
          <button className="secondary" onClick={() => patchUser({ is_active: !user.is_active })}>
            {user.is_active ? "Disable account" : "Enable account"}
          </button>
          <button className="secondary" onClick={resetPassword}>Reset password</button>
          <button className="secondary" onClick={revokeSessions}>Sign out all devices</button>
          <button className="danger" onClick={deleteUser}>Delete user</button>
        </div>
      </div>

      <SubscriptionCard user={user} plans={plans} onSaved={(msg) => { load(); flash("success", msg); }}
                        onError={(t) => flash("error", t)} />

      <div className="card">
        <h2 style={{ marginTop: 0 }}>Usage (last 30 days)</h2>
        <div className="table-wrap">
          <table>
            <thead><tr><th>Date</th><th>Applications</th><th>AI requests</th></tr></thead>
            <tbody>
              {usage.length === 0 && <tr><td colSpan={3} className="muted">No usage recorded.</td></tr>}
              {usage.map((u) => <tr key={u.date}><td>{u.date}</td><td>{u.applications}</td><td>{u.ai_requests}</td></tr>)}
            </tbody>
          </table>
        </div>
      </div>

      <div className="card">
        <h2 style={{ marginTop: 0 }}>Devices / sessions</h2>
        <div className="table-wrap">
          <table>
            <thead><tr><th>Device</th><th>OS</th><th>App version</th><th>IP</th><th>Last used</th><th>Status</th></tr></thead>
            <tbody>
              {sessions.length === 0 && <tr><td colSpan={6} className="muted">No sessions.</td></tr>}
              {sessions.map((s) => (
                <tr key={s.id}>
                  <td>{s.device_name}</td><td>{s.os}</td><td>{s.app_version}</td><td>{s.ip}</td>
                  <td className="muted">{s.last_used_at ? new Date(s.last_used_at).toLocaleString() : "-"}</td>
                  <td>{s.revoked ? <span className="badge bad">revoked</span> : <span className="badge ok">active</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

function AccountForm({ user, onSave }) {
  const [fullName, setFullName] = useState(user.full_name);
  const [notes, setNotes] = useState(user.notes);
  useEffect(() => { setFullName(user.full_name); setNotes(user.notes); }, [user.id]);
  return (
    <div className="grid-2">
      <div>
        <label>Full name</label>
        <input value={fullName} onChange={(e) => setFullName(e.target.value)} style={{ width: "100%" }} />
        <label>Admin notes</label>
        <textarea rows={3} value={notes} onChange={(e) => setNotes(e.target.value)} style={{ width: "100%" }} />
        <button style={{ marginTop: 10 }} onClick={() => onSave({ full_name: fullName, notes })}>Save</button>
      </div>
      <div className="muted" style={{ fontSize: 13 }}>
        <p>Created: {user.created_at ? new Date(user.created_at).toLocaleString() : "-"}</p>
        <p>Last login: {user.last_login_at ? new Date(user.last_login_at).toLocaleString() : "never"}</p>
        <p>Today: {user.applications_today} applications, {user.ai_today} AI requests</p>
      </div>
    </div>
  );
}

function SubscriptionCard({ user, plans, onSaved, onError }) {
  const sub = user.subscription;
  const [form, setForm] = useState({});
  useEffect(() => {
    setForm({
      plan_id: user.plan_id || "",
      expires_at: sub?.expires_at ? sub.expires_at.slice(0, 10) : "",
      is_active: sub ? sub.is_active : true,
      override_max_apps_per_day: sub?.override_max_apps_per_day ?? "",
      override_max_ai_per_day: sub?.override_max_ai_per_day ?? "",
      override_max_ai_per_month: sub?.override_max_ai_per_month ?? "",
    });
  }, [user.id, user.plan_id]);

  if (!sub) return <div className="card"><h2 style={{ marginTop: 0 }}>Subscription</h2><div className="muted">No subscription attached.</div></div>;

  const set = (k) => (e) => setForm({ ...form, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });
  const intOrNull = (v) => (v === "" || v === null ? null : Number(v));

  const save = async () => {
    try {
      await api("PATCH", `/admin/subscriptions/${user.id}`, {
        plan_id: form.plan_id ? Number(form.plan_id) : null,
        expires_at: form.expires_at ? new Date(form.expires_at).toISOString() : "",
        is_active: form.is_active,
        override_max_apps_per_day: intOrNull(form.override_max_apps_per_day),
        override_max_ai_per_day: intOrNull(form.override_max_ai_per_day),
        override_max_ai_per_month: intOrNull(form.override_max_ai_per_month),
      });
      onSaved("Subscription updated.");
    } catch (e) { onError(e.message); }
  };

  const clearOverrides = async () => {
    try {
      await api("PATCH", `/admin/subscriptions/${user.id}`, { clear_overrides: true });
      onSaved("Overrides cleared.");
    } catch (e) { onError(e.message); }
  };

  return (
    <div className="card">
      <h2 style={{ marginTop: 0 }}>Subscription</h2>
      <div className="grid-2">
        <div>
          <label>Plan</label>
          <select value={form.plan_id} onChange={set("plan_id")} style={{ width: "100%" }}>
            {plans.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
          <label>Expires (empty = never)</label>
          <input type="date" value={form.expires_at} onChange={set("expires_at")} style={{ width: "100%" }} />
          <label style={{ display: "flex", gap: 8, alignItems: "center", marginTop: 12 }}>
            <input type="checkbox" checked={Boolean(form.is_active)} onChange={set("is_active")} />
            Subscription active
          </label>
        </div>
        <div>
          <label>Override: max applications/day (empty = plan default {sub.effective_limits ? `- effective ${sub.effective_limits.max_applications_per_day}` : ""})</label>
          <input type="number" min={0} value={form.override_max_apps_per_day} onChange={set("override_max_apps_per_day")} style={{ width: "100%" }} />
          <label>Override: max AI requests/day (effective {sub.effective_limits?.max_ai_requests_per_day})</label>
          <input type="number" min={0} value={form.override_max_ai_per_day} onChange={set("override_max_ai_per_day")} style={{ width: "100%" }} />
          <label>Override: max AI requests/month (effective {sub.effective_limits?.max_ai_requests_per_month})</label>
          <input type="number" min={0} value={form.override_max_ai_per_month} onChange={set("override_max_ai_per_month")} style={{ width: "100%" }} />
        </div>
      </div>
      <div className="row" style={{ marginTop: 14 }}>
        <button onClick={save}>Save subscription</button>
        <button className="secondary" onClick={clearOverrides}>Clear overrides</button>
      </div>
    </div>
  );
}
