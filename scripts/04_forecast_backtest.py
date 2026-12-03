import logging
import warnings

import numpy as np
import pandas as pd
from prophet import Prophet
from snowflake.connector.pandas_tools import write_pandas

from _sf import connect

warnings.filterwarnings("ignore")
logging.getLogger("prophet").setLevel(logging.ERROR)
logging.getLogger("cmdstanpy").setLevel(logging.ERROR)

HOLDOUT_DAYS = 56
FUTURE_DAYS = 28
COUNTRY = {"United States": "US", "United Kingdom": "GB", "Germany": "DE",
           "Brazil": "BR", "Mexico": "MX"}

conn = connect(database="STREAMING_DB")
cur = conn.cursor()
cur.execute("SELECT CHART_DATE, REGION, TOTAL_STREAMS FROM ANALYTICS.FCT_DAILY_STREAMS")
raw = cur.fetch_pandas_all()
raw.columns = [c.lower() for c in raw.columns]
raw["chart_date"] = pd.to_datetime(raw["chart_date"])
raw["total_streams"] = raw["total_streams"].astype(float)


def seasonal_naive(train, test_dates, k):
    """Per weekday: mean of last k observed non-null train values (k=1 -> last value)."""
    obs = train.dropna()
    by_dow = {d: obs[obs.index.dayofweek == d].tail(k).mean() for d in range(7)}
    return pd.Series([by_dow[d.dayofweek] for d in test_dates], index=test_dates)


def fit_prophet(train, region, dates):
    m = Prophet(weekly_seasonality=True, yearly_seasonality=True, daily_seasonality=False)
    if region in COUNTRY:
        m.add_country_holidays(country_name=COUNTRY[region])
    df = train.dropna().rename_axis("ds").reset_index(name="y")
    m.fit(df)
    fc = m.predict(pd.DataFrame({"ds": dates}))
    return fc.set_index("ds")[["yhat", "yhat_lower", "yhat_upper"]]


def mape(y, p):
    mask = y.notna() & (y != 0)
    return float(np.mean(np.abs((y[mask] - p[mask]) / y[mask])) * 100), float(y[mask].sum())


rows, scores = [], []
for region in sorted(raw["region"].unique()):
    s = raw[raw["region"] == region].set_index("chart_date")["total_streams"].sort_index()
    s = s.reindex(pd.date_range(s.index.min(), s.index.max(), freq="D"))  # gaps stay NaN
    max_date = s.index.max()
    cutoff = max_date - pd.Timedelta(days=HOLDOUT_DAYS)
    train, test = s[s.index <= cutoff], s[s.index > cutoff]
    assert len(test) == HOLDOUT_DAYS and train.index.max() < test.index.min()
    print(f"{region}: train {train.index.min().date()}..{train.index.max().date()} "
          f"test {test.index.min().date()}..{test.index.max().date()}")

    preds = {
        "seasonal_naive_1w": pd.DataFrame({"yhat": seasonal_naive(train, test.index, 1)}),
        "seasonal_naive_4w": pd.DataFrame({"yhat": seasonal_naive(train, test.index, 4)}),
        "prophet": fit_prophet(train, region, test.index),
    }
    for name, p in preds.items():
        m, vol = mape(test, p["yhat"])
        scores.append(dict(region=region, model=name, mape=m, volume=vol))
        out = p.reindex(columns=["yhat", "yhat_lower", "yhat_upper"])
        out = out.assign(model_name=name, region=region, is_holdout=True)
        rows.append(out.rename_axis("forecast_date").reset_index())

    fut_dates = pd.date_range(max_date + pd.Timedelta(days=1), periods=FUTURE_DAYS, freq="D")
    fut = fit_prophet(s, region, fut_dates).assign(
        model_name="prophet", region=region, is_holdout=False)
    rows.append(fut.rename_axis("forecast_date").reset_index())

sc = pd.DataFrame(scores)
wide = sc.pivot(index="region", columns="model", values="mape")
vol = sc[sc.model == "prophet"].set_index("region")["volume"]
summary = wide[["seasonal_naive_1w", "seasonal_naive_4w", "prophet"]].copy()
unw = summary.mean()
wtd = summary.apply(lambda c: np.average(c, weights=vol.reindex(c.index)))
summary.loc["Overall (unweighted)"] = unw
summary.loc["Overall (volume-weighted)"] = wtd
summary["prophet_vs_1w_%"] = (summary.seasonal_naive_1w - summary.prophet) / summary.seasonal_naive_1w * 100
summary["prophet_vs_4w_%"] = (summary.seasonal_naive_4w - summary.prophet) / summary.seasonal_naive_4w * 100

tbl = ["| Region | Seasonal naive 1w MAPE % | Seasonal naive 4w MAPE % | Prophet MAPE % | Prophet reduction vs 1w | Prophet reduction vs 4w |",
       "|---|---|---|---|---|---|"]
for r, x in summary.iterrows():
    tbl.append(f"| {r} | {x.seasonal_naive_1w:.2f} | {x.seasonal_naive_4w:.2f} | {x.prophet:.2f} "
               f"| {x['prophet_vs_1w_%']:+.1f}% | {x['prophet_vs_4w_%']:+.1f}% |")
report = f"""# Backtest Results

Holdout: last {HOLDOUT_DAYS} calendar days per region; models fit strictly on earlier data.
MAPE computed on non-null (and non-zero) test days. Positive reduction = Prophet better.

{chr(10).join(tbl)}
"""
open("docs/backtest_results.md", "w").write(report)
print(report)

fc = pd.concat(rows, ignore_index=True)
fc["forecast_date"] = fc["forecast_date"].dt.date
fc = fc.rename(columns={"yhat": "predicted_streams"})
fc = fc[["model_name", "region", "forecast_date", "predicted_streams",
         "yhat_lower", "yhat_upper", "is_holdout"]]
fc.columns = [c.upper() for c in fc.columns]
ok, _, n, _ = write_pandas(conn, fc, "FCT_FORECAST", database="STREAMING_DB",
                           schema="ANALYTICS", auto_create_table=True, overwrite=True)
print(f"FCT_FORECAST written: success={ok}, rows={n:,}")
conn.close()
