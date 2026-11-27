"""Compare the locked M5 runs using paired windows and scenarios."""
import argparse
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd

from src.data import ROOT


CASE_KEYS = ['start', 'scenario']
METRICS = [
    'fill_rate', 'lost_units', 'lost_before_first_eta', 'lost_after_first_eta',
    'ordered_units', 'end_inventory', 'pipeline', 'operating_cost', 'cash_outflow',
    'unused_budget',
]
SHARED = [
    'days', 'demand', 'budget_per_review', 'effective_settings', 'review_configurations',
    'initial_inventory', 'initial_stock_days', 'actual_demand_factor',
]


def analyze(results_dir):
    protocol = json.loads((results_dir / 'protocol_locked.json').read_text(encoding='utf-8'))
    locked = protocol['simulation']
    variants = locked['dss_variants']
    cases = pd.MultiIndex.from_product([locked['starts'], locked['scenarios']], names=CASE_KEYS)
    scores = pd.read_csv(results_dir / 'simulation_metrics.csv')
    expected = pd.MultiIndex.from_product(
        [locked['starts'], locked['scenarios'], variants + ['Fixed']],
        names=[*CASE_KEYS, 'variant'],
    )
    actual = pd.MultiIndex.from_frame(scores[expected.names])
    if actual.has_duplicates or len(actual) != len(expected) or not actual.isin(expected).all():
        raise ValueError('Mỗi cửa sổ/kịch bản cần đúng một hàng cho từng biến thể đã khóa.')

    dss = scores[scores.policy.eq('DSS')]
    if set(dss.variant) != set(variants) or len(dss) != len(cases) * len(variants):
        raise ValueError('Nhãn DSS không khớp giao thức.')
    by_variant = {v: rows.set_index(CASE_KEYS).reindex(cases)
                  for v, rows in dss.groupby('variant')}
    reference = by_variant['B']
    for name, rows in by_variant.items():
        if rows[['days', 'demand', 'initial_inventory']].isna().any().any():
            raise ValueError(f'Biến thể {name} thiếu đầu vào để đối chiếu.')
        if not rows[SHARED].equals(reference[SHARED]):
            raise ValueError(f'Biến thể {name} không có cùng cấu hình và nhu cầu với B.')
        if not np.isfinite(rows[METRICS].to_numpy()).all():
            raise ValueError(f'Biến thể {name} có chỉ số không hữu hạn.')
        if not np.allclose(rows.lost_units, rows.lost_before_first_eta + rows.lost_after_first_eta):
            raise ValueError(f'Không cân bằng phần thiếu trước/sau lần nhận đầu của {name}.')
        if not np.allclose(rows.fill_rate, 1 - rows.lost_units / rows.demand, atol=1e-12):
            raise ValueError(f'Fill rate không khớp lượng thiếu của {name}.')
        if (rows.max_review_spend > rows.budget_per_review + .01).any():
            raise ValueError(f'Vượt ngân sách mỗi kỳ của {name}.')
        if not rows.stock_balance_error.eq(0).all():
            raise ValueError(f'Không cân bằng tồn kho của {name}.')

    frames = []
    for candidate, baseline in [('D', 'B'), ('E', 'C'), ('E', 'B')]:
        delta = by_variant[candidate][METRICS] - by_variant[baseline][METRICS]
        delta = delta.rename(columns={'fill_rate': 'fill_rate_pp'}).add_prefix('delta_')
        delta['delta_fill_rate_pp'] *= 100
        delta.insert(0, 'comparison', f'{candidate}-{baseline}')
        frames.append(delta.reset_index())
    return pd.concat(frames, ignore_index=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--results-dir', type=Path, default=ROOT/'results_m5_steps_4_6_v1')
    args = parser.parse_args()
    analyze(args.results_dir).to_csv(sys.stdout, index=False, float_format='%.10g')


if __name__ == '__main__':
    main()
