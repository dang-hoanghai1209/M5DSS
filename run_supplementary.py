"""Small POST-EVALUATION diagnostics, never a new default selection."""
import os
os.environ.setdefault('OMP_NUM_THREADS','4')
from pathlib import Path
import json,hashlib,itertools,contextlib,sys
from dataclasses import asdict
import numpy as np
import pandas as pd
from src.data import ROOT,load_sales,to_wide
from src.policy import Settings,allocate,default_budget
from src.inventory import normalize_receipts,project_path,service_need
from src.simulation import simulate
from run_study import CachedService,verify_baseline
from baseline.original.src.policy import plan as old_plan,Settings as OldSettings

OUT=ROOT/'results_supplementary'

def protected():
    hashes=json.loads((ROOT/'baseline/trajectory_1/PROTECTED_HASHES.json').read_text())
    for name,h in hashes.items():
        if hashlib.sha256((ROOT/name).read_bytes()).hexdigest()!=h:raise AssertionError('Protected evidence changed: '+name)
    verify_baseline()
    return len(hashes)

def planner_for(need_mode,buffer_mode,priority_mode,decisions):
    def planner(wide,origin,pred,sigma,inv,orders,cfg):
        old_cfg=OldSettings(**{k:v for k,v in asdict(cfg).items() if k in OldSettings.__dataclass_fields__})
        old_cfg=OldSettings(**{**asdict(old_cfg),'z':cfg.z if buffer_mode=='legacy' else 0.})
        base,_=old_plan(wide,origin,pred,sigma,inv,orders,old_cfg)
        L=cfg.lead;H=L+cfg.review;d=pred*cfg.demand_factor
        a,_,_=normalize_receipts(list(wide.columns),origin,orders,len(pred))
        stock=inv.set_index(['store','item']).reindex(wide.columns).on_hand.to_numpy()
        p=project_path(stock,d,a)
        need=base.need.to_numpy() if need_mode=='aggregate' else service_need(stock,d[:H],a[:H],L)+(np.ceil(cfg.z*sigma*np.sqrt(H)).astype(int) if buffer_mode=='legacy' else 0)
        start,end=(0,L) if priority_mode=='pre' else (L,H)
        priority=p['lost'][start:end].sum(0)/np.maximum(1,d[start:end].sum(0))
        request=np.minimum(need,base.capacity.to_numpy()).astype(int)
        q,spent=allocate(request,base.unit_cost,cfg.budget,cfg.fee,priority,'Cân đối')
        base['quantity']=q;base['need']=need;base['priority']=priority;base['requested']=request
        base['purchase_cost']=q*base.unit_cost;base['order_fee']=np.where(q>0,cfg.fee,0.)
        after=project_path(stock,d[:H],a[:H],q,L)
        decisions.append(dict(origin=str(pd.Timestamp(origin).date()),need_mode=need_mode,buffer_mode=buffer_mode,priority_mode=priority_mode,need_units=int(need.sum()),requested_units=int(request.sum()),quantity_units=int(q.sum()),capacity_gap=int((need-request).sum()),unallocated=int((request-q).sum()),spent=spent,budget=cfg.budget,unused=cfg.budget-spent,pre_lead_forecast_lost=float(p['lost'][:L].sum()),post_lead_forecast_lost_before=float(p['lost'][L:H].sum()),post_lead_forecast_lost_after=float(after['lost'][L:H].sum()),opened_lines=int((q>0).sum())))
        return base,{'calibration_version':'none' if buffer_mode=='none' else 'unvalidated_legacy_formula'}
    return planner

