import duckdb
from snowflake.connector.pandas_tools import write_pandas

from _sf import connect

PARQUET = "data/filtered_charts.parquet"

conn = connect()
cur = conn.cursor()
cur.execute("CREATE DATABASE IF NOT EXISTS STREAMING_DB")
cur.execute("CREATE SCHEMA IF NOT EXISTS STREAMING_DB.RAW")
cur.execute("CREATE SCHEMA IF NOT EXISTS STREAMING_DB.ANALYTICS")

df = duckdb.sql(f"""
    SELECT title, rank, strftime(date, '%Y-%m-%d') AS date, artist, url,
           region, chart, trend, streams
    FROM '{PARQUET}'
""").df()
df.columns = [c.upper() for c in df.columns]
print(f"Read {len(df):,} rows; columns: {list(df.columns)}")

success, nchunks, nrows, _ = write_pandas(
    conn, df, "RAW_CHARTS", database="STREAMING_DB", schema="RAW",
    auto_create_table=True, overwrite=True,
)
print(f"write_pandas success={success}, chunks={nchunks}, rows loaded={nrows:,}")
cur.execute("SELECT COUNT(*) FROM STREAMING_DB.RAW.RAW_CHARTS")
print(f"RAW_CHARTS row count in Snowflake: {cur.fetchone()[0]:,}")
conn.close()
