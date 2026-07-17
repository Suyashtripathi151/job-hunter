from __future__ import annotations

from app.services.answer_service import normalize
from tests.conftest import API, standard_user

# PARITY: same samples asserted in the client suite
# (client/tests/test_normalize_parity.py). The two normalize()
# implementations are a wire contract.
PARITY_SAMPLES = [
    ("  What is your\n Notice   Period? ", "what is your notice period?"),
    ("ARE YOU WILLING TO RELOCATE", "are you willing to relocate"),
    ("Tabs\tand\tspaces", "tabs and spaces"),
]


def test_normalize_parity_samples():
    for raw, expected in PARITY_SAMPLES:
        assert normalize(raw) == expected


def test_upsert_get_and_delta_sync(client):
    _, _, headers = standard_user(client)
    resp = client.put(f"{API}/answers", headers=headers,
                      json={"question_key": "  Notice   Period? ", "answer_value": "30 days"})
    assert resp.status_code == 200
    assert resp.json()["question_key"] == "notice period?"  # normalized server-side

    listing = client.get(f"{API}/answers", headers=headers).json()["answers"]
    assert len(listing) == 1 and listing[0]["answer_value"] == "30 days"

    # Delta sync: since a timestamp after the write -> empty.
    last = listing[0]["updated_at"]
    assert client.get(f"{API}/answers", params={"since": last}, headers=headers).json()["answers"] == []


def test_delete_answer(client):
    _, _, headers = standard_user(client)
    client.put(f"{API}/answers", headers=headers, json={"question_key": "q?", "answer_value": "A"})
    assert client.post(f"{API}/answers/delete", headers=headers, json={"question_key": "q?"}).status_code == 204
    assert client.get(f"{API}/answers", headers=headers).json()["answers"] == []


def test_bulk_import_is_additive_only(client):
    _, _, headers = standard_user(client)
    client.put(f"{API}/answers", headers=headers, json={"question_key": "existing?", "answer_value": "Server value"})
    resp = client.post(f"{API}/answers/bulk", headers=headers, json={"answers": [
        {"question_key": "existing?", "answer_value": "Legacy value"},
        {"question_key": "new question?", "answer_value": "Legacy answer"},
        {"question_key": "", "answer_value": "skipped"},
    ]})
    assert resp.status_code == 200
    assert resp.json()["imported"] == 1  # only the genuinely new one

    answers = {a["question_key"]: a for a in client.get(f"{API}/answers", headers=headers).json()["answers"]}
    assert answers["existing?"]["answer_value"] == "Server value"  # not clobbered
    assert answers["new question?"]["source"] == "imported"
