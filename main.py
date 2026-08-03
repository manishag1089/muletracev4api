"""
MuleTrace-IN v4 — Payment Switch Interception API
Reference implementation: FastAPI service exposing the trained ensemble +
interception policy as REST endpoints a payment switch can call synchronously
on the debit/credit path.

Endpoints:
  GET  /health              liveness check
  POST /v1/score            risk score for one account (0-1, calibrated)
  POST /v1/score/batch      risk scores for up to 500 accounts in one call
  POST /v1/decide           full transaction decision: ALLOW/STEP_UP/COOLING/BLOCK
  POST /v1/decide/batch     decisions for up to 200 transactions in one call

Run:
  uvicorn main:app --host 0.0.0.0 --port 8080 --workers 4

Docker:
  docker build -t muletrace-api . && docker run -p 8080:8080 muletrace-api

IMPORTANT — what this is and is not:
  This is a REFERENCE implementation proving the architecture is API-shaped
  and demonstrating real, measured request latency. It is NOT wired to a live
  core banking system, NPCI switch, or feature store — that integration is
  bank/institution-specific and requires their infrastructure team. Sections
  marked "PRODUCTION TODO" below mark exactly where that wiring goes.
"""

import time
import json
import fcntl
import os
from datetime import datetime, timezone
import joblib
import numpy as np
from pathlib import Path
from typing import Optional
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field, field_validator
import hash_ledger

MODEL_PATH = Path(__file__).parent / "model" / "mule_risk_v4.joblib"
_bundle = joblib.load(MODEL_PATH)
MODEL, SCALER, CALIBRATOR, FEATURES = (
    _bundle["model"], _bundle["scaler"], _bundle["calibrator"], _bundle["features"]
)

# ── Shared alert log ─────────────────────────────────────────────────────
# Append-only JSONL — deliberately immutable (an audit log of what the
# model decided, not a mutable case-management table; resolving an alert
# is a separate concern the dashboard handles in its own UI state, same
# as the existing Alert Queue's dismiss/escalate buttons).
#
# Override via env var for a real deployment where the API and dashboard
# share a mounted volume (e.g. same host, or Docker Compose with a shared
# volume). If they run on different hosts (e.g. dashboard on Streamlit
# Community Cloud, API hosted elsewhere), the file is NOT shared across
# hosts — use GET /v1/alerts instead, which serves the same log over HTTP.
LOG_PATH = Path(os.environ.get(
    "MULETRACE_LOG_PATH", str(Path(__file__).parent / "data" / "flagged_decisions.jsonl")
))
LOG_PATH.parent.mkdir(parents=True, exist_ok=True)


def _append_log(record: dict):
    """Concurrency-safe append — safe across multiple uvicorn workers via
    an OS-level exclusive lock (fcntl.flock), released automatically when
    the file handle closes. This is the reference-implementation choice;
    a production deployment should use a database or message queue
    instead of a flat file once alert volume or worker count grows."""
    line = json.dumps(record, default=str) + "\n"
    with open(LOG_PATH, "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            f.write(line)
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def _read_log(limit: int = 200, status: Optional[str] = None) -> list[dict]:
    if not LOG_PATH.exists() or LOG_PATH.stat().st_size == 0:
        return []
    with open(LOG_PATH, "r") as f:
        fcntl.flock(f, fcntl.LOCK_SH)
        try:
            lines = f.readlines()
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)
    records = [json.loads(l) for l in lines if l.strip()]
    records.sort(key=lambda r: r.get("logged_at", ""), reverse=True)
    return records[:limit]

# ── Interception policy constants (mirrors intercept_engine_v4.py) ─────────
# Thresholds from optimize_joint.py — jointly optimized (sender-block,
# beneficiary-hold, step-up as THREE independent thresholds) against the full
# compound policy on the held-out test split. RISK_BENEF is DECOUPLED from
# RISK_BLOCK: reusing one value silently gated the ₹74 Cr beneficiary
# mechanism in the earlier version — this makes that impossible.
RISK_BLOCK, RISK_STEPUP, RISK_COOL = 0.35, 0.35, 0.10
RISK_BENEF                         = 0.30   # beneficiary inward-hold, independent
AMT_BLOCK, AMT_STEPUP, AMT_COOL    = 20_000, 10_000, 100_000
BINDING_STEPUP_AMT                 = 25_000
COLLECT_DECLINE_RISK               = 0.60
REVIEW_FLAG_RISK                   = 0.30   # below action thresholds, still logged for analyst review

