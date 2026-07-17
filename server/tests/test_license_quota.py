from __future__ import annotations

import threading
import uuid
from datetime import timedelta

from app.core.timeutils import utcnow
from app.db.models import Subscription
from app.db.session import SessionLocal
from tests.conftest import API, auth_headers, login, make_plan, make_user, standard_user


def _report(client, headers, run_id=None, status="applied"):
    return client.post(f"{API}/applications", headers=headers, json={
        "client_event_id": str(uuid.uuid4()),
        "run_id": run_id,
        "company": "Acme", "title": "Engineer", "job_link": f"https://x/{uuid.uuid4()}",
        "status": status,
    })


def test_run_start_returns_remaining(client):
    _, _, headers = standard_user(client, max_applications_per_day=5)
    resp = client.post(f"{API}/runs/start", headers=headers, json={"keywords": "python"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["remaining_applications_today"] == 5
    assert body["run_id"]
    assert body["license"]["active"] is True


def test_expired_subscription_blocks_run(client):
    plan_id = make_plan()
    make_user("a@example.com", plan_id=plan_id, expires_at=utcnow() - timedelta(days=1))
    bundle = login(client, "a@example.com")
    assert bundle["license"]["active"] is False
    assert bundle["license"]["status"] == "license_expired"
    resp = client.post(f"{API}/runs/start", headers=auth_headers(bundle), json={})
    assert resp.status_code == 403
    assert resp.json()["detail"]["error"] == "license_expired"


def test_inactive_subscription_blocks_run(client):
    plan_id = make_plan()
    user_id = make_user("a@example.com", plan_id=plan_id)
    with SessionLocal() as db:
        sub = db.query(Subscription).filter_by(user_id=user_id).one()
        sub.is_active = False
        db.commit()
    bundle = login(client, "a@example.com")
    resp = client.post(f"{API}/runs/start", headers=auth_headers(bundle), json={})
    assert resp.status_code == 403
    assert resp.json()["detail"]["error"] == "license_inactive"


def test_override_limits_beat_plan(client):
    plan_id = make_plan(max_applications_per_day=10)
    user_id = make_user("a@example.com", plan_id=plan_id)
    with SessionLocal() as db:
        sub = db.query(Subscription).filter_by(user_id=user_id).one()
        sub.override_max_apps_per_day = 2
        db.commit()
    bundle = login(client, "a@example.com")
    assert bundle["license"]["limits"]["max_applications_per_day"] == 2


def test_application_reporting_increments_and_caps(client):
    _, _, headers = standard_user(client, max_applications_per_day=3)
    for expected_remaining in (2, 1, 0):
        resp = _report(client, headers)
        assert resp.status_code == 200, resp.text
        assert resp.json()["remaining_today"] == expected_remaining
    resp = _report(client, headers)
    assert resp.status_code == 429
    assert resp.json()["detail"]["error"] == "daily_cap_reached"
    # Non-applied statuses never consume quota even at the cap.
    resp = _report(client, headers, status="failed")
    assert resp.status_code == 200
    assert resp.json()["applied_today"] == 3


def test_application_report_idempotent_on_client_event_id(client):
    _, _, headers = standard_user(client, max_applications_per_day=5)
    event_id = str(uuid.uuid4())
    payload = {"client_event_id": event_id, "company": "Acme", "title": "Dev",
               "job_link": "https://x/1", "status": "applied"}
    first = client.post(f"{API}/applications", headers=headers, json=payload)
    assert first.status_code == 200 and first.json()["applied_today"] == 1
    second = client.post(f"{API}/applications", headers=headers, json=payload)
    assert second.status_code == 200
    assert second.json()["duplicate"] is True
    assert second.json()["applied_today"] == 1  # not double counted


def test_daily_cap_reached_blocks_run_start(client):
    _, _, headers = standard_user(client, max_applications_per_day=1)
    assert _report(client, headers).status_code == 200
    resp = client.post(f"{API}/runs/start", headers=headers, json={})
    assert resp.status_code == 429
    assert resp.json()["detail"]["error"] == "daily_cap_reached"


def test_concurrent_reports_never_exceed_cap(client):
    """Two 'devices' hammering /applications at the cap boundary: the
    atomic counter must stop at exactly the cap."""
    cap = 5
    _, _, headers = standard_user(client, max_applications_per_day=cap)
    results = []
    lock = threading.Lock()

    def worker():
        for _ in range(4):
            resp = _report(client, headers)
            with lock:
                results.append(resp.status_code)

    threads = [threading.Thread(target=worker) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert results.count(200) == cap
    assert results.count(429) == len(results) - cap
    usage = client.get(f"{API}/usage", headers=headers).json()
    assert usage["applications"]["today"] == cap


def test_usage_endpoint(client):
    _, _, headers = standard_user(client, max_applications_per_day=7)
    _report(client, headers)
    usage = client.get(f"{API}/usage", headers=headers).json()
    assert usage["applications"] == {"today": 1, "limit": 7}
    assert usage["ai"]["today"] == 0


def test_outdated_client_blocked_from_runs(client):
    _, bundle, headers = standard_user(client)
    admin_plan = make_plan(name="AdminPlan2")
    make_user("adm@example.com", role="admin", plan_id=admin_plan)
    admin_headers = auth_headers(login(client, "adm@example.com"))
    client.put(f"{API}/admin/client-config", headers=admin_headers,
               json={"min_client_version": "2.0.0"})

    old = {**headers, "X-Client-Version": "1.9.3"}
    resp = client.post(f"{API}/runs/start", headers=old, json={})
    assert resp.status_code == 426
    assert resp.json()["detail"]["error"] == "client_outdated"

    current = {**headers, "X-Client-Version": "2.0.0"}
    assert client.post(f"{API}/runs/start", headers=current, json={}).status_code == 200
    # Clients that don't send the header (pre-versioning) are not blocked.
    assert client.post(f"{API}/runs/start", headers=headers, json={}).status_code == 200


def test_run_finish_records_tallies(client):
    _, _, headers = standard_user(client)
    run_id = client.post(f"{API}/runs/start", headers=headers, json={}).json()["run_id"]
    resp = client.post(f"{API}/runs/{run_id}/finish", headers=headers,
                       json={"applied": 2, "skipped": 1, "failed": 0})
    assert resp.status_code == 204
