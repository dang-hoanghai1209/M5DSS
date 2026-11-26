import sys,unittest,json,tempfile
from pathlib import Path
from dataclasses import replace,asdict
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import numpy as np
import pandas as pd
from test_core import fixture
from src.policy import Settings,plan
from src.forecast import ForecastService
from src.decision import decide,default_policy,ResidualProvider
from src.uncertainty import ScenarioSet,load_scenarios
from src.provenance import capture,replay
from src.simulation import simulate
from src.versions import RELEASE_VERSION,RESULT_SCHEMA_VERSION

class RefinementTests(unittest.TestCase):
    def setUp(self):
        self.w,self.inv,self.orders=fixture()
        self.service=ForecastService(self.w,metadata={'trained_until':'2016-12-31','model_version':'synthetic'},sigma=np.ones(2)*2)
        self.service.predict=lambda origin,horizon=30,method='HGB120':np.full((horizon,2),20.+(pd.Timestamp(origin)-pd.Timestamp('2017-04-01')).days)
    def test_none_z_does_not_change_decision(self):
        for mode in ['Cân đối','Phản thực tế']:
            cfg=Settings(z=0,safety_mode='none',allocation=mode)
            a,_=decide(self.service,'2017-04-01',self.inv,self.orders,cfg)
            b,_=decide(self.service,'2017-04-01',self.inv,self.orders,replace(cfg,z=3))
            for key in ['need','quantity','service_need']:np.testing.assert_array_equal(a[key],b[key])
            self.assertTrue((a.safety_increment==0).all())
    def test_legacy_margin_exact_and_fallback_label(self):
        cfg=Settings(z=.8,lead=3,review=5,safety_mode='legacy_margin')
        a,_=decide(self.service,'2017-04-01',self.inv,self.orders,cfg)
        np.testing.assert_array_equal(a.safety_increment,np.ceil(.8*self.service.sigma*np.sqrt(8)))
        b,info=decide(self.service,'2017-04-01',self.inv,self.orders,replace(cfg,safety_mode='residual'))
        np.testing.assert_array_equal(a.quantity,b.quantity)
        self.assertIn('unavailable_or_ineligible',info['calibration_version'])
        self.assertTrue(b.reason_codes.str.contains('UNCERTAINTY_FALLBACK').all())
    def test_capture_legacy_calibration_metadata_without_adapter(self):
        cfg=Settings(safety_mode='legacy_margin')
        pred=self.service.predict('2017-04-01')
        a,info=plan(self.w,'2017-04-01',pred,self.service.sigma,self.inv,self.orders,cfg)
        saved=capture(self.w,'2017-04-01',pred,self.service.sigma,self.inv,self.orders,cfg,self.service.metadata)
        self.assertEqual(saved['versions']['calibration_version'],info['calibration_version'])
        b,_=replay(saved);pd.testing.assert_frame_equal(a,b)
    def test_full_settings_and_same_input_adapter(self):
        cfg=Settings(lead=3,review=5,z=.7,fee=11.,demand_factor=1.1,allocation='Phản thực tế',safety_mode='legacy_margin',alpha=.82,holding_rate=.003,shortage_rate=.4,budget=2e6)
        a,info=decide(self.service,'2017-04-01',self.inv,self.orders,cfg)
        b,_=plan(self.w,'2017-04-01',self.service.predict('2017-04-01'),self.service.sigma,self.inv,self.orders,cfg,model_version='synthetic')
        pd.testing.assert_frame_equal(a,b);self.assertEqual(info['effective_settings'],asdict(cfg))
        inputs=capture(self.w,'2017-04-01',info['prediction_input'],self.service.sigma,self.inv,self.orders,cfg,self.service.metadata,decision_metadata=info)
        again,_=replay(inputs);pd.testing.assert_frame_equal(a,again)
    def test_residual_rebuilt_each_review_and_adapter_parity(self):
        calls=[]
        def provider(origin,prediction,pairs):
            calls.append((str(pd.Timestamp(origin).date()),prediction.copy()))
            return ScenarioSet(np.stack([prediction,prediction+1]),np.array([.5,.5]),pairs,str((pd.Timestamp(origin)-pd.Timedelta(days=1)).date()),'synthetic-out-of-sample')
        cfg=Settings(lead=2,review=2,z=.3,fee=13.,demand_factor=1.1,allocation='Phản thực tế',safety_mode='residual',alpha=.82,holding_rate=.003,shortage_rate=.4,budget=2e6)
        observed=[]
        def observer(day,inv,orders,result,info):
            repeated,_=decide(self.service,day,inv,orders,cfg,scenario_provider=provider)
            pd.testing.assert_frame_equal(result,repeated);observed.append(day)
        score,history=simulate(self.service,'2017-04-01',6,cfg,scenario_provider=provider,decision_observer=observer)
        self.assertEqual(len(observed),3);self.assertEqual(score['calibration_version'],'synthetic-out-of-sample')
        self.assertEqual(json.loads(score['effective_settings']),asdict(cfg))
        for day,pred in calls:np.testing.assert_array_equal(pred,self.service.predict(day)*cfg.demand_factor)
        self.assertEqual(len({day for day,_ in calls}),3)
        self.assertNotEqual(calls[0][1].mean(),calls[-1][1].mean())
        self.assertEqual(score['version'],RELEASE_VERSION)
        for key in ['release_version','policy_version','allocation_version','model_version','calibration_version','result_schema_version']:
            self.assertIn(key,history);self.assertIn(key,score)
        self.assertEqual(score['result_schema_version'],RESULT_SCHEMA_VERSION)
    def test_artifact_origin_and_model_guards(self):
        with tempfile.TemporaryDirectory() as temp:
            p=Path(temp)/'residual.npz';np.savez(p,residual=np.ones((2,30,2)))
            meta=dict(eligible=True,labels_end='2017-04-01',pairs=[[1,1],[1,2]],version='test',model_version='synthetic')
            p.with_suffix('.json').write_text(json.dumps(meta))
            self.assertIsNone(load_scenarios(p,np.ones((30,2)),'2017-04-01',[(1,1),(1,2)],model_version='synthetic'))
            with self.assertRaises(ValueError):load_scenarios(p,np.ones((30,2)),'2017-04-02',[(1,1),(1,2)],model_version='wrong')
            with self.assertRaises(ValueError):decide(self.service,'2017-04-02',self.inv,self.orders,Settings(safety_mode='residual'),method='MA28',scenario_provider=ResidualProvider(p,'synthetic'))
    def test_old_provenance_remains_readable_and_evidence_immutable(self):
        root=Path(__file__).resolve().parents[1]
        data=json.loads((root/'results_trajectory/example_inputs.json').read_text(encoding='utf-8'))
        a,_=replay(data);old=pd.read_csv(root/'results_trajectory/example_decision.csv')
        np.testing.assert_array_equal(a.quantity,old.quantity)
        self.assertEqual(a.result_schema_version.iloc[0],RESULT_SCHEMA_VERSION)
        self.assertEqual(default_policy(root,self.service.metadata)['safety_mode'],'none')

if __name__=='__main__':unittest.main()