app = FastAPI(
    title="MuleTrace-IN Interception API",
    version="4.0.0",
    description="Real-time mule-account risk scoring and pre-settlement "
                 "transaction decisions for payment-switch integration.",
)


# ── Schemas ──────────────────────────────────────────────────────────────
class AccountFeatures(BaseModel):
    """Feature vector for one account. In production these are read from a
    streaming feature store (see PRODUCTION TODO in /v1/score), not supplied
    by the caller — this schema exists so the API is independently testable
    and so the feature contract is explicit and versioned."""
    account_id: str
    pass_through_ratio: float = 0.0
    max_24h_velocity: float = 0.0
    off_hours_ratio: float = 0.0
    sub_threshold_ratio: float = 0.0
    fan_in_diversity: float = 0.0
    n_counterparties_in: float = 0.0
    n_counterparties_out: float = 0.0
    amount_mean_inr: float = 0.0
    amount_std_inr: float = 0.0
    n_sent: float = 0.0
    n_recv: float = 0.0
    n_unique_ips: float = 0.0
    n_unique_devices: float = 0.0
    vpn_ratio: float = 0.0
    device_shared_accounts: float = 0.0
    ip_subnet_shared_accounts: float = 0.0
    geo_velocity_kmh_max: float = 0.0
    in_hotspot: float = 0.0
    in_degree: float = 0.0
    out_degree: float = 0.0
    pagerank: float = 0.0
    community_size: float = 0.0
    account_age_days: float = 0.0
    kyc_tier: float = 1.0
    avg_session_ms: float = 30000.0
    paste_ratio: float = 0.0
    cross_bank_ratio: float = 0.0
    sim_age_days: float = 365.0
    sim_ported_recent: float = 0.0
    kyc_updated_recent: float = 0.0
    activity_shift: float = 1.0
    burstiness: float = 0.0
    n_vpas: float = 1.0
    binding_resets: float = 0.0
    upi_share: float = 0.5
    collect_in_ratio: float = 0.0


class ConsortiumIdentifiers(BaseModel):
    """Identity fields used ONLY to compute HMAC hashes for cross-bank
    matching — never stored raw, never logged raw, never sent to the ML
    model. At least one field should be provided for a consortium check
    to be useful. bank_id identifies which consortium member is calling —
    in production this is fixed per-deployment (each bank runs its own
    copy of this API); it's a request field here purely so one demo
    process can simulate multiple banks against one shared ledger."""
    bank_id: str
    pan: Optional[str] = None
    mobile_number: Optional[str] = None
    device_id: Optional[str] = None


class ConsortiumMatch(BaseModel):
    matched_hash_count: int
    flagging_bank: str
    risk_tier: str
    decision: str
    flagged_at: float
    block_index: int


class ConsortiumCheckResponse(BaseModel):
    hashes_checked: int
    matches: list[ConsortiumMatch]
    cross_bank_hit: bool = Field(..., description="True if any OTHER bank has already flagged one of these identifiers")


def _hash_identifiers(ids: ConsortiumIdentifiers) -> list[str]:
    hashes = []
    if ids.pan:
        hashes.append(hash_ledger.hmac_identifier(ids.pan, "pan"))
    if ids.mobile_number:
        hashes.append(hash_ledger.hmac_identifier(ids.mobile_number, "mobile"))
    if ids.device_id:
        hashes.append(hash_ledger.hmac_identifier(ids.device_id, "device"))
    return hashes


class ScoreResponse(BaseModel):
    account_id: str
    risk_score: float = Field(..., description="Calibrated probability, 0-1")
    model_version: str = "v4.0.0"
    latency_ms: float


