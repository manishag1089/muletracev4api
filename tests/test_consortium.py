"""
The optional cross-bank hash-ledger layer: a bank that would ALLOW a clean-
looking account on its own model should still escalate to STEP_UP if
another consortium member already flagged the same hashed identity.
"""
from tests.conftest import base_sender, mule_sender


FRAUD_PAN, FRAUD_MOBILE = "ABCDE1234F", "9800011122"


def test_core_engine_ignores_consortium_when_absent(client):
    r = client.post("/v1/decide", json={"txn_id": "NO_CONSORTIUM", "sender": base_sender()})
    assert r.status_code == 200
    assert r.json()["cross_bank_alert"] is None


def test_confirmed_mule_writes_to_ledger_and_second_bank_escalates(client):
    r1 = client.post("/v1/decide", json={
        "txn_id": "KOTAK_T1", "sender": mule_sender(),
        "consortium": {"bank_id": "KOTAK", "pan": FRAUD_PAN, "mobile_number": FRAUD_MOBILE},
    })
    assert r1.status_code == 200
    assert r1.json()["decision"] == "INTERCEPT"

    r2 = client.post("/v1/decide", json={
        "txn_id": "HDFC_T1", "sender": base_sender(),
        "consortium": {"bank_id": "HDFC", "pan": FRAUD_PAN, "mobile_number": FRAUD_MOBILE},
    })
    assert r2.status_code == 200
    body = r2.json()
    assert body["decision"] == "STEP_UP"
    assert body["cross_bank_alert"]["cross_bank_hit"] is True
    assert body["cross_bank_alert"]["matches"][0]["flagging_bank"] == "KOTAK"


def test_unrelated_identity_no_match(client):
    client.post("/v1/decide", json={
        "txn_id": "KOTAK_T2", "sender": mule_sender(),
        "consortium": {"bank_id": "KOTAK", "pan": FRAUD_PAN, "mobile_number": FRAUD_MOBILE},
    })
    r = client.post("/v1/consortium/check", json={
        "bank_id": "HDFC", "pan": "ZZZZZ9999Z", "mobile_number": "9111122233",
    })
    assert r.status_code == 200
    assert r.json()["cross_bank_hit"] is False


def test_ledger_never_contains_raw_identifiers(client):
    client.post("/v1/decide", json={
        "txn_id": "KOTAK_T3", "sender": mule_sender(),
        "consortium": {"bank_id": "KOTAK", "pan": FRAUD_PAN, "mobile_number": FRAUD_MOBILE},
    })
    ledger = client.get("/v1/consortium/ledger").json()
    dump = str(ledger)
    assert FRAUD_PAN not in dump
    assert FRAUD_MOBILE not in dump


def test_ledger_verifies_as_untampered(client):
    client.post("/v1/decide", json={
        "txn_id": "KOTAK_T4", "sender": mule_sender(),
        "consortium": {"bank_id": "KOTAK", "pan": FRAUD_PAN, "mobile_number": FRAUD_MOBILE},
    })
    r = client.get("/v1/consortium/verify")
    assert r.status_code == 200
    assert r.json()["valid"] is True


def test_consortium_check_requires_at_least_one_identifier(client):
    r = client.post("/v1/consortium/check", json={"bank_id": "HDFC"})
    assert r.status_code == 400
