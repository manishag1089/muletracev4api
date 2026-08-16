"""
MuleTrace / Fraud Shield AI — Feature Engineering (offline training reference)

Not imported by main.py at runtime — the live API reads its feature list
and order from the trained model bundle (model/fraudshield_model.joblib).
This file is kept as the documented, runnable reference for how those
features were built from raw transactions, and as the starting point for
retraining on real data. Running it standalone needs pandas/pyarrow,
which are intentionally NOT in the API's requirements.txt (see
requirements-dev.txt).

Builds the sender-side feature matrix the models train on. Two feature
families, deliberately kept separate so the model can learn both threat paths:

  ACCOUNT-LEVEL AGGREGATES (the "is this account a mule?" signal, Path A) —
    velocity, structuring ratio, fan-out breadth, off-hours ratio, pass-through
    behaviour, binding-reset frequency, night-activity — computed per account
    over its transaction history via vectorised groupby.

  PER-TRANSACTION CONTEXT (the "is this person being coerced right now?"
    signal, Path B) — the behavioral-biometric fields carried on each
    individual transaction: hesitation, session length, paste, scam-call
    timing, first-time high-value payee. These are what a real device SDK
    (BioCatch-style) would emit at authorization time.

The model sees BOTH for every transaction: the account's standing behaviour
AND the live behavioral context of this specific payment. That fusion is the
architecture's core bet.
"""

import numpy as np
import pandas as pd


STRUCT_LOW, STRUCT_HIGH = 9000, 50000   # smurfing band (just under Rs50k radar)


def build_account_features(tx):
    """Vectorised per-account behavioural aggregates (Path A signal)."""
    g = tx.groupby("account_id")
    amt = tx.amount.values

    feats = pd.DataFrame(index=g.size().index)
    feats["n_txns"] = g.size()
    feats["amount_mean"] = g.amount.mean()
    feats["amount_std"] = g.amount.std().fillna(0)
    feats["amount_max"] = g.amount.max()

    # structuring: share of txns landing in the just-under-threshold band
    tx["_struct"] = ((tx.amount >= STRUCT_LOW) & (tx.amount < STRUCT_HIGH)).astype(int)
    feats["structuring_ratio"] = g._struct.mean()

    # off-hours / night activity ratio
    feats["night_ratio"] = g.night_flag.mean()

    # fan-out proxy: share of txns to first-time payees (many new payees = fan-out)
    feats["first_time_ratio"] = g.first_time_payee.mean()

    # paste ratio (VPA pasting — practiced mule behaviour)
    feats["paste_ratio"] = g.paste_flag.mean()

    # binding-reset frequency
    feats["binding_reset_ratio"] = g.binding_reset_recent.mean()

    # session speed: mules transact fast; low mean session = practiced
    feats["session_ms_mean"] = g.session_ms.mean()

    # velocity proxy: txns per account (burst indicator, normalised later)
    feats["txn_volume"] = g.size()

    # hesitation: account's mean — mules low, victims spike only on the event
    feats["hesitation_mean"] = g.hesitation_score.mean()

    # UPI-native standing attributes (constant per account, take first)
    feats["n_vpas"] = g.n_vpas.first()
    feats["sim_age_days"] = g.sim_age_days.first()
    feats["in_hotspot"] = g.in_hotspot.first()

    tx.drop(columns="_struct", inplace=True)
    return feats.reset_index()


def build_txn_features(tx, acc_feats):
    """Merge per-transaction behavioral context with the sender's account-level
    aggregates → the full feature row the interception engine scores."""
    df = tx.merge(acc_feats, on="account_id", how="left", suffixes=("", "_acct"))

    # per-transaction behavioral context (Path B live signals)
    df["amount_vs_acct_mean"] = df.amount / (df["amount_mean"] + 1)   # how atypical is this txn
    df["is_high_value"] = (df.amount >= 50000).astype(int)
    df["flow_push"] = (df.flow == "push").astype(int)
    df["flow_collect"] = (df.flow == "collect_pay").astype(int)

    # ── RAIL FEATURES (UPI + bank rails) ──
    df["rail_upi"] = (df.rail == "UPI").astype(int)
    df["rail_imps"] = (df.rail == "IMPS").astype(int)
    df["rail_neft"] = (df.rail == "NEFT").astype(int)
    df["rail_rtgs"] = (df.rail == "RTGS").astype(int)
    # rail-property flags carried from the simulator (batch-holdable, high-value, instant)
    # already present as columns: is_batch_rail, is_highvalue_rail, is_instant_rail

    return df


def add_account_rail_features(df):
    """Account-level rail behaviour — a sender's mix across rails. A mule
    laundering large sums shifts toward RTGS/NEFT; a coerced victim's one big
    payment is often IMPS/NEFT. Computed per account over its own history."""
    g = df.groupby("account_id")
    bank_ratio = g.apply(lambda x: (x.rail != "UPI").mean(), include_groups=False)
    highval_ratio = g["is_highvalue_rail"].mean()
    df["bank_rail_ratio"] = df.account_id.map(bank_ratio).fillna(0)
    df["highvalue_rail_ratio"] = df.account_id.map(highval_ratio).fillna(0)
    return df


FEATURE_COLS = [
    # account-level (Path A — mule structuring)
    "n_txns", "amount_mean", "amount_std", "amount_max", "structuring_ratio",
    "night_ratio", "first_time_ratio", "paste_ratio", "binding_reset_ratio",
    "session_ms_mean", "txn_volume", "hesitation_mean",
    "n_vpas", "sim_age_days", "in_hotspot",
    # per-transaction (Path B — live coercion context)
    "amount", "hour", "first_time_payee", "session_ms", "paste_flag",
    "hesitation_score", "night_flag", "binding_reset_recent", "scam_call_before",
    "amount_vs_acct_mean", "is_high_value", "flow_push", "flow_collect",
    # rail features (UPI + bank rails: IMPS / NEFT / RTGS)
    "rail_upi", "rail_imps", "rail_neft", "rail_rtgs",
    "is_batch_rail", "is_highvalue_rail", "is_instant_rail",
    "bank_rail_ratio", "highvalue_rail_ratio",
]


if __name__ == "__main__":
    import time
    t0 = time.time()
    print("[1/3] loading transactions")
    tx = pd.read_parquet("data/transactions.parquet")

    print("[2/3] building account-level features")
    acc_feats = build_account_features(tx)
    print(f"      {len(acc_feats):,} accounts, {acc_feats.shape[1]-1} account features")

    print("[3/3] building per-transaction feature matrix")
    df = build_txn_features(tx, acc_feats)
    df = add_account_rail_features(df)
    keep = ["account_id", "role", "mule_subtype", "is_suspicious"] + FEATURE_COLS
    df[keep].to_parquet("data/features.parquet", index=False)
    print(f"      {len(df):,} rows x {len(FEATURE_COLS)} features → data/features.parquet")
    print(f"done in {time.time()-t0:.1f}s")
