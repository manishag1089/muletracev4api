"""
Fraud Shield AI — Analyst Console
Sender-side multi-rail fraud interception dashboard.

The "Alert Queue -> Live API Feed" tab reads from a running instance of
this repo's main.py (POST /v1/decide flags a transaction, GET /v1/alerts
serves the queue). Everything else on this page (Overview, the Batch
Model Alerts tab, Threat Analysis, Model Performance) reads from the
static synthetic sample bundled in data/ -- it does not depend on the
live API being reachable.
"""
import json
import os
import urllib.error
import urllib.request

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

st.set_page_config(page_title="Fraud Shield AI", page_icon="🛡️", layout="wide")

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")

# Change this if you deploy the API somewhere else -- it's just the
# pre-filled default for the "API base URL" field below, not a hardcoded
# dependency.
DEFAULT_API_URL = os.environ.get(
    "FRAUDSHIELD_API_URL", "https://muletracev4api-2.onrender.com"
)

# ── styling ──
st.markdown("""<style>
  .main{background:#F7F5EE}
  .page-title{font-family:Cambria,serif;font-size:30px;font-weight:700;color:#0C1220;margin-bottom:2px}
  .page-sub{font-size:14px;color:#6B6A5E;margin-bottom:18px}
  .risk-card{background:#fff;border:1px solid #DED8C8;border-radius:7px;padding:12px 16px;margin-bottom:8px}
  .badge{display:inline-block;font-family:'Courier New',monospace;font-size:10px;padding:2px 7px;border-radius:3px;color:#fff}
  .badge-red{background:#C8372D}.badge-amber{background:#B97A1F}.badge-blue{background:#123B63}.badge-green{background:#1E7A5A}
  [data-testid="stMetricValue"]{font-family:'Courier New',monospace}
</style>""", unsafe_allow_html=True)


@st.cache_data(show_spinner=False)
def load_data():
    df = pd.read_parquet(os.path.join(DATA, "scored_sample.parquet"))
    summary = json.load(open(os.path.join(DATA, "summary.json")))
    return df, summary


def load_live_alerts_from_api(base_url, api_key=None):
    """GET /v1/alerts on a running instance of this repo's API. Sends
    X-API-Key when one is supplied -- required once MULETRACE_API_KEY is
    set on the deployed API (see PRODUCTION_READINESS.md item 5); omit it
    for a local/open instance."""
    req = urllib.request.Request(f"{base_url.rstrip('/')}/v1/alerts?limit=200")
    if api_key:
        req.add_header("X-API-Key", api_key)
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            return json.loads(r.read()).get("alerts", []), None
    except urllib.error.HTTPError as e:
        if e.code == 401:
            return [], "401 unauthorized -- this API requires an API key. Enter it below."
        return [], f"HTTP {e.code} from {base_url}"
    except urllib.error.URLError as e:
        return [], f"could not reach {base_url} ({e.reason})"
    except Exception as e:
        return [], f"error: {e}"


df, summary = load_data()
m = summary["metrics"]; im = summary["interception"]

with st.sidebar:
    st.markdown("## 🛡️ Fraud Shield AI")
    st.caption("Sender-side multi-rail fraud interception")
    page = st.radio("", ["Overview", "Alert Queue", "Threat Analysis", "Model Performance"])
    st.markdown("---")
    st.caption("All data synthetic · IIM Calcutta capstone")


