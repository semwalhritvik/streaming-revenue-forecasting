import duckdb

# NOTE: the CSV stores full country names, not ISO codes (US/GB/DE/BR/MX).
SRC = "data/charts.csv"
OUT = "data/filtered_charts.parquet"

con = duckdb.connect()
con.execute(f"""
    COPY (
        SELECT
            * EXCLUDE (date, streams),
            TRY_CAST(date AS DATE)      AS date,
            TRY_CAST(streams AS BIGINT) AS streams
        FROM read_csv('{SRC}', header = true, all_varchar = true)
        WHERE chart = 'top200'
          AND region IN ('Global', 'United States', 'United Kingdom', 'Germany', 'Brazil', 'Mexico')
    ) TO '{OUT}' (FORMAT PARQUET)
""")

total, dmin, dmax = con.execute(
    f"SELECT COUNT(*), MIN(date), MAX(date) FROM '{OUT}'"
).fetchone()
print(f"Total rows: {total:,}")
print(f"Date range: {dmin} to {dmax}")
print("Rows per region:")
for region, n in con.execute(
    f"SELECT region, COUNT(*) FROM '{OUT}' GROUP BY region ORDER BY region"
).fetchall():
    print(f"  {region:<8}{n:>12,}")
