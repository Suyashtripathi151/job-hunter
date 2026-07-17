from __future__ import annotations

from app.ai.providers.base import AIAnswer, AIProvider
from app.api.v1.ai import get_ai_provider
from app.db.models import AIRequestLog, UserAnswer
from app.db.session import SessionLocal
from app.main import app as fastapi_app
from tests.conftest import API, standard_user


class FakeProvider(AIProvider):
    name = "fake"
    model = "fake-1"

    def __init__(self, value="Yes", confidence=0.9, reasoning="test"):
        self._answer = AIAnswer(value=value, confidence=confidence, reasoning=reasoning)
        self.calls = 0

    async def answer(self, question, profile_context, options=None, positivity="balanced"):
        self.calls += 1
        return self._answer


def _use_provider(provider):
    fastapi_app.dependency_overrides[get_ai_provider] = lambda: provider


def _ask(client, headers, question="Are you willing to relocate?", **kwargs):
    payload = {"question": question, "question_key": question.lower(), "positivity": "balanced",
               "profile_context": "Total experience: 5 years", **kwargs}
    return client.post(f"{API}/ai/answer", headers=headers, json=payload)


def test_confident_answer_is_metered_and_saved(client):
    user_id, _, headers = standard_user(client)
    provider = FakeProvider(value="Yes", confidence=0.9)
    _use_provider(provider)

    resp = _ask(client, headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["value"] == "Yes"
    assert body["source"] == "ai"
    assert provider.calls == 1

    with SessionLocal() as db:
        saved = db.query(UserAnswer).filter_by(user_id=user_id).all()
        assert len(saved) == 1 and saved[0].answer_value == "Yes" and saved[0].source == "ai"
        logs = db.query(AIRequestLog).filter_by(user_id=user_id).all()
        assert len(logs) == 1 and logs[0].cache_hit is False and logs[0].provider == "fake"

    usage = client.get(f"{API}/usage", headers=headers).json()
    assert usage["ai"]["today"] == 1


def test_cache_hit_is_free_and_skips_provider(client):
    _, _, headers = standard_user(client)
    provider = FakeProvider()
    _use_provider(provider)

    _ask(client, headers)
    resp = _ask(client, headers)  # same question again
    assert resp.json()["source"] == "cache"
    assert provider.calls == 1  # no second provider call
    usage = client.get(f"{API}/usage", headers=headers).json()
    assert usage["ai"]["today"] == 1  # cache hit not metered


def test_low_confidence_answer_not_saved(client):
    user_id, _, headers = standard_user(client)
    _use_provider(FakeProvider(value="Maybe", confidence=0.3))
    body = _ask(client, headers).json()
    assert body["value"] == "Maybe" and body["confidence"] == 0.3
    with SessionLocal() as db:
        assert db.query(UserAnswer).filter_by(user_id=user_id).count() == 0


def test_ai_quota_exceeded_429(client):
    _, _, headers = standard_user(client, max_ai_requests_per_day=2)
    _use_provider(FakeProvider(value=None, confidence=0.0))  # value None -> nothing cached
    assert _ask(client, headers, question="q one?").status_code == 200
    assert _ask(client, headers, question="q two?").status_code == 200
    resp = _ask(client, headers, question="q three?")
    assert resp.status_code == 429
    assert resp.json()["detail"]["error"] == "ai_quota_exceeded"
    assert resp.json()["detail"]["scope"] == "day"


def test_no_provider_returns_null_value(client):
    _, _, headers = standard_user(client)
    _use_provider(None)
    body = _ask(client, headers).json()
    assert body["value"] is None
    assert body["source"] == "ai"


def test_ai_feature_disabled_403(client):
    from app.db.models import Subscription
    user_id, _, headers = standard_user(client)
    with SessionLocal() as db:
        sub = db.query(Subscription).filter_by(user_id=user_id).one()
        sub.override_features = {"ai": False}
        db.commit()
    resp = _ask(client, headers)
    assert resp.status_code == 403
    assert resp.json()["detail"]["error"] == "feature_disabled"
