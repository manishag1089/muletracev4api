# Deploying the dashboard to Streamlit Community Cloud (free)

This is the visual "Analyst Console" — Overview, Alert Queue, Threat
Analysis, Model Performance — that reads live flagged decisions from the
API you already deployed to Render, plus a static synthetic sample for
the charts that don't depend on live data. The app lives at
`dashboard/streamlit_app.py` in this same repo, so there's no separate
repo to create this time (unlike the Render walkthrough).

**What the free tier gives you:** a public HTTPS `streamlit.app` URL, no
credit card. **What it costs you:** the app sleeps after a period of no
traffic and takes a short moment to wake on the next visit — same
sleep/wake trade-off as the Render free tier.

## Step 1 — Push this repo's latest changes to GitHub (already done)
The dashboard code lives in `dashboard/` in `muletracev4api`. Streamlit
Cloud deploys straight from a GitHub repo + branch + file path, so as
long as this branch is pushed (it is), there's nothing to upload
manually.

## Step 2 — Create the Streamlit Cloud app (3 min)
1. Go to **share.streamlit.io** → sign in with GitHub (fastest, no extra
   account to create) — **no credit card requested**
2. **Create app** → **Deploy a public app from GitHub**
3. Fill in:
   - **Repository**: `manishag1089/muletracev4api`
   - **Branch**: `claude/mule-account-interception-14cxwm` (or `main`,
     once this branch is merged)
   - **Main file path**: `dashboard/streamlit_app.py`
4. Streamlit Cloud auto-detects `dashboard/requirements.txt` (it looks in
   the same folder as the main file first) — no extra configuration
   needed.
5. Click **Deploy**

## Step 3 — Wait for the build (2-5 min)
Streamlit streams the build log live — installing `streamlit`, `pandas`,
`plotly`, `pyarrow`. When it's done, your dashboard opens automatically at:
```
https://<something>.streamlit.app
```
(the exact name depends on what's available — Streamlit assigns it, or
lets you pick one in Advanced settings before deploying)

## Step 4 — Point it at your live API
The **Alert Queue → 🔴 Live API Feed** tab is pre-filled with
`https://muletracev4api-2.onrender.com` (this repo's `DEFAULT_API_URL`).
If that's still your Render URL, the live feed should populate
immediately with whatever's been flagged so far.

If you set `MULETRACE_API_KEY` on the Render side (recommended — see
`RENDER_DEPLOY.md`), paste the same key into the **API key** field next
to it. Without it you'll see a clear `401 unauthorized` message rather
than a silent failure.

## Step 5 — Generate something to look at
The live feed only shows transactions that have actually been scored.
From your machine (or `/docs` on the Render URL), POST a couple of the
demo scenarios from `END_TO_END_DEMO.md` (clean / mule / victim) to
`https://muletracev4api-2.onrender.com/v1/decide`, then click **🔄
Refresh feed** on the dashboard.

## Honest limits of this setup
- **The dashboard is publicly reachable at its `streamlit.app` URL** —
  Community Cloud's free tier doesn't support private apps. It doesn't
  expose your API key (it's typed into a password-style field client-side
  and only sent to the API you point it at), but anyone with the
  dashboard's link can see whatever the Live API Feed tab shows if they
  also know or guess your API's URL and key. Fine for a pilot demo you're
  sharing intentionally; not for anything with real customer data.
- **Ephemeral, shared free tier.** Like Render, the app spins down when
  idle and takes a moment to wake — warm it up (open the link) a few
  minutes before showing it to anyone.
- **The Overview / Threat Analysis / Model Performance pages are static.**
  They read `dashboard/data/summary.json`, `feature_importance.json`,
  and `scored_sample.parquet` — the same synthetic, RBI-calibrated sample
  described throughout this repo's docs. Only the **Alert Queue → Live
  API Feed** tab reflects real-time activity from your deployed API.
- **One shared API key field, no per-viewer accounts.** Same caveat as
  the API itself (`RENDER_DEPLOY.md`, `PRODUCTION_READINESS.md` item 5) —
  this is a pilot/demo setup, not a multi-analyst production console.
