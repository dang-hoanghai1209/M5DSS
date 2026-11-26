import unittest
import numpy as np
import pandas as pd
from test_core import fixture
from src.policy import Settings, plan


class ReceiptWindowTests(unittest.TestCase):
    def evaluate(self, offset, status='open'):
        wide, inventory, _ = fixture()
        orders = pd.DataFrame([dict(store=1, item=1, qty=300,
            expected_at=pd.Timestamp('2017-04-01') + pd.Timedelta(days=offset),
            status=status)])
        result, _ = plan(wide, '2017-04-01', np.full((30, 2), 20.),
            np.array([8., 8.]), inventory, orders, Settings(budget=1e9))
        return result.iloc[0]

    def test_last_day_in_protection_counts(self):
        row = self.evaluate(13)
        self.assertEqual(row.need, 120)
        self.assertEqual(row.on_order_protection, 300)
        self.assertEqual(row.alert, 'Cao')  # Still too late to avoid early loss.

    def test_first_day_outside_protection_does_not_count(self):
        row = self.evaluate(14)
        self.assertEqual(row.need, 140)
        self.assertEqual(row.quantity, 140)
        self.assertEqual(row.on_order, 300)
        self.assertEqual(row.on_order_protection, 0)
        self.assertEqual(row.on_order_outside_protection, 300)
        self.assertIn('không trừ', row.legacy_reason)

    def test_inside_forecast_but_outside_protection(self):
        self.assertEqual(self.evaluate(29).need, 140)

    def test_outside_forecast(self):
        row = self.evaluate(30)
        self.assertEqual(row.need, 140)
        self.assertEqual(row.on_order, 300)
        self.assertIn('ngoài cả kỳ dự báo', row.legacy_reason)

    def test_arriving_today_counts_once(self):
        row = self.evaluate(0)
        self.assertEqual(row.inventory_position_protection, 360)
        self.assertEqual(row.need, 0)

    def test_received_order_is_excluded(self):
        row = self.evaluate(0, 'received')
        self.assertEqual(row.on_order, 0)
        self.assertEqual(row.need, 140)

    def test_missing_receipt_date_is_rejected(self):
        wide, inventory, _ = fixture()
        orders = pd.DataFrame([dict(store=1, item=1, qty=300,
                                  expected_at=None, status='open')])
        with self.assertRaisesRegex(ValueError, 'ngày dự kiến'):
            plan(wide, '2017-04-01', np.full((30, 2), 20.),
                 np.array([8., 8.]), inventory, orders, Settings())


if __name__ == '__main__':
    unittest.main()
