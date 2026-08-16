import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest
from fastapi.testclient import TestClient


def _fresh_client(tmp_path, monkeypatch, api_key=None):
    monkeypatch.setenv("MULETRACE_DB_PATH", str(tmp_path / "alerts.db"))
    monkeypatch.setenv("MULETRACE_LEDGER_PATH", str(tmp_path / "consortium_ledger.jsonl"))
    if api_key:
        monkeypatch.setenv("MULETRACE_API_KEY", api_key)
    else:
        monkeypatch.delenv("MULETRACE_API_KEY", raising=False)
    for mod in ("main", "storage", "hash_ledger", "auth"):
        sys.modules.pop(mod, None)
    import main  # noqa: E402  (import must happen after env vars are set)
    return TestClient(main.app)


@pytest.fixture()
def client(tmp_path, monkeypatch):
    """No API key configured — matches the open-by-default reference setup."""
    return _fresh_client(tmp_path, monkeypatch)


@pytest.fixture()
def auth_client(tmp_path, monkeypatch):
    """API key configured to 'test-key-123' — use with the X-API-Key header."""
    return _fresh_client(tmp_path, monkeypatch, api_key="test-key-123")


def base_sender(**over):
    s = {
        "n_txns": 15, "amount_mean": 2000, "amount_std": 500, "amount_max": 5000,
        "structuring_ratio": 0, "night_ratio": 0.05, "first_time_ratio": 0.1,
        "paste_ratio": 0.05, "binding_reset_ratio": 0, "session_ms_mean": 30000,
        "txn_volume": 30000, "hesitation_mean": 0.15, "n_vpas": 1, "sim_age_days": 800,
        "in_hotspot": 0, "amount": 2000, "hour": 14, "first_time_payee": 0,
        "session_ms": 30000, "paste_flag": 0, "hesitation_score": 0.15, "night_flag": 0,
        "binding_reset_recent": 0, "scam_call_before": 0, "amount_vs_acct_mean": 1.0,
        "is_high_value": 0, "flow_push": 1, "flow_collect": 0,
        "rail_upi": 1, "rail_imps": 0, "rail_neft": 0, "rail_rtgs": 0,
        "is_batch_rail": 0, "is_highvalue_rail": 0, "is_instant_rail": 1,
        "bank_rail_ratio": 0, "highvalue_rail_ratio": 0,
    }
    s.update(over)
    return s


def mule_sender(**over):
    s = base_sender(
        n_txns=15, amount_mean=40000, amount_max=49000, structuring_ratio=0.8,
        night_ratio=0.6, paste_ratio=0.6, binding_reset_ratio=0.5, session_ms_mean=9000,
        amount=45000, hour=2, first_time_payee=1, session_ms=8000, night_flag=1,
        binding_reset_recent=1, is_high_value=1,
    )
    s.update(over)
    return s


def victim_sender(**over):
    s = base_sender(
        amount=75000, hour=15, first_time_payee=1, session_ms=160000, paste_flag=1,
        hesitation_score=0.8, scam_call_before=1, amount_vs_acct_mean=9.0, is_high_value=1,
    )
    s.update(over)
    return s
