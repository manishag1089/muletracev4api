"""
When MULETRACE_API_KEY is set, every endpoint except /health must reject
requests without a matching X-API-Key header. When it's unset (the
default, open-by-design local/demo mode), requests go through unchecked.
"""
from tests.conftest import base_sender


def test_open_by_default_when_no_key_configured(client):
    r = client.post("/v1/score", json=base_sender())
    assert r.status_code == 200


def test_health_never_requires_a_key(auth_client):
    r = auth_client.get("/health")
    assert r.status_code == 200


def test_protected_endpoint_rejects_missing_key(auth_client):
    r = auth_client.post("/v1/score", json=base_sender())
    assert r.status_code == 401


def test_protected_endpoint_rejects_wrong_key(auth_client):
    r = auth_client.post("/v1/score", json=base_sender(), headers={"X-API-Key": "wrong"})
    assert r.status_code == 401


def test_protected_endpoint_accepts_correct_key(auth_client):
    r = auth_client.post("/v1/score", json=base_sender(), headers={"X-API-Key": "test-key-123"})
    assert r.status_code == 200
