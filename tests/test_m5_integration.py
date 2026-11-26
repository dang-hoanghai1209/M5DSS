"""Integration verifier must not hide metric changes or overwrite inputs."""
import contextlib
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from verify_m5_integration import compare_pilot, main


class M5IntegrationVerifierTests(unittest.TestCase):
    def test_empty_csv_metadata_is_not_a_numeric_metric(self):
        current = {'fill_rate': .8, 'fixed_ignored_settings': '', 'elapsed_seconds': 10.}
        saved = pd.Series({'fill_rate': .8, 'fixed_ignored_settings': np.nan, 'elapsed_seconds': 2.})
        self.assertEqual(compare_pilot(current, saved), {'fill_rate': 0.})

    def test_changed_metric_is_rejected(self):
        with self.assertRaises(AssertionError):
            compare_pilot({'lost_units': 11}, pd.Series({'lost_units': 10}))

    def test_missing_numeric_metric_is_not_silently_ignored(self):
        with self.assertRaises(AssertionError):
            compare_pilot({'fill_rate': .8}, pd.Series({'fill_rate': np.nan}))

    def test_input_overlap_refused_before_writes(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for output in (root, root / 'data' / 'nested'):
                argv = ['verify_m5_integration.py', '--data-dir', str(root / 'data'),
                        '--output-dir', str(output)]
                with self.subTest(output=str(output)), patch.object(sys, 'argv', argv):
                    with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
                        main()
                    self.assertEqual(error.exception.code, 2)
                self.assertFalse((root / 'data').exists())

    def test_existing_output_is_never_reused(self):
        with tempfile.TemporaryDirectory() as temp:
            argv = ['verify_m5_integration.py', '--output-dir', temp]
            with patch.object(sys, 'argv', argv), self.assertRaises(FileExistsError):
                main()
            self.assertEqual(list(Path(temp).iterdir()), [])


if __name__ == '__main__':
    unittest.main()
