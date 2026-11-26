"""Replay locked MVP A/B/C and the B/Base pilot; never train or run the batch."""
from __future__ import annotations

import argparse
import contextlib
from dataclasses import asdict
from datetime import datetime, timezone
import json
from pathlib import Path
import platform
import sys
import time
import traceback

import numpy as np
import pandas as pd
from pandas.testing import assert_frame_equal

from src.data import ROOT
from src.experiments import M5
from src.m5 import FILES, load_m5_covariates
from src.m5_study import (
    METHODS, VARIANTS, M5ForecastService, StudyPaths, _assert_simulation_invariants,
    _metric_rows, _settings, locked_protocol, sha256, validate_mvp,
)
from src.policy import catalog
from src.simulation import simulate


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)
                    + '\n', encoding='utf-8')


def snapshot(directories, data_dir):
    files = [data_dir / name for name in FILES]
    for directory in directories:
        files.extend(path for path in sorted(directory.rglob('*')) if path.is_file())
    return {str(path.resolve()): sha256(path) for path in files}


def compare_pilot(pilot, saved):
    """Compare metrics and metadata; pandas reads empty string metadata as NaN."""
    deltas = {}
    for name, expected in saved.items():
        if name == 'elapsed_seconds':
            continue
        if pd.isna(expected):
            assert pilot[name] == '', f'Unexpected missing value for {name}'
        elif isinstance(expected, (int, float, np.number)):
            np.testing.assert_allclose(pilot[name], expected, rtol=0, atol=1e-7, err_msg=name)
            deltas[name] = float(pilot[name] - expected)
        elif name in ('effective_settings', 'review_configurations'):
            assert json.loads(pilot[name]) == json.loads(expected), name
        else:
            assert pilot[name] == expected, name
    return deltas