class TransactionRequest(BaseModel):
    txn_id: str
    sender: AccountFeatures
    receiver_risk_score: Optional[float] = Field(
        None, description="Pre-computed beneficiary risk score, if known. "
                           "PRODUCTION TODO: fetched from the beneficiary "
                           "bank via NPCI's risk-hint channel or a shared registry.")
    amount: float
    hour_of_day: int = Field(..., ge=0, le=23)
    is_first_time_payee: bool
    txn_flow: str = Field("push", description="push | qr_p2m | collect_request | autopay | circle_delegate")
    sender_binding_resets: float = 0.0
    consortium: Optional[ConsortiumIdentifiers] = Field(
        None, description="If provided: (a) checked against the cross-bank hash "
                          "ledger for prior flags by other banks, surfaced in the "
                          "decision reason; (b) if this transaction resolves to "
                          "BLOCK, the hashed identifiers are written to the ledger "
                          "for other consortium members to match against.")

    @field_validator("amount")
    @classmethod
    def positive_amount(cls, v):
        if v <= 0:
            raise ValueError("amount must be positive")
        return v


class DecisionResponse(BaseModel):
    txn_id: str
    decision: str = Field(..., description="ALLOW | STEP_UP | COOLING | BLOCK — the AUTOMATED action taken")
    reason: str
    sender_risk_score: float
    insertion_point: str = Field(..., description="remitter_bank | beneficiary_bank | npci_cooling | none")
    flagged_for_review: bool = Field(
        ..., description="True if this record should appear in an analyst queue — "
                          "independent of `decision`. A BLOCK/STEP_UP/COOLING is always "
                          "flagged; an ALLOW can ALSO be flagged if risk is elevated but "
                          "below the automated-action threshold, so the customer is not "
                          "inconvenienced but a human still sees the account.")
    review_reason: Optional[str] = None
    cross_bank_alert: Optional[ConsortiumCheckResponse] = Field(
        None, description="Populated only if `consortium` identifiers were supplied on the request")
    latency_ms: float


# ── Core scoring ─────────────────────────────────────────────────────────
def _score(acc: AccountFeatures) -> float:
    x = np.array([[getattr(acc, f, 0.0) for f in FEATURES]])
    xs = SCALER.transform(x)
    raw = MODEL.predict_proba(xs)[0, 1]
    return float(CALIBRATOR.predict([raw])[0])


def _decide(sender_risk: float, receiver_risk: float, amount: float,
            hour: int, first_time: bool, flow: str, binding_resets: float):
    night = hour < 6 or hour >= 22

    if flow == "collect_request" and receiver_risk >= COLLECT_DECLINE_RISK:
        return "BLOCK", "collect request from high-risk payee declined at remitter PSP", "remitter_bank"
    if sender_risk >= RISK_BLOCK and (amount >= AMT_BLOCK or first_time):
        return "BLOCK", "sender risk exceeds block threshold", "remitter_bank"
    if receiver_risk >= RISK_BENEF and amount >= AMT_STEPUP:
        return "BLOCK", "beneficiary risk exceeds inward-hold threshold — inward credit held", "beneficiary_bank"
    if binding_resets >= 2 and amount >= BINDING_STEPUP_AMT:
        return "STEP_UP", "fresh device-SIM binding reset on high-value transfer", "remitter_bank"
    if sender_risk >= RISK_STEPUP and (amount >= AMT_STEPUP or first_time or night):
        return "STEP_UP", "sender risk exceeds step-up threshold", "remitter_bank"
    if first_time and amount >= AMT_COOL and sender_risk >= RISK_COOL:
        return "COOLING", "first-time payee, high value, risk-qualified cooling window", "npci_cooling"
    return "ALLOW", "below all intervention thresholds", "none"


def _review_flag(decision: str, sender_risk: float, receiver_risk: float) -> tuple[bool, Optional[str]]:
    """Whether this transaction should surface to an analyst queue.
    Independent of the automated action: a BLOCK is always flagged (for
    post-action compliance review / possible STR filing); an ALLOW can
    ALSO be flagged if risk is elevated but stayed below the action
    threshold — the customer isn't inconvenienced, but a human still sees it."""
    if decision != "ALLOW":
        return True, f"automated {decision} — routed to analyst queue for compliance review"
    if sender_risk >= REVIEW_FLAG_RISK:
        return True, f"sender risk {sender_risk:.2f} elevated but below action threshold — logged for review"
    if receiver_risk >= REVIEW_FLAG_RISK:
        return True, f"beneficiary risk {receiver_risk:.2f} elevated but below action threshold — logged for review"
    return False, None


