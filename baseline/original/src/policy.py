"""Công thức DSS và phân bổ. Thuần Python, không phụ thuộc Streamlit."""
from dataclasses import dataclass,asdict
import math
import numpy as np
import pandas as pd

@dataclass(frozen=True)
class Settings:
    lead: int=7
    review: int=7
    z: float=1.645
    budget: float=3_000_000_000
    fee: float=20_000
    demand_factor: float=1.0
    allocation: str='Cân đối'
    holding_rate: float=.001
    shortage_rate: float=.5

    def validate(self,horizon=30):
        if not isinstance(self.lead,int) or not isinstance(self.review,int) or self.lead<1 or self.review<1:
            raise ValueError('Lead time và chu kỳ phải là số nguyên dương.')
        if self.lead+self.review>horizon:
            raise ValueError('Lead time + chu kỳ vượt độ dài dự báo.')
        values=[self.z,self.budget,self.fee,self.demand_factor,self.holding_rate,self.shortage_rate]
        if not np.isfinite(values).all() or min(values)<0 or self.demand_factor<=0:
            raise ValueError('Tham số phải hữu hạn, không âm; hệ số nhu cầu phải > 0.')
        if self.allocation not in ['Cân đối','Ưu tiên rủi ro','Lợi ích biên']:
            raise ValueError('Phương pháp phân bổ không hợp lệ.')
        return self

def catalog(wide,origin):
    history=wide.loc[wide.index<pd.Timestamp(origin)]
    reference=history.loc[history.index.year==pd.Timestamp(origin).year-1]
    mean=(reference if len(reference) else history.iloc[-28:]).mean().to_numpy()
    pairs=list(wide.columns)
    return pd.DataFrame({'store':[x[0] for x in pairs],'item':[x[1] for x in pairs],
                         'unit_cost':[10000+1000*(x[1]%10) for x in pairs],
                         'capacity':np.ceil(14*mean).astype(int),'mean_reference':mean,'mean28':history.iloc[-28:].mean().to_numpy()})

def allocate(request,cost,budget,fee,priority,mode='Cân đối'):
    request=np.asarray(request,int);cost=np.asarray(cost,float);priority=np.asarray(priority,float)
    if (request<0).any() or (cost<=0).any() or not np.isfinite(cost).all():
        raise ValueError('Lượng yêu cầu hoặc giá không hợp lệ.')
    n=len(request);q=np.zeros(n,dtype=int);cash=float(budget)
    # Cấp theo tỷ trọng trước để hạn chế bỏ đói các mã đứng cuối danh sách.
    if mode=='Cân đối' and (request>0).any():
        active=np.flatnonzero(request>0)
        unitbudget=max(0,cash-len(active)*fee)
        ratio=min(1,unitbudget/max(1,float(request@cost)))
        q=np.floor(request*ratio).astype(int)
        cash-=float(q@cost)+int((q>0).sum())*fee
    order=np.lexsort((np.arange(n),-priority))
    for j in order:
        extra_fee=fee if q[j]==0 else 0
        possible=math.floor(max(0,cash-extra_fee)/cost[j])
        extra=min(int(request[j]-q[j]),possible)
        if extra>0:
            q[j]+=extra;cash-=extra*cost[j]+extra_fee
    spent=float(q@cost)+int((q>0).sum())*fee
    if spent>budget+1e-6:raise AssertionError('Vượt ngân sách.')
    return q,spent

