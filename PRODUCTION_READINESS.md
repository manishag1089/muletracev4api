# Production Readiness — honest gap list

This repo is a **reference implementation** proving the MuleTrace /
Fraud Shield AI architecture is API-shaped and that the dual-path,
multi-rail decision logic works, measured end-to-end with a real running
server — not a system wired into a live bank or payment rail. This
document lists, plainly, everything that stands between what's here today
and something a bank could actually run in production. Each item below
is also marked `PRODUCTION TODO` at the relevant place in the code.

| # | Gap | Why it matters | Status in this repo |
|---|---|---|---|
| 1 | **Live feature pipeline** | `/v1/score` and `/v1/decide` expect the caller to hand over ~35 pre-computed numbers about the sender (average transaction size, night-activity ratio, session length, etc.) in the request body. In production, a bank's own systems would need to keep those numbers continuously up to date and hand them to this API in well under a second on every outgoing payment — normally a streaming pipeline (Kafka/Flink) feeding a low-latency feature store (Redis/Feast). | Not built. `features.py` documents how the numbers are *derived offline* from a transaction history; nothing here computes them live. |
| 2 | **Real behavioural-biometric signal** | The victim-protection path (this system's best differentiator) depends on live signals — hesitation, copy-paste, a scam call just before the payment — that in real life come from a phone/web SDK inside the bank's app (a BioCatch-style product), not from training data. | Simulated in training data only. Build-vs-buy decision, not a coding task — see the main strategy plan. |
| 3 | **Inbound connector from a payment rail** | Nothing here receives a live transaction from a UPI switch, NPCI, or a core banking system. This API is built to be *called* on the debit path; nobody has built the calling side. | Not built — and normally owned by the bank's own core-banking/switch vendor, not buildable in isolation. |
| 4 | **Case-management workflow** | A fraud/compliance team needs to know who reviewed a flagged transaction, when, and what they decided, with an audit trail. | Improved from a flat JSONL file to a real SQLite table (`storage.py`) with a `status` column and `PATCH /v1/alerts/{id}` for reviewer sign-off — a genuine step up. `dashboard/streamlit_app.py`'s Live API Feed tab now reads this schema directly via `/v1/alerts` (see `STREAMLIT_DEPLOY.md`). Still missing: roles/permissions (anyone with the dashboard link and API key sees everything), multi-instance concurrency guarantees (SQLite is single-writer), and a UI for the `PATCH` reviewer-disposition endpoint itself (it exists on the API but the dashboard doesn't yet expose Dismiss/Escalate buttons wired to it). |
| 5 | **Authentication & access control** | Neither original prototype required a key — anyone with the URL could call `/v1/decide`. | Improved: `auth.py` adds a shared-secret `X-API-Key` check (`MULETRACE_API_KEY`), enforced on every endpoint except `/health`. Still a single shared key, not per-caller credentials — a real deployment needs one key (or OAuth client) per integrating bank/system, so a leaked key can be revoked without breaking every integration, plus rate limiting and TLS termination in front of this service. |
| 6 | **Model validation on real data** | Every number in the accompanying methodology document (99%+ catch rates, 0.995 AUC) is measured on **synthetic, RBI-calibrated** data; the document itself estimates real-world AUC around 0.88–0.94. | The only way to know the real number is validating against a bank's actual (anonymised) transaction history and confirmed fraud/mule cases — requires a data-sharing agreement, ideally inside RBI's regulatory sandbox. Not done. |
| 7 | **Consortium layer legal clearance** | `hash_ledger.py`'s HMAC hash-sharing design shrinks the DPDP compliance surface but does not eliminate it — whether a keyed hash of a PAN/mobile still counts as "personal data" under a broad DPDP reading is an open legal question. | Not resolved; the code itself says so (`CONSORTIUM_HASH_LEDGER.md`). Needs a real legal opinion before any multi-bank pilot, and is optional — the core single-bank engine does not depend on it. |
| 8 | **Load testing & horizontal scale** | The reference numbers in `API_LATENCY_NOTES.md` are single-request, single-core measurements. | Not load-tested at real transaction volumes. SQLite alert storage in particular would need to move to a client-server database (Postgres) before running multiple API instances against one alert store. |
| 9 | **Monitoring & drift detection** | A model's real-world accuracy can decay silently as fraud patterns evolve. | No monitoring, no retraining pipeline, no alerting on accuracy drift exists here. |
| 10 | **Graph/network typologies** | Round-trip, scatter-gather, coordinated multi-account laundering, and cross-bank forwarding are — by the sender-side design's own admission — invisible to this model. | Out of scope for the core engine by design; MuleTrace's graph features (`in_degree`, `out_degree`, `pagerank`, `community_size`) are a documented upgrade path once a bank has enough of its own transaction graph, not implemented in this merged API yet. |

None of this is a criticism of the prototype work — proving the *idea*
end-to-end before spending production engineering budget is exactly the
right sequencing. This list exists so the next phase of work is scoped
honestly. See the project's strategy plan for the phased roadmap that
addresses these in order.
