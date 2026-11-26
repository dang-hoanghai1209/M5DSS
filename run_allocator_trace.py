"""One post-evaluation replay to inspect the existing allocator stop rule."""
import os
os.environ.setdefault('OMP_NUM_THREADS','4')
import json,contextlib
import numpy as np
import pandas as pd
from src.data import ROOT,load_sales,to_wide
from src.forecast import ForecastService
from src.policy import Settings,default_budget
from src.simulation import simulate
from run_study import CachedService
from run_supplementary import protected

def main():
    out=ROOT/'results_supplementary';protocol=out/'allocator_trace_protocol.json'
    if protocol.exists():raise RuntimeError('Trace already exists; do not overwrite')
    protocol.write_text(json.dumps(dict(label='POST-EVALUATION one-case replay; not reselection',start='2017-10-01',days=30,budget_factor=.7,allocation='Phản thực tế',safety='none',model='unchanged HGB120',purpose='inspect objective gains, fees and nonpositive stopping; same published V2 case'),indent=2),encoding='utf-8')
    loaded=ForecastService.from_disk(to_wide(load_sales()));service=CachedService(loaded.wide,loaded.model,loaded.metadata,loaded.sigma)
    cfg=Settings(budget=default_budget(service.wide,'2017-10-01')*.7,allocation='Phản thực tế');rows=[]
    def observer(day,inv,orders,result,info):
        rows.append(dict(origin=str(day.date()),budget=cfg.budget,spent=info['spent'],remaining=info['remaining'],objective_before=info['objective_before'],objective_after=info['objective_after'],objective_reduction=info['objective_before']-info['objective_after'],steps=info['allocation_steps'],opened_lines=int((result.quantity>0).sum()),fee=float(result.order_fee.sum()),unallocated_units=int(result.unallocated.sum()),nonpositive_lines=int(result.reason_codes.str.contains('NON_POSITIVE_OBJECTIVE_GAIN').sum()),budget_limited_lines=int(result.reason_codes.str.contains('BUDGET_LIMIT').sum())))
    score,_=simulate(service,'2017-10-01',30,cfg,decision_observer=observer)
    old=pd.read_csv(ROOT/'results_trajectory/evaluation.csv');old=old[(old.start=='2017-10-01')&(old.budget_factor==.7)&(old.variant=='V2_counterfactual')].iloc[0]
    for key in ['operating_cost','lost_units','purchase','ordering_cost','end_inventory','pipeline']:assert np.isclose(score[key],old[key]),key
    pd.DataFrame(rows).to_csv(out/'allocator_stop_trace.csv',index=False)
    (out/'allocator_trace_verification.json').write_text(json.dumps(dict(match_published=True,decisions=len(rows),metrics_compared=6,protected=protected(),default_reselected=False),indent=2),encoding='utf-8')
    print(pd.DataFrame(rows).to_string(index=False))

if __name__=='__main__':
    with (ROOT/'results_supplementary/allocator_execution.log').open('x',encoding='utf-8') as log,contextlib.redirect_stdout(log),contextlib.redirect_stderr(log):main()
