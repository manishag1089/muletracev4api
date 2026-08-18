# MuleTrace / Fraud Shield AI — Interception API (reference implementation)

A merged, working reference implementation combining two prior prototypes:

- **MuleTrace-IN v4** — a cross-bank consortium design (graph/network
  features, a tamper-evident HMAC hash-matching ledger, UPI-only).
- **Fraud Shield AI** — a harder-constrained redesign that works for **one
  bank acting alone** (no cross-bank sharing required), covers **all four
  major retail rails** (UPI, IMPS, NEFT, RTGS), and adds a dual-path model
  that tells apart a criminal laundering money outward (a **mule**) from a
  genuine customer being scammed in real time (a **victim**) — and
  responds to each differently.

This repo now ships Fraud Shield's engine as the core (the FastAPI
service you'd actually deploy), with MuleTrace's hash-ledger brought back
as an **optional** module: pass a `consortium` block on `/v1/decide` to
also check/contribute to a cross-bank ledger. The core engine works with
that omitted entirely — a single bank does not need any other bank's
cooperation to run this.

See `PRODUCTION_READINESS.md` for a plain, honest list of what stands
between this reference API and a system wired into a live core banking
system, UPI switch, or NPCI.

## The differentiator
One model, two threat paths: a MULE laundering money outward → **INTERCEPT**;
a coerced VICTIM (an APP/social-engineering scam) → **STEP_UP + scam
warning**, never a hard block. See `END_TO_END_DEMO.md` for a walkthrough.

## Quickstart
```bash
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 8080
```
Docs auto-generated at `http://localhost:8080/docs` (Swagger UI).

By default no API key is required (open, for local development). Set
`MULETRACE_API_KEY` before exposing this anywhere else — every endpoint
except `/health` will then require a matching `X-API-Key` header.

## Docker
```bash
docker build -t muletrace-fraudshield-api .
docker run -p 8080:8080 -e MULETRACE_API_KEY=change-me muletrace-fraudshield-api
```

## Endpoints
| Method | Path | Purpose |
|---|---|---|
| GET | /health | liveness (no auth) |
| POST | /v1/score | calibrated sender risk + threat type |
| POST | /v1/score/batch | up to 500 accounts |
| POST | /v1/decide | full ALLOW/FLAG/STEP_UP/INTERCEPT decision |
| POST | /v1/decide/batch | up to 200 transactions |
| GET | /v1/alerts | flagged-decision queue, filterable by `status` |
| PATCH | /v1/alerts/{id} | record a reviewer's disposition (reviewed / escalated / dismissed) |
| POST | /v1/consortium/check | has any OTHER bank flagged these hashed identifiers? |
| GET | /v1/consortium/ledger | full hash-only chain |
| GET | /v1/consortium/verify | tamper-evidence check |

## Multi-rail coverage
`sender` features include `rail_upi` / `rail_imps` / `rail_neft` /
`rail_rtgs` one-hot flags plus rail-property flags (`is_batch_rail`,
`is_highvalue_rail`, `is_instant_rail`). NEFT's batch settlement is a
genuine interception advantage — a flagged transfer can be held before
its batch closes; UPI/IMPS/RTGS are instant, so the decision must land
inside the authorisation window.

## The optional consortium layer
`hash_ledger.py` shares only keyed-HMAC hashes of PAN / mobile / device
ID across banks — never raw identifiers, never account data. See
`CONSORTIUM_HASH_LEDGER.md` for the design and `consortium_demo.py` for
a runnable end-to-end demo. This layer exists specifically to catch what
a single-bank, sender-side-only model cannot see by construction (a clean
sender paying a payee another bank already knows is bad) — it is an
upgrade path, not a Phase-1 dependency.

## What this is / is not
This is a reference implementation proving the architecture end-to-end
(data → dual-path model → live API → dashboard) on **synthetic, RBI-
calibrated data**, with basic auth and a real (SQLite) alert store — a
meaningful step up from either original prototype, but still not wired to
a live core banking system, NPCI switch, or streaming feature store, and
not validated on real transaction data. `PRODUCTION_READINESS.md` lists
exactly what's missing and why, so it's easy to hand to a bank's
engineering team for evaluation.

## Dashboard
`dashboard/streamlit_app.py` is the analyst-facing console (Overview,
Alert Queue with a live feed from `/v1/alerts`, Threat Analysis, Model
Performance). Run it locally with `streamlit run dashboard/streamlit_app.py`,
or deploy it publicly — see `STREAMLIT_DEPLOY.md`.

## Deploying to a public host (Render — free tier)
See `RENDER_DEPLOY.md`.

## Latency notes
See `API_LATENCY_NOTES.md` for why the ~5ms API-round-trip number and the
~17-23µs in-process replay number are both honest and both matter,
depending on the integration pattern.

## Thresholds
`RISK_INTERCEPT=0.85 · RISK_STEPUP=0.55 · RISK_FLAG=0.30` (calibrated
probabilities) · `AMT_INTERCEPT=₹20,000 · AMT_STEPUP=₹10,000 ·
COERCION_STEPUP_AMT=₹5,000`. See `FraudShieldAI_Methodology.pdf` (in the
project dossier) for how these were derived.