def verify(args, output):
    started = time.monotonic()
    protected = [args.mvp_results_dir, args.mvp_models_dir, args.study_results_dir,
                 ROOT / 'models', ROOT / 'results', ROOT / 'results_trajectory',
                 ROOT / 'results_supplementary']
    before = snapshot(protected, args.data_dir)
    write_json(output / 'protected_before.json', before)
    print('Verifying raw CSV hashes, frozen mapping, saved artifacts and MVP A/B/C replay.', flush=True)
    mvp = validate_mvp(args.data_dir, args.mvp_results_dir, args.mvp_models_dir)
    write_json(output / 'mvp_replay.json', mvp['compatibility'])
    protocol = json.loads((args.study_results_dir / 'protocol_locked.json').read_text(encoding='utf-8'))
    covariates = load_m5_covariates(args.data_dir, mvp['mapping'])
    current = locked_protocol(StudyPaths(
        args.data_dir, args.mvp_results_dir, args.mvp_models_dir,
        output, output / 'unused-model-path-no-training'), mvp, covariates)
    # Paths identify a run, not its numeric protocol. No new lock is selected.
    for key in sorted(set(protocol) | set(current)):
        if key != 'write_isolation':
            assert json.dumps(current[key], sort_keys=True) == json.dumps(protocol[key], sort_keys=True), key
    print('Current code matches every locked protocol field except output/input locations.', flush=True)

    wide = mvp['wide']
    origins = M5.origins['test']
    actual = np.concatenate([wide.loc[pd.date_range(origin, periods=30)].to_numpy().reshape(-1)
                             for origin in origins])
    metric_rows = []
    service_deltas = {}
    for variant in ('A', 'B', 'C'):
        service = M5ForecastService(wide, variant, mvp['models'].get(variant), mvp['sigma_b'])
        predictions = np.concatenate([service.predict(origin, 30, METHODS[variant]).reshape(-1)
                                      for origin in origins])
        saved = mvp['saved_predictions'][VARIANTS[variant]].to_numpy()
        np.testing.assert_allclose(predictions, saved, rtol=1e-10, atol=1e-10)
        service_deltas[variant] = float(np.max(np.abs(predictions - saved)))
        metric_rows.extend(_metric_rows(wide, origins, actual, predictions, variant, 'test'))
    metric_table = pd.DataFrame(metric_rows)
    metric_table.to_csv(output / 'forecast_metric_replay.csv', index=False)
    metric_columns = ['MAE', 'RMSE', 'sMAPE (%)', 'bias_pred_minus_actual',
                      'mean_series_rmsse', 'rmsse_origin_series_n', 'n']
    keys = ['model', 'split', 'horizon']
    replay = metric_table.set_index(keys).sort_index()
    saved_metrics = mvp['saved_metrics'].query("split == 'test'").set_index(keys).sort_index()
    assert replay.index.equals(saved_metrics.index)
    np.testing.assert_allclose(replay[metric_columns], saved_metrics[metric_columns], rtol=1e-10, atol=1e-10)

    saved_pilot = pd.read_csv(args.study_results_dir / 'pilot_90_day.csv').iloc[0]
    config = protocol['simulation']
    assert saved_pilot['variant'] == 'B' and saved_pilot['scenario'] == 'Base'
    start = config['starts'][0]
    settings = _settings(wide, start, 'Base')
    assert asdict(settings) == json.loads(saved_pilot['effective_settings'])
    service = M5ForecastService(wide, 'B', mvp['models']['B'], mvp['sigma_b'])
    quantities = {}
    review_rows = []

    def observe(day, inventory, orders, result, info):
        assert len(result) == 500
        assert result[['store', 'item']].values.tolist() == [list(pair) for pair in wide.columns]
        assert (result.quantity >= 0).all() and (result.quantity % 1 == 0).all()
        assert (result.quantity <= result.requested).all() and (result.requested <= result.capacity).all()
        assert result.safety_increment.eq(0).all()
        assert (result.lost_reduction >= -1e-9).all()
        spend = float(result.purchase_cost.sum() + result.order_fee.sum())
        assert spend <= settings.budget + .01
        quantities[day] = result.quantity.to_numpy().copy()
        review_rows.append({'date': str(day.date()), 'quantity': int(result.quantity.sum()),
                            'spend': spend, 'budget': settings.budget,
                            'safety_increment': int(result.safety_increment.sum()),
                            'rows': len(result)})

    print(f'Running only B/Base {start}, {config["days_each"]} days, {wide.shape[1]} real M5 series.', flush=True)
    pilot_started = time.monotonic()
    pilot, history = simulate(service, start, config['days_each'], settings, policy='DSS',
                              actual_factor=config['scenarios']['Base']['actual_factor'],
                              method=METHODS['B'], initial_stock_days=14, decision_observer=observe)
    pilot.update(variant='B', scenario='Base', elapsed_seconds=time.monotonic() - pilot_started)
    _assert_simulation_invariants(pilot)
    pd.DataFrame([pilot]).to_csv(output / 'pilot_90_day.csv', index=False)
    history.to_csv(output / 'pilot_90_day_history.csv', index=False)
    pd.DataFrame(review_rows).to_csv(output / 'review_checks.csv', index=False)
    deltas = compare_pilot(pilot, saved_pilot)
    saved_history = pd.read_csv(args.study_results_dir / 'pilot_90_day_history.csv', parse_dates=['date'])
    assert_frame_equal(history, saved_history, check_dtype=False, check_exact=False, rtol=0, atol=1e-7)
    assert json.loads(pilot['review_configurations']) == json.loads(saved_pilot['review_configurations'])

    # Independent replay of all daily per-series balances from actual sales and issued quantities.
    cat = catalog(wide, pd.Timestamp(start))
    initial = np.ceil(14 * cat.mean_reference.to_numpy())
    stock = initial.copy()
    total_ordered = np.zeros_like(stock)
    total_served = np.zeros_like(stock)
    pending = {}
    price = cat.unit_cost.to_numpy()
    for row in history.itertuples(index=False):
        stock += pending.pop(row.date, np.zeros_like(stock))
        q = quantities.get(row.date, np.zeros_like(stock))
        if row.date in quantities:
            pending[row.date + pd.Timedelta(days=settings.lead)] = q
            total_ordered += q
        demand = wide.loc[row.date].to_numpy()
        served = np.minimum(stock, demand)
        lost = demand - served
        stock -= served
        total_served += served
        assert (stock >= 0).all()
        np.testing.assert_allclose([stock.sum(), lost.sum(), served.sum(), q @ price + (q > 0).sum() * settings.fee],
                                   [row.inventory, row.lost, row.served, row.review_spend], rtol=0, atol=1e-7)
    pipeline = sum(pending.values(), np.zeros_like(stock))
    np.testing.assert_array_equal(initial + total_ordered, stock + total_served + pipeline)
    assert pilot['served_units'] + pilot['lost_units'] == pilot['demand']
    assert pilot['operating_cost'] == pilot['holding_cost'] + pilot['ordering_cost'] + pilot['shortage_cost']
    assert pilot['cash_outflow'] == pilot['purchase'] + pilot['ordering_cost']

    after = snapshot(protected, args.data_dir)
    assert after == before, 'Protected MVP/batch/data/packaged artifacts changed.'
    report = {
        'exit_code': 0, 'command': [sys.executable, '-B', *sys.argv],
        'utc': datetime.now(timezone.utc).isoformat(), 'python': sys.version, 'platform': platform.platform(),
        'mvp_replay': mvp['compatibility'], 'wrapper_prediction_max_abs_diff': service_deltas,
        'forecast_test_metric_rows_compared': len(metric_table),
        'forecast_scope': 'A/B/C, four locked test origins, 7/14/30-day metrics; no validation refitting',
        'sigma_note': 'Saved B sigma reused; A/C wrapper sigma irrelevant under locked safety_mode=none.',
        'locked_protocol_matches_except_locations': True,
        'pilot_numeric_columns_compared': list(deltas), 'pilot_max_abs_numeric_diff': max(map(abs, deltas.values())),
        'pilot_numeric_deltas': deltas, 'pilot_history_rows_compared': len(history),
        'review_count_checked': len(review_rows), 'daily_per_series_conservation_replayed': True,
        'pilot_summary': {key: pilot[key] for key in ('fill_rate', 'lost_units', 'operating_cost', 'cash_outflow',
                          'purchase', 'ordering_cost', 'budget_per_review', 'max_review_spend', 'stock_balance_error')},
        'protected_file_count': len(before), 'protected_hashes_unchanged': True,
        'full_96_batch_rerun': False, 'training_performed': False,
        'elapsed_seconds': time.monotonic() - started,
    }
    write_json(output / 'verification.json', report)
    print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-dir', type=Path, default=ROOT / 'data_m5')
    parser.add_argument('--mvp-results-dir', type=Path, default=ROOT / 'results_m5')
    parser.add_argument('--mvp-models-dir', type=Path, default=ROOT / 'models_m5')
    parser.add_argument('--study-results-dir', type=Path, default=ROOT / 'results_m5_steps_4_6_v1')
    parser.add_argument('--output-dir', type=Path, required=True)
    args = parser.parse_args()
    output = args.output_dir.resolve()
    protected = [args.data_dir, args.mvp_results_dir, args.mvp_models_dir, args.study_results_dir,
                 ROOT / 'models', ROOT / 'results', ROOT / 'results_trajectory', ROOT / 'results_supplementary']
    for directory in protected:
        directory = directory.resolve()
        if output == directory or output in directory.parents or directory in output.parents:
            parser.error(f'Output overlaps protected input: {directory}')
    output.mkdir(parents=True, exist_ok=False)
    with (output / 'execution.log').open('w', encoding='utf-8') as log:
        with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
            try:
                verify(args, output)
            except Exception:
                traceback.print_exc()
                write_json(output / 'failure.json', {'exit_code': 1, 'command': sys.argv})
                raise
    print(f'PASS: {output / "verification.json"}')


if __name__ == '__main__':
    main()
