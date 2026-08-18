"""
MuleTrace / Fraud Shield AI — Sender-Side, Multi-Rail Mule Interception API
=============================================================================

A real-time REST service that scores an OUTGOING transaction — on UPI or
a bank rail (IMPS / NEFT / RTGS) — from the SENDER's own bank perspective
and returns a FLAG / STEP_UP / INTERCEPT decision, before the payment
settles. This is a merge of two prior prototypes built separately:

  MuleTrace-IN v4 — a cross-bank consortium design: graph/network features,
  a tamper-evident HMAC hash-matching ledger so one bank's flagged account
  is recognisable by another bank, UPI-only.

  Fraud Shield AI — a harder-constrained redesign: no cross-bank sharing
  required, works for ONE bank acting alone, covers all four major retail
  rails, and adds a genuinely different capability: a DUAL THREAT PATH.

This merged API keeps Fraud Shield's engine as the core (it is the one a
single bank can turn on without waiting for other banks), and brings back
MuleTrace's hash-ledger as an OPTIONAL module: pass a `consortium` block on
`/v1/decide` to also check/contribute to the cross-bank ledger. Nothing
about the core interception logic depends on the consortium being present.

DUAL THREAT PATH (the core differentiator, unchanged from Fraud Shield):
  The same sender-side signals can mean two very different things. A MULE
  is a criminal laundering money outward. A VICTIM is a genuine customer
  being coerced in real time (an APP/social-engineering scam). A second
  "threat-attribution" model decides which, and the engine responds
  DIFFERENTLY:
      mule    -> INTERCEPT  (stop the criminal)
      victim  -> STEP_UP + scam-warning  (protect — never block the victim)
  A structural safeguard means a payment showing coercion signals is never
  hard-INTERCEPTed, even if the risk model alone would have called it a mule.

RAIL AWARENESS: rail is a model feature, not a separate model. NEFT is
batch-settled, so a flagged transfer can be HELD before its batch closes —
a genuine bank-rail advantage the engine uses; UPI/IMPS/RTGS are instant,
so the decision must land inside the authorisation window.

Endpoints:
  GET  /health                    liveness (no auth required)
  POST /v1/score                  calibrated sender risk + threat type
  POST /v1/score/batch            up to 500 accounts
  POST /v1/decide                 full ALLOW/FLAG/STEP_UP/INTERCEPT decision
  POST /v1/decide/batch           up to 200 transactions
  GET  /v1/alerts                 flagged-decision queue (filter by status)
  PATCH /v1/alerts/{alert_id}     record a reviewer's disposition
  POST /v1/consortium/check       has any OTHER bank flagged these hashes?
  GET  /v1/consortium/ledger      full hash-only chain
  GET  /v1/consortium/verify      tamper-evidence check

IMPORTANT — what this is and is not: see PRODUCTION_READINESS.md for the
full, honest gap list between this reference implementation and a system
wired into a live core banking system, UPI switch, or NPCI. Every number
in the accompanying methodology document was measured on synthetic data —
treat it as an upper bound, not a production result.
"""

import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import joblib
import numpy as np
from fastapi import APIRouter, Depends, FastAPI, HTTPException
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

import hash_ledger
import storage
from auth import require_api_key

# ── model bundle ────────────────────────────────────────────────────────
MODEL_PATH = os.environ.get(
    "MULETRACE_MODEL_PATH", str(Path(__file__).parent / "model" / "fraudshield_model.joblib")
)
_bundle = joblib.load(MODEL_PATH)
RISK_MODEL = _bundle["risk_model"]
ISO = _bundle["iso"]
SCALER = _bundle["scaler"]
CALIBRATOR = _bundle["calibrator"]
ATTR_MODEL = _bundle["attr_model"]
ISO_MIN, ISO_MAX = _bundle["iso_min"], _bundle["iso_max"]
FEATURES = _bundle["features"]

# ── decision thresholds (calibrated probabilities) ──────────────────────
RISK_INTERCEPT, RISK_STEPUP, RISK_FLAG = 0.85, 0.55, 0.30
AMT_INTERCEPT, AMT_STEPUP, COERCION_STEPUP_AMT = 20_000, 10_000, 5_000

storage.init_db()

app = FastAPI(
    title="MuleTrace / Fraud Shield AI",
    version="2.0.0",
    description="Sender-side, multi-rail (UPI + IMPS/NEFT/RTGS) real-time mule "
                "interception with dual-path victim protection, plus an optional "
                "cross-bank hash-matching consortium layer.",
)

if not os.environ.get("MULETRACE_API_KEY"):
    print(
        "PRODUCTION TODO WARNING: MULETRACE_API_KEY is not set — every endpoint "
        "below /health is open to any caller with the URL. Set this env var "
        "before exposing this API anywhere beyond your own machine."
    )

