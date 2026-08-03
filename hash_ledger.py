"""
MuleTrace-IN — Cross-Bank Hash-Matching Ledger

The consortium layer described in the DPDP discussion: banks share ONLY
keyed-HMAC hashes of identity fields (PAN, mobile number, device ID) plus
a risk tier — never account numbers, never names, never raw transaction
data. Full case detail always stays inside the flagging bank's own
DPDP-governed systems; a cross-bank HASH MATCH is a trigger to open a
proper lawful-basis request, not an automatic data disclosure.

Two design points worth being explicit about, because getting them wrong
quietly defeats the whole privacy argument:

1. WHY HMAC, NOT PLAIN SHA-256.
   A PAN follows a fixed, guessable format (5 letters + 4 digits + 1
   letter). Plain-hashing it is only mildly harder to reverse than not
   hashing it at all — an attacker with ledger access could brute-force
   the ~10^12 possible PANs against every hash in minutes. HMAC with a
   secret key that only consortium members hold closes that hole: without
   the key, the hashes are not practically reversible. The key itself is
   the thing that must be tightly controlled (env var here; a proper
   deployment would use an HSM or the certificate/MSP infrastructure a
   real permissioned-ledger platform like Hyperledger Fabric provides).

2. WHY PAN / MOBILE, NOT ACCOUNT NUMBER.
   Account numbers are bank-specific by construction — hashing one can
   never produce a cross-bank match. PAN and mobile number are the
   identifiers that are actually shared across a person's accounts at
   different banks (the same fields CKYC itself uses for deduplication),
   so they're what a fraudster operating across banks is forced to reuse
   or re-register.

WHAT THIS FILE IS: a working prototype of the tamper-evidence and
hash-matching PATTERN — a real chained, verifiable append-only log.
WHAT IT IS NOT: a production permissioned-blockchain deployment. A real
consortium needs multi-organisation consensus (so no single bank can
unilaterally rewrite its own past entries), proper identity/certificate
management per member, and — before any of this touches a real account —
a legal opinion on whether HMAC'd PAN/mobile still constitutes personal
data under DPDP (the honest answer: probably yes, in a broad reading;
this design shrinks the compliance surface, it does not eliminate it).
"""

import hashlib
import hmac
import json
import os
import time
from pathlib import Path
from typing import Optional


LEDGER_PATH = Path(os.environ.get(
    "MULETRACE_LEDGER_PATH", str(Path(__file__).parent / "data" / "consortium_ledger.jsonl")
))
LEDGER_PATH.parent.mkdir(parents=True, exist_ok=True)

# In production this key is provisioned once per consortium via the
# ledger platform's own identity infrastructure (Fabric's MSP, an HSM,
# or a KMS-backed secret) — never a plain env var checked into a repo.
_CONSORTIUM_KEY = os.environ.get(
    "MULETRACE_CONSORTIUM_KEY", "demo-only-shared-consortium-key-rotate-in-production"
).encode()


def hmac_identifier(value: str, id_type: str) -> str:
    """Keyed hash of one identity field. id_type is folded into the HMAC
    input so a PAN and a mobile number that happened to share a raw value
    could never collide."""
    payload = f"{id_type}:{value.strip().upper()}".encode()
    return hmac.new(_CONSORTIUM_KEY, payload, hashlib.sha256).hexdigest()


def _block_hash(index: int, timestamp: float, entries: list, prev_hash: str) -> str:
    payload = json.dumps({"index": index, "timestamp": timestamp,
                          "entries": entries, "prev_hash": prev_hash}, sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()


def _load_chain() -> list:
    if not LEDGER_PATH.exists() or LEDGER_PATH.stat().st_size == 0:
        return []
    with open(LEDGER_PATH, "r") as f:
        return [json.loads(l) for l in f if l.strip()]


def _genesis_block() -> dict:
    ts = time.time()
    return {"index": 0, "timestamp": ts, "entries": [], "prev_hash": "0" * 64,
            "hash": _block_hash(0, ts, [], "0" * 64)}


def append_entry(bank_id: str, identifier_hashes: list[str], risk_tier: str,
                  decision: str) -> dict:
    """Seal a new block containing one flagged account's hashes. Each
    write is its own block (simple, and gives per-flag tamper-evidence)
    — a high-volume production version would batch entries per block on
    a time or count window, the way real chains do."""
    chain = _load_chain()
    new_lines = []
    if not chain:
        genesis = _genesis_block()
        new_lines.append(genesis)
        chain = [genesis]
    prev = chain[-1]
    idx = prev["index"] + 1
    ts = time.time()
    entries = [{"bank_id": bank_id, "hashes": identifier_hashes,
                "risk_tier": risk_tier, "decision": decision}]
    block = {"index": idx, "timestamp": ts, "entries": entries,
             "prev_hash": prev["hash"]}
    block["hash"] = _block_hash(idx, ts, entries, prev["hash"])
    new_lines.append(block)
    with open(LEDGER_PATH, "a") as f:
        for line in new_lines:
            f.write(json.dumps(line) + "\n")
    return block


def check_hashes(query_hashes: list[str], exclude_bank_id: Optional[str] = None) -> list[dict]:
    """Does any OTHER bank's flagged entry share any of these hashes?
    Returns matches with bank_id, risk_tier, decision, when, and WHICH
    hash matched — never anything that could reconstruct the underlying
    PAN/mobile/device value."""
    chain = _load_chain()
    matches = []
    qset = set(query_hashes)
    for block in chain:
        for entry in block.get("entries", []):
            if exclude_bank_id and entry["bank_id"] == exclude_bank_id:
                continue
            hit = qset.intersection(entry["hashes"])
            if hit:
                matches.append({
                    "matched_hash_count": len(hit),
                    "flagging_bank": entry["bank_id"],
                    "risk_tier": entry["risk_tier"],
                    "decision": entry["decision"],
                    "flagged_at": block["timestamp"],
                    "block_index": block["index"],
                })
    matches.sort(key=lambda m: m["flagged_at"], reverse=True)
    return matches


def get_chain() -> list[dict]:
    """Full chain for inspection — hashes only, safe to expose to any
    consortium member (or, for this demo, to the person reading it)."""
    return _load_chain()


def verify_chain() -> dict:
    """Walk the chain and confirm every block's stored hash matches a
    fresh recomputation, and that each block correctly references its
    predecessor. This is the tamper-evidence property: editing any past
    entry breaks the hash of that block and every block after it."""
    chain = _load_chain()
    if not chain:
        return {"valid": True, "blocks_checked": 0, "broken_at": None}
    prev_hash = "0" * 64
    for block in chain:
        recomputed = _block_hash(block["index"], block["timestamp"],
                                 block["entries"], block["prev_hash"])
        if recomputed != block["hash"] or block["prev_hash"] != prev_hash:
            return {"valid": False, "blocks_checked": chain.index(block) + 1,
                    "broken_at": block["index"],
                    "reason": "stored hash does not match recomputed hash, "
                              "or prev_hash link is broken — entry was altered "
                              "after being written"}
        prev_hash = block["hash"]
    return {"valid": True, "blocks_checked": len(chain), "broken_at": None}
