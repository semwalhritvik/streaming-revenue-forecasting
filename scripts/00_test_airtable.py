import os

import pandas as pd
from dotenv import load_dotenv
from pyairtable import Api

load_dotenv()

api = Api(os.environ["AIRTABLE_PAT"])
table = api.table(os.environ["AIRTABLE_BASE_ID"], os.environ["AIRTABLE_TABLE_NAME"])
records = table.all()

df = pd.DataFrame([{"id": r["id"], **r["fields"]} for r in records])
pd.set_option("display.max_columns", None, "display.width", 200)
print(f"Fetched {len(records)} records")
print(df.dtypes)
print(df)
