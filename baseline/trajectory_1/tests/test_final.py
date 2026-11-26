import unittest,tempfile
from pathlib import Path
from dataclasses import replace
import numpy as np
import pandas as pd
from test_core import fixture
from src.policy import Settings,plan,default_budget,marginal_allocate
from src.storage import Repository
from src.forecast import ForecastService
from src.simulation import compare

class BudgetTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.repo=Repository(Path(self.temp.name)/'test.db')
        self.w,self.inv,self.orders=fixture();self.day='2017-04-01';self.repo.seed(self.w,self.day)
    def tearDown(self):self.temp.cleanup()
    def draft(self,qty=10,budget=300000,fee=20000):
        row=pd.DataFrame([dict(store=1,item=1,quantity=qty,unit_cost=10000,
                               expected_at='2017-04-08')])
        return self.repo.save_run(self.day,self.repo.rev(self.day),
                                 dict(budget_total=budget,fee=fee),row)
    def test_multiple_approvals_do_not_reset_budget(self):
        self.repo.approve(self.draft())
        self.assertEqual(self.repo.budget_spent(self.day),120000)
        self.repo.approve(self.draft())
        self.assertEqual(self.repo.budget_spent(self.day),240000)
        third=self.draft()
        with self.assertRaisesRegex(ValueError,'Ngân sách'):self.repo.approve(third)
        self.assertEqual(self.repo.budget_spent(self.day),240000)
        self.assertEqual(len(self.repo.orders(self.day).query("run_id==@third")),0)
    def test_revision_blocks_second_simultaneous_draft(self):
        a=self.draft();b=self.draft();self.repo.approve(a)
        with self.assertRaises(ValueError):self.repo.approve(b)
    def test_no_double_charge(self):
        run=self.draft();self.repo.approve(run)
        with self.assertRaises(ValueError):self.repo.approve(run)
        self.assertEqual(self.repo.budget_spent(self.day),120000)
    def test_reject_does_not_charge_or_create_orders(self):
        run=self.draft();self.repo.reject(run,'Hoán','Cần kiểm tra lịch nhận')
        with self.assertRaises(ValueError):self.repo.approve(run)
        self.assertEqual(self.repo.budget_spent(self.day),0)
    def test_actor_and_reason_required(self):
        run=self.draft()
        with self.assertRaises(ValueError):self.repo.approve(run,'','')
    def test_lower_budget_than_spent_rejected(self):
        self.repo.approve(self.draft())
        with self.assertRaises(ValueError):self.repo.approve(self.draft(1,100000))
    def test_snapshot_independence_is_explicit(self):
        self.repo.approve(self.draft())
        self.assertEqual(self.repo.budget_spent('2017-04-02'),0)
    def test_reschedule_invalidates_existing_plan(self):
        run=self.draft();oid=self.repo.orders(self.day).iloc[0].order_id
        self.repo.reschedule(self.day,oid,'2017-05-15',self.repo.rev(self.day),'Nhà cung cấp giao chậm')
        with self.assertRaises(ValueError):self.repo.approve(run)

class PolicyFinalTests(unittest.TestCase):
    def test_marginal_spends_on_avoidable_shortage_before_buffer(self):
        deficits=np.zeros((14,2));deficits[7,1]=10
        q,spent=marginal_allocate([10,10],np.array([100.,100.]),1000,0,deficits,7,Settings())
        self.assertEqual(q.tolist(),[0,10]);self.assertEqual(spent,1000)
    def test_item_priority_changes_choice(self):
        deficits=np.zeros((14,2));deficits[7]=10
        q,_=marginal_allocate([10,10],np.array([100.,100.]),1000,0,deficits,7,Settings(),[1,2])
        self.assertEqual(q.tolist(),[0,10])
    def test_marginal_fee_and_budget(self):
        rng=np.random.default_rng(42)
        for budget in [0,10,100,1000,10000]:
            deficits=rng.integers(0,5,(14,8));req=rng.integers(1,50,8);cost=rng.integers(1,100,8)
            q,spent=marginal_allocate(req,cost,budget,20,deficits,7,Settings())
            self.assertLessEqual(spent,budget+1e-8)
            self.assertTrue(((q>=0)&(q<=req)).all())
    def test_budget_reference_uses_only_past(self):
        w,_,_=fixture();b=default_budget(w,'2017-04-01')
        w.loc['2017-04-01':]=999999
        self.assertEqual(default_budget(w,'2017-04-01'),b)
    def test_shared_simulation_deterministic_and_balanced(self):
        w,_,_=fixture();service=ForecastService(w,metadata={'trained_until':'2016-12-31'},sigma=np.ones(2))
        # Simple deterministic service tests inventory arithmetic independently of ML.
        service.predict=lambda origin,horizon=30,method='HGB120':np.full((horizon,2),20.)
        cfg=Settings(budget=1e7,allocation='Lợi ích biên')
        a,h=compare(service,'2017-04-01',30,cfg,1.)
        b,_=compare(service,'2017-04-01',30,cfg,1.)
        pd.testing.assert_frame_equal(a,b)
        self.assertEqual(a.demand.nunique(),1)
        self.assertTrue(a.fill_rate.between(0,1).all())
    def test_bad_simulation_range_rejected(self):
        w,_,_=fixture();service=ForecastService(w,metadata={'trained_until':'2016-12-31'},sigma=np.ones(2))
        for start,days in [('2016-12-31',30),('2017-12-31',30),('2017-04-01',0)]:
            with self.assertRaises(ValueError):compare(service,start,days,Settings(),1.)