def marginal_allocate(request, cost, budget, fee, deficits, lead, settings, weights=None):
    """Greedy daily demand blocks; only shortages avoidable after arrival count.

    Score = (weighted avoided-shortage penalty - holding until consumption) /
    (purchase cost + opening fee). Re-score after every day-block. Safety stock
    is lower priority than forecast shortages. Heuristic, not integer optimum.
    """
    import heapq
    request=np.asarray(request,int);cost=np.asarray(cost,float)
    weights=np.ones(len(request)) if weights is None else np.asarray(weights,float)
    if weights.shape!=request.shape or not np.isfinite(weights).all() or (weights<=0).any():
        raise ValueError('Trọng số ưu tiên phải hữu hạn và dương.')
    blocks=[]
    for j in range(len(request)):
        remaining=int(request[j]);parts=[]
        for k in range(lead, min(len(deficits),lead+settings.review)):
            qty=min(remaining,int(np.ceil(deficits[k,j])))
            if qty:
                benefit=cost[j]*(settings.shortage_rate*weights[j]-settings.holding_rate*(k-lead))
                parts.append([qty,max(0.,benefit),k]);remaining-=qty
        if remaining:parts.append([remaining,0.,lead+settings.review])
        blocks.append(parts)
    q=np.zeros(len(request),int);cash=float(budget);heap=[]
    def push(j):
        if not blocks[j]:return
        qty,benefit,k=blocks[j][0]
        affordable=int(max(0,cash-(fee if q[j]==0 else 0))//cost[j])
        size=min(qty,affordable)
        if size<=0:return
        score=benefit*size/(cost[j]*size+(fee if q[j]==0 else 0))
        # Chronological ties, then larger unmet fraction, then stable pair order.
        heapq.heappush(heap,(-score,k,-float(deficits[lead:,j].sum()/max(1,request[j])),j))
    for j in range(len(request)):push(j)
    while heap:
        _,_,_,j=heapq.heappop(heap)
        qty,benefit,k=blocks[j][0]
        extra_fee=fee if q[j]==0 else 0
        amount=min(qty,int(max(0,cash-extra_fee)//cost[j]))
        if amount<=0:continue
        # Spending changes affordability but not the ordering of positive benefits
        # within a day's constant block. This is a deterministic block heuristic.
        q[j]+=amount;cash-=amount*cost[j]+extra_fee
        blocks[j][0][0]-=amount
        if blocks[j][0][0]==0:blocks[j].pop(0)
        push(j)
    spent=float(q@cost)+(q>0).sum()*fee
    if spent>budget+1e-6:raise AssertionError('Vượt ngân sách.')
    return q,float(spent)

def default_budget(wide, origin, review=7):
    cat=catalog(wide,origin)
    return float(1.10*(review*cat.mean_reference*cat.unit_cost).sum())

def plan(wide,origin,prediction,sigma,inventory,orders,settings,item_weights=None):
    origin=pd.Timestamp(origin).normalize()
    prediction=np.asarray(prediction,float)
    if prediction.ndim!=2:raise ValueError('Dự báo phải là ma trận ngày × chuỗi.')
    settings.validate(len(prediction))
    if prediction.shape[1]!=wide.shape[1] or not np.isfinite(prediction).all() or (prediction<0).any():
        raise ValueError('Ma trận dự báo không hợp lệ.')
    n=wide.shape[1];pairs=list(wide.columns);lookup={x:i for i,x in enumerate(pairs)}
    inv=inventory.set_index(['store','item']).reindex(wide.columns)
    if inv.on_hand.isna().any() or not np.isfinite(inv.on_hand.to_numpy()).all() or (inv.on_hand<0).any() or (inv.on_hand%1!=0).any():
        raise ValueError('Tồn kho không đầy đủ hoặc âm.')
    stock=inv.on_hand.to_numpy(dtype=float)
    sigma=np.asarray(sigma,float)
    if sigma.shape!=(n,) or not np.isfinite(sigma).all() or (sigma<0).any():
        raise ValueError('Sigma không hợp lệ.')
    fp=prediction*settings.demand_factor
    L=settings.lead;H=L+settings.review
    # Protection covers origin through origin+H-1, inclusive. Keep the full
    # pipeline for reporting, but only timely receipts can cover this period.
    arrivals=np.zeros_like(fp);onorder=np.zeros(n);late=np.zeros(n)
    protection_orders=np.zeros(n);lead_orders=np.zeros(n)
    for row in orders.itertuples():
        if getattr(row,'status','open')!='open':continue
        key=(int(row.store),int(row.item))
        if key not in lookup:raise ValueError('Đơn chờ có mã không hợp lệ.')
        qty=float(row.qty)
        if not math.isfinite(qty) or qty<0 or qty%1:raise ValueError('Lượng đơn chờ không hợp lệ.')
        expected=pd.Timestamp(row.expected_at)
        if pd.isna(expected):raise ValueError('Đơn chờ thiếu ngày dự kiến nhận.')
        offset=(expected.normalize()-origin).days
        if offset<0:raise ValueError('Có đơn quá hạn. Nhận hàng hoặc cập nhật ngày về trước khi lập kế hoạch.')
        j=lookup[key];onorder[j]+=qty
        if offset<H:protection_orders[j]+=qty
        if offset<L:lead_orders[j]+=qty
        if offset<len(fp):arrivals[offset,j]+=qty
        else:late[j]+=qty
    # Nhận hàng trong ngày mốc trước khi xem xét đặt.
    ip=stock+protection_orders
    ip_lead=stock+lead_orders
    ssL=np.ceil(settings.z*sigma*np.sqrt(L));ssH=np.ceil(settings.z*sigma*np.sqrt(H))
    rop=fp[:L].sum(0)+ssL;target=fp[:H].sum(0)+ssH
    raw=np.maximum(0,np.ceil(target-ip)).astype(int)
    cat=catalog(wide,origin)
    capped=np.minimum(raw,cat.capacity.to_numpy()).astype(int)
    running=stock.copy();first=[None]*n;earlyshort=np.zeros(n)
    path=[];deficits=[]
    for k in range(len(fp)):
        running+=arrivals[k]
        missing=np.maximum(0,fp[k]-running)
        deficits.append(missing.copy())
        if k<L:earlyshort+=missing
        for j in np.flatnonzero(missing>1e-9):
            if first[j] is None:first[j]=(origin+pd.Timedelta(days=k)).strftime('%Y-%m-%d')
        # Không mang lượng thiếu thành nợ trong mô phỏng mất doanh số.
        running=np.maximum(0,running-fp[k])
        path.append(running.copy())
    priority=earlyshort/np.maximum(1,fp[:L].sum(0))
    deficits=np.array(deficits)
    if settings.allocation=='Lợi ích biên':
        qty,spent=marginal_allocate(capped,cat.unit_cost.to_numpy(),settings.budget,settings.fee,
                                   deficits,L,settings,item_weights)
    else:
        qty,spent=allocate(capped,cat.unit_cost,settings.budget,settings.fee,priority,settings.allocation)
    out=cat.copy();out['on_hand']=stock.astype(int);out['on_order']=onorder.astype(int)
    out['on_order_protection']=protection_orders.astype(int)
    out['on_order_outside_protection']=(onorder-protection_orders).astype(int)
    out['inventory_position_protection']=ip.astype(int)
    out['protection_end']=(origin+pd.Timedelta(days=H-1)).strftime('%Y-%m-%d')
    out['demand_lead']=fp[:L].sum(0);out['demand_protection']=fp[:H].sum(0)
    out['safety_stock']=ssH.astype(int);out['rop']=np.ceil(rop).astype(int)
    out['target']=np.ceil(target).astype(int);out['need']=raw;out['requested']=capped
    out['quantity']=qty;out['unfunded']=capped-qty;out['capacity_gap']=raw-capped
    out['avoidable_shortage']=deficits[L:H].sum(0)
    out['item_weight']=np.ones(n) if item_weights is None else item_weights
    out['priority']=priority;out['first_shortage']=first
    out['latest_order']=[(pd.Timestamp(x)-pd.Timedelta(days=L)).strftime('%Y-%m-%d') if x else '' for x in first]
    out['alert']=np.where(earlyshort>0,'Cao',np.where((ip_lead<=rop)|(raw>0),'Trung bình','Thấp'))
    out['purchase_cost']=qty*cat.unit_cost;out['order_fee']=np.where(qty>0,settings.fee,0)
    out['expected_at']=(origin+pd.Timedelta(days=L)).strftime('%Y-%m-%d')
    reasons=[]
    for j,row in out.iterrows():
        parts=[]
        if earlyshort[j]>0:parts.append('Có thể thiếu trước khi đơn mới về')
        if raw[j]==0:parts.append('Tồn và hàng về trong kỳ bảo vệ đủ mức mục tiêu; vẫn cần xem ngày thiếu')
        else:parts.append(f'Cần {raw[j]} để đạt mức mục tiêu {int(out.target[j])}')
        if onorder[j]>protection_orders[j]:
            parts.append(f'{int(onorder[j]-protection_orders[j])} đơn vị về ngoài kỳ bảo vệ, không trừ khỏi lượng cần kỳ này')
        if late[j]>0:parts.append('Có hàng về ngoài cả kỳ dự báo; vẫn giữ trong danh sách đơn chờ')
        if raw[j]>capped[j]:parts.append('Bị giới hạn cung ứng')
        if qty[j]<capped[j]:parts.append('Chưa cấp đủ do ngân sách')
        if settings.allocation=='Lợi ích biên':parts.append('Ưu tiên thiếu có thể tránh sau khi hàng mới về trên mỗi đồng chi phí')
        if qty[j]>0:parts.append(f'Đề xuất {qty[j]} đơn vị')
        reasons.append('; '.join(parts))
    out['reason']=reasons
    return out,{'spent':spent,'remaining':settings.budget-spent,'projected_stock':np.array(path),'allocation_version':'v2.0'}

def settings_dict(settings):
    return asdict(settings)
