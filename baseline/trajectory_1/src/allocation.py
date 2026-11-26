"""Exact single-receipt counterfactual curves; deterministic block heuristic."""
import numpy as np
from .inventory import project_path

class ObjectiveCurves:
    def __init__(self,stock,scenarios,receipts,lead,cost,holding_rate,shortage_rate,fee,weights=None):
        scenarios=np.asarray(scenarios,float)
        if scenarios.ndim!=3 or not np.isfinite(scenarios).all() or (scenarios<0).any():raise ValueError('Expected scenario x day x pair')
        self.weights=np.full(len(scenarios),1/len(scenarios)) if weights is None else np.asarray(weights,float)
        if self.weights.shape!=(len(scenarios),) or (self.weights<0).any() or not np.isfinite(self.weights).all() or not np.isclose(self.weights.sum(),1):raise ValueError('Invalid scenario weights')
        paths=[project_path(stock,d,receipts) for d in scenarios]
        self.cumulative=np.stack([np.cumsum(p['lost'][lead:],axis=0) for p in paths]) # S,R,N
        self.base_holding=np.stack([p['end_stock'][lead:].sum(0) for p in paths])
        self.cost=np.asarray(cost,float);self.holding=self.cost*holding_rate;self.penalty=self.cost*shortage_rate
        self.fee=float(fee);self.n=len(cost)

    def values(self,j,quantities):
        q=np.asarray(quantities,float).reshape(-1)
        cumulative=self.cumulative[:,:,j]
        lost=np.maximum(0,cumulative[:,-1,None]-q)
        # Exact identity: extra inventory at end k = max(q-cumulative baseline losses through k,0).
        holding=self.base_holding[:,j,None]+np.maximum(0,q[None,None,:]-cumulative[:,:,None]).sum(1)
        return (self.weights[:,None]*(self.penalty[j]*lost+self.holding[j]*holding)).sum(0)+self.fee*(q>0)

    def total(self,q):return float(sum(self.values(j,[x])[0] for j,x in enumerate(q)))

    def matrix_values(self,q):
        q=np.asarray(q,float) # N,K
        c=self.cumulative.transpose(2,0,1) # N,S,R
        lost=np.maximum(0,c[:,:,-1,None]-q[:,None,:])
        holding=self.base_holding.T[:,:,None]+np.maximum(0,q[:,None,None,:]-c[:,:,:,None]).sum(2)
        return (self.weights[None,:,None]*(self.penalty[:,None,None]*lost+self.holding[:,None,None]*holding)).sum(1)+self.fee*(q>0)

def counterfactual_allocate(request,cost,budget,fee,curves):
    request=np.asarray(request,float);cost=np.asarray(cost,float)
    if request.ndim!=1 or request.shape!=cost.shape or not np.isfinite(request).all() or (request<0).any() or (request%1).any() or not np.isfinite(cost).all() or (cost<=0).any() or not np.isfinite([budget,fee]).all() or min(budget,fee)<0:raise ValueError('Invalid allocation inputs')
    request=request.astype(int);n=len(request);q=np.zeros(n,int);cash=float(budget)
    points=[];values=[]
    for j in range(n):
        breaks=curves.cumulative[:,:,j].ravel()
        p=np.unique(np.clip(np.r_[0,1,request[j],np.floor(breaks),np.ceil(breaks)],0,request[j])).astype(int)
        points.append(p);values.append(curves.values(j,p))
    width=max(map(len,points));P=np.zeros((n,width),int);V=np.full((n,width),np.inf)
    for j in range(n):P[j,:len(points[j])]=points[j];V[j,:len(points[j])]=values[j]
    current=np.array([curves.values(j,[0])[0] for j in range(n)]);steps=0
    while True:
        fees=np.where(q==0,fee,0.)
        upper=np.minimum(request,q+np.floor(np.maximum(0,cash-fees)/cost).astype(int))
        dynamic=np.column_stack([upper,np.minimum(upper,q+1)])
        dv=curves.matrix_values(dynamic)
        targets=np.column_stack([P,dynamic]);target_values=np.column_stack([V,dv])
        amounts=targets-q[:,None];spends=amounts*cost[:,None]+fees[:,None]
        gain=current[:,None]-target_values
        feasible=(amounts>0)&(targets<=upper[:,None])&(spends<=cash+1e-7)&(gain>1e-8)
        score=np.where(feasible,gain/np.maximum(spends,1e-30),-np.inf)
        flat=int(np.argmax(score))
        if not np.isfinite(score.flat[flat]):break
        j,k=np.unravel_index(flat,score.shape)
        cash-=float(spends[j,k]);q[j]=targets[j,k];current[j]=target_values[j,k];steps+=1
    spent=float(q@cost)+(q>0).sum()*fee
    if spent>budget+1e-6:raise AssertionError('Budget violated')
    reasons=[]
    for j in range(n):
        if q[j]>=request[j]:reasons.append('TARGET_FILLED');continue
        if cash<cost[j]+(fee if q[j]==0 else 0)-1e-7:reasons.append('BUDGET_LIMIT');continue
        alternatives=np.unique(np.r_[points[j][points[j]>q[j]],q[j]+1])
        # This is an unconstrained single-line improvement test, not a causal budget attribution.
        best=float(np.max(current[j]-curves.values(j,alternatives)))
        reasons.append('BUDGET_LIMIT' if best>1e-8 else 'NON_POSITIVE_OBJECTIVE_GAIN')
    return q,spent,{'allocation_steps':steps,'allocation_reasons':reasons,'objective_after':curves.total(q),'objective_before':curves.total(np.zeros(n,int)),'heuristic':'full-rescore block; stable pair then ascending breakpoint ties; not global optimum'}
