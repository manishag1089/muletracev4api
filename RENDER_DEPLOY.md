# Deploying this API to Render (free tier, no credit card)

Render is the pick for this project because its free tier genuinely
requires no credit card, it builds directly from a Dockerfile (this repo
already has one, tuned for it), and the deploy flow is the same
"push to GitHub, connect it, click deploy" pattern you've already used
for the Streamlit app — nothing new to learn.

**What the free tier gives you:** 512 MB RAM, a public HTTPS `onrender.com`
URL, and 750 free instance-hours/month. **What it costs you:** the
service spins down after 15 minutes of no traffic and takes ~30-60
seconds to wake on the next request — the same sleep/wake behavior your
Streamlit app already has, so this will feel familiar.

## Step 1 — Push this folder to a new GitHub repo (3 min)
1. github.com → **New repository** → name it `muletrace-api` → **Public**
   (Render's free tier can deploy private repos too, but public is simplest)
   → **Create repository**
2. **Add file → Upload files** → drag in everything from this repo:
   `main.py`, `auth.py`, `storage.py`, `hash_ledger.py`, `features.py`,
   `requirements.txt`, `Dockerfile`, `README.md`, and the whole `model/`
   folder (drag the folder itself so it uploads as `model/...`, same
   trick as the Streamlit `data/` folder before) → Commit

## Step 2 — Create the Render service (5 min)
1. Go to **render.com** → **Get Started** → sign up (GitHub sign-in is
   fastest) — **no credit card requested**
2. Dashboard → **New** → **Web Service**
3. **Connect a repository** → authorize Render on GitHub if prompted →
   select `muletrace-api`
4. Render auto-detects the `Dockerfile` and shows "Docker" as the
   environment — leave it
5. Name: `muletrace-api` (this becomes part of your URL)
6. Instance type: **Free**
7. Click **Deploy Web Service**

## Step 3 — Wait for the build (2-4 min)
Render streams the build log live. First build installs FastAPI, XGBoost,
and scikit-learn — slower than a pure-Python build, but well within the
free tier's limits (see the troubleshooting note below if this step
fails). When it says **"Live"**, your API is at:
```
https://muletrace-api.onrender.com
```
(or whatever name you chose, if `muletrace-api` was already taken globally)

## Step 4 — Verify
```bash
curl https://muletrace-api.onrender.com/health
```
Expect: `{"status":"ok","model_version":"2.0.0","features_loaded":37,"model":"MuleTrace / Fraud Shield AI (sender-side, multi-rail, dual-path)"}`

Before sending any real-looking data, set `MULETRACE_API_KEY` in Render's
**Environment** tab and re-deploy — every endpoint except `/health` will
then require a matching `X-API-Key` header (see the Authentication note
below).

First call after any idle period takes ~30-60s (cold start) — that's
normal, not a failure. Interactive API docs are auto-generated at
`https://muletrace-api.onrender.com/docs`.

## Step 5 — Point the dashboard at it
In your Streamlit app → **Alert Queue → 🔴 Live API Feed** tab → set
**Source** to "HTTP — GET /v1/alerts" → paste your Render URL into
**API base URL**. POST a few `/v1/decide` calls (via `curl`, Postman, or
the `/docs` page's "Try it out" button) and refresh the feed.

## Troubleshooting: "pip install -r requirements.txt" fails during the build

If Render's build log ends with something like:
```
error: failed to solve: process "/bin/sh -c pip install --no-cache-dir -r requirements.txt" did not complete successfully: exit code: 1
```
this is almost always **not** a bug in this code — it's the official
`xgboost` package on PyPI being unexpectedly huge. Its "universal" wheel
bundles NVIDIA GPU (CUDA/NCCL) support that a CPU-only deployment like
this never uses: recent versions (2.1 and up) pull in a separate
`nvidia-nccl-cu12`/`cu13` package that alone is **~340 MB**, on top of the
already 100–300 MB xgboost wheel itself. On Render's free-tier build
environment, that combined download/unpack routinely blows past the
available disk or memory and pip exits with code 1 — with no clearer
error than the one above.

**The fix (already applied in `requirements.txt`):** install
[`xgboost-cpu`](https://pypi.org/project/xgboost-cpu/) instead of
`xgboost`. It's the official CPU-only build from the same project — same
`import xgboost`, same API, fully compatible with the trained model
bundle here (verified against the full test suite) — but its wheel is
**~6 MB** instead of hundreds. If you ever see this failure again after
editing `requirements.txt`, check first whether something reintroduced a
plain `xgboost` dependency instead of `xgboost-cpu`.

## Honest limits of the free tier for this project
- **Disk is ephemeral.** `data/alerts.db` (SQLite) and
  `data/consortium_ledger.jsonl` are wiped every time the service spins
  down and restarts after 15 minutes idle. Fine for a live demo in one
  sitting; not a permanent audit log. A real deployment needs a
  client-server database (Postgres) — see `PRODUCTION_READINESS.md` item 4
  and 8. Render's managed Postgres is a few clicks away, ~$7/mo after its
  own 30-day free trial.
- **Authentication is a single shared key, not per-caller credentials.**
  Set `MULETRACE_API_KEY` (see Step 4) so the URL alone isn't enough to
  call `/v1/decide` — but every caller shares one key, so revoking access
  for one integration means rotating the key for everyone. Fine for a
  demo or a single design-partner pilot; not for multiple banks sharing
  one deployment. See `PRODUCTION_READINESS.md` item 5.
- **750 free hours/month, shared across everything in your Render
  workspace.** A demo used for a few hours around your presentation
  won't come close to the cap.
- **Warm it up before presenting** — same advice as your Streamlit app:
  hit `/health` a few minutes before the jury sees it, so the cold-start
  wait doesn't happen live.