protected = APIRouter(dependencies=[Depends(require_api_key)])


# ── request/response schemas ────────────────────────────────────────────
class SenderFeatures(BaseModel):
    """Sender-side features. Account-level aggregates describe the sender's
    standing behaviour; per-transaction fields describe THIS payment's live
    session. All are things the sender's own bank can observe."""
    n_txns: float = 0
    amount_mean: float = 0
    amount_std: float = 0
    amount_max: float = 0
    structuring_ratio: float = 0
    night_ratio: float = 0
    first_time_ratio: float = 0
    paste_ratio: float = 0
    binding_reset_ratio: float = 0
    session_ms_mean: float = 0
    txn_volume: float = 0
    hesitation_mean: float = 0
    n_vpas: float = 1
    sim_age_days: float = 365
    in_hotspot: float = 0
    amount: float = Field(..., description="This transaction's amount (INR)")
    hour: float = Field(..., description="Hour of day 0-23")
    first_time_payee: float = 0
    session_ms: float = 0
    paste_flag: float = 0
    hesitation_score: float = 0
    night_flag: float = 0
    binding_reset_recent: float = 0
    scam_call_before: float = Field(0, description="1 if an inbound call preceded this payment")
    amount_vs_acct_mean: float = 0
    is_high_value: float = 0
    flow_push: float = 1
    flow_collect: float = 0
    # rail features (UPI + bank rails: IMPS / NEFT / RTGS)
    rail_upi: float = Field(1, description="1 if this transaction is on UPI")
    rail_imps: float = Field(0, description="1 if IMPS")
    rail_neft: float = Field(0, description="1 if NEFT (batch-settled — holdable pre-settlement)")
    rail_rtgs: float = Field(0, description="1 if RTGS (high-value rail)")
    is_batch_rail: float = Field(0, description="1 if NEFT (interceptable before batch settlement)")
    is_highvalue_rail: float = Field(0, description="1 if RTGS or amount >= 2 lakh")
    is_instant_rail: float = Field(1, description="1 if UPI or IMPS (instant settlement)")
    bank_rail_ratio: float = Field(0, description="account's historical share of non-UPI transactions")
    highvalue_rail_ratio: float = Field(0, description="account's historical share of high-value-rail transactions")


class ConsortiumIdentifiers(BaseModel):
    """Identity fields used ONLY to compute HMAC hashes for cross-bank
    matching — never stored raw, never logged raw, never sent to the ML
    model. bank_id identifies which consortium member is calling — in
    production this is fixed per-deployment (each bank runs its own copy
    of this API); it's a request field here purely so one demo process
    can simulate multiple banks against one shared ledger."""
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
    risk_score: float = Field(..., description="Calibrated probability 0-1")
    threat_type: str = Field(..., description="mule_structuring | victim_coercion")
    model_version: str = "2.0.0"
    latency_ms: float


class TransactionRequest(BaseModel):
    txn_id: str
    sender: SenderFeatures
    consortium: Optional[ConsortiumIdentifiers] = Field(
        None, description="If provided: (a) checked against the cross-bank hash "
                          "ledger for prior flags by other banks — a hit can escalate "
                          "an ALLOW to STEP_UP; (b) if this transaction resolves to "
                          "INTERCEPT on a confirmed mule (never on a protected victim), "
                          "the hashed identifiers are written to the ledger for other "
                          "consortium members to match against. Optional — the core "
                          "engine works with this omitted entirely.")


class DecisionResponse(BaseModel):
    txn_id: str
    decision: str = Field(..., description="ALLOW | FLAG | STEP_UP | INTERCEPT")
    reason: str
    threat_type: str
    protect_victim: bool = Field(..., description="True when the action protects a coerced victim rather than stopping a criminal")
    risk_score: float
    flagged_for_review: bool
    cross_bank_alert: Optional[ConsortiumCheckResponse] = Field(
        None, description="Populated only if `consortium` identifiers were supplied on the request")
    latency_ms: float


class AlertStatusUpdate(BaseModel):
    status: str = Field(..., description="one of: reviewed | escalated | dismissed")
    reviewer: Optional[str] = None


# ── scoring core ────────────────────────────────────────────────────────
def _vectorize(s: SenderFeatures) -> np.ndarray:
    d = s.model_dump()
    return np.array([[d[f] for f in FEATURES]], dtype=np.float32)


def _score(s: SenderFeatures):
    X = SCALER.transform(_vectorize(s)).astype(np.float32)
    raw = RISK_MODEL.predict_proba(X)[:, 1]
    iso_raw = -ISO.score_samples(X)
    iso_norm = (iso_raw - ISO_MIN) / (ISO_MAX - ISO_MIN + 1e-9)
    risk = float(CALIBRATOR.predict(0.80 * raw + 0.20 * iso_norm)[0])
    threat_is_coercion = int(ATTR_MODEL.predict(X)[0]) == 1
    return risk, threat_is_coercion


