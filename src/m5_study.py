"""Locked M5 steps 4-6: exogenous forecasts and ordering simulation."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from importlib.metadata import version
import hashlib
import json
from pathlib import Path
import platform
import time

import joblib
import numpy as np
import pandas as pd
from sklearn.base import clone

from .data import ROOT
from .experiments import M5, collect, make_estimators, make_model
from .forecast import FEATURES, ForecastService, feature_matrix, metrics
from .m5 import (
    FILES, PRICE_EVENT_FEATURES, load_m5_covariates, load_m5_frozen,
)
from .policy import Settings, default_budget
from .simulation import simulate


VERSION = 'm5-steps-4-6-v1'
VARIANTS = {
    'A': 'Seasonal Naive 7',
    'B': 'HGB120',
    'C': 'LightGBM',
    'D': 'HGB120 + price/event',
    'E': 'LightGBM + price/event',
}
METHODS = {
    'A': 'Seasonal Naive 7',
    'B': 'HGB120',
    'C': 'LightGBM',
    'D': 'HGB120+price_event',
    'E': 'LightGBM+price_event',
}
SCENARIOS = {
    'Base': {'lead': 7, 'actual_factor': 1.0, 'budget_factor': 1.0},
    'DemandPlus20': {'lead': 7, 'actual_factor': 1.2, 'budget_factor': 1.0},
    'LeadTime10': {'lead': 10, 'actual_factor': 1.0, 'budget_factor': 1.0},
    'BudgetMinus30': {'lead': 7, 'actual_factor': 1.0, 'budget_factor': 0.7},
}
SIMULATION_STARTS = tuple(str(day.date()) for day in M5.origins['test'])
SIMULATION_DAYS = 90
ALLOCATION = 'Cân đối'


def sha256(path):
    path = Path(path)
    with path.open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()


def _json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def _actual(wide, origins):
    return np.concatenate([
        wide.loc[pd.date_range(origin, periods=30)].to_numpy().reshape(-1)
        for origin in origins
    ])


def _metric_rows(wide, origins, actual, predictions, variant, split):
    rows = []
    n_series = wide.shape[1]
    scales = np.stack([
        wide.loc[wide.index < origin].diff().pow(2).mean().to_numpy()
        for origin in origins
    ])
    valid = np.isfinite(scales) & (scales > 0)
    for horizon in (7, 14, 30):
        a = actual.reshape(len(origins), 30, n_series)[:, :horizon]
        p = predictions.reshape(len(origins), 30, n_series)[:, :horizon]
        scores = metrics(a.reshape(-1), p.reshape(-1))
        mse = ((p.astype(float) - a) ** 2).mean(axis=1)
        rmsse = np.sqrt(mse[valid] / scales[valid])
        scores.update({
            'bias_pred_minus_actual': float(np.mean(p - a)),
            'mean_series_rmsse': float(rmsse.mean()) if rmsse.size else np.nan,
            'rmsse_origin_series_n': int(rmsse.size),
        })
        rows.append({
            'variant': variant,
            'model': VARIANTS[variant],
            'split': split,
            'horizon': horizon,
            'n': int(a.size),
            **scores,
        })
    return rows


def validate_mvp(data_dir, mvp_result_dir, mvp_model_dir):
    """Validate and replay A/B/C without changing their saved artifacts."""
    data_dir = Path(data_dir)
    mvp_result_dir = Path(mvp_result_dir)
    mvp_model_dir = Path(mvp_model_dir)
    required_results = (
        'protocol_locked_m5.json', 'series_mapping.csv',
        'forecast_metrics.csv', 'forecast_predictions.csv',
    )
    required_models = ('hgb120.joblib', 'lightgbm.joblib', 'metadata.json', 'sigma.npy')
    for path in [*(mvp_result_dir / name for name in required_results),
                 *(mvp_model_dir / name for name in required_models),
                 *(data_dir / name for name in FILES)]:
        if not path.is_file():
            raise FileNotFoundError(path)
    protocol = _json(mvp_result_dir / 'protocol_locked_m5.json')
    if protocol.get('version') != 'm5-mvp-1':
        raise ValueError('Expected the locked m5-mvp-1 protocol.')
    hashes = {name: sha256(data_dir / name) for name in FILES}
    if hashes != protocol['data_sha256']:
        raise ValueError('Raw M5 CSV hashes differ from the MVP protocol.')
    mapping_path = mvp_result_dir / 'series_mapping.csv'
    if sha256(mapping_path) != protocol['selection']['mapping_sha256']:
        raise ValueError('MVP mapping hash differs from the locked protocol.')
    mapping = pd.read_csv(mapping_path)
    if len(mapping) != 500 or protocol['selection']['series_count'] != 500:
        raise ValueError('MVP must contain exactly 500 frozen series.')
    wide = load_m5_frozen(data_dir, mapping)
    metadata = _json(mvp_model_dir / 'metadata.json')
    pairs = [list(pair) for pair in wide.columns]
    if pairs != metadata['pairs']:
        raise ValueError('Frozen wide column order differs from MVP model metadata.')
    expected_origins = {
        split: [str(day.date()) for day in dates] for split, dates in M5.origins.items()
    }
    if protocol['origins'] != expected_origins or protocol['horizons'] != [7, 14, 30]:
        raise ValueError('MVP origins or horizons differ from the code configuration.')
    if protocol['variants'] != {'A': VARIANTS['A'], 'B': VARIANTS['B'], 'C': VARIANTS['C']}:
        raise ValueError('MVP A/B/C labels differ from the locked definitions.')

    saved = pd.read_csv(mvp_result_dir / 'forecast_predictions.csv')
    saved['origin'] = pd.to_datetime(saved['origin'])
    saved['date'] = pd.to_datetime(saved['date'])
    expected_keys = pd.MultiIndex.from_product(
        [M5.origins['test'], range(1, 31), list(wide.columns)],
        names=['origin', 'horizon', 'pair'],
    ).to_frame(index=False)
    expected_store = [pair[0] for pair in expected_keys['pair']]
    expected_item = [pair[1] for pair in expected_keys['pair']]
    if (len(saved) != len(expected_keys)
            or not np.array_equal(saved['origin'].to_numpy(), expected_keys['origin'].to_numpy())
            or saved['horizon'].tolist() != expected_keys['horizon'].tolist()
            or saved['store'].tolist() != expected_store
            or saved['item'].tolist() != expected_item):
        raise ValueError('MVP prediction row order differs from origin/horizon/frozen-series order.')
    actual = _actual(wide, M5.origins['test'])
    if not np.array_equal(saved['actual'].to_numpy(), actual):
        raise ValueError('MVP saved actuals differ from the raw frozen sales rows.')

    models = {
        'B': joblib.load(mvp_model_dir / 'hgb120.joblib'),
        'C': joblib.load(mvp_model_dir / 'lightgbm.joblib'),
    }
    replay = {'A': [], 'B': [], 'C': []}
    baseline = ForecastService(wide)
    for origin in M5.origins['test']:
        base = feature_matrix(wide, origin, 30)
        replay['A'].append(baseline.predict(origin, 30, 'Seasonal Naive 7').reshape(-1))
        replay['B'].append(np.maximum(0, models['B'].predict(base)))
        replay['C'].append(np.maximum(0, models['C'].predict(pd.DataFrame(base, columns=FEATURES))))
    saved_columns = {'A': 'Seasonal Naive 7', 'B': 'HGB120', 'C': 'LightGBM'}
    max_abs_diff = {}
    for variant, values in replay.items():
        values = np.concatenate(values)
        delta = np.abs(values - saved[saved_columns[variant]].to_numpy())
        max_abs_diff[variant] = float(delta.max(initial=0))
        if not np.allclose(values, saved[saved_columns[variant]], rtol=1e-10, atol=1e-10):
            raise ValueError(f'MVP {variant} predictions are not reproducible from the saved model.')
    compatibility = {
        'protocol_version': protocol['version'],
        'data_sha256': hashes,
        'mapping_sha256': sha256(mapping_path),
        'series_count': wide.shape[1],
        'column_order_matches_model': True,
        'origins_and_horizons_match': True,
        'actuals_match_raw_sales': True,
        'prediction_replay_max_abs_diff': max_abs_diff,
        'artifact_sha256': {
            **{f'results/{name}': sha256(mvp_result_dir / name) for name in required_results},
            **{f'models/{name}': sha256(mvp_model_dir / name) for name in required_models},
        },
        'mvp_results_unchanged': True,
    }
    return {
        'protocol': protocol,
        'mapping': mapping,
        'wide': wide,
        'saved_predictions': saved,
        'saved_metrics': pd.read_csv(mvp_result_dir / 'forecast_metrics.csv'),
        'models': models,
        'metadata': metadata,
        'sigma_b': np.load(mvp_model_dir / 'sigma.npy'),
        'compatibility': compatibility,
    }


def _extended_collect(wide, covariates, origins):
    base, actual = collect(wide, origins)
    exogenous = np.vstack([covariates.feature_matrix(origin, 30) for origin in origins])
    if len(base) != len(exogenous):
        raise AssertionError('Base and price/event rows do not align.')
    return np.hstack([base, exogenous]).astype('float32'), actual


def train_extended(mvp, covariates, model_dir):
    """Train D/E and validation-only replicas needed for per-variant sigma."""
    wide = mvp['wide']
    model_dir = Path(model_dir)
    base_train, y_train = collect(wide, M5.origins['train'])
    base_val, y_val = collect(wide, M5.origins['validation'])
    ext_train, y_ext_train = _extended_collect(wide, covariates, M5.origins['train'])
    ext_val, y_ext_val = _extended_collect(wide, covariates, M5.origins['validation'])
    ext_refit, y_refit = _extended_collect(wide, covariates, M5.origins['refit'])
    ext_test, y_test = _extended_collect(wide, covariates, M5.origins['test'])
    if not (np.array_equal(y_train, y_ext_train)
            and np.array_equal(y_val, y_ext_val)
            and np.array_equal(y_test, _actual(wide, M5.origins['test']))):
        raise AssertionError('Sales targets changed while adding price/event features.')

    estimators = make_estimators(M5)
    validation_models = {
        'B': clone(estimators['HGB120']).fit(base_train, y_train),
        'C': clone(estimators['LightGBM']).fit(pd.DataFrame(base_train, columns=FEATURES), y_train),
        'D': make_model(120).fit(ext_train, y_train),
        'E': clone(estimators['LightGBM']).fit(
            pd.DataFrame(ext_train, columns=FEATURES + list(PRICE_EVENT_FEATURES)), y_train,
        ),
    }
    val_predictions = {
        'A': np.concatenate([
            ForecastService(wide).predict(origin, 30, 'Seasonal Naive 7').reshape(-1)
            for origin in M5.origins['validation']
        ]),
        'B': np.maximum(0, validation_models['B'].predict(base_val)),
        'C': np.maximum(0, validation_models['C'].predict(pd.DataFrame(base_val, columns=FEATURES))),
        'D': np.maximum(0, validation_models['D'].predict(ext_val)),
        'E': np.maximum(0, validation_models['E'].predict(
            pd.DataFrame(ext_val, columns=FEATURES + list(PRICE_EVENT_FEATURES)))),
    }
    final_models = {
        'D': make_model(120).fit(ext_refit, y_refit),
        'E': clone(estimators['LightGBM']).fit(
            pd.DataFrame(ext_refit, columns=FEATURES + list(PRICE_EVENT_FEATURES)), y_refit,
        ),
    }
    test_predictions = {
        'D': np.maximum(0, final_models['D'].predict(ext_test)),
        'E': np.maximum(0, final_models['E'].predict(
            pd.DataFrame(ext_test, columns=FEATURES + list(PRICE_EVENT_FEATURES)))),
    }
    n_series = wide.shape[1]
    sigmas = {
        variant: (y_val - prediction).reshape(-1, n_series).std(axis=0, ddof=1)
        for variant, prediction in val_predictions.items()
    }
    if not all(sigma.shape == (n_series,) and np.isfinite(sigma).all() and (sigma >= 0).all()
               for sigma in sigmas.values()):
        raise ValueError('Per-variant validation sigma is invalid.')
    # The saved B sigma is part of the MVP compatibility contract.
    if not np.allclose(sigmas['B'], mvp['sigma_b'], rtol=1e-10, atol=1e-10):
        raise ValueError('Recomputed B validation sigma differs from the MVP artifact.')
    replay_rows = []
    for variant in ('A', 'B', 'C'):
        replay_rows.extend(_metric_rows(
            wide, M5.origins['validation'], y_val, val_predictions[variant], variant, 'validation'))
    replay = pd.DataFrame(replay_rows).set_index(['model', 'split', 'horizon'])
    saved_validation = mvp['saved_metrics'].query("split == 'validation'").set_index(
        ['model', 'split', 'horizon'])
    score_columns = ['MAE', 'RMSE', 'sMAPE (%)', 'bias_pred_minus_actual',
                     'mean_series_rmsse', 'rmsse_origin_series_n']
    replay_delta = (replay[score_columns] - saved_validation[score_columns]).abs()
    validation_replay_max_abs_diff = {
        column: float(replay_delta[column].max()) for column in score_columns
    }
    if not np.allclose(replay[score_columns], saved_validation[score_columns],
                       rtol=1e-10, atol=1e-10):
        raise ValueError('Recomputed A/B/C validation metrics differ from the MVP table.')

    joblib.dump(final_models['D'], model_dir / 'd_hgb120_price_event.joblib')
    joblib.dump(final_models['E'], model_dir / 'e_lightgbm_price_event.joblib')
    np.savez(model_dir / 'validation_sigma_a_to_e.npz', **sigmas)
    metadata = {
        'version': VERSION,
        'trained_until': M5.refit_until,
        'pairs': [list(pair) for pair in wide.columns],
        'base_features': FEATURES,
        'price_event_features': list(PRICE_EVENT_FEATURES),
        'model_files': {
            'D': 'd_hgb120_price_event.joblib',
            'E': 'e_lightgbm_price_event.joblib',
            'A_B_C': 'Reused unchanged from the m5-mvp-1 model directory',
        },
        'sigma_file': 'validation_sigma_a_to_e.npz',
        'sigma_use': 'diagnostic only because safety_mode is locked to none',
    }
    (model_dir / 'metadata.json').write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    return {
        'validation_actual': y_val,
        'validation_predictions': val_predictions,
        'test_actual': y_test,
        'test_predictions': test_predictions,
        'final_models': final_models,
        'sigmas': sigmas,
        'metadata': metadata,
        'validation_metric_replay_max_abs_diff': validation_replay_max_abs_diff,
    }


def forecast_outputs(mvp, trained):
    """Combine untouched A/B/C evidence with newly trained D/E evidence."""
    wide = mvp['wide']
    mvp_metrics = mvp['saved_metrics'].copy()
    reverse = {VARIANTS[key]: key for key in ('A', 'B', 'C')}
    mvp_metrics.insert(0, 'variant', mvp_metrics['model'].map(reverse))
    if mvp_metrics['variant'].isna().any():
        raise ValueError('Unknown model label in MVP metrics.')
    rows = [mvp_metrics]
    for variant in ('D', 'E'):
        rows.append(pd.DataFrame(
            _metric_rows(wide, M5.origins['validation'], trained['validation_actual'],
                         trained['validation_predictions'][variant], variant, 'validation')
            + _metric_rows(wide, M5.origins['test'], trained['test_actual'],
                           trained['test_predictions'][variant], variant, 'test')
        ))
    metric_table = pd.concat(rows, ignore_index=True)

    saved = mvp['saved_predictions'].copy()
    predictions = saved[['origin', 'horizon', 'store', 'item', 'actual', 'date']].copy()
    predictions['A'] = saved[VARIANTS['A']]
    predictions['B'] = saved[VARIANTS['B']]
    predictions['C'] = saved[VARIANTS['C']]
    predictions['D'] = trained['test_predictions']['D']
    predictions['E'] = trained['test_predictions']['E']
    score_columns = ['MAE', 'RMSE', 'sMAPE (%)', 'bias_pred_minus_actual', 'mean_series_rmsse']
    indexed = metric_table.set_index(['variant', 'split', 'horizon'])
    deltas = {
        'C_minus_B': indexed.loc['C', score_columns] - indexed.loc['B', score_columns],
        'D_minus_B': indexed.loc['D', score_columns] - indexed.loc['B', score_columns],
        'E_minus_C': indexed.loc['E', score_columns] - indexed.loc['C', score_columns],
    }
    zero_rows = []
    actual = predictions['actual'].to_numpy(float)
    for variant in VARIANTS:
        pred = predictions[variant].to_numpy(float)
        for label, mask in [('actual_zero', actual == 0), ('actual_positive', actual > 0)]:
            score = metrics(actual[mask], pred[mask])
            zero_rows.append({
                'variant': variant,
                'group': label,
                'n': int(mask.sum()),
                **score,
                'zero_zero_share': float(np.mean(pred[mask] == 0)) if label == 'actual_zero' else np.nan,
                'positive_prediction_share': float(np.mean(pred[mask] > 0)),
                'note': ('For actual=0, each positive forecast contributes 200% sMAPE; '
                         'zero/zero contributes 0, irrespective of error magnitude.') if label == 'actual_zero' else '',
            })
    return metric_table, predictions, deltas, pd.DataFrame(zero_rows)


class M5ForecastService(ForecastService):
    """ForecastService-compatible wrapper for locked A-E variants."""
    def __init__(self, wide, variant, model, sigma, covariates=None):
        if variant not in VARIANTS:
            raise ValueError(f'Unknown variant {variant}.')
        super().__init__(
            wide=wide,
            model=model,
            metadata={
                'model_version': f'{VERSION}-{variant}',
                'trained_until': M5.refit_until,
                'pairs': [list(pair) for pair in wide.columns],
            },
            sigma=np.asarray(sigma, float),
        )
        self.variant = variant
        self.covariates = covariates
        self._cache = {}

    def predict(self, origin, horizon=30, method='HGB120'):
        origin = pd.Timestamp(origin).normalize()
        if method != METHODS[self.variant]:
            raise ValueError(f'{self.variant} requires method {METHODS[self.variant]}.')
        key = (origin, horizon)
        if key in self._cache:
            return self._cache[key].copy()
        if origin <= pd.Timestamp(self.metadata['trained_until']):
            raise ValueError('M5 simulation origin must be after the refit cutoff.')
        if self.variant == 'A':
            prediction = super().predict(origin, horizon, 'Seasonal Naive 7')
        else:
            matrix = feature_matrix(self.wide, origin, horizon)
            names = list(FEATURES)
            if self.variant in ('D', 'E'):
                if self.covariates is None:
                    raise ValueError('D/E require M5 price/event covariates.')
                matrix = np.hstack([matrix, self.covariates.feature_matrix(origin, horizon)])
                names += list(PRICE_EVENT_FEATURES)
            model_input = pd.DataFrame(matrix, columns=names) if self.variant in ('C', 'E') else matrix
            prediction = np.maximum(0, self.model.predict(model_input)).reshape(horizon, self.wide.shape[1])
        self._cache[key] = prediction
        return prediction.copy()


def _settings(wide, start, scenario):
    config = SCENARIOS[scenario]
    return Settings(
        lead=config['lead'], review=7, z=1.645,
        budget=default_budget(wide, start) * config['budget_factor'],
        fee=20_000, demand_factor=1.0, allocation=ALLOCATION,
        holding_rate=.001, shortage_rate=.5, safety_mode='none', alpha=.9,
    )


def _assert_simulation_invariants(result):
    if abs(float(result['stock_balance_error'])) > 1e-7:
        raise AssertionError('Simulation stock conservation failed.')
    if result['max_review_spend'] > result['budget_per_review'] + .01:
        raise AssertionError('Simulation exceeded a review budget.')
    if result['unused_budget'] < -.01:
        raise AssertionError('Simulation reported negative unused budget.')


def run_simulations(mvp, covariates, trained):
    wide = mvp['wide']
    services = {
        'A': M5ForecastService(wide, 'A', None, trained['sigmas']['A']),
        'B': M5ForecastService(wide, 'B', mvp['models']['B'], trained['sigmas']['B']),
        'C': M5ForecastService(wide, 'C', mvp['models']['C'], trained['sigmas']['C']),
        'D': M5ForecastService(wide, 'D', trained['final_models']['D'], trained['sigmas']['D'], covariates),
        'E': M5ForecastService(wide, 'E', trained['final_models']['E'], trained['sigmas']['E'], covariates),
    }
    pilot_start = SIMULATION_STARTS[0]
    pilot_settings = _settings(wide, pilot_start, 'Base')
    pilot_started = time.monotonic()
    pilot, pilot_history = simulate(
        services['B'], pilot_start, SIMULATION_DAYS, pilot_settings,
        policy='DSS', actual_factor=1.0, method=METHODS['B'], initial_stock_days=14,
    )
    pilot['variant'] = 'B'
    pilot['scenario'] = 'Base'
    pilot['elapsed_seconds'] = time.monotonic() - pilot_started
    _assert_simulation_invariants(pilot)

    rows, histories = [], []
    for start in SIMULATION_STARTS:
        for scenario, scenario_config in SCENARIOS.items():
            settings = _settings(wide, start, scenario)
            # Fixed is one separately locked comparator. Its risk priority uses A.
            fixed, history = simulate(
                services['A'], start, SIMULATION_DAYS, settings,
                policy='Fixed', actual_factor=scenario_config['actual_factor'],
                method=METHODS['A'], initial_stock_days=14,
            )
            fixed.update(variant='Fixed', forecast_variant_for_priority='A', scenario=scenario)
            _assert_simulation_invariants(fixed)
            history['variant'] = 'Fixed'
            history['forecast_variant_for_priority'] = 'A'
            history['scenario'] = scenario
            history['start_window'] = start
            rows.append(fixed)
            histories.append(history)
            for variant, service in services.items():
                score, history = simulate(
                    service, start, SIMULATION_DAYS, settings,
                    policy='DSS', actual_factor=scenario_config['actual_factor'],
                    method=METHODS[variant], initial_stock_days=14,
                )
                score.update(variant=variant, forecast_variant_for_priority=variant, scenario=scenario)
                _assert_simulation_invariants(score)
                history['variant'] = variant
                history['forecast_variant_for_priority'] = variant
                history['scenario'] = scenario
                history['start_window'] = start
                rows.append(score)
                histories.append(history)
    scores = pd.DataFrame(rows)
    if len(scores) != len(SIMULATION_STARTS) * len(SCENARIOS) * 6:
        raise AssertionError('Expected 96 Fixed/DSS simulation cases.')
    return pd.DataFrame([pilot]), pilot_history, scores, pd.concat(histories, ignore_index=True)


@dataclass(frozen=True)
class StudyPaths:
    data_dir: Path
    mvp_result_dir: Path
    mvp_model_dir: Path
    result_dir: Path = ROOT / 'results_m5_steps_4_6_v1'
    model_dir: Path = ROOT / 'models_m5_steps_4_6_v1'

    def validate(self):
        resolved = {name: Path(value).resolve() for name, value in asdict(self).items()}
        protected = {resolved['data_dir'], resolved['mvp_result_dir'], resolved['mvp_model_dir'],
                     (ROOT / 'results').resolve(), (ROOT / 'models').resolve()}
        for name in ('result_dir', 'model_dir'):
            path = resolved[name]
            if any(path == source or source in path.parents for source in protected):
                raise ValueError(f'{name} overlaps a protected input or packaged artifact directory.')
            if path.exists() or path.is_symlink():
                raise FileExistsError(f'{path} already exists; outputs are never overwritten.')
        if resolved['result_dir'] == resolved['model_dir']:
            raise ValueError('Result and model directories must be separate.')
        if (resolved['result_dir'] in resolved['model_dir'].parents
                or resolved['model_dir'] in resolved['result_dir'].parents):
            raise ValueError('Result and model directories must not contain each other.')
        return self


def locked_protocol(paths, mvp, covariates):
    estimators = make_estimators(M5)
    return {
        'version': VERSION,
        'locked_before_training': True,
        'retrospective_disclosure': (
            'All 2015 test outcomes were already viewed in the forecast-only MVP. '
            'They are retrospective evidence, not a blind test.'),
        'mvp': {
            'protocol_version': mvp['protocol']['version'],
            'protocol_sha256': sha256(paths.mvp_result_dir / 'protocol_locked_m5.json'),
            'mapping_sha256': mvp['protocol']['selection']['mapping_sha256'],
            'artifact_sha256': mvp['compatibility']['artifact_sha256'],
            'series_count': 500,
            'reuse': 'A/B/C predictions, final models, mapping, origins and horizons remain unchanged.',
        },
        'data_sha256': mvp['protocol']['data_sha256'],
        'versions': {
            'python': platform.python_version(),
            **{package: version(package)
               for package in ('numpy', 'pandas', 'scikit-learn', 'lightgbm')},
        },
        'origins': mvp['protocol']['origins'],
        'horizons': [7, 14, 30],
        'variants': VARIANTS,
        'features': {
            'A_B_C': FEATURES,
            'D_E_added': list(PRICE_EVENT_FEATURES),
            'price_ratio_denominator': 'mean daily forward-filled price on origin-28 through origin-1 only',
            'target_price_assumption': 'Target-week price is a pre-announced plan available at origin.',
            'missing_price': ('Carry the last price forward; preserve a target_price_missing flag. '
                              'Never back-fill from a later week.'),
            'events': 'Two event slots joined by target date; four event-type indicators plus count.',
            'snap': 'Target-date SNAP flag selected by the state prefix of store_id (CA/TX/WI).',
        },
        'estimator_params': {
            'D': make_model(120).get_params(),
            'E': estimators['LightGBM'].get_params(),
        },
        'validation_sigma': 'Computed separately for A-E; diagnostic only because safety_mode is locked to none.',
        'simulation': {
            'starts': list(SIMULATION_STARTS),
            'days_each': SIMULATION_DAYS,
            'scenarios': SCENARIOS,
            'dss_variants': list(VARIANTS),
            'fixed_cases': 16,
            'dss_cases': 80,
            'allocation': ALLOCATION,
            'safety_mode': 'none',
            'initial_stock': 'ceil(14 * previous-calendar-year mean demand) per series',
            'capacity': 'ceil(14 * previous-calendar-year mean demand) per review',
            'unit_cost': 'Synthetic trajectory catalog: 10000 + 1000 * (internal item_id modulo 10)',
            'fee': 20_000,
            'holding_rate': .001,
            'shortage_rate': .5,
            'budget': '110% of review demand value; scenario multiplier applied independently each review; no rollover',
            'receipt_rule': 'Receive before demand on ETA; new order ETA is origin + known lead time.',
            'fixed_rule': ('ceil(7 * previous-calendar-year mean) order target, capacity capped, '
                           'risk-greedy priority from Seasonal Naive 7 for every Fixed comparison.'),
            'fixed_difference': ('This is the current trajectory Fixed implementation. Its forecast-based priority '
                                 'is not necessarily identical to the original external M5 study comparator.'),
        },
        'metrics': {
            'forecast': ['MAE', 'RMSE', 'sMAPE (%)', 'bias_pred_minus_actual', 'mean_series_rmsse'],
            'simulation': ['fill_rate', 'lost_units', 'stockout_sku_days', 'end_inventory',
                           'operating_cost', 'cash_outflow'],
            'smape_zero_note': ('actual=0/prediction>0 contributes 200%; actual=prediction=0 contributes 0. '
                                'The diagnostic is reported separately from positive actuals.'),
        },
        'write_isolation': {
            'result_dir': str(Path(paths.result_dir).resolve()),
            'model_dir': str(Path(paths.model_dir).resolve()),
            'protected': [str(Path(paths.mvp_result_dir).resolve()), str(Path(paths.mvp_model_dir).resolve()),
                          str((ROOT / 'results').resolve()), str((ROOT / 'models').resolve())],
        },
        'price_audit_preview': covariates.audit(
            list(M5.origins['validation']) + list(M5.origins['test'])
        ).to_dict('records'),
        'scope': ('500-series frozen M5 subset. Forecast and ordering evidence is retrospective and depends '
                  'on synthetic procurement cost, capacity and initial inventory assumptions.'),
    }


def _write_report(result_dir, forecast_metrics, simulation_metrics, pilot, elapsed):
    test30 = forecast_metrics.query("split == 'test' and horizon == 30").sort_values('MAE')
    simulation_summary = simulation_metrics.groupby(['policy', 'variant'], as_index=False).agg(
        cases=('fill_rate', 'size'),
        mean_fill_rate=('fill_rate', 'mean'),
        lost_units=('lost_units', 'sum'),
        stockout_sku_days=('stockout_sku_days', 'sum'),
        mean_end_inventory=('end_inventory', 'mean'),
        operating_cost=('operating_cost', 'sum'),
        cash_outflow=('cash_outflow', 'sum'),
    )
    simulation_summary.to_csv(result_dir / 'simulation_summary.csv', index=False)
    best_forecast = test30.iloc[0]
    dss = simulation_summary.query("policy == 'DSS'").sort_values('operating_cost')
    best_sim = dss.iloc[0]
    report = f"""# M5 steps 4-6 report

