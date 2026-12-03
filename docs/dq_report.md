# Data Quality Report

## Summary
- RAW_CHARTS rows: 2,166,439
- STG_CHARTS rows: 2,166,439
- Rows with NULL or <= 0 streams / unparseable date (filtered): 0
- Duplicate (DATE, REGION, RANK) rows removed: 0
- Regions with missing calendar dates: 6 of 6 (22 missing region-days total)

## 1. Date coverage per region (STG_CHARTS)
| REGION | MIN_DATE | MAX_DATE | ACTIVE_DAYS |
|---|---|---|---|
| Brazil | 2017-01-01 | 2021-12-31 | 1823 |
| Germany | 2017-01-01 | 2021-11-30 | 1791 |
| Global | 2017-01-01 | 2021-12-20 | 1811 |
| Mexico | 2017-01-01 | 2021-11-30 | 1792 |
| United Kingdom | 2017-01-01 | 2021-12-07 | 1799 |
| United States | 2017-01-01 | 2021-12-31 | 1821 |

## 2. Missing calendar dates per region (FCT_DAILY_STREAMS)
| REGION | CALENDAR_DAYS | MISSING_DAYS | MISSING_DATES |
|---|---|---|---|
| Brazil | 1826 | 3 | 2017-05-30, 2017-05-31, 2017-06-02 |
| Germany | 1795 | 4 | 2017-05-30, 2017-05-31, 2017-06-02, 2018-10-13 |
| Global | 1815 | 4 | 2017-02-23, 2017-05-30, 2017-05-31, 2017-06-02 |
| Mexico | 1795 | 3 | 2017-05-30, 2017-05-31, 2017-06-02 |
| United Kingdom | 1802 | 3 | 2017-05-30, 2017-05-31, 2017-06-02 |
| United States | 1826 | 5 | 2017-05-30, 2017-05-31, 2017-06-02, 2021-12-01, 2021-12-02 |

## 3. Null or <= 0 streams in RAW_CHARTS
| TOTAL_RAW_ROWS | NULL_STREAMS | NONPOSITIVE_STREAMS |
|---|---|---|
| 2166439 | 0 | 0 |

## 4. Duplicates removed (RAW_CHARTS -> STG_CHARTS)
| Metric | Rows |
|---|---|
| RAW_CHARTS rows | 2,166,439 |
| Removed: null/<=0 streams or bad date | 0 |
| Removed: duplicate (DATE, REGION, RANK) | 0 |
| STG_CHARTS rows | 2,166,439 |
