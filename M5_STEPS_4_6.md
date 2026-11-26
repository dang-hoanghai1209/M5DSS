# M5 steps 4-6

This study extends the locked `m5-mvp-1` forecast-only experiment without
overwriting its protocol, models or results. The 500-series mapping, CSV hashes,
training/refit dates, four validation/test origins and 7/14/30-day horizons are
replayed and checked before a new protocol is written. All 2015 outcomes had
already been viewed in the MVP and are retrospective evidence, not a blind test.

## Forecast variants

- A: Seasonal Naive 7.
- B: HGB120 with the original 12 features.
- C: LightGBM with the original 12 features.
- D: HGB120 with the original features plus planned price, events and SNAP.
- E: LightGBM with the same extended features as D.

The target-week price is assumed to be a plan known at the forecast origin. The
price ratio denominator uses exactly the 28 dates before origin. A missing weekly
price is carried forward and flagged; a later price is never back-filled. Events
join by target date, and SNAP joins through the CA/TX/WI prefix of `store_id`.
A/B/C saved predictions are replayed from the MVP models before D/E training.

## Simulation protocol

Each of A-E is wrapped behind the existing `ForecastService` interface and sent
through the unchanged `decide()`/`plan()`/`simulate()` trajectory path. Policy is
locked to `Cân đối`, `safety_mode=none`, seven-day review and the four existing
scenarios. Per-variant validation sigma is diagnostic only and does not affect
orders. Four 90-day 2015 windows produce 80 DSS cases. Fixed is run separately
for 16 cases; its order target is the existing seven-day previous-year rule and
its risk priority always uses A (Seasonal Naive 7).

M5 does not provide the inventory/procurement ledger needed by this DSS. The
simulation therefore locks the existing synthetic catalog: initial stock is 14
days of previous-year mean demand, review capacity is 14 days, unit cost is
`10000 + 1000 * (internal item modulo 10)`, fee is 20,000, and the default budget
is 110% of review demand value. Operating cost (holding + shortage penalty + fee)
and purchase cash outflow (purchase + fee) are reported separately.

## Reproduce

From the `codex/m5` worktree, with the original MVP artifacts still present:

```powershell
python research_m5_steps_4_6.py `
  --data-dir D:\DSS\saved\DA_Nhom12_V3\data_m5 `
  --mvp-results-dir D:\DSS\saved\DA_Nhom12_V3\results_m5 `
  --mvp-models-dir D:\DSS\saved\DA_Nhom12_V3\models_m5
```

The command refuses existing output directories. Small evidence is written to
`results_m5_steps_4_6_v1/`; D/E models go to `models_m5_steps_4_6_v1/`. Large
prediction/history CSVs and the execution log remain local and ignored. The
packaged `models/`, `results/`, UI and trajectory defaults are unchanged.
