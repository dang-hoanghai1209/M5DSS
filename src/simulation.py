"""Mô phỏng mất doanh số, dùng chung hàm plan với giao diện."""
from dataclasses import replace,asdict
import json
import numpy as np
import pandas as pd
from .policy import plan,catalog,allocate
from .inventory import step_day,project_path,normalize_receipts
from .decision import decide
from .versions import metadata,RELEASE_VERSION

def simulate(service,start,days,settings,policy='DSS',actual_factor=1.0,planner=None,method='HGB120',initial_stock_days=14,scenario_provider=None,decision_observer=None):
    settings.validate(30);wide=service.wide;start=pd.Timestamp(start)
    end=start+pd.Timedelta(days=days-1)
    if days<1 or start<=pd.Timestamp(service.metadata['trained_until']) or end>wide.index.max():
        raise ValueError('Mô phỏng cần ngày sau huấn luyện và đủ nhu cầu thực trong lịch sử.')
    if actual_factor<=0 or not np.isfinite(actual_factor):raise ValueError('Hệ số nhu cầu thực phải dương.')
    cat=catalog(wide,start);mu=cat.mean_reference.to_numpy();pairs=list(wide.columns)
    stock=np.ceil(initial_stock_days*mu);initial=stock.copy();pending={};history=[];total_ordered=np.zeros(len(pairs))
    loss=np.zeros(len(pairs));served_total=np.zeros(len(pairs));hold=order_fee=purchase=0;stockout_days=0;max_spend=0.
    fixed=np.ceil(settings.review*mu).astype(int);opened=0;early_loss=0.;review_count=0;review_configs=[];calibrations=set()
    for day in pd.date_range(start,end):
        review_spend=0.;review_lines=0
        stock+=pending.pop(day,np.zeros(len(pairs)))
        if (day-start).days%settings.review==0:
            inv=pd.DataFrame({'store':cat.store,'item':cat.item,'on_hand':stock})
            orderrows=[]
            for eta,qty in pending.items():
                for j in np.flatnonzero(qty):
                    orderrows.append({'store':pairs[j][0],'item':pairs[j][1],'qty':qty[j],
                                      'expected_at':eta,'status':'open'})
            orders=pd.DataFrame(orderrows,columns=['store','item','qty','expected_at','status'])
            if policy=='Fixed':
                fp=service.predict(day,30,method)
                # Fixed's legacy risk rule is invariant to the DSS planner/mode.
                receipts,_,_=normalize_receipts(pairs,day,orders,len(fp))
                base=project_path(stock,fp*settings.demand_factor,receipts)
                priority=base['lost'][:settings.lead].sum(0)/np.maximum(1,(fp*settings.demand_factor)[:settings.lead].sum(0))
                q,spend=allocate(np.minimum(fixed,catalog(wide,day).capacity),cat.unit_cost,
                                settings.budget,settings.fee,priority,'Ưu tiên rủi ro')
            else:
                if planner is None or planner is plan:
                    result,info=decide(service,day,inv,orders,settings,method,scenario_provider)
                else:
                    if settings.safety_mode=='residual':raise ValueError('External planner has no residual contract')
                    fp=service.predict(day,30,method)
                    result,info=planner(wide,day,fp,service.sigma,inv,orders,settings)
                calibrations.add(info.get('calibration_version','external-unspecified'))
                review_configs.append(dict(origin=str(day.date()),settings=asdict(settings),calibration_version=info.get('calibration_version','external-unspecified')))
                if decision_observer is not None:decision_observer(day,inv.copy(),orders.copy(),result,info)
                q=result.quantity.to_numpy()
                spend=float(result.purchase_cost.sum()+result.order_fee.sum())
            if spend>settings.budget+.01:raise AssertionError('Vượt ngân sách trong mô phỏng.')
            max_spend=max(max_spend,spend)
            review_spend=spend;review_lines=int((q>0).sum());opened+=review_lines;review_count+=1
            eta=day+pd.Timedelta(days=settings.lead)
            pending[eta]=pending.get(eta,np.zeros(len(pairs)))+q
            total_ordered+=q;purchase+=float(q@cat.unit_cost);order_fee+=float((q>0).sum()*settings.fee)
        demand=np.round(wide.loc[day].to_numpy()*actual_factor)
        stock,served,missing=step_day(stock,demand,np.zeros_like(stock))
        loss+=missing;served_total+=served;stockout_days+=int((missing>0).sum())
        if (day-start).days<settings.lead:early_loss+=float(missing.sum())
        hold+=float(stock@(cat.unit_cost.to_numpy()*settings.holding_rate))
        history.append({'date':day,'inventory':float(stock.sum()),'lost':float(missing.sum()),
                        'served':float(served.sum()),'review_spend':review_spend,'opened_lines':review_lines})
    pipeline=sum(pending.values(),np.zeros(len(pairs)))
    assert np.allclose(initial+total_ordered,stock+served_total+pipeline)
    shortage=float(loss@(cat.unit_cost.to_numpy()*settings.shortage_rate))
    total=float(loss.sum()+served_total.sum())
    model_version=service.metadata.get('model_version','unspecified') if method=='HGB120' else method
    versions=metadata(settings.allocation if policy!='Fixed' else 'Ưu tiên rủi ro',model_version,','.join(sorted(calibrations)) if calibrations else 'not_used_by_fixed',policy_version='fixed-previous-year-1' if policy=='Fixed' else 'trajectory-1' if planner is None or planner is plan else 'external-planner')
    history=pd.DataFrame(history)
    for key,value in versions.items():history[key]=value
    return {'policy':policy,'fill_rate':float(served_total.sum()/total) if total else 1.,
            'lost_units':int(loss.sum()),'stockout_sku_days':stockout_days,
            'avg_inventory':float(history.inventory.mean()),
            'end_inventory':int(stock.sum()),'pipeline':int(pipeline.sum()),'purchase':purchase,
            'holding_cost':hold,'ordering_cost':order_fee,'shortage_cost':shortage,
            'operating_cost':hold+order_fee+shortage,'demand':int(total),'allocation':settings.allocation if policy=='DSS' else 'Ưu tiên rủi ro',
            'start':str(start.date()),'days':days,'budget_per_review':settings.budget,
            'reference_year':start.year-1,'version':RELEASE_VERSION,**versions,
            'effective_settings':json.dumps(asdict(settings),sort_keys=True),
            'review_configurations':json.dumps(review_configs,sort_keys=True),
            'actual_demand_factor':actual_factor,'lead_information':'known before decision; not surprise delay',
            'fixed_ignored_settings':'allocation,safety_mode,alpha,z' if policy=='Fixed' else '',
            'initial_inventory':int(initial.sum()),'ordered_units':int(total_ordered.sum()),
            'served_units':int(served_total.sum()),'max_review_spend':float(max_spend),
            'lost_before_first_eta':early_loss,'lost_after_first_eta':float(loss.sum())-early_loss,
            'cash_outflow':purchase+order_fee,'opened_lines':opened,'review_count':review_count,
            'unused_budget':review_count*settings.budget-purchase-order_fee,
            'end_inventory_value':float(stock@cat.unit_cost),'pipeline_value':float(pipeline@cat.unit_cost),
            'forecast_method':method,'initial_stock_days':initial_stock_days,
            'stock_balance_error':float((initial+total_ordered-stock-served_total-pipeline).sum())},history

def compare(service,start,days,settings,actual_factor,scenario_provider=None,method='HGB120'):
    results=[];histories=[]
    for policy in ['Fixed','DSS']:
        r,h=simulate(service,start,days,settings,policy,actual_factor,method=method,scenario_provider=scenario_provider)
        results.append(r);h['policy']=policy;histories.append(h)
    return pd.DataFrame(results),pd.concat(histories,ignore_index=True)
