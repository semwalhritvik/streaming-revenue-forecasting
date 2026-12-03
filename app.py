import os
import time

import pandas as pd
import plotly.graph_objects as go
import snowflake.connector
import streamlit as st
from dotenv import load_dotenv
from pyairtable import Api

load_dotenv()
st.set_page_config(page_title="Streaming Revenue Forecasting", layout="wide")

REGIONS = ["United States", "United Kingdom", "Germany", "Brazil", "Mexico", "Global"]
MODELS = ["prophet", "seasonal_naive_4w", "seasonal_naive_1w"]
CONTEXT_DAYS = 140


def cfg(key, default=None):
    """.env / environment first, then st.secrets (Streamlit Community Cloud)."""
    if os.environ.get(key):
        return os.environ[key]
    try:
        return st.secrets[key]
    except Exception:
        return default


# ---------------------------------------------------------------- data layer
@st.cache_resource
def get_connection():
    kwargs = dict(
        account=cfg("SNOWFLAKE_ACCOUNT"),
        user=cfg("SNOWFLAKE_USER"),
        password=cfg("SNOWFLAKE_PASSWORD"),
        warehouse=cfg("SNOWFLAKE_WAREHOUSE"),
        database="STREAMING_DB",
        client_session_keep_alive=True,
    )
    if cfg("SNOWFLAKE_ROLE"):
        kwargs["role"] = cfg("SNOWFLAKE_ROLE")
    return snowflake.connector.connect(**kwargs)


def run_query(sql: str) -> pd.DataFrame:
    cur = get_connection().cursor()
    try:
        cur.execute(sql)
        df = cur.fetch_pandas_all()
    finally:
        cur.close()
    df.columns = [c.lower() for c in df.columns]
    return df


@st.cache_data(ttl=300)
def load_actuals():
    t0 = time.perf_counter()
    df = run_query(f"""
        SELECT CHART_DATE, REGION, TOTAL_STREAMS
        FROM STREAMING_DB.ANALYTICS.FCT_DAILY_STREAMS
        QUALIFY CHART_DATE > MAX(CHART_DATE) OVER (PARTITION BY REGION) - {CONTEXT_DAYS}
    """)
    df["chart_date"] = pd.to_datetime(df["chart_date"])
    df["total_streams"] = df["total_streams"].astype(float)
    return df, time.perf_counter() - t0


@st.cache_data(ttl=300)
def load_forecast():
    t0 = time.perf_counter()
    df = run_query("SELECT * FROM STREAMING_DB.ANALYTICS.FCT_FORECAST")
    df["forecast_date"] = pd.to_datetime(df["forecast_date"])
    for c in ["predicted_streams", "yhat_lower", "yhat_upper"]:
        df[c] = df[c].astype(float)
    return df, time.perf_counter() - t0


@st.cache_data(ttl=300)  # cleared by the refresh button
def load_assumptions():
    t0 = time.perf_counter()
    table = Api(cfg("AIRTABLE_PAT")).table(cfg("AIRTABLE_BASE_ID"), cfg("AIRTABLE_TABLE_NAME"))
    df = pd.DataFrame([r["fields"] for r in table.all()])
    df.columns = [c.lower() for c in df.columns]
    for c in ["rate_per_stream", "alert_threshold_pct", "scenario_multiplier"]:
        df[c] = pd.to_numeric(df[c])
    return df, time.perf_counter() - t0


# ------------------------------------------------------------------- sidebar
st.sidebar.title("Controls")
region = st.sidebar.selectbox("Region", REGIONS, index=0)
model = st.sidebar.selectbox("Model", MODELS, index=0)
if st.sidebar.button("Refresh Airtable Assumptions"):
    st.cache_data.clear()
    st.rerun()

try:
    actuals_all, t_act = load_actuals()
    forecast_all, t_fc = load_forecast()
    assumptions, t_air = load_assumptions()
except Exception as e:
    st.error(f"Data load failed: {e}")
    st.stop()

row = assumptions[assumptions["region"] == region]
if row.empty:
    st.error(f"No Airtable assumptions row for region '{region}'.")
    st.stop()
