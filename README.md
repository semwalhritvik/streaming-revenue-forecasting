# Streaming Revenue Forecasting & Variance Analysis

## Business question

What should regional Spotify Top 200 streaming revenue have been, and which weeks missed that expectation by more than the business is willing to tolerate? The project forecasts daily streams for six regions (Global, United States, United Kingdom, Germany, Brazil, Mexico), converts them to estimated revenue with a per-stream rate, and flags weekly variance against assumptions that the business edits live.

## Architecture

```
Kaggle charts.csv --> DuckDB filter --> Snowflake RAW --> ANALYTICS --> Prophet / baselines --> Streamlit
 (3.5 GB)            (parquet)          RAW_CHARTS        STG_CHARTS     FCT_FORECAST           app.py
                                                          FCT_DAILY_STREAMS   |                   ^
                                                          DIM_RATES           v                   |
                                                          FCT_DAILY_REVENUE  VW_WEEKLY_VARIANCE   |
                                                                              Airtable assumptions +
```

| Step | Script |
|---|---|
| Filter `top200` rows for 6 regions with DuckDB (no pandas) | `scripts/00_filter_data.py` |
| Airtable connectivity smoke test | `scripts/00_test_airtable.py` |
| Load parquet into `STREAMING_DB.RAW.RAW_CHARTS` | `scripts/01_ingest_snowflake.py` |
| Build staging, fact and rate tables | `sql/transform.sql`, `scripts/02_run_transforms.py` |
| Data quality audit | `scripts/03_dq_checks.py` -> `docs/dq_report.md` |
| 56-day backtest, Prophet refit, 28-day forecast | `scripts/04_forecast_backtest.py` -> `docs/backtest_results.md` |
| Weekly variance view | `sql/variance_view.sql`, `scripts/05_create_variance_view.py` |
| Dashboard | `app.py` |

Run the scripts in numeric order, then `streamlit run app.py`.

### Setup

```
pip install -r requirements.txt
```

Create a `.env` with `SNOWFLAKE_ACCOUNT`, `SNOWFLAKE_USER`, `SNOWFLAKE_PASSWORD`, `SNOWFLAKE_ROLE`, `SNOWFLAKE_WAREHOUSE`, `AIRTABLE_PAT`, `AIRTABLE_BASE_ID`, `AIRTABLE_TABLE_NAME`. On Streamlit Community Cloud, put the same keys in app secrets; `app.py` falls back to `st.secrets`. Place the Kaggle file at `data/charts.csv`. `.env` and `data/` are git-ignored.

## Data quality findings

Full report: `docs/dq_report.md`.

- 2,166,439 rows in `RAW_CHARTS`, all retained in `STG_CHARTS`.
- 0 null or non-positive stream rows, and 0 duplicate (date, region, rank) rows.
- 22 missing region-days across all 6 regions. All six miss 2017-05-30, 2017-05-31 and 2017-06-02. The rest are Global 2017-02-23, Germany 2018-10-13, and United States 2021-12-01 and 2021-12-02.
- Regional series end on different dates: Germany and Mexico 2021-11-30, United Kingdom 2021-12-07, Global 2021-12-20, Brazil and United States 2021-12-31.

Consequences: missing days stay `NaN` in the backtest (never zero-filled), each region's 56-day holdout ends at its own max date, and the variance view inner-joins actuals to forecasts so a missing data day is not reported as a revenue miss.

The source CSV stores full country names (for example `United States`), so all filters and `DIM_RATES` use those rather than ISO codes. Prophet holiday calendars use the ISO codes.

## Backtest results

Holdout is the last 56 calendar days per region; models are fit strictly on earlier data. MAPE is computed on non-null test days. Positive reduction means Prophet is better.

| Region | Seasonal naive 1w MAPE % | Seasonal naive 4w MAPE % | Prophet MAPE % | Prophet reduction vs 1w | Prophet reduction vs 4w |
|---|---|---|---|---|---|
| Brazil | 10.42 | 8.01 | 9.09 | +12.8% | -13.4% |
| Germany | 5.01 | 5.37 | 10.27 | -105.0% | -91.2% |
| Global | 5.05 | 5.30 | 5.58 | -10.5% | -5.3% |
| Mexico | 2.04 | 3.02 | 3.51 | -71.8% | -16.0% |
| United Kingdom | 12.19 | 10.38 | 6.56 | +46.2% | +36.8% |
| United States | 16.51 | 16.08 | 9.95 | +39.7% | +38.1% |
| Overall (unweighted) | 8.54 | 8.03 | 7.49 | +12.2% | +6.7% |
| Overall (volume-weighted) | 7.53 | 7.36 | 6.76 | +10.1% | +8.1% |

**Analysis.** Prophet reduces volume-weighted MAPE by 10.1% against the 1-week seasonal naive (and 8.1% against the 4-week version). The gain is concentrated in the United Kingdom (+46.2%) and the United States (+39.7%), whose holdout windows contain the Thanksgiving and December holiday spikes. A seasonal naive model repeats recent weekdays and cannot anticipate those shifts, while Prophet's yearly seasonality and country holiday calendars can.

In low-variance markets the simple baselines win. Mexico (2.04% for 1-week naive) and Germany (5.01%) have stable weekly patterns during their holdouts, so repeating last week is already close to the truth. Prophet's extra flexibility adds error there, and Germany's holdout ends before the main December period. Global is roughly a tie. Brazil favors the 4-week average, which smooths noisy weekdays.

## Live assumptions and latency

An Airtable table with one row per region controls `rate_per_stream`, `alert_threshold_pct` and `scenario_multiplier`. The dashboard reads it at runtime, so changing a rate, tightening an alert threshold or applying a scenario shock (for example 0.9 for a 10% revenue drop) needs no code change or redeploy. Clicking "Refresh Airtable Assumptions" clears caches and re-reads the table.

Measured refresh latency (shown in the sidebar): about 3.4 seconds on a cold start, which includes opening the Snowflake connection and running both queries, and about 0.5 seconds on a refresh with a warm connection (Airtable about 0.2 to 0.3 seconds). Data is otherwise cached for 5 minutes.

## Limitations and next steps

- **Top 200 concentration.** The chart covers only the head of the catalog. Long-tail streams are not represented, so revenue is a lower bound on total royalties and is sensitive to chart-membership churn.
- **Blended royalty proxy.** A single per-stream rate per region ignores subscription versus ad-supported tier splits, which pay very different amounts. Next step: carry tier mix per region in Airtable and model revenue per tier.
- **Regional model routing.** No single model wins everywhere. Next step: select the model per region from backtest results (for example Prophet for the US and UK, seasonal naive for Mexico and Germany), and use rolling-origin backtests instead of one 56-day window to make that choice more robust.
- Holdout windows differ by region and are short; one window is a limited basis for model selection.
