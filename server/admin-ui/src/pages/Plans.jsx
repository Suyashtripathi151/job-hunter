import React, { useEffect, useState } from "react";
import { api } from "../api.js";

const EMPTY = {
  name: "", description: "", max_applications_per_day: 50,
  max_ai_requests_per_day: 200, max_ai_requests_per_month: 3000,
  features: { ai: true, scheduler: true }, is_active: true,
};

export default function Plans() {
  const [plans, setPlans] = useState([]);
  const [editing, setEditing] = useState(null); // null | {id?...}
  const [error, setError] = useState("");

  const load = () => api("GET", "/admin/plans").then((r) => setPlans(r.plans)).catch((e) => setError(e.message));
  useEffect(load, []);

  const save = async (plan) => {
    setError("");
    try {
      if (plan.id) await api("PATCH", `/admin/plans/${plan.id}`, plan);
      else await api("POST", "/admin/plans", plan);
      setEditing(null);
      load();
    } catch (e) {
      setError(e.detail?.error === "plan_name_exists" ? "A plan with this name already exists." : e.message);
    }
  };

  return (
    <div>
      <h1>Subscription Plans</h1>
      <div className="row" style={{ marginBottom: 14 }}>
        <div style={{ flex: 1 }} />
        <button onClick={() => setEditing({ ...EMPTY })}>+ New Plan</button>
      </div>
      {error && <div className="error">{error}</div>}
      {editing && <PlanForm plan={editing} onSave={save} onCancel={() => setEditing(null)} />}

      <div className="card">
        <div className="table-wrap">
          <table>
            <thead>
              <tr><th>Name</th><th>Apps/day</th><th>AI/day</th><th>AI/month</th><th>Features</th><th>Users</th><th>Active</th><th></th></tr>
            </thead>
            <tbody>
              {plans.map((p) => (
                <tr key={p.id}>
                  <td><b>{p.name}</b><div className="muted">{p.description}</div></td>
                  <td>{p.max_applications_per_day}</td>
                  <td>{p.max_ai_requests_per_day}</td>
                  <td>{p.max_ai_requests_per_month}</td>
                  <td>{Object.entries(p.features).filter(([, v]) => v).map(([k]) => k).join(", ")}</td>
                  <td>{p.user_count}</td>
                  <td>{p.is_active ? <span className="badge ok">yes</span> : <span className="badge bad">no</span>}</td>
                  <td><button className="secondary" onClick={() => setEditing({ ...p })}>Edit</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

function PlanForm({ plan, onSave, onCancel }) {
  const [form, setForm] = useState(plan);
  useEffect(() => setForm(plan), [plan.id]);
  const set = (k, cast = (x) => x) => (e) => setForm({ ...form, [k]: cast(e.target.value) });
  const setFeature = (k) => (e) => setForm({ ...form, features: { ...form.features, [k]: e.target.checked } });

  return (
    <form className="card" onSubmit={(e) => { e.preventDefault(); onSave(form); }}>
      <h2 style={{ marginTop: 0 }}>{plan.id ? `Edit plan: ${plan.name}` : "New plan"}</h2>
      <div className="grid-2">
        <div>
          <label>Name</label>
          <input required value={form.name} onChange={set("name")} style={{ width: "100%" }} />
          <label>Description</label>
          <input value={form.description} onChange={set("description")} style={{ width: "100%" }} />
          <label style={{ display: "flex", gap: 8, alignItems: "center", marginTop: 12 }}>
            <input type="checkbox" checked={form.is_active}
                   onChange={(e) => setForm({ ...form, is_active: e.target.checked })} />
            Plan active (available for assignment)
          </label>
          <h2>Features</h2>
          <label style={{ display: "flex", gap: 8, alignItems: "center" }}>
            <input type="checkbox" checked={Boolean(form.features.ai)} onChange={setFeature("ai")} /> AI question answering
          </label>
          <label style={{ display: "flex", gap: 8, alignItems: "center" }}>
            <input type="checkbox" checked={Boolean(form.features.scheduler)} onChange={setFeature("scheduler")} /> Scheduler
          </label>
        </div>
        <div>
          <label>Max applications per day</label>
          <input type="number" min={0} value={form.max_applications_per_day}
                 onChange={set("max_applications_per_day", Number)} style={{ width: "100%" }} />
          <label>Max AI requests per day</label>
          <input type="number" min={0} value={form.max_ai_requests_per_day}
                 onChange={set("max_ai_requests_per_day", Number)} style={{ width: "100%" }} />
          <label>Max AI requests per month</label>
          <input type="number" min={0} value={form.max_ai_requests_per_month}
                 onChange={set("max_ai_requests_per_month", Number)} style={{ width: "100%" }} />
        </div>
      </div>
      <div className="row" style={{ marginTop: 14 }}>
        <button type="submit">Save</button>
        <button type="button" className="secondary" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}
