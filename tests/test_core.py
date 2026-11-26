import sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from dataclasses import replace
import numpy as np,pandas as pd
from src.data import validate_inventory
from src.forecast import feature_matrix
from src.policy import Settings,allocate,plan
from src.storage import Repository

def fixture():
    dates=pd.date_range('2015-01-01','2017-12-31')
    wide=pd.DataFrame(np.full((len(dates),2),20.),index=dates,
                      columns=pd.MultiIndex.from_tuples([(1,1),(1,2)]))
    inv=pd.DataFrame({'store':[1,1],'item':[1,2],'on_hand':[60,400]})
    orders=pd.DataFrame(columns=['store','item','qty','expected_at','status'])
    return wide,inv,orders

class CoreTests(unittest.TestCase):
    def test_no_future_leakage(self):
        w,_,_=fixture();x=feature_matrix(w,'2017-04-01',30)
        changed=w.copy();changed.loc['2017-04-01':]=999999
        np.testing.assert_array_equal(x,feature_matrix(changed,'2017-04-01',30))
    def test_forecast_beyond_history(self):
        w,_,_=fixture()
        self.assertEqual(feature_matrix(w,'2018-01-01',30).shape,(60,12))
    def test_formula_and_capacity(self):
        w,inv,orders=fixture()
        out,info=plan(w,'2017-04-01',np.full((30,2),20.),np.array([8.,8.]),inv,orders,Settings(budget=1e9))
        self.assertEqual(out.need.tolist(),[140,0])
        self.assertEqual(out.quantity.tolist(),[140,0])
        self.assertEqual(out.alert[0],'Cao')
    def test_late_receipt_does_not_hide_shortage(self):
        w,inv,orders=fixture()
        orders=pd.DataFrame([{'store':1,'item':1,'qty':300,'expected_at':'2017-04-10','status':'open'}])
        out,_=plan(w,'2017-04-01',np.full((30,2),20.),np.array([8.,8.]),inv,orders,Settings(budget=1e9))
        self.assertEqual(out.need[0],40)
        self.assertEqual(out.alert[0],'Cao')
        self.assertEqual(out.first_shortage[0],'2017-04-04')
    def test_zero_budget(self):
        q,s=allocate([10,20],[100,200],0,20,[1,.5])
        self.assertEqual(q.sum(),0);self.assertEqual(s,0)
    def test_fee_budget_boundary(self):
        q,s=allocate([170],[10000],1000000,20000,[1],'Ưu tiên rủi ro')
        self.assertEqual(q[0],98);self.assertEqual(s,1000000)
    def test_balanced_allocation(self):
        q,s=allocate([100,100],[10,10],1000,0,[1,0],'Cân đối')
        self.assertEqual(q.tolist(),[50,50]);self.assertEqual(s,1000)
    def test_invalid_horizon(self):
        with self.assertRaises(ValueError):Settings(lead=21,review=14).validate()
    def test_invalid_inventory(self):
        for qty in [-1,float('nan'),1.5]:
            with self.assertRaises(ValueError):
                validate_inventory(pd.DataFrame({'store':[1],'item':[1],'on_hand':[qty]}),[(1,1)])
    def test_order_and_revision_transactions(self):
        w,inv,orders=fixture()
        with tempfile.TemporaryDirectory() as temp:
            r=Repository(Path(temp)/'app.db');r.seed(w,'2017-04-01')
            rev=r.rev('2017-04-01')
            result,_=plan(w,'2017-04-01',np.full((30,2),20.),np.array([8.,8.]),inv,orders,Settings(budget=1e9))
            run=r.save_run('2017-04-01',rev,{'budget_total':1e9,'fee':20000},result)
            r.update_inventory('2017-04-01',inv,[(1,1),(1,2)],rev)
            with self.assertRaises(ValueError):r.approve(run)
            run=r.save_run('2017-04-01',r.rev('2017-04-01'),{'budget_total':1e9,'fee':20000},result)
            count=r.approve(run);self.assertEqual(count,1)
            with self.assertRaises(ValueError):r.approve(run)
    def test_receive_once(self):
        w,inv,orders=fixture()
        with tempfile.TemporaryDirectory() as temp:
            r=Repository(Path(temp)/'app.db');r.seed(w,'2017-04-01')
            before=r.inventory('2017-04-01').set_index(['store','item']).loc[(1,2),'on_hand']
            r.add_order('2017-04-01',1,2,100,'2017-04-01',list(w.columns),r.rev('2017-04-01'))
            order=r.orders('2017-04-01').query("run_id=='manual'").iloc[0]
            r.receive('2017-04-01',order.order_id)
            after=r.inventory('2017-04-01').set_index(['store','item']).loc[(1,2),'on_hand']
            self.assertEqual(after-before,100)
            with self.assertRaises(ValueError):r.receive('2017-04-01',order.order_id)

if __name__=='__main__':unittest.main()
