import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.m5 import M5Covariates, PRICE_EVENT_FEATURES, load_m5_covariates
from src.m5_study import METHODS, M5ForecastService, StudyPaths


def covariate_fixture():
    dates = pd.date_range('2014-01-01', periods=100, name='date')
    calendar = pd.DataFrame(index=dates)
    calendar['event_name_1'] = None
    calendar['event_type_1'] = None
    calendar['event_name_2'] = None
    calendar['event_type_2'] = None
    calendar[['snap_CA', 'snap_TX', 'snap_WI']] = 0
    pairs = pd.MultiIndex.from_tuples([(1, 1), (2, 2)], names=['store', 'item'])
    raw = pd.DataFrame(10.0, index=dates, columns=pairs)
    filled = raw.copy()
    return calendar, raw, filled


class M5PriceEventTests(unittest.TestCase):
    def test_denominator_uses_only_28_pre_origin_days(self):
        calendar, raw, filled = covariate_fixture()
        origin = pd.Timestamp('2014-03-15')
        first = M5Covariates(calendar, raw, filled, ('CA', 'TX')).feature_matrix(origin, 7)
        changed_raw = raw.copy()
        changed_filled = filled.copy()
        changed_raw.loc[origin + pd.Timedelta(days=5):] = 9999
        changed_filled.loc[origin + pd.Timedelta(days=5):] = 9999
        second = M5Covariates(calendar, changed_raw, changed_filled, ('CA', 'TX')).feature_matrix(origin, 7)
        ratio = PRICE_EVENT_FEATURES.index('price_ratio_28')
        np.testing.assert_array_equal(first[:10, ratio], second[:10, ratio])
        self.assertFalse(np.array_equal(first[10:, ratio], second[10:, ratio]))

    def test_missing_price_is_forward_only_and_flagged(self):
        calendar, raw, filled = covariate_fixture()
        origin = pd.Timestamp('2014-03-15')
        raw.loc[origin, (1, 1)] = np.nan
        filled = raw.ffill()
        matrix = M5Covariates(calendar, raw, filled, ('CA', 'TX')).feature_matrix(origin, 1)
        planned = PRICE_EVENT_FEATURES.index('planned_sell_price')
        missing = PRICE_EVENT_FEATURES.index('target_price_missing')
        self.assertEqual(matrix[0, planned], 10)
        self.assertEqual(matrix[0, missing], 1)
        self.assertEqual(matrix[1, missing], 0)

    def test_event_and_snap_join_by_target_date_and_store_state(self):
        calendar, raw, filled = covariate_fixture()
        origin = pd.Timestamp('2014-03-15')
        calendar.loc[origin, ['event_name_1', 'event_type_1', 'snap_CA', 'snap_TX']] = [
            'Festival', 'Cultural', 1, 0,
        ]
        matrix = M5Covariates(calendar, raw, filled, ('CA', 'TX')).feature_matrix(origin, 1)
        event = PRICE_EVENT_FEATURES.index('event_cultural')
        snap = PRICE_EVENT_FEATURES.index('snap')
        self.assertEqual(matrix[:, event].tolist(), [1, 1])
        self.assertEqual(matrix[:, snap].tolist(), [1, 0])

    def test_weekly_price_and_snap_are_joined_to_daily_target(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            dates = pd.date_range('2011-01-29', '2016-06-19')
            weeks = 11101 + np.arange(len(dates)) // 7
            calendar = pd.DataFrame({
                'date': dates.strftime('%Y-%m-%d'),
                'd': [f'd_{day}' for day in range(1, len(dates) + 1)],
                'wm_yr_wk': weeks,
                'event_name_1': None, 'event_type_1': None,
                'event_name_2': None, 'event_type_2': None,
                'snap_CA': 0, 'snap_TX': 1, 'snap_WI': 0,
            })
            calendar.to_csv(root / 'calendar.csv', index=False)
            unique_weeks = pd.unique(weeks)
            pd.DataFrame({
                'store_id': 'TX_1', 'item_id': 'FOODS_1_001',
                'wm_yr_wk': unique_weeks,
                'sell_price': np.arange(len(unique_weeks), dtype=float) + 1,
            }).to_csv(root / 'sell_prices.csv', index=False)
            mapping = pd.DataFrame([{
                'store': 1, 'item': 1, 'store_id': 'TX_1',
                'item_id': 'FOODS_1_001', 'cat_id': 'FOODS',
            }])
            covariates = load_m5_covariates(root, mapping)
            origin = pd.Timestamp('2015-01-01')
            matrix = covariates.feature_matrix(origin, 1)
            week = calendar.loc[calendar.date.eq(str(origin.date())), 'wm_yr_wk'].iloc[0]
            expected_price = float(np.flatnonzero(unique_weeks == week)[0] + 1)
            self.assertEqual(matrix[0, PRICE_EVENT_FEATURES.index('planned_sell_price')], expected_price)
            self.assertEqual(matrix[0, PRICE_EVENT_FEATURES.index('snap')], 1)


class M5ServiceAndIsolationTests(unittest.TestCase):
    def test_variant_a_service_keeps_forecast_service_contract(self):
        dates = pd.date_range('2013-01-01', '2015-03-31')
        wide = pd.DataFrame(
            np.arange(len(dates) * 2).reshape(len(dates), 2) % 7,
            index=dates,
            columns=pd.MultiIndex.from_tuples([(1, 1), (1, 2)]),
        )
        service = M5ForecastService(wide, 'A', None, np.ones(2))
        prediction = service.predict('2015-01-01', 30, METHODS['A'])
        expected = np.tile(wide.loc[:'2014-12-31'].iloc[-7:].to_numpy(), (5, 1))[:30]
        np.testing.assert_array_equal(prediction, expected)
        self.assertEqual(prediction.shape, (30, 2))

    def test_output_directories_are_exclusive(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            result = root / 'new-results'
            model = root / 'new-models'
            StudyPaths(root / 'data', root / 'mvp-results', root / 'mvp-models', result, model).validate()
            result.mkdir()
            with self.assertRaises(FileExistsError):
                StudyPaths(root / 'data', root / 'mvp-results', root / 'mvp-models', result, model).validate()
            with self.assertRaises(ValueError):
                StudyPaths(root / 'data', root / 'mvp-results', root / 'mvp-models',
                           root / 'mvp-results' / 'nested', root / 'other-models').validate()


if __name__ == '__main__':
    unittest.main()
