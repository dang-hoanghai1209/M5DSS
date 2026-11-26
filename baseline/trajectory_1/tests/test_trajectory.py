import sys,unittest,tempfile,threading,itertools
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import numpy as np
import pandas as pd
from src.inventory import project_path,service_need,normalize_receipts
from src.storage import Repository
from test_core import fixture

class KernelTests(unittest.TestCase):
    def test_equivalent_to_original_arithmetic(self):
        rng=np.random.default_rng(12);d=rng.uniform(0,20,(30,5));a=rng.integers(0,10,(30,5));stock=np.arange(5)*10.;q=np.arange(5)*4
        ref=stock.copy();end=[];lost=[]
        for k in range(30):
            ref+=a[k]+(q if k==7 else 0)
            lost.append(np.maximum(0,d[k]-ref));ref=np.maximum(0,ref-d[k]);end.append(ref.copy())
        path=project_path(stock,d,a,q,7)
        np.testing.assert_allclose(path['end_stock'],end)
        np.testing.assert_allclose(path['lost'],lost)
    def test_required_A_B(self):
        d=np.full((14,1),20.);a=np.zeros_like(d);a[13]=300
        q=service_need([60],d,a,7);self.assertEqual(q.tolist(),[120])
        b=project_path([60],d,a);p=project_path([60],d,a,q,7)
        self.assertEqual(b['lost'][:7].sum(),80);self.assertEqual(b['lost'].sum(),200);self.assertEqual(p['lost'].sum(),80)
        self.assertEqual(service_need([0],d,np.zeros_like(d),7).tolist(),[140])
    def test_random_minimality_conservation_monotonicity(self):
        rng=np.random.default_rng(42)
        for _ in range(70):
            d=rng.uniform(0,6,(14,4));a=rng.integers(0,5,(14,4));i=rng.integers(0,5,4)
            q=service_need(i,d,a,7);b=project_path(i,d,a);p=project_path(i,d,a,q,7)
            self.assertLess(p['lost'][7:].sum(),1e-8)
            less=project_path(i,d,a,np.maximum(0,q-1),7)
            self.assertTrue((less['lost'][7:].sum(0)[q>0]>1e-9).all())
            np.testing.assert_allclose(b['lost'][:7],p['lost'][:7])
            self.assertTrue((p['lost']<=b['lost']+1e-9).all())
            np.testing.assert_allclose(i+a.sum(0)+q,p['served'].sum(0)+p['end_stock'][-1])
    def test_receipt_boundaries(self):
        orders=pd.DataFrame([dict(store=1,item=1,qty=3,expected_at=pd.Timestamp('2017-04-01')+pd.Timedelta(days=k),status='open',order_id=str(k)) for k in [0,7,13,14,30]])
        a,total,out=normalize_receipts([(1,1)],'2017-04-01',orders,14)
        self.assertEqual(a.sum(),9);self.assertEqual(total[0],15);self.assertEqual(out[0],6)
        orders.loc[0,'status']='received';self.assertEqual(normalize_receipts([(1,1)],'2017-04-01',orders,14)[0].sum(),6)

class StorageSafetyTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.r=Repository(Path(self.temp.name)/'test.sqlite');self.w,_,_=fixture();self.day='2017-04-01';self.r.seed(self.w,self.day)
    def tearDown(self):self.temp.cleanup()
    def draft(self,q=1):
        return pd.DataFrame([dict(store=1,item=1,quantity=q,unit_cost=100.,expected_at=self.day)])
    def save(self,rows=None):
        return self.r.save_run(self.day,self.r.rev(self.day),dict(budget_total=120,fee=20),self.draft() if rows is None else rows)
    def test_negative_offset_and_invalid_inputs(self):
        for q in [-1,1.5,np.nan,np.inf]:
            with self.assertRaises(ValueError):self.save(self.draft(q))
        for field,value in [('unit_cost',0),('unit_cost',np.inf),('item',999),('expected_at','2017-03-31')]:
            rows=self.draft();rows[field]=value
            with self.assertRaises(ValueError):self.save(rows)
        with self.assertRaises(ValueError):self.save(pd.concat([self.draft(),self.draft()]))
    def test_boundary_and_repeat(self):
        run=self.save();self.r.approve(run);self.assertEqual(self.r.budget_spent(self.day),120)
        with self.assertRaises(ValueError):self.r.approve(run)
        self.assertEqual(self.r.orders(self.day).query('run_id==@run').qty.sum(),1)
    def test_revalidate_tampered_draft(self):
        run=self.save()
        with self.r.connect() as c:c.execute('UPDATE runs SET rows_json=? WHERE run_id=?',(self.draft(-1).to_json(orient='records'),run))
        with self.assertRaises(ValueError):self.r.approve(run)
        self.assertEqual(self.r.budget_spent(self.day),0)
    def test_atomic_rollback_mid_transaction(self):
        run=self.save()
        with self.r.connect() as c:c.execute("CREATE TRIGGER injected BEFORE INSERT ON orders WHEN NEW.run_id!='demo' BEGIN SELECT RAISE(ABORT,'injected'); END")
        with self.assertRaises(Exception):self.r.approve(run)
        self.assertEqual(self.r.budget_spent(self.day),0)
        self.assertEqual(self.r.runs().set_index('run_id').loc[run,'status'],'draft')
    def test_parallel_approval_same_revision(self):
        a=self.save();b=self.save();barrier=threading.Barrier(2);out=[]
        def worker(run):
            barrier.wait()
            try:self.r.approve(run);out.append('ok')
            except ValueError:out.append('blocked')
        threads=[threading.Thread(target=worker,args=(run,)) for run in [a,b]]
        for t in threads:t.start()
        for t in threads:t.join()
        self.assertEqual(sorted(out),['blocked','ok']);self.assertEqual(self.r.budget_spent(self.day),120)
    def test_connection_closed(self):
        with self.r.connect() as c:c.execute('SELECT 1')
        with self.assertRaises(Exception):c.execute('SELECT 1')
    def test_invalid_fees_and_second_stale_draft(self):
        for fee in [-1,float('nan'),float('inf')]:
            with self.assertRaises(ValueError):self.r.save_run(self.day,self.r.rev(self.day),dict(budget_total=1000,fee=fee),self.draft())
        a=self.save();b=self.save();self.r.approve(a)
        with self.assertRaises(ValueError):self.r.approve(b)
        self.assertEqual(self.r.budget_spent(self.day),120)

if __name__=='__main__':unittest.main()
