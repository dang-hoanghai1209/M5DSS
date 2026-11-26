"""Locked retrospective policy study; no fitting, no operational DB access."""
import os
os.environ.setdefault('OMP_NUM_THREADS','4')
from pathlib import Path
import json,hashlib,time,itertools,sys,contextlib,platform
from dataclasses import asdict
import numpy as np
import pandas as pd
from src.data import load_sales,to_wide,ROOT
from src.forecast import ForecastService
from src.policy import Settings,plan,default_budget,catalog
from src.simulation import simulate
from src.inventory import project_path
from src.allocation import ObjectiveCurves,counterfactual_allocate
from baseline.original.src.policy import plan as original_plan,Settings as OriginalSettings

OUT=ROOT/'results_trajectory'

class CachedService(ForecastService):
    def predict(self,origin,horizon=30,method='HGB120'):
        if not hasattr(self,'cache'):self.cache={}
        key=(str(pd.Timestamp(origin)),horizon,method)
        if key not in self.cache:self.cache[key]=super().predict(origin,horizon,method)
        return self.cache[key]

def original(*args):
    args=list(args);args[-1]=OriginalSettings(**{k:v for k,v in asdict(args[-1]).items() if k in OriginalSettings.__dataclass_fields__})
    return original_plan(*args)

def verify_baseline():
    root=ROOT/'baseline/original';manifest=json.loads((root/'BASELINE_HASHES.json').read_text())
    bad=[name for name,h in manifest.items() if hashlib.sha256((root/name).read_bytes()).hexdigest()!=h]
    if bad:raise RuntimeError('Baseline changed: '+str(bad))
    for folder in ['data','models']:
        for name,h in manifest.items():
            if name.startswith(folder+'/') and hashlib.sha256((ROOT/name).read_bytes()).hexdigest()!=h:raise RuntimeError('Original data/model changed')

def calibration(service,protocol):
    origins=protocol['calibration_origins'];res=[];diagnostics=[]
    for o in origins:
        pred=service.predict(o,30);actual=service.wide.loc[pd.date_range(o,periods=30)].to_numpy()
        res.append(actual-pred)
    residual=np.stack(res);nonoverlap=[]
    for o in map(pd.Timestamp,origins):
        if not nonoverlap or o>=nonoverlap[-1]+pd.Timedelta(days=30):nonoverlap.append(o)
    meta=dict(version='residual-q1-2017-research-1',model_version=service.metadata['model_version'],origins=origins,labels_end=str((pd.Timestamp(origins[-1])+pd.Timedelta(days=29)).date()),nonoverlapping_origins=len(nonoverlap),eligible=len(nonoverlap)>=12,pairs=[list(p) for p in service.wide.columns],pooling='none',normalization='none',overlap='weekly origins, overlapping 30-day windows; not independent samples',quantile='linear; ceil once',seed=42,scenarios=len(origins),limitation='Q1 too short for >=12 nonoverlapping paths; V3 not promoted or evaluated. Synthetic tests validate code only.')
    np.savez_compressed(OUT/'residual_paths.npz',residual=residual)
    (OUT/'residual_paths.json').write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding='utf-8')
    for a,b in [(0,7),(7,14),(0,14),(0,30)]:
        cumulative=residual[:,a:b].sum(1)
        diagnostics.append(dict(start=a,end=b,origins=len(origins),nonoverlap=len(nonoverlap),mean_bias=float(cumulative.mean()),std_across_origins_mean=float(cumulative.std(0,ddof=1).mean()),q90_pooled_diagnostic_only=float(np.quantile(cumulative,.9)),rmse=float(np.sqrt((cumulative**2).mean()))))
    pd.DataFrame(diagnostics).to_csv(OUT/'calibration_diagnostics.csv',index=False)
    print('Calibration:',meta['nonoverlapping_origins'],'nonoverlapping windows; eligible=',meta['eligible'],flush=True)

def small_reference():
    rng=np.random.default_rng(42);rows=[]
    for case in range(40):
        n=2+case%3;r=rng.integers(0,9,n);c=rng.integers(1,9,n);fee=int(rng.integers(0,9));budget=int(rng.integers(0,100))
        scenarios=rng.uniform(0,6,(2,5,n));a=rng.integers(0,4,(5,n));initial=rng.integers(0,4,n)
        curves=ObjectiveCurves(initial,scenarios,a,1,c,.01,.5,fee)
        t=time.perf_counter();q,spent,_=counterfactual_allocate(r,c,budget,fee,curves)
        feasible=[x for x in itertools.product(*(range(v+1) for v in r)) if np.dot(x,c)+fee*np.count_nonzero(x)<=budget]
        optimum=min(curves.total(x) for x in feasible);value=curves.total(q)
        rows.append(dict(case=case,pairs=n,objective=value,optimum=optimum,gap=value-optimum,spent=spent,budget=budget,seconds=time.perf_counter()-t,quantity=json.dumps(q.tolist())))
    pd.DataFrame(rows).to_csv(OUT/'exhaustive_reference.csv',index=False)