def _decide(risk, coercion, s: SenderFeatures):
    amt, first, night = s.amount, s.first_time_payee, s.night_flag
    scam = s.scam_call_before
    # rail governs how an intercept executes: NEFT is batch-settled (holdable),
    # UPI/IMPS/RTGS are instant (decision must land in the auth window)
    hold_mode = "pre-batch hold" if s.rail_neft >= 1 else "in-auth-window block"
    if coercion:
        if risk >= RISK_STEPUP and (amt >= COERCION_STEPUP_AMT or scam or first):
            return ("STEP_UP", "possible scam-in-progress: coercion signals detected — "
                    "authentication + scam warning inserted to break pressure",
                    "victim_coercion", True)
        if risk >= RISK_FLAG:
            return ("FLAG", "mild coercion indicators — logged for review", "victim_coercion", True)
        return ("ALLOW", "below coercion thresholds", "victim_coercion", False)
    # SAFETY GUARD: coercion signals veto a hard INTERCEPT.
    coercion_signal = bool(scam) or s.hesitation_score >= 0.65
    if risk >= RISK_INTERCEPT and (amt >= AMT_INTERCEPT or first) and not coercion_signal:
        return ("INTERCEPT", f"high-confidence mule structuring — payment stopped ({hold_mode})",
                "mule_structuring", False)
    if coercion_signal and risk >= RISK_STEPUP:
        return ("STEP_UP", "mule-attributed but coercion signals present — "
                "downgraded to step-up as a victim safeguard", "mule_structuring", True)
    if risk >= RISK_STEPUP and (amt >= AMT_STEPUP or first or night):
        return ("STEP_UP", "elevated mule risk — step-up authentication required",
                "mule_structuring", False)
    if risk >= RISK_FLAG:
        return ("FLAG", "sub-threshold mule risk — logged for analyst review",
                "mule_structuring", False)
    return ("ALLOW", "below all thresholds", "none", False)


def _apply_consortium(decision, reason, threat, protect, risk, txn: TransactionRequest):
    """Optional cross-bank layer. A hit escalates ALLOW to STEP_UP (never
    straight to INTERCEPT — a mere cross-bank hash match is corroborating
    evidence, not proof, and the victim safeguard above already governs
    when INTERCEPT is allowed). A confirmed-mule INTERCEPT contributes its
    hashes to the ledger for other consortium members; a protected victim
    never does, even if attributed to a mule path upstream."""
    cross_bank = None
    if txn.consortium is not None:
        id_hashes = _hash_identifiers(txn.consortium)
        if id_hashes:
            matches = hash_ledger.check_hashes(id_hashes, exclude_bank_id=txn.consortium.bank_id)
            cross_bank = ConsortiumCheckResponse(
                hashes_checked=len(id_hashes), matches=matches, cross_bank_hit=len(matches) > 0)
            if cross_bank.cross_bank_hit and decision == "ALLOW":
                decision = "STEP_UP"
                reason = (f"cross-bank alert: flagged by {matches[0]['flagging_bank']} "
                          f"({matches[0]['risk_tier']} risk) — this bank's own model "
                          f"alone would have allowed it")
            if decision == "INTERCEPT" and threat == "mule_structuring" and not protect:
                risk_tier = "high" if risk >= RISK_INTERCEPT else "medium"
                hash_ledger.append_entry(txn.consortium.bank_id, id_hashes, risk_tier, decision)
    return decision, reason, cross_bank


def _log_alert(txn_id, decision, reason, threat, protect, risk, sender: SenderFeatures):
    storage.append_alert({
        "logged_at": datetime.now(timezone.utc).isoformat(),
        "txn_id": txn_id, "decision": decision, "reason": reason,
        "threat_type": threat, "protect_victim": protect,
        "risk_score": round(risk, 4), "amount": sender.amount,
        "first_time_payee": sender.first_time_payee,
        "scam_call_before": sender.scam_call_before,
    })


# ── endpoints ───────────────────────────────────────────────────────────
@app.get("/", include_in_schema=False)
def root():
    """No API functionality lives at the bare root — this exists purely
    so a human pasting the deployed URL into a browser lands somewhere
    useful (the interactive docs) instead of a bare 404."""
    return RedirectResponse(url="/docs")


@app.get("/health")
def health():
    return {"status": "ok", "model_version": "2.0.0", "features_loaded": len(FEATURES),
            "model": "MuleTrace / Fraud Shield AI (sender-side, multi-rail, dual-path)"}


