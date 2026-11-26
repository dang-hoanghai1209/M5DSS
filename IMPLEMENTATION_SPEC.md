# Đặc tả thực thi — trajectory decision engine

Release label: trajectory-1. Experiment labels (independent): V0_original,
V1_path, V2_counterfactual, V3_residual, Fixed, MA28_path.

Lost sales; receipts before demand; origin k=0; new receipt k=L; protection
[0,L+R). Original data/HGB120 untouched. Whole-chain allocation. Simulation
budget replenished each review without rollover; app ledger cumulative per snapshot.

Nominal service_need is the smallest integer receipt at L removing forecast
losses on [L,H). No replacement of pre-lead lost demand. Safety mode none by
default; legacy fallback explicitly adds ceil(z*sigma*sqrt(H)) to service_need
(quantity margin, NOT endpoint target, NOT calibrated service level).

Residual mode uses completed out-of-sample paths, linear empirical quantile,
ceil once at the end: need=max(service_need,ceil(Q_alpha(service_need_s))).
No endpoint b or lambda. Objective: expected post-lead lost penalty + daily
holding + opening fee. Purchase is a cash constraint, not profit. Block benefit
is exact objective reduction, divided by incremental purchase+opening cash.
All affordable candidates re-scored at every iteration. Stop at nonpositive
gain or no affordable candidate. Deterministic ties. No global optimality claim.

Legacy fields retained as explicitly marked diagnostics. Unfunded=requested-q
means unallocated target, not a causal claim about budget. Return before/after
paths and structured reasons. Provenance includes actual inputs, not hashes only.

Calibration Jan–Mar 2017; development Apr–Jun 2017; retrospective evaluation
Jul–Dec 2017. 2017 has already been inspected: NOT blind. Same frozen model;
calibration labels must end before origin. Protocol and selection criteria are
written before running new evaluation. No changes based on evaluation outcomes.

No operational DB access for evidence. All tests/UI use explicit temporary
DSS_DB_PATH. No user processes stopped. Baseline includes code/config/results,
hashes and environment, excludes runtime/DB/cache. Original outputs not overwritten.
