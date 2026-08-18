# End-to-end demo: score → decide → flag → analyst review

## 1. Start the API
```bash
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 8080
```

## 2. The three canonical scenarios
Paste each into `/docs` → `POST /v1/decide` → *Try it out*, or `curl` them.

### Clean transaction → ALLOW
```json
{"txn_id":"DEMO_CLEAN","sender":{"n_txns":15,"amount_mean":2000,"amount_std":500,"amount_max":5000,"structuring_ratio":0,"night_ratio":0.05,"first_time_ratio":0.1,"paste_ratio":0.05,"binding_reset_ratio":0,"session_ms_mean":30000,"txn_volume":30000,"hesitation_mean":0.15,"n_vpas":1,"sim_age_days":800,"in_hotspot":0,"amount":2000,"hour":14,"first_time_payee":0,"session_ms":30000,"paste_flag":0,"hesitation_score":0.15,"night_flag":0,"binding_reset_recent":0,"scam_call_before":0,"amount_vs_acct_mean":1.0,"is_high_value":0,"flow_push":1,"flow_collect":0,"rail_upi":1,"rail_imps":0,"rail_neft":0,"rail_rtgs":0,"is_batch_rail":0,"is_highvalue_rail":0,"is_instant_rail":1,"bank_rail_ratio":0,"highvalue_rail_ratio":0}}
```

### Mule structurer → INTERCEPT (stop the criminal)
```json
{"txn_id":"DEMO_MULE","sender":{"n_txns":15,"amount_mean":40000,"amount_std":500,"amount_max":49000,"structuring_ratio":0.8,"night_ratio":0.6,"first_time_ratio":0.1,"paste_ratio":0.6,"binding_reset_ratio":0.5,"session_ms_mean":9000,"txn_volume":30000,"hesitation_mean":0.15,"n_vpas":1,"sim_age_days":800,"in_hotspot":0,"amount":45000,"hour":2,"first_time_payee":1,"session_ms":8000,"paste_flag":0,"hesitation_score":0.15,"night_flag":1,"binding_reset_recent":1,"scam_call_before":0,"amount_vs_acct_mean":1.0,"is_high_value":1,"flow_push":1,"flow_collect":0,"rail_upi":1,"rail_imps":0,"rail_neft":0,"rail_rtgs":0,"is_batch_rail":0,"is_highvalue_rail":0,"is_instant_rail":1,"bank_rail_ratio":0,"highvalue_rail_ratio":0}}
```

### Coerced victim → STEP_UP + protect (never a hard block)
```json
{"txn_id":"DEMO_VICTIM","sender":{"n_txns":15,"amount_mean":8000,"amount_std":500,"amount_max":15000,"structuring_ratio":0,"night_ratio":0.05,"first_time_ratio":0.1,"paste_ratio":0.05,"binding_reset_ratio":0,"session_ms_mean":30000,"txn_volume":30000,"hesitation_mean":0.15,"n_vpas":1,"sim_age_days":800,"in_hotspot":0,"amount":75000,"hour":15,"first_time_payee":1,"session_ms":160000,"paste_flag":1,"hesitation_score":0.8,"night_flag":0,"binding_reset_recent":0,"scam_call_before":1,"amount_vs_acct_mean":9.0,"is_high_value":1,"flow_push":1,"flow_collect":0,"rail_upi":1,"rail_imps":0,"rail_neft":0,"rail_rtgs":0,"is_batch_rail":0,"is_highvalue_rail":0,"is_instant_rail":1,"bank_rail_ratio":0,"highvalue_rail_ratio":0}}
```

The differentiated response — mule INTERCEPT vs victim STEP_UP+protect
from one sender-side model — is the core architectural claim, and it's
covered by an automated test in `tests/test_demo_scenarios.py` so it
can't regress silently.

## 3. See it land in the alert queue
Because DEMO_MULE and DEMO_VICTIM are flagged, they're appended to the
SQLite alert store (`data/alerts.db` by default). Fetch them:
```bash
curl http://localhost:8080/v1/alerts
```
And record a reviewer's disposition:
```bash
curl -X PATCH http://localhost:8080/v1/alerts/1 \
  -H "Content-Type: application/json" \
  -d '{"status":"reviewed","reviewer":"manish"}'
```

## 4. Point the dashboard at it
```bash
cd dashboard
pip install -r requirements.txt
streamlit run streamlit_app.py
```
Sidebar → **Alert Queue → 🔴 Live API Feed** tab. The **API base URL**
field is pre-filled with the deployed Render URL (see `DEFAULT_API_URL`
in `dashboard/streamlit_app.py`) — point it at `http://localhost:8080`
instead for a fully local run. If `MULETRACE_API_KEY` is set on the API,
paste the same value into the **API key** field next to it. See
`STREAMLIT_DEPLOY.md` for deploying this dashboard itself to a public URL.

## 5. Optional: the cross-bank consortium layer
```bash
python consortium_demo.py --base-url http://localhost:8080
```
Walks through a fraudster reusing one identity across two banks — see
`CONSORTIUM_HASH_LEDGER.md` for what this proves and its honest limits.

## What's real vs. reference here
- The scoring, dual-path decision logic, SQLite-backed alert queue, and
  optional consortium escalation are all real, tested code — covered by
  `tests/` and verified with a running server.
- Every risk number quoted in the accompanying methodology document was
  measured on **synthetic** data — see `PRODUCTION_READINESS.md` for what
  it would take to get real numbers.
