from __future__ import annotations

import os
import tempfile

# Must be set before any app module imports (Settings reads env at import).
_TMPDIR = tempfile.mkdtemp(prefix="jobhunter_server_test_")
os.environ["DATABASE_URL"] = f"sqlite:///{_TMPDIR}/test.db"
os.environ["RATE_LIMIT_ENABLED"] = "false"
os.environ["AUTO_CREATE_TABLES"] = "false"
os.environ["JWT_SECRET"] = "test-secret-0123456789-0123456789-0123456789"
os.environ["AI_PROVIDER"] = "none"

import pytest
from fastapi.testclient import TestClient

import app.db.models  # noqa: F401  (register tables)
from app.core.security import hash_password
from app.db.base import Base
from app.db.models import ClientConfig, Subscription, SubscriptionPlan, User
from app.db.session import SessionLocal, engine
from app.main import app as fastapi_app

API = "/api/v1"


@pytest.fixture()
def client():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    fastapi_app.dependency_overrides.clear()
    with TestClient(fastapi_app) as c:
        yield c
    fastapi_app.dependency_overrides.clear()


def make_plan(**kwargs) -> int:
    defaults = dict(name="Standard", max_applications_per_day=50, max_ai_requests_per_day=200,
                    max_ai_requests_per_month=3000)
    defaults.update(kwargs)
    with SessionLocal() as db:
        plan = SubscriptionPlan(**defaults)
        db.add(plan)
        db.commit()
        return plan.id


def make_user(email: str, password: str = "password123", role: str = "user",
              is_active: bool = True, plan_id: int | None = None, **sub_kwargs) -> int:
    with SessionLocal() as db:
        user = User(email=email, password_hash=hash_password(password), role=role, is_active=is_active)
        db.add(user)
        db.flush()
        if plan_id is not None:
            db.add(Subscription(user_id=user.id, plan_id=plan_id, **sub_kwargs))
        if db.get(ClientConfig, 1) is None:
            db.add(ClientConfig(id=1))
        db.commit()
        return user.id


def login(client: TestClient, email: str, password: str = "password123") -> dict:
    resp = client.post(f"{API}/auth/login", json={"email": email, "password": password,
                                                  "device": {"name": "test-device", "app_version": "1.0"}})
    assert resp.status_code == 200, resp.text
    return resp.json()


def auth_headers(bundle: dict) -> dict:
    return {"Authorization": f"Bearer {bundle['access_token']}"}


def standard_user(client: TestClient, email: str = "user@example.com", **plan_kwargs):
    """Plan + active user + login; returns (user_id, bundle, headers)."""
    plan_id = make_plan(**plan_kwargs)
    user_id = make_user(email, plan_id=plan_id)
    bundle = login(client, email)
    return user_id, bundle, auth_headers(bundle)
