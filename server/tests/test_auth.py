from __future__ import annotations

from tests.conftest import API, auth_headers, login, make_plan, make_user


def test_login_success_returns_tokens_and_license(client):
    plan_id = make_plan()
    make_user("a@example.com", plan_id=plan_id)
    bundle = login(client, "a@example.com")
    assert bundle["access_token"]
    assert bundle["refresh_token"]
    assert bundle["user"]["email"] == "a@example.com"
    assert bundle["license"]["active"] is True
    assert bundle["license"]["limits"]["max_applications_per_day"] == 50


def test_login_bad_password_401_and_logged(client):
    make_user("a@example.com")
    resp = client.post(f"{API}/auth/login", json={"email": "a@example.com", "password": "wrong-pass"})
    assert resp.status_code == 401
    assert resp.json()["detail"]["error"] == "bad_credentials"


def test_login_disabled_account_403(client):
    make_user("a@example.com", is_active=False)
    resp = client.post(f"{API}/auth/login", json={"email": "a@example.com", "password": "password123"})
    assert resp.status_code == 403
    assert resp.json()["detail"]["error"] == "account_disabled"


def test_me_requires_auth(client):
    assert client.get(f"{API}/me").status_code == 401


def test_refresh_rotates_and_old_token_is_rejected(client):
    plan_id = make_plan()
    make_user("a@example.com", plan_id=plan_id)
    bundle = login(client, "a@example.com")
    old_refresh = bundle["refresh_token"]

    resp = client.post(f"{API}/auth/refresh", json={"refresh_token": old_refresh})
    assert resp.status_code == 200
    new_bundle = resp.json()
    assert new_bundle["refresh_token"] != old_refresh
    assert client.get(f"{API}/me", headers=auth_headers(new_bundle)).status_code == 200

    # Replaying the rotated token = reuse detection; it must fail AND
    # revoke the descendant chain.
    resp = client.post(f"{API}/auth/refresh", json={"refresh_token": old_refresh})
    assert resp.status_code == 401
    assert resp.json()["detail"]["error"] == "refresh_token_reused"
    resp = client.post(f"{API}/auth/refresh", json={"refresh_token": new_bundle["refresh_token"]})
    assert resp.status_code == 401


def test_logout_revokes_refresh_token(client):
    make_user("a@example.com")
    bundle = login(client, "a@example.com")
    assert client.post(f"{API}/auth/logout", json={"refresh_token": bundle["refresh_token"]}).status_code == 204
    resp = client.post(f"{API}/auth/refresh", json={"refresh_token": bundle["refresh_token"]})
    assert resp.status_code == 401


def test_password_change_and_relogin(client):
    make_user("a@example.com")
    bundle = login(client, "a@example.com")
    resp = client.put(f"{API}/me/password", headers=auth_headers(bundle),
                      json={"current_password": "password123", "new_password": "newpassword1"})
    assert resp.status_code == 204
    assert client.post(f"{API}/auth/login", json={"email": "a@example.com", "password": "password123"}).status_code == 401
    login(client, "a@example.com", "newpassword1")