rate = float(row.iloc[0]["rate_per_stream"])
thr = float(row.iloc[0]["alert_threshold_pct"])
mult = float(row.iloc[0]["scenario_multiplier"])

refresh_latency = t_air + t_act + t_fc
st.sidebar.divider()
st.sidebar.subheader(f"Assumptions: {region}")
st.sidebar.metric("Rate / Stream", f"${rate:.4f}")
st.sidebar.metric("Alert Threshold", f"{thr:.1%}")
st.sidebar.metric("Scenario Multiplier", f"{mult:.2f}x")
st.sidebar.caption(f"Refreshed in {refresh_latency:.2f}s "
                   f"(Airtable {t_air:.2f}s · Snowflake {t_act + t_fc:.2f}s)")

# ----------------------------------------------------------------- data prep
act = actuals_all[actuals_all["region"] == region].sort_values("chart_date")
fc = forecast_all[(forecast_all["region"] == region)]
hold = fc[(fc["model_name"] == model) & fc["is_holdout"]].sort_values("forecast_date")
# Future forecasts only exist for Prophet.
fut = fc[(fc["model_name"] == "prophet") & ~fc["is_holdout"]].sort_values("forecast_date")

cutoff = hold["forecast_date"].min() - pd.Timedelta(days=1)

# Inner join on days where actuals exist, so missing calendar days are not zero-stream misses.
j = hold.merge(act, left_on="forecast_date", right_on="chart_date", how="inner")
j["actual_rev"] = j["total_streams"] * rate
j["fcst_rev"] = j["predicted_streams"] * rate * mult
j["week_start"] = j["forecast_date"] - pd.to_timedelta(j["forecast_date"].dt.day_of_week, unit="D")

weekly = (j.groupby("week_start")
            .agg(days_reported=("total_streams", "count"),
                 actual_streams=("total_streams", "sum"),
                 forecast_streams=("predicted_streams", "sum"),
                 actual_rev=("actual_rev", "sum"),
                 fcst_rev=("fcst_rev", "sum"))
            .reset_index())
weekly["var_usd"] = weekly["actual_rev"] - weekly["fcst_rev"]
weekly["var_pct"] = weekly["var_usd"] / weekly["fcst_rev"].where(weekly["fcst_rev"] != 0)
weekly["breach"] = weekly["var_pct"].abs() > thr

tot_actual, tot_fcst = j["actual_rev"].sum(), j["fcst_rev"].sum()
tot_var = tot_actual - tot_fcst
tot_var_pct = tot_var / tot_fcst if tot_fcst else float("nan")

# -------------------------------------------------------------------- header
st.title("Streaming Revenue Forecasting & Variance Analysis")
banner = f"**{region}** · model `{model}` · rate **${rate:.4f}/stream** · scenario multiplier **{mult:.2f}x**"
if mult != 1.0:
    st.markdown(
        '<div style="background-color:#451a1a;color:#fca5a5;padding:0.75rem 1rem;'
        'border-radius:0.5rem;">'
        f"<strong>Scenario shock active:</strong> forecast scaled by {mult:.2f}x. "
        f"<strong>{region}</strong> &middot; model <code>{model}</code> &middot; "
        f"rate <strong>${rate:.4f}/stream</strong> &middot; "
        f"scenario multiplier <strong>{mult:.2f}x</strong></div>",
        unsafe_allow_html=True)
else:
    st.info(f"Baseline scenario (no shock). {banner}")

c1, c2, c3, c4 = st.columns(4)
c1.metric("Actual Revenue (8-wk holdout)", f"${tot_actual:,.0f}")
c2.metric("Scenario Forecast Revenue", f"${tot_fcst:,.0f}")
c3.metric("Net Revenue Variance", f"${tot_var:,.0f}", f"{tot_var_pct:+.1%}")
c4.metric("Threshold Breaches", f"{int(weekly['breach'].sum())} / {len(weekly)} weeks",
          help=f"Weeks where |variance %| > {thr:.1%}")

# --------------------------------------------------------------------- chart
st.subheader("Daily Revenue: Actual vs. Forecast & 28-Day Projection")
fig = go.Figure()


