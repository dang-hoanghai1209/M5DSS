"""Run the locked M5 A/B/C forecasting experiment."""
import argparse
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import platform
import time

from src.experiments import M5, evaluate_forecast, make_estimators
from src.forecast import FEATURES
from src.m5 import FILES, load_m5


def sha256(path):
    with path.open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-dir', required=True, type=Path,
                        help='Thư mục dữ liệu M5 đã giải nén.')
    args = parser.parse_args()
    for name in FILES:
        if not (args.data_dir / name).is_file():
            parser.error(f'Thiếu tệp {args.data_dir / name}.')
    for directory in (M5.model_dir, M5.result_dir):
        if directory.exists() or directory.is_symlink():
            parser.error(f'{directory} đã tồn tại. Hãy chuyển kết quả đó sang chỗ khác trước khi chạy lại.')

    started = time.monotonic()
    estimators = make_estimators(M5)
    seed, count = 42, 500
    data_hashes = {name: sha256(args.data_dir / name) for name in FILES}
    wide, mapping = load_m5(args.data_dir, M5.training_start, count=count, seed=seed)
    if data_hashes != {name: sha256(args.data_dir / name) for name in FILES}:
        raise ValueError('Dữ liệu M5 đã thay đổi trong khi nạp.')
    protocol = {
        'version': 'm5-mvp-1',
        'data_sha256': data_hashes,
        'versions': {
            'python': platform.python_version(),
            **{package: version(package)
               for package in ('numpy', 'pandas', 'scikit-learn', 'lightgbm')},
        },
        'sales_range': [str(wide.index[0].date()), str(wide.index[-1].date())],
        'selection': {
            'seed': seed, 'series_count': count,
            'eligibility': 'Positive price in the first M5 week; one store per unique item',
            'stratification': 'Category and tercile of mean sales before training_start',
            'mapping_file': 'series_mapping.csv',
        },
        'training_start': M5.training_start,
        'training_until': M5.training_until,
        'refit_until': M5.refit_until,
        'origins': {split: [str(date.date()) for date in dates]
                    for split, dates in M5.origins.items()},
        'horizons': [7, 14, 30],
        'variants': dict(zip(('A', 'B', 'C'), M5.models)),
        'features': FEATURES,
        'estimator_params': {name: model.get_params() for name, model in estimators.items()},
        'metric_notes': {
            'bias': 'Mean prediction minus actual',
            'mean_series_rmsse': 'Unweighted mean across origin-series; scale from first differences before origin; omit zero scale',
        },
        'scope': 'Forecast-only subset of M5. Weekly prices screen initial availability only.',
    }
    # Exclusive directories also reject pre-existing symlinks into the Kaggle outputs.
    M5.result_dir.mkdir()
    M5.model_dir.mkdir()
    mapping_path = M5.result_dir / 'series_mapping.csv'
    mapping.to_csv(mapping_path, index=False)
    protocol['selection']['mapping_sha256'] = sha256(mapping_path)
    (M5.result_dir / 'protocol_locked_m5.json').write_text(
        json.dumps(protocol, ensure_ascii=False, indent=2, allow_nan=False) + '\n', encoding='utf-8',
    )
    print(f'Đã khóa giao thức và chọn {wide.shape[1]} chuỗi. Đang huấn luyện...', flush=True)
    metrics, predictions, _, _, _ = evaluate_forecast(wide, M5)
    predictions.to_csv(M5.result_dir / 'forecast_predictions.csv', index=False)
    metrics.to_csv(M5.result_dir / 'forecast_metrics.csv', index=False)
    by_model = metrics.set_index(['model', 'split', 'horizon'])
    score_columns = ['MAE', 'RMSE', 'sMAPE (%)', 'bias_pred_minus_actual', 'mean_series_rmsse']
    model_c = by_model.loc['LightGBM', score_columns]
    model_b = by_model.loc['HGB120', score_columns]
    (model_c - model_b).to_csv(M5.result_dir / 'forecast_delta_c_minus_b.csv')
    print(metrics.to_string(index=False))
    print(f'Đã ghi kết quả vào {M5.result_dir} sau {time.monotonic() - started:.1f}s.')


if __name__ == '__main__':
    main()
