from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
import unittest

import pandas as pd

from analyze_m5_decisions import analyze
from src.data import ROOT


class PairedDecisionAnalysisTests(unittest.TestCase):
    source = ROOT / 'results_m5_steps_4_6_v1'

    def test_reconciles_published_runs(self):
        delta = analyze(self.source)
        self.assertEqual(delta.groupby('comparison').size().to_dict(), {'D-B': 16, 'E-B': 16, 'E-C': 16})
        eb = delta[delta.comparison.eq('E-B')]
        self.assertEqual((eb.delta_fill_rate_pp > 0).sum(), 3)
        self.assertEqual(eb.delta_lost_units.sum(), 5086)
        self.assertEqual(eb.delta_lost_before_first_eta.abs().sum(), 0)

    def test_rejects_duplicate_case(self):
        scores = pd.read_csv(self.source / 'simulation_metrics.csv')
        scores.iloc[-1] = scores.iloc[0]
        self.assert_invalid(scores, 'đúng một hàng')

    def test_rejects_different_budget(self):
        scores = pd.read_csv(self.source / 'simulation_metrics.csv')
        first_e = scores.index[scores.variant.eq('E')][0]
        scores.loc[first_e, 'budget_per_review'] += 1
        self.assert_invalid(scores, 'không có cùng cấu hình')

    def assert_invalid(self, scores, message):
        with TemporaryDirectory() as folder:
            path = Path(folder)
            copyfile(self.source / 'protocol_locked.json', path / 'protocol_locked.json')
            scores.to_csv(path / 'simulation_metrics.csv', index=False)
            with self.assertRaisesRegex(ValueError, message):
                analyze(path)


if __name__ == '__main__':
    unittest.main()