# ══ OVERVIEW ══
if page == "Overview":
    st.markdown("<div class='page-title'>Overview</div>"
                "<div class='page-sub'>Sender-side, dual-path — one model stops the mule and protects the victim</div>",
                unsafe_allow_html=True)
    c = st.columns(4)
    c[0].metric("Suspicious value caught", f"{im['suspicious_value_caught_pct']}%")
    c[1].metric("Benign friction", f"{im['benign_friction_pct']}%")
    c[2].metric("Victims protected", f"{im['by_threat_path']['victims_protected_not_blocked']:,}")
    c[3].metric("Decision latency", f"{im['latency_us_per_decision']}µs")

    st.markdown("### Decision mix (2.14M transaction replay)")
    mix = im["decision_mix"]
    fig = go.Figure(go.Bar(
        x=list(mix.values()), y=list(mix.keys()), orientation="h",
        marker_color=["#1E7A5A", "#123B63", "#B97A1F", "#C8372D"],
        text=[f"{v:,}" for v in mix.values()], textposition="outside"))
    fig.update_layout(height=260, margin=dict(l=10, r=40, t=10, b=10),
                      paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                      xaxis_type="log", font=dict(size=13))
    st.plotly_chart(fig, use_container_width=True)

    a, b = st.columns(2)
    with a:
        st.markdown("#### Path A — mule-sender")
        st.markdown("A criminal laundering money outward. Response: **INTERCEPT**.")
        st.metric("Mule-path recall", f"{m['dual_path_recall']['mule_sender_recall']}")
    with b:
        st.markdown("#### Path B — victim-sender")
        st.markdown("A coerced victim (APP scam). Response: **STEP_UP + protect**, never block.")
        st.metric("Victim-path recall", f"{m['dual_path_recall']['victim_sender_recall']}")

    if "by_rail" in im:
        st.markdown("### Interception across rails (UPI + bank rails)")
        rails = list(im["by_rail"].keys())
        caught = [im["by_rail"][r]["suspicious_caught_pct"] for r in rails]
        fig2 = go.Figure(go.Bar(x=rails, y=caught,
            marker_color=["#1E7A5A", "#2E5C8A", "#B97A1F", "#C8372D"],
            text=[f"{c}%" for c in caught], textposition="outside"))
        fig2.update_layout(height=260, margin=dict(l=10, r=10, t=10, b=10),
                           yaxis_range=[90, 101], yaxis_title="suspicious value caught %",
                           paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", font=dict(size=13))
        st.plotly_chart(fig2, use_container_width=True)
        cols = st.columns(len(rails))
        for i, r in enumerate(rails):
            cols[i].metric(f"{r}", f"{im['by_rail'][r]['suspicious_caught_pct']}%",
                          f"{im['by_rail'][r]['transactions']:,} txns")


# ══ ALERT QUEUE ══
elif page == "Alert Queue":
    st.markdown("<div class='page-title'>Alert Queue</div>"
                "<div class='page-sub'>Batch model alerts · plus a live feed from the interception API</div>",
                unsafe_allow_html=True)
    tab_batch, tab_live = st.tabs(["📊 Batch Model Alerts", "🔴 Live API Feed"])

    with tab_batch:
        alerts = df[df.risk >= 0.30].sort_values("risk", ascending=False)
        st.caption(f"{len(alerts):,} accounts above the flag threshold")
        thr = st.select_slider("Threat filter", ["all", "mule_structuring", "victim_coercion"], "all")
        show = alerts if thr == "all" else alerts[alerts.threat == thr]
        for _, r in show.head(40).iterrows():
            col = "#C8372D" if r.risk >= .85 else "#B97A1F" if r.risk >= .55 else "#123B63"
            badge = "badge-red" if r.threat == "mule_structuring" else "badge-blue"
            tlabel = "MULE" if r.threat == "mule_structuring" else "VICTIM"
            st.markdown(f"""<div class='risk-card' style='border-left:3px solid {col}'>
              <div style='display:flex;align-items:center;gap:12px'>
                <div style='font-family:Courier New;font-size:19px;font-weight:700;color:{col};min-width:52px'>{r.risk:.2f}</div>
                <div style='flex:1'><div style='font-family:Courier New;font-size:13px;font-weight:700'>{r.account_id}
                &nbsp;<span class='badge {badge}'>{tlabel}</span></div>
                <div style='font-size:12px;color:#6B6A5E'>₹{r.amount:,.0f} · {r.rail} · hour {int(r.hour)} ·
                {"first-time payee · " if r.first_time_payee else ""}{"scam-call · " if r.scam_call_before else ""}hesitation {r.hesitation_score:.2f}</div></div>
              </div></div>""", unsafe_allow_html=True)

    with tab_live:
        st.markdown("<div style='font-size:12.5px;color:#6B6A5E;margin-bottom:12px'>"
                    "Live decisions from the running MuleTrace / Fraud Shield AI API. "
                    "Path: score → decide → flag → here.</div>",
                    unsafe_allow_html=True)
        col_url, col_key = st.columns([3, 2])
        with col_url:
            api_url = st.text_input("API base URL", value=DEFAULT_API_URL,
                                    help="Your deployed Render URL, e.g. https://muletracev4api-2.onrender.com")
        with col_key:
            api_key = st.text_input("API key (if set)", value="", type="password",
                                    help="Only needed if MULETRACE_API_KEY is configured on the API. "
                                         "Leave blank for a local/open instance.")
        live, err = load_live_alerts_from_api(api_url, api_key or None)
        if err:
            st.info(f"No live feed yet — {err}\n\nStart the API and POST a few /v1/decide calls to populate this.")
        elif not live:
            st.info("API reachable but no flagged decisions logged yet.")
        else:
            st.caption(f"{len(live)} live alerts")
            DC = {"INTERCEPT": "#C8372D", "STEP_UP": "#B97A1F", "FLAG": "#123B63", "ALLOW": "#6B6A5E"}
            for a in live[:40]:
                d = a.get("decision", "ALLOW"); col = DC.get(d, "#6B6A5E")
                prot = "&nbsp;<span class='badge badge-green'>VICTIM PROTECTED</span>" if a.get("protect_victim") else ""
                status = a.get("status", "pending")
                status_badge = "" if status == "pending" else f"&nbsp;<span class='badge badge-blue'>{status.upper()}</span>"
                st.markdown(f"""<div class='risk-card' style='border-left:3px solid {col}'>
                  <div style='display:flex;align-items:center;gap:12px'>
                    <div style='font-family:Courier New;font-size:14px;font-weight:700;color:{col};min-width:82px'>{d}</div>
                    <div style='flex:1'><div style='font-family:Courier New;font-size:13px;font-weight:700'>{a.get('txn_id','')} {prot}{status_badge}</div>
                    <div style='font-size:12px;color:#6B6A5E'>₹{a.get('amount',0):,.0f} · {a.get('threat_type','')} ·
                    risk {a.get('risk_score',0):.2f} · {a.get('logged_at','')[:19].replace('T',' ')} UTC</div>
                    <div style='font-size:11.5px;color:#8A8676;margin-top:2px'>{a.get('reason','')}</div></div>
                  </div></div>""", unsafe_allow_html=True)
            st.button("🔄 Refresh feed")


# ══ THREAT ANALYSIS ══
elif page == "Threat Analysis":
    st.markdown("<div class='page-title'>Threat Analysis</div>"
                "<div class='page-sub'>Mule-structuring vs victim-coercion — the two-axis view</div>",
                unsafe_allow_html=True)
    susp = df[df.is_suspicious == 1]
    a, b = st.columns(2)
    with a:
        st.markdown("#### Caught fraud by threat type")
        counts = susp.threat.value_counts()
        fig = go.Figure(go.Pie(labels=counts.index, values=counts.values, hole=.5,
                               marker_colors=["#C8372D", "#123B63"]))
        fig.update_layout(height=300, margin=dict(t=10, b=10), paper_bgcolor="rgba(0,0,0,0)")
        st.plotly_chart(fig, use_container_width=True)
    with b:
        st.markdown("#### Hesitation: mule vs victim")
        mule_h = susp[susp.threat == "mule_structuring"].hesitation_score
        vic_h = susp[susp.threat == "victim_coercion"].hesitation_score
        fig = go.Figure()
        fig.add_trace(go.Histogram(x=mule_h, name="mule", marker_color="#C8372D", opacity=.7, nbinsx=25))
        fig.add_trace(go.Histogram(x=vic_h, name="victim", marker_color="#123B63", opacity=.7, nbinsx=25))
        fig.update_layout(height=300, barmode="overlay", margin=dict(t=10, b=10),
                          paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
        st.plotly_chart(fig, use_container_width=True)
    st.markdown("The victim distribution skews to **high hesitation** (distress under coercion); "
                "the mule distribution skews **low** (practised, confident). That separation is what "
                "the attribution head learns.")


# ══ MODEL PERFORMANCE ══
else:
    st.markdown("<div class='page-title'>Model Performance</div>"
                "<div class='page-sub'>Held-out test · all figures synthetic upper bounds</div>",
                unsafe_allow_html=True)
    r = m["risk_model_calibrated"]
    c = st.columns(3)
    c[0].metric("AUC-ROC", r["auc_roc"])
    c[1].metric("Precision @0.5", r["precision_at_0.5"])
    c[2].metric("Recall @0.5", r["recall_at_0.5"])
    c = st.columns(3)
    c[0].metric("Precision @ real prevalence", r["precision_at_real_prevalence_0.3pct"], help="0.3% prior — the honest deployment number")
    c[1].metric("Mule-path recall", m["dual_path_recall"]["mule_sender_recall"])
    c[2].metric("Victim-path recall", m["dual_path_recall"]["victim_sender_recall"])
    st.info("The victim path scores lower than the mule path — this is expected and honest. "
            "A coerced victim's transaction overlaps ordinary high-value first-time payments far "
            "more than a structuring mule does, so it is a genuinely harder signal.")
    st.markdown("### Feature importance")
    try:
        fi = json.load(open(os.path.join(DATA, "feature_importance.json")))
    except Exception:
        fi = None
    if fi is None:
        st.caption("(feature_importance.json not bundled — see the model package)")
    else:
        fi_sorted = sorted(fi, key=lambda x: x["importance"])
        fig = go.Figure(go.Bar(
            x=[f["importance"] for f in fi_sorted],
            y=[f["feature"] for f in fi_sorted],
            orientation="h", marker_color="#123B63",
            text=[f"{f['importance']:.3f}" for f in fi_sorted], textposition="outside"))
        fig.update_layout(height=max(300, 24 * len(fi_sorted)),
                          margin=dict(l=10, r=40, t=10, b=10),
                          paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                          font=dict(size=12), xaxis_title="relative importance")
        st.plotly_chart(fig, use_container_width=True)