## Forecast quality

The locked sample contains 500 real M5 store-item series. A/B/C are copied from and
replayed against the unchanged MVP evidence. D/E add planned weekly price, dated
events and state SNAP. On the already-reviewed 2015 test origins at horizon 30,
the lowest MAE is **{best_forecast.variant}** ({best_forecast['MAE']:.6f}). See
`forecast_metrics.csv`, the three delta tables, and `smape_actual_zero_diagnostic.csv`.
sMAPE on zero actuals is interpreted separately because any positive forecast has
200% point error regardless of magnitude.

## Ordering simulation

The pilot completed in {float(pilot.iloc[0].elapsed_seconds):.3f}s with stock balance
error {float(pilot.iloc[0].stock_balance_error):.3g} and maximum review spend
{float(pilot.iloc[0].max_review_spend):.2f} against budget
{float(pilot.iloc[0].budget_per_review):.2f}. The full batch completed 96 cases:
80 DSS cases (A-E) and 16 separately locked Fixed cases over four 90-day windows
and four scenarios. Among DSS variants, the lowest summed operating cost is
**{best_sim.variant}** ({best_sim.operating_cost:.2f}); this is descriptive,
retrospective evidence, not a new blind selection claim.

Operating cost is holding + shortage penalty + order fees. Cash outflow is purchase
value + order fees and is reported separately. Unit costs, capacity, starting stock,
budget and fees are simulation assumptions locked in `protocol_locked.json`; M5 does
not provide the inventory or procurement ledger needed to validate them as real.

