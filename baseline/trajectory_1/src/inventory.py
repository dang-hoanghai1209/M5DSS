"""Pure daily lost-sales arithmetic. All arrays have explicit pair ordering."""
import numpy as np
import pandas as pd

TOL=1e-9

def nonnegative(value,name):
    x=np.asarray(value,dtype=float)
    if not np.isfinite(x).all() or (x<0).any():raise ValueError(f'{name}: finite nonnegative values required')
    return x

def normalize_receipts(pairs,origin,orders,horizon):
    origin=pd.Timestamp(origin).normalize();lookup={p:j for j,p in enumerate(pairs)}
    if len(lookup)!=len(pairs):raise ValueError('Duplicate pairs')
    arrivals=np.zeros((horizon,len(pairs)));total=np.zeros(len(pairs));outside=np.zeros(len(pairs));seen=set()
    for row in orders.itertuples():
        if getattr(row,'status','open')!='open':continue
        if hasattr(row,'order_id'):
            if row.order_id in seen:raise ValueError('Duplicate order_id')
            seen.add(row.order_id)
        key=(row.store,row.item)
        if key not in lookup:raise ValueError('Invalid order pair')
        qty=float(row.qty);eta=pd.Timestamp(row.expected_at)
        if not np.isfinite(qty) or qty<0 or qty%1:raise ValueError('Invalid receipt quantity')
        if pd.isna(eta) or eta.tzinfo is not None:raise ValueError('Đơn chờ thiếu ngày dự kiến nhận hợp lệ.')
        k=(eta.normalize()-origin).days
        if k<0:raise ValueError('Có đơn quá hạn; nhận hoặc dời lịch trước khi lập kế hoạch.')
        j=lookup[key];total[j]+=qty
        if k<horizon:arrivals[k,j]+=qty
        else:outside[j]+=qty
    return arrivals,total,outside

def step_day(stock,demand,receipts):
    stock=nonnegative(stock,'stock');demand=nonnegative(demand,'demand');receipts=nonnegative(receipts,'receipts')
    if stock.shape!=demand.shape or stock.shape!=receipts.shape:raise ValueError('Mismatched day vectors')
    available=stock+receipts;served=np.minimum(available,demand)
    return available-served,served,demand-served

def project_path(stock,demand,receipts,quantity=None,lead=0):
    stock=nonnegative(stock,'stock').copy();demand=nonnegative(demand,'demand');receipts=nonnegative(receipts,'receipts')
    if stock.ndim!=1 or demand.ndim!=2 or demand.shape!=receipts.shape or demand.shape[1]!=len(stock):raise ValueError('Expected day x pair arrays')
    if not isinstance(lead,int) or lead<0:raise ValueError('Invalid lead')
    q=np.zeros_like(stock) if quantity is None else nonnegative(quantity,'quantity')
    if q.shape!=stock.shape or (q%1).any():raise ValueError('Quantity must be integer pair vector')
    ending=[];served=[];lost=[]
    for k in range(len(demand)):
        stock,s,l=step_day(stock,demand[k],receipts[k]+(q if k==lead else 0))
        ending.append(stock.copy());served.append(s);lost.append(l)
    return {'end_stock':np.asarray(ending),'served':np.asarray(served),'lost':np.asarray(lost)}

def service_need(stock,demand,receipts,lead):
    path=project_path(stock,demand,receipts)
    return np.ceil(np.maximum(0,path['lost'][lead:].sum(0)-TOL)).astype(np.int64)

def compare_paths(stock,demand,receipts,quantity,lead):
    before=project_path(stock,demand,receipts)
    after=project_path(stock,demand,receipts,quantity,lead)
    return before,after
