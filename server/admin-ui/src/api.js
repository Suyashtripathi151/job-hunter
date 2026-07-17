// Thin fetch wrapper for /api/v1 with automatic refresh-token rotation.
// Access token lives in memory; the refresh token in localStorage.

const BASE = "/api/v1";

let accessToken = "";

export function setAccessToken(token) {
  accessToken = token;
}

export function getRefreshToken() {
  return localStorage.getItem("jh_refresh_token") || "";
}

export function storeSession(bundle) {
  accessToken = bundle.access_token;
  localStorage.setItem("jh_refresh_token", bundle.refresh_token);
  localStorage.setItem("jh_user", JSON.stringify(bundle.user || {}));
}

export function clearSession() {
  accessToken = "";
  localStorage.removeItem("jh_refresh_token");
  localStorage.removeItem("jh_user");
}

export function storedUser() {
  try {
    return JSON.parse(localStorage.getItem("jh_user") || "null");
  } catch {
    return null;
  }
}

export class ApiError extends Error {
  constructor(status, detail) {
    super((detail && detail.error) || `HTTP ${status}`);
    this.status = status;
    this.detail = detail || {};
  }
}

async function rawRequest(method, path, body, useAuth = true) {
  const headers = { "Content-Type": "application/json" };
  if (useAuth && accessToken) headers["Authorization"] = `Bearer ${accessToken}`;
  const resp = await fetch(`${BASE}${path}`, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (resp.status === 204) return {};
  let payload = {};
  try {
    payload = await resp.json();
  } catch {
    /* empty body */
  }
  if (!resp.ok) throw new ApiError(resp.status, payload.detail || payload);
  return payload;
}

async function tryRefresh() {
  const refresh = getRefreshToken();
  if (!refresh) return false;
  try {
    const bundle = await rawRequest("POST", "/auth/refresh", { refresh_token: refresh }, false);
    storeSession(bundle);
    return true;
  } catch {
    clearSession();
    return false;
  }
}

export async function api(method, path, body) {
  try {
    return await rawRequest(method, path, body);
  } catch (err) {
    if (err instanceof ApiError && err.status === 401 && (await tryRefresh())) {
      return await rawRequest(method, path, body);
    }
    throw err;
  }
}

export async function login(email, password) {
  const bundle = await rawRequest(
    "POST",
    "/auth/login",
    { email, password, device: { name: "admin-panel", os: navigator.userAgent.slice(0, 60), app_version: "admin" } },
    false
  );
  if (bundle.user.role !== "admin") {
    throw new ApiError(403, { error: "admin_required" });
  }
  storeSession(bundle);
  return bundle;
}

export async function logout() {
  const refresh = getRefreshToken();
  if (refresh) {
    try {
      await rawRequest("POST", "/auth/logout", { refresh_token: refresh }, false);
    } catch {
      /* best effort */
    }
  }
  clearSession();
}
