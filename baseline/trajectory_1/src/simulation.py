"""Mô phỏng mất doanh số, dùng chung hàm plan với giao diện."""
from dataclasses import replace
import numpy as np
import pandas as pd
from .policy import plan,catalog,allocate
from .inventory import step_day,project_path,normalize_receipts

def simulate(service,start,days,settings,policy='DSS',actual_factor=1.0,planner=None,method='HGB120',initial_stock_days=14):
    settings.validate(30);wide=service.wide;start=pd.Timestamp(start)
    end=start+pd.Timedelta(days=days-1)
    if days<1 or start<=pd.Timestamp(service.metadata['trained_until']) or end>wide.index.max():
        raise ValueError('Mô phỏng cần ngày sau huấn luyện và đủ nhu cầu thực trong lịch sử.')
    if actual_factor<=0 or not np.isfinite(actual_factor):raise ValueError('Hệ số nhu cầu thực phải dương.')
    cat=catalog(wide,start);mu=cat.mean_reference.to_numpy();pairs=list(wide.columns)
    stock=np.ceil(initial_stock_days*mu);initial=stock.copy();pending={};history=[];total_ordered=np.zeros(len(pairs))
    loss=np.zeros(len(pairs));served_total=np.zeros(len(pairs));hold=order_fee=purchase=0;stockout_days=0;max_spend=0.
    fixed=np.ceil(settings.review*mu).astype(int);opened=0;early_loss=0.;review_count=0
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
            fp=service.predict(day,30,method)
            if policy=='Fixed':
                # Fixed's legacy risk rule is invariant to the DSS planner/mode.
                receipts,_,_=normalize_receipts(pairs,day,orders,len(fp))
                base=project_path(stock,fp*settings.demand_factor,receipts)
                priority=base['lost'][:settings.lead].sum(0)/np.maximum(1,(fp*settings.demand_factor)[:settings.lead].sum(0))
                q,spend=allocate(np.minimum(fixed,catalog(wide,day).capacity),cat.unit_cost,
                                settings.budget,settings.fee,priority,'Ưu tiên rủi ro')
            else:
                result,_=(planner or plan)(wide,day,fp,service.sigma,inv,orders,settings)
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
    return {'policy':policy,'fill_rate':float(served_total.sum()/total) if total else 1.,
            'lost_units':int(loss.sum()),'stockout_sku_days':stockout_days,
            'avg_inventory':float(np.mean([x['inventory'] for x in history])),
            'end_inventory':int(stock.sum()),'pipeline':int(pipeline.sum()),'purchase':purchase,
            'holding_cost':hold,'ordering_cost':order_fee,'shortage_cost':shortage,
            'operating_cost':hold+order_fee+shortage,'demand':int(total),'allocation':settings.allocation if policy=='DSS' else 'Ưu tiên rủi ro',
            'start':str(start.date()),'days':days,'budget_per_review':settings.budget,
            'reference_year':start.year-1,'version':'v2.0',
            'initial_inventory':int(initial.sum()),'ordered_units':int(total_ordered.sum()),
            'served_units':int(served_total.sum()),'max_review_spend':float(max_spend),
            'lost_before_first_eta':early_loss,'lost_after_first_eta':float(loss.sum())-early_loss,
            'cash_outflow':purchase+order_fee,'opened_lines':opened,'review_count':review_count,
            'unused_budget':review_count*settings.budget-purchase-order_fee,
            'end_inventory_value':float(stock@cat.unit_cost),'pipeline_value':float(pipeline@cat.unit_cost),
            'forecast_method':method,'initial_stock_days':initial_stock_days,
            'stock_balance_error':float((initial+total_ordered-stock-served_total-pipeline).sum())},pd.DataFrame(history)

def compare(service,start,days,settings,actual_factor):
    results=[];histories=[]
    for policy in ['Fixed','DSS']:
        r,h=simulate(service,start,days,settings,policy,actual_factor)
        results.append(r);h['policy']=policy;histories.append(h)
    return pd.DataFrame(results),pd.concat(histories,ignore_index=True)
