import sys,unittest,itertools,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import numpy as np
import pandas as pd
from src.allocation import ObjectiveCurves,counterfactual_allocate
from src.inventory import project_path
from src.policy import plan,Settings
from src.uncertainty import ScenarioSet
from test_core import fixture

class AllocationTrajectoryTests(unittest.TestCase):
    def test_exact_curves_against_daily_kernel(self):
        rng=np.random.default_rng(33);s=rng.uniform(0,10,(3,14,4));a=rng.integers(0,8,(14,4));i=np.arange(4)*3;c=np.arange(1,5)*100
        curves=ObjectiveCurves(i,s,a,7,c,.01,.5,20)
        for q in [np.zeros(4,int),np.arange(4)*7,np.full(4,60)]:
            direct=0
            for d in s:
                p=project_path(i,d,a,q,7)
                direct+=float((p['lost'][7:].sum(0)*c*.5+p['end_stock'][7:].sum(0)*c*.01).sum())/len(s)
            direct+=(q>0).sum()*20
            self.assertAlmostEqual(curves.total(q),direct,places=7)
            np.testing.assert_allclose(curves.matrix_values(q[:,None])[:,0],[curves.values(j,[q[j]])[0] for j in range(4)])
    def test_small_exhaustive_reference_and_constraints(self):
        rng=np.random.default_rng(6)
        for _ in range(12):
            n=3;r=rng.integers(0,5,n);c=rng.integers(1,8,n);b=int(rng.integers(0,50));fee=3
            curves=ObjectiveCurves(np.zeros(n),rng.uniform(0,4,(2,4,n)),np.zeros((4,n)),1,c,.01,.5,fee)
            q,spent,info=counterfactual_allocate(r,c,b,fee,curves)
            candidates=[x for x in itertools.product(*(range(v+1) for v in r)) if np.dot(x,c)+fee*np.count_nonzero(x)<=b]
            optimum=min(curves.total(x) for x in candidates)
            self.assertGreaterEqual(curves.total(q)+1e-7,optimum);self.assertLessEqual(curves.total(q),curves.total(np.zeros(n))+1e-7)
            self.assertLessEqual(spent,b+1e-7);self.assertTrue(((q>=0)&(q<=r)).all())
            q2,_,_=counterfactual_allocate(r,c,b,fee,curves);np.testing.assert_array_equal(q,q2)
    def test_old_heap_regression_rescores_cash(self):
        d=np.zeros((1,14,3));d[0,7]=[4,4,7];c=np.array([19000,18000,10000])
        curves=ObjectiveCurves(np.zeros(3),d,np.zeros((14,3)),7,c,.001,10.,20000)
        q,spent,_=counterfactual_allocate([4,4,7],c,136000,20000,curves)
        self.assertEqual(q.tolist(),[4,0,2]);self.assertEqual(spent,136000)
        # At the actual default penalty, opening another line has negative net gain.
        default=ObjectiveCurves(np.zeros(3),d,np.zeros((14,3)),7,c,.001,.5,20000)
        q,spent,_=counterfactual_allocate([4,4,7],c,136000,20000,default)
        self.assertEqual(q.tolist(),[4,0,0]);self.assertEqual(spent,96000)
    def test_safety_valued_on_paths_not_endpoint(self):
        s=np.array([[[10.],[0.],[0.]],[[20.],[0.],[0.]]]);a=np.array([[0.],[100.],[0.]])
        curves=ObjectiveCurves([0],s,a,0,[100],.01,.5,0)
        self.assertAlmostEqual(curves.values(0,[10])[0]-curves.values(0,[20])[0],235.)
    def test_quantile_and_prelead_recomputed(self):
        w,inv,orders=fixture();pred=np.full((30,2),20.);scenarios=np.stack([pred,pred*2])
        artifact=ScenarioSet(scenarios,np.array([.5,.5]),list(w.columns),'2017-03-31','synthetic-test-only')
        cfg=Settings(safety_mode='residual',allocation='Phản thực tế',budget=1e9,fee=0)
        result,_=plan(w,'2017-04-01',pred,np.ones(2),inv,orders,cfg,scenario_set=artifact)
        self.assertEqual(result.service_need[0],140);self.assertEqual(result.need[0],266)
        self.assertEqual(result.safety_increment[0],126)
        artifact.labels_end='2017-04-01'
        with self.assertRaises(ValueError):plan(w,'2017-04-01',pred,np.ones(2),inv,orders,cfg,scenario_set=artifact)
    def test_policy_before_after_and_future_invariance(self):
        w,inv,orders=fixture();p=np.full((30,2),20.);cfg=Settings(allocation='Phản thực tế',fee=0,budget=1e9)
        out,info=plan(w,'2017-04-01',p,np.ones(2),inv,orders,cfg)
        self.assertEqual(out.lost_reduction[0],140);self.assertEqual(out.lost_after_lead_after[0],0)
        w.loc['2017-04-01':]=999999
        again,_=plan(w,'2017-04-01',p,np.ones(2),inv,orders,cfg)
        np.testing.assert_array_equal(out.quantity,again.quantity)
        np.testing.assert_array_equal(info['lost_before'][:7],info['lost_after'][:7])
    def test_replay_full_inputs(self):
        from src.provenance import capture,replay
        w,inv,orders=fixture();pred=np.full((30,2),20.);cfg=Settings(allocation='Phản thực tế',fee=0)
        a,info=plan(w,'2017-04-01',pred,np.ones(2),inv,orders,cfg)
        inputs=capture(w,'2017-04-01',pred,np.ones(2),inv,orders,cfg,{'model_version':'synthetic'})
        b,again=replay(inputs)
        pd.testing.assert_frame_equal(a,b)
        np.testing.assert_allclose(info['projected_stock_after'],again['projected_stock_after'])

if __name__=='__main__':unittest.main()
