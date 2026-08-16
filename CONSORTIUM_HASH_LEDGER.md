# Cross-Bank Hash-Matching Ledger — Design Notes

Prototype of the architecture discussed for DPDP-compliant cross-bank mule
signal sharing: banks exchange **HMAC hashes of identity fields and a risk
tier — never account numbers, names, or transaction data.** A cross-bank
match is a trigger to open a lawful-basis follow-up, not an automatic
data disclosure.

This module is **optional** in the merged MuleTrace / Fraud Shield AI API
— the core sender-side, dual-path engine in `main.py` runs for one bank
alone with the `consortium` field omitted entirely. It exists specifically
to catch what a single-bank model cannot see by construction: a clean
sender paying a payee another bank already knows is bad. Treat it as a
Phase-2 upgrade a bank opts into, not a Phase-1 dependency.

## Why these specific design choices

**HMAC, not plain SHA-256.** A PAN follows a fixed, guessable format —
plain-hashing it is only mildly harder to reverse than not hashing it at
all. HMAC with a secret key only consortium members hold closes that
hole. The key is the thing that needs real protection in production (an
HSM, or the certificate/MSP infrastructure a platform like Hyperledger
Fabric already provides) — `hash_ledger.py` uses an env var, which is
fine for a prototype and wrong for production.

**PAN / mobile number, not account number.** Account numbers are
bank-specific by construction — hashing one can never produce a
cross-bank match. PAN and mobile are the fields actually shared across a
person's accounts at different banks (the same fields CKYC itself uses
for deduplication), so they're what a fraudster operating across banks
is forced to reuse.

**Chained, verifiable blocks — not a plain log.** Each entry's hash
depends on the previous entry's hash, so altering any past record breaks
every hash after it. `GET /v1/consortium/verify` proves this, not just
claims it — see the tamper test below.

## What was actually tested, not just designed

Run `python consortium_demo.py` against a live instance for the full
walkthrough. Summary of what it proves:

| Step | What happens | Result |
|---|---|---|
| 1 | Bank A (Kotak) flags a mule account with its own model | `BLOCK`, hashes written to ledger |
| 2 | Same PAN/mobile opens a fresh, clean-looking account at Bank B (HDFC) | Bank B's own model alone → `ALLOW`. Consortium check finds Bank A's flag → escalates to `STEP_UP`, with the reason stating plainly that Bank B's own model alone would have missed it |
| 3 | An unrelated identity, checked at Bank B | No match — confirms the ledger isn't just always saying yes |
| 4 | Dump the full ledger, search for the raw PAN/mobile strings | Not found — only hex digests |
| 5 | Verify the chain, then hand-edit one block's risk tier on disk, verify again | First check: `valid: true`. After tampering: `valid: false`, exact block index identified |

## What this is / is not

**A working prototype of the tamper-evidence and hash-matching pattern** —
the chaining, the verification, and the cross-bank escalation logic are
all real and tested, not simulated with fake data.

**Not a production permissioned-blockchain deployment.** A real
consortium needs multi-organisation consensus (so no single bank can
unilaterally rewrite its own past entries — this prototype's
tamper-evidence would *detect* a rewrite but nothing stops someone with
disk access from attempting one; real consensus prevents the write from
succeeding in the first place), proper per-member identity and
certificate management, and secure key distribution.

**Not a legal clearance.** Whether an HMAC of a PAN or mobile number
still counts as "personal data" under a broad DPDP reading is a real
open question this design does not resolve on its own — it meaningfully
shrinks the compliance surface (no bank ever receives another bank's raw
customer data), but a consortium of this kind still needs its own legal
basis (most likely "compliance with law," anchored to existing RBI/PMLA
reporting obligations, not an assumed blanket fraud-prevention
exemption) and its own DPDP legal opinion before it touches a real
account. Get that opinion before this goes anywhere near production.

## API surface added

| Endpoint | Purpose |
|---|---|
| `POST /v1/decide` (extended) | Optional `consortium` field: checks hashes against the ledger and can escalate ALLOW→STEP_UP on a cross-bank hit; auto-writes hashes to the ledger when a transaction resolves to INTERCEPT on a confirmed mule (never on a protected victim) |
| `POST /v1/consortium/check` | Pure query — any other bank flagged these hashes? |
| `GET /v1/consortium/ledger` | Full hash-only chain |
| `GET /v1/consortium/verify` | Tamper-evidence check |

See `consortium_demo.py` for a runnable walkthrough and
`tests/test_consortium.py` for the automated version of the same
scenario (Bank A flags a mule, Bank B's own model alone would allow the
same identity, the ledger match escalates it to STEP_UP).
