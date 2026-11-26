# M5 steps 4-6 report

## Forecast quality

The locked sample contains 500 real M5 store-item series. A/B/C are copied from and
replayed against the unchanged MVP evidence. D/E add planned weekly price, dated
events and state SNAP. On the already-reviewed 2015 test origins at horizon 30,
the lowest MAE is **E** (1.075013). See
`forecast_metrics.csv`, the three delta tables, and `smape_actual_zero_diagnostic.csv`.
sMAPE on zero actuals is interpreted separately because any positive forecast has
200% point error regardless of magnitude.

## Ordering simulation

The pilot completed in 2.375s with stock balance
error 0 and maximum review spend
65741000.00 against budget
77769029.59. The full batch completed 96 cases:
80 DSS cases (A-E) and 16 separately locked Fixed cases over four 90-day windows
and four scenarios. Among DSS variants, the lowest summed operating cost is
**A** (3197648963.00); this is descriptive,
retrospective evidence, not a new blind selection claim.

Operating cost is holding + shortage penalty + order fees. Cash outflow is purchase
value + order fees and is reported separately. Unit costs, capacity, starting stock,
budget and fees are simulation assumptions locked in `protocol_locked.json`; M5 does
not provide the inventory or procurement ledger needed to validate them as real.

Total runner elapsed time: 126.125s.
