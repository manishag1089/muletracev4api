"""
MuleTrace-IN — Cross-Bank Hash-Matching Ledger Demo

Run this against a live instance of the API (`uvicorn main:app`) to see
the full scenario: a fraudster reuses one identity across two banks, the
second bank's own model would have missed it, and the shared hash ledger
catches it anyway — without either bank ever seeing the other's raw
account or personal data. Then a tamper attempt gets caught.

Usage:
    uvicorn main:app --host 0.0.0.0 --port 8080 &
    python consortium_demo.py [--base-url http://localhost:8080]
"""
import argparse
import json
import requests


def acc(aid, **over):
    a = {"account_id": aid, "pass_through_ratio": 0.1, "max_24h_velocity": 2,
        "off_hours_ratio": 0.05, "sub_threshold_ratio": 0.0, "fan_in_diversity": 0.1,
        "n_counterparties_in": 3, "n_counterparties_out": 2, "amount_mean_inr": 2000,
        "amount_std_inr": 500, "n_sent": 10, "n_recv": 10, "n_unique_ips": 1,
        "n_unique_devices": 1, "vpn_ratio": 0.0, "device_shared_accounts": 1,
        "ip_subnet_shared_accounts": 1, "geo_velocity_kmh_max": 20, "in_hotspot": 0,
        "in_degree": 2, "out_degree": 2, "pagerank": 0.00001, "community_size": 5,
        "account_age_days": 800, "kyc_tier": 3, "avg_session_ms": 50000,
        "paste_ratio": 0.05, "cross_bank_ratio": 0.5, "sim_age_days": 1200,
        "sim_ported_recent": 0, "kyc_updated_recent": 0, "activity_shift": 1.0,
        "burstiness": 0.1, "n_vpas": 1, "binding_resets": 0, "upi_share": 0.6,
        "collect_in_ratio": 0.0}
    a.update(over)
    return a


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--base-url", default="http://localhost:8080")
    a = p.parse_args()
    BASE = a.base_url

    FRAUD_PAN, FRAUD_MOBILE = "ABCDE1234F", "9800011122"
    mule_acc = acc("KOTAK_ACC_991", pass_through_ratio=0.97, max_24h_velocity=18,
                   off_hours_ratio=0.6, device_shared_accounts=9,
                   ip_subnet_shared_accounts=30, sim_age_days=20, binding_resets=3,
                   avg_session_ms=8000, paste_ratio=0.8, n_vpas=4, in_hotspot=1)

    print("STEP 1 — Bank A (Kotak) catches this account with its own model.")
    r1 = requests.post(f"{BASE}/v1/decide", json={
        "txn_id": "KOTAK_T1", "sender": mule_acc, "receiver_risk_score": 0.1,
        "amount": 25000, "hour_of_day": 2, "is_first_time_payee": True,
        "txn_flow": "push", "sender_binding_resets": 3,
        "consortium": {"bank_id": "KOTAK", "pan": FRAUD_PAN, "mobile_number": FRAUD_MOBILE},
    }, timeout=5).json()
    print(f"  decision={r1['decision']}  ({r1['reason']})\n")

    print("STEP 2 — Same person, fresh clean-looking account at Bank B (HDFC).")
    print("         Bank B's own model alone would ALLOW this.")
    clean_acc = acc("HDFC_ACC_204")
    r2 = requests.post(f"{BASE}/v1/decide", json={
        "txn_id": "HDFC_T1", "sender": clean_acc, "receiver_risk_score": 0.05,
        "amount": 8000, "hour_of_day": 14, "is_first_time_payee": False,
        "txn_flow": "push", "sender_binding_resets": 0,
        "consortium": {"bank_id": "HDFC", "pan": FRAUD_PAN, "mobile_number": FRAUD_MOBILE},
    }, timeout=5).json()
    print(f"  decision={r2['decision']}  ({r2['reason']})\n")

    print("STEP 3 — Control: an unrelated identity at Bank B. Expect no match.")
    r3 = requests.post(f"{BASE}/v1/consortium/check", json={
        "bank_id": "HDFC", "pan": "ZZZZZ9999Z", "mobile_number": "9111122233",
    }, timeout=5).json()
    print(f"  cross_bank_hit={r3['cross_bank_hit']}\n")

    print("STEP 4 — Inspect the ledger: confirm no raw PAN/mobile ever appears.")
    ledger = requests.get(f"{BASE}/v1/consortium/ledger", timeout=5).json()
    dump = json.dumps(ledger)
    print(f"  blocks={len(ledger['chain'])}  raw PAN present={FRAUD_PAN in dump}  "
          f"raw mobile present={FRAUD_MOBILE in dump}\n")

    print("STEP 5 — Tamper-evidence.")
    print("  verify before tampering:", requests.get(f"{BASE}/v1/consortium/verify", timeout=5).json())
    print("  (to see detection fire, edit data/consortium_ledger.jsonl by hand and re-run verify)")


if __name__ == "__main__":
    main()
