# Why the API is ~5ms and the engine replay is ~17-23µs — and why that's fine

Two honest numbers, two different things:

**~17-23 µs** (the full 2.14M-transaction replay reported in the
methodology dossier) is pure in-process Python: scoring + the dual-path
decision logic, applied to a pre-loaded numpy array, in a tight loop, with
no network, no serialization, no process boundary. It answers: "how much
CPU does scoring + the decision logic cost once the feature vector is
already in memory?"

**~5 ms p50** (this API) is a full HTTP request: TCP handshake overhead
(amortized by keep-alive), JSON serialization of a 36-field payload,
FastAPI/Pydantic validation, model inference (XGBoost predict + isotonic
calibration), JSON serialization of the response, and the trip back. It
answers: "how long does a REAL network caller wait for an answer?"

**Which number matters for a payment switch?** Neither in isolation —
it depends on the integration pattern:

1. **Synchronous REST call per transaction** (this reference API): ~5ms
   p50 is well inside UPI's few-second end-to-end SLA. This is the
   simplest integration and is what this repo demonstrates.

2. **Batched scoring** (score a window of pending transactions in one
   call): ~0.12 ms/txn — closer to the engine's raw number because HTTP
   overhead is amortized across the batch.

3. **In-process embedding** (the switch's own service imports the model
   directly — a Python/Java/Go inference library call, no HTTP): would
   approach the ~17-23 µs number, because there's no network hop. This is
   what a Tier-1 bank's engineering team would build for the debit-path
   hot loop; the REST API here is the integration layer for everyone else
   (fraud ops dashboards, batch review queues, smaller institutions
   without in-house ML infra).

The honest takeaway for the jury: **the model is fast enough for every
realistic integration pattern.** The engineering choice is which pattern
matches the switch's existing architecture — not whether latency is a
blocker.
