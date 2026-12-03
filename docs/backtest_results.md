# Backtest Results

Holdout: last 56 calendar days per region; models fit strictly on earlier data.
MAPE computed on non-null (and non-zero) test days. Positive reduction = Prophet better.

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
