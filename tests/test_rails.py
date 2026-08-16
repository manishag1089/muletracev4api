"""Edge cases: all four rails score without error, and batch endpoints
enforce their documented size limits."""
import pytest

from tests.conftest import base_sender


RAIL_FLAGS = {
    "UPI": dict(rail_upi=1, rail_imps=0, rail_neft=0, rail_rtgs=0, is_instant_rail=1, is_batch_rail=0),
    "IMPS": dict(rail_upi=0, rail_imps=1, rail_neft=0, rail_rtgs=0, is_instant_rail=1, is_batch_rail=0),
    "NEFT": dict(rail_upi=0, rail_imps=0, rail_neft=1, rail_rtgs=0, is_instant_rail=0, is_batch_rail=1),
    "RTGS": dict(rail_upi=0, rail_imps=0, rail_neft=0, rail_rtgs=1, is_instant_rail=0, is_batch_rail=0,
                 is_highvalue_rail=1, amount=250000, amount_mean=250000),
}


@pytest.mark.parametrize("rail", list(RAIL_FLAGS))
def test_every_rail_scores_without_error(client, rail):
    r = client.post("/v1/score", json=base_sender(**RAIL_FLAGS[rail]))
    assert r.status_code == 200
    body = r.json()
    assert 0.0 <= body["risk_score"] <= 1.0
    assert body["threat_type"] in ("mule_structuring", "victim_coercion")


def test_score_batch_rejects_over_500(client):
    r = client.post("/v1/score/batch", json=[base_sender()] * 501)
    assert r.status_code == 400


def test_decide_batch_rejects_over_200(client):
    txns = [{"txn_id": f"T{i}", "sender": base_sender()} for i in range(201)]
    r = client.post("/v1/decide/batch", json=txns)
    assert r.status_code == 400


def test_decide_batch_within_limit_succeeds(client):
    txns = [{"txn_id": f"T{i}", "sender": base_sender()} for i in range(5)]
    r = client.post("/v1/decide/batch", json=txns)
    assert r.status_code == 200
    assert r.json()["count"] == 5


def test_missing_required_field_rejected(client):
    bad = base_sender()
    del bad["amount"]
    r = client.post("/v1/score", json=bad)
    assert r.status_code == 422