# ── Endpoints ────────────────────────────────────────────────────────────
@app.get("/health")
def health():
    return {"status": "ok", "model_version": "v4.0.0", "features_loaded": len(FEATURES)}


@app.post("/v1/score", response_model=ScoreResponse)
def score(acc: AccountFeatures):
    """
    PRODUCTION TODO: in a live deployment, the caller supplies only
    `account_id` and this handler pulls the 36-feature vector from a
    streaming feature store (Redis/Feast) populated by a Kafka/Flink
    pipeline computing rolling windows — NOT from the request body as
    this reference implementation does for testability.
    """
    t0 = time.perf_counter()
    s = _score(acc)
    return ScoreResponse(account_id=acc.account_id, risk_score=round(s, 4),
                         latency_ms=round((time.perf_counter() - t0) * 1000, 3))


@app.post("/v1/score/batch", response_model=list[ScoreResponse])
def score_batch(accounts: list[AccountFeatures]):
    if len(accounts) > 500:
        raise HTTPException(400, "max 500 accounts per batch call")
    t0 = time.perf_counter()
    X = np.array([[getattr(a, f, 0.0) for f in FEATURES] for a in accounts])
    Xs = SCALER.transform(X)
    raw = MODEL.predict_proba(Xs)[:, 1]
    cal = CALIBRATOR.predict(raw)
    dt = round((time.perf_counter() - t0) * 1000, 3)
    return [ScoreResponse(account_id=a.account_id, risk_score=round(float(c), 4),
                          latency_ms=dt) for a, c in zip(accounts, cal)]


@app.post("/v1/decide", response_model=DecisionResponse)
def decide(txn: TransactionRequest):
    """
    Single synchronous call a payment switch makes on the debit path before
    settlement. Wraps scoring + the ALLOW/STEP_UP/COOLING/BLOCK policy from
    intercept_engine_v4.py so the switch gets one decision in one round trip.
    """
    t0 = time.perf_counter()
    sender_risk = _score(txn.sender)
    receiver_risk = txn.receiver_risk_score if txn.receiver_risk_score is not None else 0.0
    decision, reason, insertion = _decide(
        sender_risk, receiver_risk, txn.amount, txn.hour_of_day,
        txn.is_first_time_payee, txn.txn_flow, txn.sender_binding_resets)

    cross_bank = None
    if txn.consortium is not None:
        id_hashes = _hash_identifiers(txn.consortium)
        if id_hashes:
            matches = hash_ledger.check_hashes(id_hashes, exclude_bank_id=txn.consortium.bank_id)
            cross_bank = ConsortiumCheckResponse(
                hashes_checked=len(id_hashes), matches=matches, cross_bank_hit=len(matches) > 0)
            if cross_bank.cross_bank_hit and decision == "ALLOW":
                # another bank already flagged this identity — escalate even
                # though this bank's OWN model saw nothing suspicious
                decision = "STEP_UP"
                reason = (f"cross-bank alert: flagged by {matches[0]['flagging_bank']} "
                          f"({matches[0]['risk_tier']} risk) — this bank's own model "
                          f"alone would have allowed it")
                insertion = "remitter_bank"

    flagged, review_reason = _review_flag(decision, sender_risk, receiver_risk)
    if flagged:
        _append_log({
            "logged_at": datetime.now(timezone.utc).isoformat(),
            "txn_id": txn.txn_id, "account_id": txn.sender.account_id,
            "decision": decision, "reason": reason, "review_reason": review_reason,
            "sender_risk_score": round(sender_risk, 4), "receiver_risk_score": receiver_risk,
            "amount": txn.amount, "insertion_point": insertion, "txn_flow": txn.txn_flow,
            "hour_of_day": txn.hour_of_day, "is_first_time_payee": txn.is_first_time_payee,
        })
    if decision == "BLOCK" and txn.consortium is not None:
        id_hashes = _hash_identifiers(txn.consortium)
        if id_hashes:
            risk_tier = "high" if sender_risk >= RISK_BLOCK else "medium"
            hash_ledger.append_entry(txn.consortium.bank_id, id_hashes, risk_tier, decision)

    return DecisionResponse(
        txn_id=txn.txn_id, decision=decision, reason=reason,
        sender_risk_score=round(sender_risk, 4), insertion_point=insertion,
        flagged_for_review=flagged, review_reason=review_reason,
        cross_bank_alert=cross_bank,
        latency_ms=round((time.perf_counter() - t0) * 1000, 3))


