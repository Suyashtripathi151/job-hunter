import React, { useState } from "react";
import { NavLink, Navigate, Route, Routes, useNavigate } from "react-router-dom";
import { getRefreshToken, logout, storedUser } from "./api.js";
import Login from "./pages/Login.jsx";
import Dashboard from "./pages/Dashboard.jsx";
import Users from "./pages/Users.jsx";
import UserDetail from "./pages/UserDetail.jsx";
import Plans from "./pages/Plans.jsx";
import Logs from "./pages/Logs.jsx";
import ClientConfig from "./pages/ClientConfig.jsx";
import AIConfig from "./pages/AIConfig.jsx";

function Layout({ children, onLogout }) {
  const user = storedUser();
  return (
    <div className="layout">
      <nav className="sidebar">
        <div className="brand">Job Hunter Admin</div>
        <NavLink to="/" end>Dashboard</NavLink>
        <NavLink to="/users">Users</NavLink>
        <NavLink to="/plans">Plans</NavLink>
        <NavLink to="/ai-config">AI Provider</NavLink>
        <NavLink to="/logs">Logs</NavLink>
        <NavLink to="/client-config">Client Config</NavLink>
        <div className="spacer" />
        <div className="muted" style={{ padding: "6px 10px", fontSize: 12 }}>{user?.email}</div>
        <a href="#" onClick={(e) => { e.preventDefault(); onLogout(); }}>Log out</a>
      </nav>
      <main className="main">{children}</main>
    </div>
  );
}

export default function App() {
  const [authed, setAuthed] = useState(Boolean(getRefreshToken()));
  const navigate = useNavigate();

  const handleLogout = async () => {
    await logout();
    setAuthed(false);
    navigate("/login");
  };

  if (!authed) {
    return (
      <Routes>
        <Route path="/login" element={<Login onLogin={() => setAuthed(true)} />} />
        <Route path="*" element={<Navigate to="/login" replace />} />
      </Routes>
    );
  }

  return (
    <Layout onLogout={handleLogout}>
      <Routes>
        <Route path="/" element={<Dashboard />} />
        <Route path="/users" element={<Users />} />
        <Route path="/users/:id" element={<UserDetail />} />
        <Route path="/plans" element={<Plans />} />
        <Route path="/ai-config" element={<AIConfig />} />
        <Route path="/logs" element={<Logs />} />
        <Route path="/client-config" element={<ClientConfig />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Layout>
  );
}
