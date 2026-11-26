"""Verify measured v2 outputs, inventory conservation, budgets and locked selection."""
from src.data import ROOT
import json
import numpy as np,pandas as pd

def check():
    out=ROOT/'results';s=pd.read_csv(out/'simulation_metrics_v2.csv')
    assert len(s)==48
    assert (s.demand==s.served_units+s.lost_units).all()
    assert (s.initial_inventory+s.ordered_units==s.served_units+s.end_inventory+s.pipeline).all()
    assert np.allclose(s.stock_balance_error,0)
    assert (s.max_review_spend<=s.budget_per_review+.01).all()
    assert np.allclose(s.operating_cost,s.holding_cost+s.ordering_cost+s.shortage_cost)
    assert s.groupby(['start','scenario']).demand.nunique().eq(1).all()
    d=pd.read_csv(out/'development_metrics.csv')
    selected=d.groupby('mode').operating_cost.sum().idxmin()
    protocol=json.loads((out/'protocol_locked.json').read_text(encoding='utf-8'))
    assert selected==protocol['selected_allocation']
    f=pd.read_csv(out/'forecast_metrics.csv');p=pd.read_csv(out/'forecast_predictions.csv')
    from src.forecast import metrics
    for name in p.columns:
        if name not in ['HGB60','HGB120','MA28','Seasonal Naive 7']:continue
        actual=metrics(p.actual,p[name])
        recorded=f[(f.split=='test')&(f.horizon==30)&(f.model==name)].iloc[0]
        for key,val in actual.items():assert np.isclose(val,recorded[key])
    checks=pd.DataFrame([{'check':'demand_balance','cases':48,'result':'PASS'},
      {'check':'stock_balance','cases':48,'result':'PASS'},
      {'check':'per_review_budget','cases':48,'result':'PASS'},
      {'check':'cost_components','cases':48,'result':'PASS'},
      {'check':'same_scenario_demand','cases':12,'result':'PASS'},
      {'check':'development_selection','cases':1,'result':'PASS'},
      {'check':'forecast_csv_metrics','cases':4,'result':'PASS'}])
    checks.to_csv(out/'invariant_checks_v2.csv',index=False);print(checks.to_string(index=False))
if __name__=='__main__':check()
