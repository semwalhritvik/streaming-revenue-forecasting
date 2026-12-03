from _sf import connect

conn = connect(database="STREAMING_DB")
cur = conn.cursor()

statements = [s.strip() for s in open("sql/transform.sql").read().split(";") if s.strip()]
for i, stmt in enumerate(statements, 1):
    first = next(l for l in stmt.splitlines() if not l.strip().startswith("--"))
    print(f"[{i}/{len(statements)}] {first.strip()[:90]}")
    cur.execute(stmt)

print("\nRow counts:")
for t in ["STG_CHARTS", "FCT_DAILY_STREAMS", "DIM_RATES", "FCT_DAILY_REVENUE"]:
    cur.execute(f"SELECT COUNT(*) FROM STREAMING_DB.ANALYTICS.{t}")
    print(f"  {t:<20}{cur.fetchone()[0]:>12,}")
conn.close()
