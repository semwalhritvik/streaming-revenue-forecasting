import pandas as pd

from _sf import connect

conn = connect(database="STREAMING_DB")


def q(sql):
    cur = conn.cursor()
    cur.execute(sql)
    return cur.fetch_pandas_all()


coverage = q("""
    SELECT REGION, MIN(CHART_DATE) AS MIN_DATE, MAX(CHART_DATE) AS MAX_DATE,
           COUNT(DISTINCT CHART_DATE) AS ACTIVE_DAYS
    FROM ANALYTICS.STG_CHARTS GROUP BY REGION ORDER BY REGION
""")

missing = q("""
    WITH bounds AS (
        SELECT REGION, MIN(CHART_DATE) AS MIN_D, MAX(CHART_DATE) AS MAX_D
        FROM ANALYTICS.FCT_DAILY_STREAMS GROUP BY REGION
    ),
    spine AS (
        SELECT b.REGION, DATEADD(day, g.n, b.MIN_D) AS D
        FROM bounds b
        JOIN (SELECT ROW_NUMBER() OVER (ORDER BY SEQ4()) - 1 AS n
              FROM TABLE(GENERATOR(ROWCOUNT => 5000))) g
          ON DATEADD(day, g.n, b.MIN_D) <= b.MAX_D
    )
    SELECT s.REGION,
           COUNT(*) AS CALENDAR_DAYS,
           COUNT_IF(f.CHART_DATE IS NULL) AS MISSING_DAYS,
           LISTAGG(CASE WHEN f.CHART_DATE IS NULL THEN TO_VARCHAR(s.D) END, ', ')
               WITHIN GROUP (ORDER BY s.D) AS MISSING_DATES
    FROM spine s
    LEFT JOIN ANALYTICS.FCT_DAILY_STREAMS f ON f.REGION = s.REGION AND f.CHART_DATE = s.D
    GROUP BY s.REGION ORDER BY s.REGION
""")
missing["MISSING_DATES"] = missing["MISSING_DATES"].fillna("").map(
    lambda s: s if len(s) <= 120 else s[:117] + "..."
)

bad = q("""
    SELECT COUNT(*) AS TOTAL_RAW_ROWS,
           COUNT_IF(STREAMS IS NULL) AS NULL_STREAMS,
           COUNT_IF(STREAMS <= 0) AS NONPOSITIVE_STREAMS
    FROM RAW.RAW_CHARTS
""")

dups = q("""
    SELECT
        (SELECT COUNT(*) FROM RAW.RAW_CHARTS) AS RAW_ROWS,
        (SELECT COUNT(*) FROM ANALYTICS.STG_CHARTS) AS STG_ROWS,
        (SELECT COUNT(*) FROM RAW.RAW_CHARTS
          WHERE TRY_TO_DATE(DATE) IS NOT NULL AND STREAMS > 0) AS VALID_RAW_ROWS
""")
r = dups.iloc[0]
raw_rows, stg_rows, valid_rows = int(r.RAW_ROWS), int(r.STG_ROWS), int(r.VALID_RAW_ROWS)
dup_removed = valid_rows - stg_rows
invalid_removed = raw_rows - valid_rows


def md(df):
    cols = list(df.columns)
    lines = ["| " + " | ".join(cols) + " |", "|" + "|".join("---" for _ in cols) + "|"]
    for row in df.itertuples(index=False):
        lines.append("| " + " | ".join(str(v) for v in row) + " |")
    return "\n".join(lines)


b = bad.iloc[0]
report = f"""# Data Quality Report

## Summary
- RAW_CHARTS rows: {raw_rows:,}
- STG_CHARTS rows: {stg_rows:,}
- Rows with NULL or <= 0 streams / unparseable date (filtered): {invalid_removed:,}
- Duplicate (DATE, REGION, RANK) rows removed: {dup_removed:,}
- Regions with missing calendar dates: {int((missing.MISSING_DAYS > 0).sum())} of {len(missing)} ({int(missing.MISSING_DAYS.sum()):,} missing region-days total)

## 1. Date coverage per region (STG_CHARTS)
{md(coverage)}

## 2. Missing calendar dates per region (FCT_DAILY_STREAMS)
{md(missing)}

## 3. Null or <= 0 streams in RAW_CHARTS
{md(bad)}

## 4. Duplicates removed (RAW_CHARTS -> STG_CHARTS)
| Metric | Rows |
|---|---|
| RAW_CHARTS rows | {raw_rows:,} |
| Removed: null/<=0 streams or bad date | {invalid_removed:,} |
| Removed: duplicate (DATE, REGION, RANK) | {dup_removed:,} |
| STG_CHARTS rows | {stg_rows:,} |
"""
with open("docs/dq_report.md", "w") as fh:
    fh.write(report)
print(report)
conn.close()