def band(df, color):
    if df["yhat_upper"].notna().any():
        x = pd.concat([df["forecast_date"], df["forecast_date"][::-1]])
        y = pd.concat([df["yhat_upper"] * rate * mult, (df["yhat_lower"] * rate * mult)[::-1]])
        fig.add_trace(go.Scatter(x=x, y=y, fill="toself", fillcolor=color, line=dict(width=0),
                                 hoverinfo="skip", name="Confidence band", showlegend=False))


band(hold, "rgba(255,127,14,0.18)")
band(fut, "rgba(44,160,44,0.18)")
fig.add_trace(go.Scatter(x=act["chart_date"], y=act["total_streams"] * rate, name="Actual",
                         mode="lines", line=dict(color="#1f77b4", width=2.5)))
fig.add_trace(go.Scatter(x=hold["forecast_date"], y=hold["predicted_streams"] * rate * mult,
                         name=f"Holdout forecast ({model})", mode="lines",
                         line=dict(color="#ff7f0e", width=2, dash="dash")))
fig.add_trace(go.Scatter(x=fut["forecast_date"], y=fut["predicted_streams"] * rate * mult,
                         name="28-day projection (prophet)", mode="lines",
                         line=dict(color="#2ca02c", width=2, dash="dot")))
fig.add_shape(type="line", x0=cutoff, x1=cutoff, y0=0, y1=1, yref="paper",
              line=dict(color="gray", width=1.5, dash="longdash"))
fig.add_annotation(x=cutoff, y=1, yref="paper", text="Holdout cutoff", showarrow=False,
                   xanchor="left", yanchor="bottom", font=dict(color="gray"))
fig.update_layout(height=450, margin=dict(l=10, r=10, t=30, b=10), hovermode="x unified",
                  yaxis=dict(title="Daily revenue ($)", tickprefix="$", rangemode="tozero"),
                  legend=dict(orientation="h", y=-0.15))
st.plotly_chart(fig, width='stretch')
if model != "prophet":
    st.caption("Forward projection is only produced by Prophet, so it is shown regardless of model.")

# --------------------------------------------------------------------- table
st.subheader("Weekly Variance & Alerts (Holdout Window)")
tbl = pd.DataFrame({
    "Week Start": weekly["week_start"].dt.strftime("%Y-%m-%d"),
    "Days Reported": weekly["days_reported"],
    "Actual Streams": weekly["actual_streams"],
    "Forecast Streams": weekly["forecast_streams"],
    "Actual Revenue ($)": weekly["actual_rev"],
    "Scenario Forecast Revenue ($)": weekly["fcst_rev"],
    "Revenue Variance ($)": weekly["var_usd"],
    "Variance (%)": weekly["var_pct"] * 100,
    "Status": weekly["breach"].map({True: "BREACH", False: "OK"}),
})
BREACH_STYLE = "background-color: #451a1a; color: #fca5a5;"
OK_STYLE = "background-color: #143321; color: #86efac;"


def style_row(r):
    if r["Status"] == "BREACH":
        return [BREACH_STYLE] * len(r)
    return [OK_STYLE if c == "Status" else "" for c in r.index]


styled = (tbl.style
          .apply(style_row, axis=1)
          .format({"Actual Streams": "{:,.0f}", "Forecast Streams": "{:,.0f}",
                   "Actual Revenue ($)": "${:,.0f}", "Scenario Forecast Revenue ($)": "${:,.0f}",
                   "Revenue Variance ($)": "${:+,.0f}", "Variance (%)": "{:+.1f}%"}))
st.dataframe(styled, width='stretch', hide_index=True)
st.caption("Weeks start Monday. Only days with reported actuals are summed on both sides.")

# ------------------------------------------------------------------ backtest
with st.expander("Model Backtest Benchmarks (All Regions)"):
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "docs", "backtest_results.md")
    if os.path.exists(path):
        st.markdown(open(path).read())
    else:
        st.info("docs/backtest_results.md not found. Run scripts/04_forecast_backtest.py.")
