# End-to-end demo: score → decide → flag → analyst review

This walks through the full pipeline the project promised: a transaction
comes in, gets scored, gets an automated decision, and — if it's flagged —
lands in the dashboard's Alert Queue for a human to see.

## 1. Start the API
```bash
cd api
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 8080
```

## 2. Send a few transactions through it
```bash
curl -X POST http://localhost:8080/v1/decide -H "Content-Type: application/json" -d '{
  "txn_id": "DEMO001",
  "sender": {"account_id":"ACC_TEST","pass_through_ratio":0.97,"max_24h_velocity":18,
    "off_hours_ratio":0.6,"sub_threshold_ratio":0,"fan_in_diversity":0.1,
    "n_counterparties_in":3,"n_counterparties_out":2,"amount_mean_inr":2000,
    "amount_std_inr":500,"n_sent":10,"n_recv":10,"n_unique_ips":1,"n_unique_devices":1,
    "vpn_ratio":0,"device_shared_accounts":9,"ip_subnet_shared_accounts":30,
    "geo_velocity_kmh_max":20,"in_hotspot":1,"in_degree":2,"out_degree":2,
    "pagerank":0.00001,"community_size":5,"account_age_days":800,"kyc_tier":3,
    "avg_session_ms":8000,"paste_ratio":0.8,"cross_bank_ratio":0.5,"sim_age_days":20,
    "sim_ported_recent":0,"kyc_updated_recent":0,"activity_shift":1.0,"burstiness":0.1,
    "n_vpas":4,"binding_resets":3,"upi_share":0.6,"collect_in_ratio":0},
  "receiver_risk_score": 0.1, "amount": 25000, "hour_of_day": 2,
  "is_first_time_payee": true, "txn_flow": "push", "sender_binding_resets": 3
}'
```
This scores as a high-risk mule account and returns `"decision":"BLOCK"`.
Because it's flagged, it's also appended to `api/data/flagged_decisions.jsonl`.

## 3. Point the dashboard at the same data
- **Same host / local demo:** copy or symlink `api/data/flagged_decisions.jsonl`
  into the dashboard's `data/` folder (or set `MULETRACE_LOG_PATH` when
  starting the API to write directly into the dashboard's `data/` folder).
- **Different hosts** (e.g. dashboard on Streamlit Community Cloud, API
  hosted elsewhere): in the dashboard's Alert Queue → Live API Feed tab,
  switch the source to "HTTP — GET /v1/alerts" and enter the API's public URL.

## 4. Open the dashboard
```bash
streamlit run streamlit_app.py
```
Go to **Alert Queue → 🔴 Live API Feed**. The BLOCK decision from step 2
appears immediately, with its reason, risk score, and Dismiss/Escalate
buttons — the same review workflow as the existing batch alert queue.

## What's real vs. reference here
- The API writing the log, the dashboard reading it (both by file and by
  HTTP), and the decision logic are all real, tested code — verified with
  a running server and live HTTP calls during development.
- The log is deliberately append-only (an audit trail), matching how
  compliance logs should behave — dismiss/escalate only change what the
  *dashboard* shows you, not the underlying record.
- File-sharing only works when both processes see the same filesystem.
  For any real deployment across separate hosts, use the HTTP mode — it's
  the same underlying log, served over `/v1/alerts`.
