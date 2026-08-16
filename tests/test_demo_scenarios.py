"""
The three canonical scenarios from END_TO_END_DEMO.md, turned into
automated tests so future changes to the engine can't silently break the
architectural claim (dual-path: mule -> INTERCEPT, victim -> STEP_UP).
"""
from tests.conftest import base_sender, mule_sender, victim_sender


def test_health_requires_no_auth(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_clean_transaction_allows(client):
    r = client.post("/v1/decide", json={"txn_id": "DEMO_CLEAN", "sender": base_sender()})
    assert r.status_code == 200
    body = r.json()
    assert body["decision"] == "ALLOW"
    assert body["flagged_for_review"] is False


def test_mule_structurer_intercepted(client):
    r = client.post("/v1/decide", json={"txn_id": "DEMO_MULE", "sender": mule_sender()})
    assert r.status_code == 200
    body = r.json()
    assert body["decision"] == "INTERCEPT"
    assert body["threat_type"] == "mule_structuring"
    assert body["protect_victim"] is False
    assert body["flagged_for_review"] is True


def test_coerced_victim_stepped_up_never_blocked(client):
    r = client.post("/v1/decide", json={"txn_id": "DEMO_VICTIM", "sender": victim_sender()})
    assert r.status_code == 200
    body = r.json()
    assert body["decision"] in ("STEP_UP", "FLAG")
    assert body["decision"] != "INTERCEPT"
    if body["decision"] == "STEP_UP":
        assert body["protect_victim"] is True


def test_flagged_decisions_are_queryable_via_alerts(client):
    client.post("/v1/decide", json={"txn_id": "DEMO_MULE_2", "sender": mule_sender()})
    r = client.get("/v1/alerts")
    assert r.status_code == 200
    body = r.json()
    assert body["count"] >= 1
    assert any(a["txn_id"] == "DEMO_MULE_2" for a in body["alerts"])
