from __future__ import annotations

from tests.conftest import API, auth_headers, login, make_plan, make_user, standard_user


def _admin(client):
    plan_id = make_plan(name="AdminPlan")
    make_user("admin@example.com", role="admin", plan_id=plan_id)
    bundle = login(client, "admin@example.com")
    return auth_headers(bundle), plan_id


def test_non_admin_gets_403(client):
    _, _, headers = standard_user(client)
    assert client.get(f"{API}/admin/users", headers=headers).status_code == 403


def test_admin_user_crud_and_audit(client):
    admin_headers, plan_id = _admin(client)

    resp = client.post(f"{API}/admin/users", headers=admin_headers, json={
        "email": "new@example.com", "password": "password123", "full_name": "New User", "plan_id": plan_id,
    })
    assert resp.status_code == 201, resp.text
    user = resp.json()
    assert user["plan"] == "AdminPlan" and user["license_status"] == "ok"

    resp = client.patch(f"{API}/admin/users/{user['id']}", headers=admin_headers, json={"is_active": False})
    assert resp.json()["is_active"] is False

    # Disabled user cannot log in.
    assert client.post(f"{API}/auth/login", json={"email": "new@example.com", "password": "password123"}).status_code == 403

    resp = client.post(f"{API}/admin/users/{user['id']}/reset-password", headers=admin_headers)
    temp = resp.json()["temporary_password"]
    client.patch(f"{API}/admin/users/{user['id']}", headers=admin_headers, json={"is_active": True})
    login(client, "new@example.com", temp)

    audit = client.get(f"{API}/admin/logs/audit", headers=admin_headers).json()
    actions = [row["action"] for row in audit["logs"]]
    assert "user.create" in actions and "user.update" in actions and "user.reset_password" in actions

    assert client.delete(f"{API}/admin/users/{user['id']}", headers=admin_headers).status_code == 204
    assert client.get(f"{API}/admin/users/{user['id']}", headers=admin_headers).status_code == 404


def test_admin_plans_and_subscription_override(client):
    admin_headers, plan_id = _admin(client)
    resp = client.post(f"{API}/admin/plans", headers=admin_headers, json={
        "name": "Pro", "max_applications_per_day": 500, "max_ai_requests_per_day": 1000,
    })
    assert resp.status_code == 201
    pro_id = resp.json()["id"]

    user_id = make_user("u@example.com", plan_id=plan_id)
    resp = client.patch(f"{API}/admin/subscriptions/{user_id}", headers=admin_headers, json={
        "plan_id": pro_id, "override_max_apps_per_day": 750,
    })
    assert resp.status_code == 200
    body = resp.json()
    assert body["plan"] == "Pro"
    assert body["effective_limits"]["max_applications_per_day"] == 750  # override wins
    assert body["effective_limits"]["max_ai_requests_per_day"] == 1000  # plan value

    resp = client.patch(f"{API}/admin/subscriptions/{user_id}", headers=admin_headers, json={"clear_overrides": True})
    assert resp.json()["effective_limits"]["max_applications_per_day"] == 500


def test_admin_stats_and_login_logs(client):
    admin_headers, _ = _admin(client)
    stats = client.get(f"{API}/admin/stats/overview", headers=admin_headers).json()
    assert stats["total_users"] == 1
    logs = client.get(f"{API}/admin/logs/logins", headers=admin_headers).json()
    assert logs["total"] >= 1 and logs["logs"][0]["success"] is True


def test_ai_config_ui_roundtrip_and_masking(client):
    admin_headers, _ = _admin(client)

    # Default view falls back to env (provider none, no keys).
    cfg = client.get(f"{API}/admin/ai-config", headers=admin_headers).json()
    assert cfg["provider"] == "none"
    assert cfg["openai_key_set"] is False
    assert "openai_api_key" not in cfg  # raw key never serialized

    # Configure OpenAI via the UI endpoint.
    resp = client.put(f"{API}/admin/ai-config", headers=admin_headers, json={
        "provider": "openai", "openai_api_key": "sk-secret-123", "openai_model": "gpt-4o-mini",
    })
    assert resp.status_code == 200
    body = resp.json()
    assert body["provider"] == "openai" and body["source"] == "database"
    assert body["openai_key_set"] is True
    assert "openai_api_key" not in body  # still masked on write response

    # Blank key on a later save keeps the existing one.
    resp = client.put(f"{API}/admin/ai-config", headers=admin_headers, json={
        "provider": "openai", "openai_model": "gpt-4o",
    })
    assert resp.json()["openai_key_set"] is True

    # The AI endpoint now builds the DB-configured provider.
    from app.services import ai_config_service
    from app.db.session import SessionLocal
    with SessionLocal() as db:
        provider = ai_config_service.build_provider(db)
        assert provider is not None and provider.name == "openai" and provider.model == "gpt-4o"

    # Clearing wipes the key.
    resp = client.put(f"{API}/admin/ai-config", headers=admin_headers, json={"clear_openai_key": True})
    assert resp.json()["openai_key_set"] is False

    # Invalid provider rejected.
    assert client.put(f"{API}/admin/ai-config", headers=admin_headers,
                      json={"provider": "bogus"}).status_code == 422

    # Audit recorded without leaking key material.
    audit = client.get(f"{API}/admin/logs/audit", headers=admin_headers).json()
    ai_updates = [r for r in audit["logs"] if r["action"] == "ai_config.update"]
    assert ai_updates and all("sk-secret" not in str(r["detail"]) for r in ai_updates)


def test_ai_config_test_endpoint_disabled_when_none(client):
    admin_headers, _ = _admin(client)
    resp = client.post(f"{API}/admin/ai-config/test", headers=admin_headers)
    assert resp.status_code == 200
    assert resp.json()["ok"] is False and resp.json()["provider"] == "none"


def test_ai_config_requires_admin(client):
    _, _, headers = standard_user(client)
    assert client.get(f"{API}/admin/ai-config", headers=headers).status_code == 403


def test_client_config_roundtrip(client):
    admin_headers, _ = _admin(client)
    resp = client.put(f"{API}/admin/client-config", headers=admin_headers, json={
        "min_client_version": "1.2.0", "flags": {"offline_grace_hours": 24, "max_unreported_applications": 3,
                                                 "outbox_give_up_minutes": 10, "telemetry_logs_enabled": True},
    })
    assert resp.status_code == 200
    cfg = client.get(f"{API}/client-config", headers=admin_headers).json()
    assert cfg["min_client_version"] == "1.2.0"
    assert cfg["flags"]["offline_grace_hours"] == 24
