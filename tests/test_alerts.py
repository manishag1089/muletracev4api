"""The minimal case-management workflow the SQLite alert store adds over
the original flat-file log: a reviewer can mark a flagged decision as
reviewed/escalated/dismissed, and that status is queryable."""
from tests.conftest import mule_sender


def _flag_one(client, txn_id="ALERT_T1"):
    r = client.post("/v1/decide", json={"txn_id": txn_id, "sender": mule_sender()})
    assert r.json()["flagged_for_review"] is True
    alerts = client.get("/v1/alerts").json()["alerts"]
    match = next(a for a in alerts if a["txn_id"] == txn_id)
    return match["id"]


def test_new_alert_defaults_to_pending(client):
    alert_id = _flag_one(client)
    row = client.get("/v1/alerts?status=pending").json()["alerts"]
    assert any(a["id"] == alert_id for a in row)


def test_reviewer_can_update_status(client):
    alert_id = _flag_one(client, "ALERT_T2")
    r = client.patch(f"/v1/alerts/{alert_id}", json={"status": "escalated", "reviewer": "manish"})
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "escalated"
    assert body["reviewer"] == "manish"
    assert body["reviewed_at"] is not None


def test_invalid_status_rejected(client):
    alert_id = _flag_one(client, "ALERT_T3")
    r = client.patch(f"/v1/alerts/{alert_id}", json={"status": "not_a_real_status"})
    assert r.status_code == 400


def test_updating_unknown_alert_404s(client):
    r = client.patch("/v1/alerts/999999", json={"status": "reviewed"})
    assert r.status_code == 404