def run_case(service,start,days,bfactor,variant,profile=None,stress=None):
    profile=profile or {};lead=10 if stress=='lead10' else 7
    config=Settings(lead=lead,budget=default_budget(service.wide,start)*bfactor,allocation='Phản thực tế' if variant=='V2_counterfactual' else 'Cân đối',**{k:v for k,v in profile.items() if k in ['fee','holding_rate','shortage_rate']})
    policy='Fixed' if variant=='Fixed' else 'DSS'
    planner=original if variant in ['V0_original','Fixed'] else plan
    method='MA28' if variant=='MA28_path' else 'HGB120'
    before=time.perf_counter()
    score,hist=simulate(service,start,days,config,policy,1.2 if stress=='unannounced_demand120' else 1.,planner=planner,method=method,initial_stock_days=2 if stress=='initial_stock2days' else 14)
    score.update(variant=variant,budget_factor=bfactor,elapsed_seconds=time.perf_counter()-before,cost_profile=profile.get('name','base'),stress=stress or 'none')
    hist['variant']=variant;hist['start']=start;hist['budget_factor']=bfactor;hist['cost_profile']=score['cost_profile'];hist['stress']=score['stress']
    print(start,bfactor,variant,score['fill_rate'],score['operating_cost'],round(score['elapsed_seconds'],2),'s',flush=True)
    return score,hist

def main():
    OUT.mkdir(exist_ok=True)
    if (OUT/'locked_protocol.json').exists():raise RuntimeError('Study already started; do not overwrite locked evidence')
    verify_baseline();p=json.loads((ROOT/'experiment_protocol.json').read_text(encoding='utf-8'))
    p['source_hashes']={str(x.relative_to(ROOT)):hashlib.sha256(x.read_bytes()).hexdigest() for x in (ROOT/'src').glob('*.py')}
    p['model_sha256']=hashlib.sha256((ROOT/'models/hgb120.joblib').read_bytes()).hexdigest()
    (OUT/'locked_protocol.json').write_text(json.dumps(p,ensure_ascii=False,indent=2),encoding='utf-8')
    loaded=ForecastService.from_disk(to_wide(load_sales()));service=CachedService(loaded.wide,loaded.model,loaded.metadata,loaded.sigma)
    calibration(service,p);small_reference()
    cat=catalog(service.wide,'2017-04-01');inv=cat[['store','item']].copy();inv['on_hand']=0
    t=time.perf_counter();plan(service.wide,'2017-04-01',service.predict('2017-04-01'),service.sigma,inv,pd.DataFrame(columns=['store','item','qty','expected_at','status']),Settings(allocation='Phản thực tế'))
    (OUT/'performance.json').write_text(json.dumps(dict(pairs=500,nominal_decision_seconds=time.perf_counter()-t,scenario_count=1),indent=2),encoding='utf-8')
    dev=[];histories=[]
    for start in p['development_starts']:
        for b in p['budget_factors']:
            for v in p['variants']:
                score,h=run_case(service,start,p['days'],b,v);dev.append(score);histories.append(h)
    development=pd.DataFrame(dev);development.to_csv(OUT/'development.csv',index=False)
    totals=development[development.variant.isin(p['candidate_defaults'])].groupby('variant').operating_cost.sum().to_dict()
    selected='V2_counterfactual' if totals['V2_counterfactual']<totals['V1_path']-1 else 'V1_path'
    selection=dict(selected_variant=selected,selected_allocation='Phản thực tế' if selected=='V2_counterfactual' else 'Cân đối',criterion=p['selection'],development_costs=totals,protocol_sha256=hashlib.sha256((OUT/'locked_protocol.json').read_bytes()).hexdigest(),locked_before_evaluation=True)
    (OUT/'development_selection.json').write_text(json.dumps(selection,ensure_ascii=False,indent=2),encoding='utf-8')
    print('DEFAULT LOCKED',selection,flush=True)
    final=[]
    for start in p['evaluation_starts']:
        for b in p['budget_factors']:
            for v in p['variants']:
                score,h=run_case(service,start,p['days'],b,v);final.append(score);histories.append(h)
    pd.DataFrame(final).to_csv(OUT/'evaluation.csv',index=False)
    extras=[]
    for profile in p['cost_sensitivity_evaluation']['profiles']:
        for v in ['V0_original','V1_path','V2_counterfactual','Fixed']:
            score,h=run_case(service,'2017-10-01',p['days'],.7,v,profile);extras.append(score);histories.append(h)
    for stress in p['stress_evaluation']['scenarios']:
        for v in ['V0_original','V1_path','V2_counterfactual','Fixed']:
            score,h=run_case(service,'2017-10-01',p['days'],.7,v,stress=stress);extras.append(score);histories.append(h)
    pd.DataFrame(extras).to_csv(OUT/'sensitivity_stress.csv',index=False)
    pd.concat(histories).to_csv(OUT/'daily_history.csv',index=False)
    summary=dict(selection=selection,development_cases=len(dev),evaluation_cases=len(final),sensitivity_stress_cases=len(extras),v3='not run: insufficient independent calibration paths',environment=dict(python=sys.version,platform=platform.platform()),caveat=p['caveat'])
    (OUT/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    print('COMPLETED',summary,flush=True)

if __name__=='__main__':
    OUT.mkdir(exist_ok=True)
    with (OUT/'execution.log').open('x',encoding='utf-8') as log,contextlib.redirect_stdout(log),contextlib.redirect_stderr(log):
        try:main()
        except BaseException:
            import traceback;traceback.print_exc();raise