@app.post("/v1/consortium/check", response_model=ConsortiumCheckResponse)
def consortium_check(ids: ConsortiumIdentifiers):
    """Pure query — does any OTHER consortium bank already have a flagged
    entry matching these hashed identifiers? Does not write anything."""
    id_hashes = _hash_identifiers(ids)
    if not id_hashes:
        raise HTTPException(400, "provide at least one of pan / mobile_number / device_id")
    matches = hash_ledger.check_hashes(id_hashes, exclude_bank_id=ids.bank_id)
    return ConsortiumCheckResponse(hashes_checked=len(id_hashes), matches=matches,
                                   cross_bank_hit=len(matches) > 0)


@app.get("/v1/consortium/ledger")
def consortium_ledger():
    """Full hash-only chain — safe to expose to any consortium member.
    Never contains a raw PAN, mobile number, device ID, account number,
    or name; only HMAC digests, risk tiers, and flagging bank IDs."""
    return {"chain": hash_ledger.get_chain(), "ledger_path": str(hash_ledger.LEDGER_PATH)}


@app.get("/v1/consortium/verify")
def consortium_verify():
    """Tamper-evidence check: recomputes every block's hash and confirms
    the prev_hash chain is intact. If any past entry was altered after
    being written, this returns valid=False and the exact block index
    where the chain breaks."""
    return hash_ledger.verify_chain()


@app.post("/v1/decide/batch", response_model=list[DecisionResponse])
def decide_batch(txns: list[TransactionRequest]):
    if len(txns) > 200:
        raise HTTPException(400, "max 200 transactions per batch call")
    t0 = time.perf_counter()
    X = np.array([[getattr(t.sender, f, 0.0) for f in FEATURES] for t in txns])
    Xs = SCALER.transform(X)
    raw = MODEL.predict_proba(Xs)[:, 1]
    sender_risks = CALIBRATOR.predict(raw)
    out = []
    for t, sr in zip(txns, sender_risks):
        rr = t.receiver_risk_score if t.receiver_risk_score is not None else 0.0
        decision, reason, insertion = _decide(
            float(sr), rr, t.amount, t.hour_of_day, t.is_first_time_payee,
            t.txn_flow, t.sender_binding_resets)
        flagged, review_reason = _review_flag(decision, float(sr), rr)
        if flagged:
            _append_log({
                "logged_at": datetime.now(timezone.utc).isoformat(),
                "txn_id": t.txn_id, "account_id": t.sender.account_id,
                "decision": decision, "reason": reason, "review_reason": review_reason,
                "sender_risk_score": round(float(sr), 4), "receiver_risk_score": rr,
                "amount": t.amount, "insertion_point": insertion, "txn_flow": t.txn_flow,
                "hour_of_day": t.hour_of_day, "is_first_time_payee": t.is_first_time_payee,
            })
        out.append(DecisionResponse(txn_id=t.txn_id, decision=decision, reason=reason,
                   sender_risk_score=round(float(sr), 4), insertion_point=insertion,
                   flagged_for_review=flagged, review_reason=review_reason,
                   latency_ms=round((time.perf_counter() - t0) * 1000, 3)))
    return out


@app.get("/v1/alerts")
def list_alerts(limit: int = 200, status: Optional[str] = None):
    """Serves the same flagged-decision log over HTTP — for a dashboard
    that does NOT share a filesystem with this API (e.g. deployed on a
    different host). Returns most-recent-first."""
    return {"alerts": _read_log(limit=limit), "log_path": str(LOG_PATH)}