def main():
    if (OUT/'locked_protocol.json').exists():raise RuntimeError('Supplementary evidence exists; never overwrite')
    OUT.mkdir(exist_ok=True);protected()
    protocol=dict(label='POST-EVALUATION diagnostics; not independent evaluation; no default reselection',start='2017-10-01',days=30,budget_factor=.7,factors=dict(need=['aggregate','path'],buffer=['none','legacy'],priority=['pre','post']),allocation='Cân đối',model='unchanged HGB120_train2016_v2',settings=asdict(Settings()),initial_stock_days=14,initial_pipeline='empty',external_conditions='identical actual demand, model, inventory rule, prices, capacity, review dates and cash limit',aggregate_buffer='max(0,ceil(D_H+ceil(z*sigma*sqrt(H))-IP_H))',path_buffer='service_need+ceil(z*sigma*sqrt(H))',caveat='Two different buffer placements, neither a calibrated policy. Interaction includes formula placement.',selection='none: default remains locked V1 Cân đối / safety none')
    (OUT/'locked_protocol.json').write_text(json.dumps(protocol,ensure_ascii=False,indent=2),encoding='utf-8')
    from src.forecast import ForecastService
    loaded=ForecastService.from_disk(to_wide(load_sales()));service=CachedService(loaded.wide,loaded.model,loaded.metadata,loaded.sigma)
    cfg=Settings(budget=default_budget(service.wide,protocol['start'])*.7)
    rows=[];decisions=[];histories=[]
    for nm,bm,pm in itertools.product(['aggregate','path'],['none','legacy'],['pre','post']):
        result,h=simulate(service,protocol['start'],30,cfg,planner=planner_for(nm,bm,pm,decisions))
        result.update(need_mode=nm,buffer_mode=bm,priority_mode=pm,diagnostic_label=protocol['label']);rows.append(result)
        for key,value in [('need_mode',nm),('buffer_mode',bm),('priority_mode',pm)]:h[key]=value
        histories.append(h);print(nm,bm,pm,result['operating_cost'],result['lost_units'],flush=True)
    frame=pd.DataFrame(rows);frame.to_csv(OUT/'factorial_metrics.csv',index=False)
    pd.DataFrame(decisions).to_csv(OUT/'review_decisions.csv',index=False)
    pd.concat(histories).to_csv(OUT/'daily_history.csv',index=False)
    # Paired conditional effects, not attribution to a single mechanism.
    effects=[]
    for factor,low,high in [('need_mode','aggregate','path'),('buffer_mode','none','legacy'),('priority_mode','pre','post')]:
        others=[x for x in ['need_mode','buffer_mode','priority_mode'] if x!=factor]
        for values,g in frame.groupby(others):
            a=g[g[factor]==low].iloc[0];b=g[g[factor]==high].iloc[0]
            effects.append(dict(factor=factor,conditions=str(dict(zip(others,values))),delta_operating_cost=float(b.operating_cost-a.operating_cost),delta_lost_units=int(b.lost_units-a.lost_units),delta_purchase=float(b.purchase-a.purchase),direction=high+' minus '+low))
    pd.DataFrame(effects).to_csv(OUT/'conditional_effects.csv',index=False)
    # Forecast error on the representative 30-day case, known only retrospectively.
    forecasts=[]
    for o in pd.date_range('2017-10-01',periods=5,freq='7D'):
        p=service.predict(o,30);actual=service.wide.loc[pd.date_range(o,periods=14)].to_numpy();e=actual-p[:14]
        forecasts.append(dict(origin=str(o.date()),forecast_14_total=float(p[:14].sum()),actual_14_total=float(actual.sum()),bias_actual_minus_pred=float(e.mean()),mae=float(abs(e).mean())))
    pd.DataFrame(forecasts).to_csv(OUT/'forecast_diagnostics.csv',index=False)
    original=pd.read_csv(ROOT/'results_trajectory/evaluation.csv')
    for need,buffer,priority,variant in [('aggregate','legacy','pre','V0_original'),('path','none','post','V1_path')]:
        old=original[(original.start=='2017-10-01')&(original.budget_factor==.7)&(original.variant==variant)].iloc[0]
        new=frame[(frame.need_mode==need)&(frame.buffer_mode==buffer)&(frame.priority_mode==priority)].iloc[0]
        for key in ['operating_cost','lost_units','purchase','ordering_cost','end_inventory','pipeline']:assert np.isclose(old[key],new[key]),(variant,key)
    (OUT/'verification.json').write_text(json.dumps(dict(exit_code=0,cases=8,anchors_match_published=True,protected_artifacts=protected(),default_reselected=False),indent=2),encoding='utf-8')

if __name__=='__main__':
    OUT.mkdir(exist_ok=True)
    with (OUT/'execution.log').open('x',encoding='utf-8') as log,contextlib.redirect_stdout(log),contextlib.redirect_stderr(log):
        try:main()
        except BaseException:
            import traceback;traceback.print_exc();raise
