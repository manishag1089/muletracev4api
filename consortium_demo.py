"""
MuleTrace / Fraud Shield AI — Cross-Bank Hash-Matching Ledger Demo
====================================================================

Run this against a live instance of the API (`uvicorn main:app`) to see
the optional consortium layer end to end: a fraudster reuses one identity
across two banks, the second bank's OWN model would have missed it (clean
account, no mule signature yet), and the shared hash ledger catches it
anyway — without either bank ever seeing the other's raw account or
personal data. Then a tamper attempt gets caught.

This is the same scenario MuleTrace-IN v4 demonstrated; it's rewritten
here against the merged Fraud Shield engine's sender-feature schema.

Usage:
    uvicorn main:app --host 0.0.0.0 --port 8080 &
    python consortium_demo.py [--base-url http://localhost:8080] [--api-key KEY]
"""
import argparse

import requests


def sender(**over):
    s = {
        "n_txns": 15, "amount_mean": 2000, "amount_std": 500, "amount_max": 5000,
        "structuring_ratio": 0, "night_ratio": 0.05, "first_time_ratio": 0.1,
        "paste_ratio": 0.05, "binding_reset_ratio": 0, "session_ms_mean": 30000,
        "txn_volume": 30000, "hesitation_mean": 0.15, "n_vpas": 1, "sim_age_days": 800,
        "in_hotspot": 0, "amount": 2000, "hour": 14, "first_time_payee": 0,
        "session_ms": 30000, "paste_flag": 0, "hesitation_score": 0.15, "night_flag": 0,
        "binding_reset_recent": 0, "scam_call_before": 0, "amount_vs_acct_mean": 1.0,
        "is_high_value": 0, "flow_push": 1, "flow_collect": 0,
        "rail_upi": 1, "rail_imps": 0, "rail_neft": 0, "rail_rtgs": 0,
        "is_batch_rail": 0, "is_highvalue_rail": 0, "is_instant_rail": 1,
        "bank_rail_ratio": 0, "highvalue_rail_ratio": 0,
    }
    s.update(over)
    return s


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--base-url", default="http://localhost:8080")
    p.add_argument("--api-key", default=None, help="value of MULETRACE_API_KEY, if the API was started with one set")
    a = p.parse_args()
    BASE = a.base_url
    headers = {"X-API-Key": a.api_key} if a.api_key else {}

    FRAUD_PAN, FRAUD_MOBILE = "ABCDE1234F", "9800011122"

    mule_sender = sender(
        n_txns=15, amount_mean=40000, amount_max=49000, structuring_ratio=0.8,
        night_ratio=0.6, paste_ratio=0.6, binding_reset_ratio=0.5, session_ms_mean=9000,
        amount=45000, hour=2, first_time_payee=1, session_ms=8000, night_flag=1,
        binding_reset_recent=1, is_high_value=1,
    )

    print("STEP 1 — Bank A (Kotak) catches this account with its own model.")
    r1 = requests.post(f"{BASE}/v1/decide", headers=headers, json={
        "txn_id": "KOTAK_T1", "sender": mule_sender,
        "consortium": {"bank_id": "KOTAK", "pan": FRAUD_PAN, "mobile_number": FRAUD_MOBILE},
    }, timeout=5).json()
    print(f"  decision={r1['decision']}  ({r1['reason']})\n")

    print("STEP 2 — Same person, fresh clean-looking account at Bank B (HDFC).")
    print("         Bank B's own model alone would ALLOW this.")
    clean_sender = sender(amount=8000, hour=14, first_time_payee=0)
    r2 = requests.post(f"{BASE}/v1/decide", headers=headers, json={
        "txn_id": "HDFC_T1", "sender": clean_sender,
        "consortium": {"bank_id": "HDFC", "pan": FRAUD_PAN, "mobile_number": FRAUD_MOBILE},
    }, timeout=5).json()
    print(f"  decision={r2['decision']}  ({r2['reason']})\n")

    print("STEP 3 — Control: an unrelated identity at Bank B. Expect no match.")
    r3 = requests.post(f"{BASE}/v1/consortium/check", headers=headers, json={
        "bank_id": "HDFC", "pan": "ZZZZZ9999Z", "mobile_number": "9111122233",
    }, timeout=5).json()
    print(f"  cross_bank_hit={r3['cross_bank_hit']}\n")

    print("STEP 4 — Inspect the ledger: confirm no raw PAN/mobile ever appears.")
    ledger = requests.get(f"{BASE}/v1/consortium/ledger", headers=headers, timeout=5).json()
    import json
    dump = json.dumps(ledger)
    print(f"  blocks={len(ledger['chain'])}  raw PAN present={FRAUD_PAN in dump}  "
          f"raw mobile present={FRAUD_MOBILE in dump}\n")

    print("STEP 5 — Tamper-evidence.")
    print("  verify before tampering:",
          requests.get(f"{BASE}/v1/consortium/verify", headers=headers, timeout=5).json())
    print("  (to see detection fire, edit data/consortium_ledger.jsonl by hand and re-run verify)")


if __name__ == "__main__":
    main()
