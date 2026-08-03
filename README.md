# MuleTrace-IN v4 — Interception API (reference implementation)

A FastAPI service exposing the trained risk model and interception policy
as REST endpoints, proving the MuleTrace-IN pipeline is API-shaped and
measuring real (not simulated) request latency.

## Quickstart
```bash
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 8080 --workers 4
```
Docs auto-generated at `http://localhost:8080/docs` (Swagger UI).

## Docker
```bash
docker build -t muletrace-api .
docker run -p 8080:8080 muletrace-api
```

## Endpoints
| Method | Path | Purpose |
|---|---|---|
| GET | /health | liveness check |
| POST | /v1/score | risk score for one account |
| POST | /v1/score/batch | risk scores, up to 500 accounts |
| POST | /v1/decide | full ALLOW/STEP_UP/COOLING/BLOCK decision for one transaction |
| POST | /v1/decide/batch | decisions, up to 200 transactions |

## Measured latency (this reference build, single CPU core, localhost)
- `/v1/decide`, sequential HTTP calls, persistent connection: **p50 4.7 ms · p95 6.3 ms · p99 7.4 ms**
- `/v1/decide/batch`, 200 transactions in one call: **23.5 ms total → 0.12 ms/txn → ~8,500 req/sec equivalent**

These are HTTP+JSON round-trip numbers, not the ~14 µs pure in-process
decision time reported in the interception-engine replay — see
`API_LATENCY_NOTES.md` for why the gap exists and what it means for
switch integration.

## What this is / is not
This is a reference implementation proving feasibility with real measurements.
It is NOT wired to a live core banking system, NPCI switch, or streaming
feature store. Every place that wiring is needed is marked
`PRODUCTION TODO` in `main.py`.

## Deploying to a public host (Render — recommended, free, no card)

See `RENDER_DEPLOY.md` for the full step-by-step walkthrough.

## Cross-bank hash-matching layer (prototype)

See `CONSORTIUM_HASH_LEDGER.md` for the design and `consortium_demo.py`
for a runnable end-to-end demo — banks share only HMAC hashes of PAN /
mobile / device ID, never raw personal data. Adds `/v1/consortium/check`,
`/v1/consortium/ledger`, `/v1/consortium/verify`, and an optional
`consortium` field on `/v1/decide`.

## Thresholds (v4, joint-optimized)
sender-block 0.35 · beneficiary-hold 0.30 (decoupled) · step-up 0.35 · flag 0.30. See THRESHOLD_OPTIMIZATION.md in the deploy repo for the derivation.
