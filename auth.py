"""
MuleTrace / Fraud Shield AI — API-key authentication
=====================================================

Neither original prototype (MuleTrace-IN v4 or the Fraud Shield AI capstone
API) had any authentication — anyone with the URL could call /v1/decide.
That's fine for a demo, wrong for anything resembling a pilot.

This is deliberately minimal: a single shared-secret header, checked
against one env var. It is enough to stop opportunistic/anonymous callers
and is a real improvement over "nothing" — it is NOT what a production
deployment should run long-term. A real deployment needs per-caller
credentials (one key per bank/integration, so a leaked key can be revoked
without taking down every integration), rotation, and rate limiting —
none of which this implements. See PRODUCTION_READINESS.md.
"""

import os

from fastapi import Header, HTTPException

API_KEY = os.environ.get("MULETRACE_API_KEY")


async def require_api_key(x_api_key: str = Header(default=None)):
    """FastAPI dependency. If MULETRACE_API_KEY is unset, every request is
    allowed through (with a startup warning printed in main.py) — this
    keeps local development and quick demos frictionless. Set the env var
    before exposing this API anywhere it could be reached by someone
    other than you."""
    if API_KEY is None:
        return
    if x_api_key != API_KEY:
        raise HTTPException(401, "missing or invalid X-API-Key header")