Total runner elapsed time: {elapsed:.3f}s.
"""
    (result_dir / 'REPORT.md').write_text(report, encoding='utf-8')
    return simulation_summary


def run_study(paths):
    paths = paths.validate()
    started = time.monotonic()
    mvp = validate_mvp(paths.data_dir, paths.mvp_result_dir, paths.mvp_model_dir)
    covariates = load_m5_covariates(paths.data_dir, mvp['mapping'])
    Path(paths.result_dir).mkdir()
    Path(paths.model_dir).mkdir()
    log_path = Path(paths.result_dir) / 'execution.log'

    def log(message):
        stamp = time.strftime('%Y-%m-%dT%H:%M:%S%z')
        with log_path.open('a', encoding='utf-8') as target:
            target.write(f'{stamp} {message}\n')
        print(message, flush=True)

    mvp['mapping'].to_csv(Path(paths.result_dir) / 'series_mapping.csv', index=False)
    protocol = locked_protocol(paths, mvp, covariates)
    (Path(paths.result_dir) / 'protocol_locked.json').write_text(
        json.dumps(protocol, indent=2, ensure_ascii=False, allow_nan=False) + '\n', encoding='utf-8')
    (Path(paths.result_dir) / 'mvp_compatibility.json').write_text(
        json.dumps(mvp['compatibility'], indent=2, ensure_ascii=False, allow_nan=False) + '\n',
        encoding='utf-8')
    covariates.audit(list(M5.origins['validation']) + list(M5.origins['test'])).to_csv(
        Path(paths.result_dir) / 'price_feature_audit.csv', index=False)
    log('Locked protocol after validating unchanged MVP A/B/C; starting D/E training.')

    trained = train_extended(mvp, covariates, paths.model_dir)
    (Path(paths.result_dir) / 'mvp_validation_metric_replay.json').write_text(
        json.dumps(trained['validation_metric_replay_max_abs_diff'], indent=2,
                   ensure_ascii=False, allow_nan=False) + '\n', encoding='utf-8')
    forecast_metrics, predictions, deltas, zero_diagnostic = forecast_outputs(mvp, trained)
    forecast_metrics.to_csv(Path(paths.result_dir) / 'forecast_metrics.csv', index=False)
    predictions.to_csv(Path(paths.result_dir) / 'forecast_predictions.csv', index=False)
    for name, frame in deltas.items():
        frame.to_csv(Path(paths.result_dir) / f'forecast_delta_{name.lower()}.csv')
    zero_diagnostic.to_csv(Path(paths.result_dir) / 'smape_actual_zero_diagnostic.csv', index=False)
    log('Forecast A-E outputs complete; starting the locked 90-day pilot.')

    pilot, pilot_history, simulation_metrics, simulation_history = run_simulations(mvp, covariates, trained)
    pilot.to_csv(Path(paths.result_dir) / 'pilot_90_day.csv', index=False)
    pilot_history.to_csv(Path(paths.result_dir) / 'pilot_90_day_history.csv', index=False)
    log('Pilot invariants passed; full 96-case simulation batch complete.')
    simulation_metrics.to_csv(Path(paths.result_dir) / 'simulation_metrics.csv', index=False)
    simulation_history.to_csv(Path(paths.result_dir) / 'simulation_history.csv', index=False)
    elapsed = time.monotonic() - started
    simulation_summary = _write_report(
        Path(paths.result_dir), forecast_metrics, simulation_metrics, pilot, elapsed)
    summary = {
        'version': VERSION,
        'elapsed_seconds': elapsed,
        'forecast_rows': len(forecast_metrics),
        'simulation_cases_completed': len(simulation_metrics),
        'pilot_cases_completed': len(pilot),
        'mvp_compatibility': mvp['compatibility'],
        'mvp_validation_metric_replay_max_abs_diff': trained['validation_metric_replay_max_abs_diff'],
        'forecast_test_horizon_30': forecast_metrics.query(
            "split == 'test' and horizon == 30").to_dict('records'),
        'simulation_summary': simulation_summary.to_dict('records'),
    }
    (Path(paths.result_dir) / 'summary.json').write_text(
        json.dumps(summary, indent=2, ensure_ascii=False, allow_nan=False) + '\n', encoding='utf-8')
    log(f'Completed {len(simulation_metrics)} simulation cases in {elapsed:.3f}s.')
    return summary
