import pandas as pd

from _sf import connect

conn = connect(database="STREAMING_DB")
cur = conn.cursor()
cur.execute(open("sql/variance_view.sql").read().strip().rstrip(";"))
cur.execute("SELECT COUNT(*) FROM ANALYTICS.VW_WEEKLY_VARIANCE")
print(f"VW_WEEKLY_VARIANCE rows: {cur.fetchone()[0]:,}")
cur.execute("SELECT * FROM ANALYTICS.VW_WEEKLY_VARIANCE ORDER BY REGION, MODEL_NAME, WEEK_START LIMIT 10")
pd.set_option("display.max_columns", None, "display.width", 250)
print(cur.fetch_pandas_all())
conn.close()