@protected.post("/v1/score", response_model=ScoreResponse)
def score(s: SenderFeatures):
    t0 = time.perf_counter()
    risk, coercion = _score(s)
    return ScoreResponse(
        risk_score=round(risk, 4),
        threat_type="victim_coercion" if coercion else "mule_structuring",
        latency_ms=round((time.perf_counter() - t0) * 1000, 3))


@protected.post("/v1/score/batch")
def score_batch(senders: list[SenderFeatures]):
    if len(senders) > 500:
        raise HTTPException(400, "max 500 accounts per batch")
    t0 = time.perf_counter()
    out = []
    for s in senders:
        risk, coercion = _score(s)
        out.append({"risk_score": round(risk, 4),
                    "threat_type": "victim_coercion" if coercion else "mule_structuring"})
    return {"results": out, "count": len(out),
            "latency_ms": round((time.perf_counter() - t0) * 1000, 3)}


@protected.post("/v1/decide", response_model=DecisionResponse)
def decide(txn: TransactionRequest):
    t0 = time.perf_counter()
    risk, coercion = _score(txn.sender)
    decision, reason, threat, protect = _decide(risk, coercion, txn.sender)
    decision, reason, cross_bank = _apply_consortium(decision, reason, threat, protect, risk, txn)
    flagged = decision != "ALLOW"
    if flagged:
        _log_alert(txn.txn_id, decision, reason, threat, protect, risk, txn.sender)
    return DecisionResponse(
        txn_id=txn.txn_id, decision=decision, reason=reason, threat_type=threat,
        protect_victim=protect, risk_score=round(risk, 4), flagged_for_review=flagged,
        cross_bank_alert=cross_bank,
        latency_ms=round((time.perf_counter() - t0) * 1000, 3))


@protected.post("/v1/decide/batch")
def decide_batch(txns: list[TransactionRequest]):
    if len(txns) > 200:
        raise HTTPException(400, "max 200 transactions per batch")
    t0 = time.perf_counter()
    out = []
    for txn in txns:
        risk, coercion = _score(txn.sender)
        decision, reason, threat, protect = _decide(risk, coercion, txn.sender)
        decision, reason, cross_bank = _apply_consortium(decision, reason, threat, protect, risk, txn)
        flagged = decision != "ALLOW"
        if flagged:
            _log_alert(txn.txn_id, decision, reason, threat, protect, risk, txn.sender)
        out.append({"txn_id": txn.txn_id, "decision": decision, "threat_type": threat,
                    "protect_victim": protect, "risk_score": round(risk, 4),
                    "cross_bank_hit": bool(cross_bank and cross_bank.cross_bank_hit)})
    return {"results": out, "count": len(out),
            "latency_ms": round((time.perf_counter() - t0) * 1000, 3)}


@protected.get("/v1/alerts")
def alerts(limit: int = 200, status: Optional[str] = None):
    if status is not None and status not in storage.VALID_STATUSES:
        raise HTTPException(400, f"status must be one of {sorted(storage.VALID_STATUSES)}")
    recs = storage.read_alerts(limit=limit, status=status)
    return {"alerts": recs, "count": len(recs)}


@protected.patch("/v1/alerts/{alert_id}")
def update_alert(alert_id: int, update: AlertStatusUpdate):
    if update.status not in storage.VALID_STATUSES or update.status == "pending":
        raise HTTPException(400, "status must be one of: reviewed, escalated, dismissed")
    updated = storage.update_alert_status(alert_id, update.status, update.reviewer)
    if updated is None:
        raise HTTPException(404, f"no alert with id {alert_id}")
    return updated


@protected.post("/v1/consortium/check", response_model=ConsortiumCheckResponse)
def consortium_check(ids: ConsortiumIdentifiers):
    """Pure query — does any OTHER consortium bank already have a flagged
    entry matching these hashed identifiers? Does not write anything."""
    id_hashes = _hash_identifiers(ids)
    if not id_hashes:
        raise HTTPException(400, "provide at least one of pan / mobile_number / device_id")
    matches = hash_ledger.check_hashes(id_hashes, exclude_bank_id=ids.bank_id)
    return ConsortiumCheckResponse(hashes_checked=len(id_hashes), matches=matches,
                                   cross_bank_hit=len(matches) > 0)


@protected.get("/v1/consortium/ledger")
def consortium_ledger():
    """Full hash-only chain — safe to expose to any consortium member.
    Never contains a raw PAN, mobile number, device ID, or name; only
    HMAC digests, risk tiers, and flagging bank IDs."""
    return {"chain": hash_ledger.get_chain(), "ledger_path": str(hash_ledger.LEDGER_PATH)}


@protected.get("/v1/consortium/verify")
def consortium_verify():
    """Tamper-evidence check: recomputes every block's hash and confirms
    the prev_hash chain is intact."""
    return hash_ledger.verify_chain()


app.include_router(protected)
