from pathlib import Path
import json, time, platform, hashlib
import numpy as np, pandas as pd, sklearn
from sklearn.ensemble import HistGradientBoostingRegressor
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
ROOT=Path(__file__).resolve().parent
DATA=ROOT/'data' if (ROOT/'data/train.csv').exists() else ROOT.parent/'upload'; OUT=ROOT/'results'; AS=ROOT/'assets'
OUT.mkdir(exist_ok=True); AS.mkdir(exist_ok=True)
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10})
df=pd.read_csv(DATA/'train.csv',parse_dates=['date'])
wide=df.pivot(index='date',columns=['store','item'],values='sales').sort_index()
Y=wide.to_numpy(dtype=float); dates=wide.index; pairs=list(wide.columns); N=len(pairs)
stores=np.array([x[0] for x in pairs]); items=np.array([x[1] for x in pairs])
def build(origin,H=30):
 o=dates.get_loc(pd.Timestamp(origin)); rows=[]
 recent=Y[o-28:o].mean(0)
 wdmean=np.stack([Y[np.arange(o-28,o)[dates[o-28:o].dayofweek==w]].mean(0) for w in range(7)])
 yrmean=Y[o-392:o-364].mean(0)
 for h in range(H):
  k=o+h; dt=dates[k]; wd=dt.dayofweek
  rows.append(np.column_stack([stores,items,np.full(N,h+1),np.full(N,wd),
   np.full(N,dt.month),np.full(N,np.sin(2*np.pi*dt.dayofyear/365.25)),
   np.full(N,np.cos(2*np.pi*dt.dayofyear/365.25)), recent,wdmean[wd],
   Y[k-364],Y[k-371],recent/np.maximum(yrmean,1)]))
 return np.vstack(rows).astype('float32'),Y[o:o+H].reshape(-1)
def dataset(origins):
 packs=[build(x) for x in origins]
 return np.vstack([x[0] for x in packs]),np.concatenate([x[1] for x in packs])
train_orig=pd.date_range('2014-02-01','2015-12-01',freq='MS')
val_orig=pd.to_datetime(['2016-01-01','2016-04-01','2016-07-01','2016-10-01'])
test_orig=pd.to_datetime(['2017-01-01','2017-04-01','2017-07-01','2017-10-01'])
# February windows with 30-day horizons overlap March slightly in training only.
Xtr,ytr=dataset(train_orig); Xv,yv=dataset(val_orig); Xt,yt=dataset(test_orig)
def baseline(origins,method):
 ps=[]
 for origin in origins:
  o=dates.get_loc(origin)
  a=np.tile(Y[o-28:o].mean(0),(30,1)) if method=='MA28' else np.tile(Y[o-7:o],(5,1))[:30]
  ps.append(a.reshape(-1))
 return np.concatenate(ps)
def metrics(y,p):
 den=np.abs(y)+np.abs(p)
 return dict(MAE=float(np.mean(abs(y-p))),RMSE=float(np.sqrt(np.mean((y-p)**2))),
 SMAPE=float(100*np.mean(np.divide(2*abs(y-p),den,out=np.zeros_like(y),where=den!=0))))
valpred={m:baseline(val_orig,m) for m in ['MA28','SeasonalNaive7']}
models={}
for it in [60,120]:
 m=HistGradientBoostingRegressor(max_iter=it,max_leaf_nodes=31,learning_rate=.08,
 min_samples_leaf=30,l2_regularization=1,early_stopping=False,random_state=42)
 m.fit(Xtr,ytr); key=f'HGB{it}';models[key]=m;valpred[key]=np.maximum(0,m.predict(Xv))
 print('validation',key,metrics(yv,valpred[key]),flush=True)
valmetrics={k:metrics(yv,p) for k,p in valpred.items()}
best=min(valmetrics,key=lambda k:valmetrics[k]['MAE'])
besthgb=min(models,key=lambda k:valmetrics[k]['MAE'])
# Select before inspecting test. Refit HGB candidates through 2016 for comparison.
Xref,yref=dataset(pd.date_range('2014-02-01','2016-12-01',freq='MS'))
testpred={m:baseline(test_orig,m) for m in ['MA28','SeasonalNaive7']}
refmodels={}
for key in models:
 m=HistGradientBoostingRegressor(max_iter=int(key[3:]),max_leaf_nodes=31,learning_rate=.08,
 min_samples_leaf=30,l2_regularization=1,early_stopping=False,random_state=42)
 m.fit(Xref,yref);refmodels[key]=m;testpred[key]=np.maximum(0,m.predict(Xt))
testmetrics={k:metrics(yt,p) for k,p in testpred.items()}
horizon={}
for key,pr in testpred.items():
 a=yt.reshape(4,30,N);b=pr.reshape(4,30,N)
 horizon[key]={str(h):metrics(a[:,:h].reshape(-1),b[:,:h].reshape(-1)) for h in [7,14,30]}
# operational forecasting uses frozen selected model or baseline, as selected on validation.
def forecast(origin,H=30):
 if best in ['MA28','SeasonalNaive7']:
  o=dates.get_loc(origin)
  return np.tile(Y[o-28:o].mean(0),(H,1)) if best=='MA28' else np.tile(Y[o-7:o],((H+6)//7,1))[:H]
 return np.maximum(0,refmodels[best].predict(build(origin,H)[0])).reshape(H,N)
res=(yv-valpred[best]).reshape(4,30,N)
sigma=res.reshape(-1,N).std(0,ddof=1)
mu=Y[(dates.year==2016)].mean(0)
cost=10000+1000*(items%10); qtyfixed=np.ceil(7*mu).astype(int)
basebudget=float(np.sum(7*mu*cost)*1.10)
def simulate(policy,lead=7,mult=1,budgetmult=1):
 start=dates.get_loc('2017-04-01');end=dates.get_loc('2017-06-30')
 stock=np.ceil(14*mu).astype(float);pending={}; demandtotal=fulfilled=lost=hold=ordercost=purchases=events=0
 hist=[]; orders=[]; totaldays=0; lost_by_item=np.zeros(N)
 for k in range(start,end+1):
  idx=k-start
  stock+=pending.pop(k,np.zeros(N))
  if idx%7==0:
   fp=forecast(dates[k],30)
   onorder=sum(pending.values(),np.zeros(N))
   ip=stock+onorder; ss=np.ceil(1.645*sigma*np.sqrt(lead+7))
   if policy=='DSS': req=np.maximum(0,np.ceil(fp[:lead+7].sum(0)+ss-ip)).astype(int)
   else:req=qtyfixed.copy()
   cap=np.ceil(2*7*mu).astype(int);req=np.minimum(req,cap)
   risk=np.maximum(0,fp[:lead].sum(0)-stock)/np.maximum(1,fp[:lead].sum(0))
   seq=np.lexsort((items,stores,-risk)); cash=basebudget*budgetmult
   q=np.zeros(N,dtype=int)
   for j in seq:
    if req[j]==0:continue
    amount=min(int(req[j]),int(max(0,cash-20000)//cost[j]))
    if amount:
     q[j]=amount;cash-=amount*cost[j]+20000
   pending[k+lead]=pending.get(k+lead,np.zeros(N))+q
   purchases+=float(q@cost); num=int((q>0).sum());events+=num;ordercost+=num*20000
   orders.append({'date':str(dates[k].date()),'units':int(q.sum()),'spend':float(q@cost+num*20000)})
  demand=np.round(Y[k]*mult)
  served=np.minimum(stock,demand); missing=demand-served;stock-=served
  fulfilled+=served.sum();lost+=missing.sum();demandtotal+=demand.sum();lost_by_item+=missing
  totaldays+=int((missing>0).sum())
  hold+=float(stock@(.001*cost))
  hist.append({'date':str(dates[k].date()),'stock':float(stock.sum()),'lost':float(missing.sum())})
 intransit=sum(pending.values(),np.zeros(N))
 result={'policy':policy,'demand':int(demandtotal),'fulfilled':int(fulfilled),'lost_units':int(lost),
 'fill_rate':float(fulfilled/demandtotal),'stockout_sku_days':totaldays,
 'avg_end_day_inventory':float(np.mean([r['stock'] for r in hist])),
 'end_inventory':float(stock.sum()),'pipeline_end':float(intransit.sum()),
 'holding_cost':hold,'ordering_cost':ordercost,'shortage_cost':float(lost_by_item@(.5*cost)),
 'purchases':purchases,'order_events':events}
 result['operating_cost']=result['holding_cost']+result['ordering_cost']+result['shortage_cost']
 return result,hist,orders
sims=[];histories={}
for name,L,m,b in [('Base',7,1,1),('DemandPlus20',7,1.2,1),('LeadTime10',10,1,1),('BudgetMinus30',7,1,.7)]:
 for policy in ['Fixed','DSS']:
  r,h,o=simulate(policy,L,m,b);r['scenario']=name;sims.append(r);histories[name+'_'+policy]=h
  pd.DataFrame(o).to_csv(OUT/(name+'_'+policy+'_orders.csv'),index=False)
pd.DataFrame(sims).to_csv(OUT/'simulation_metrics.csv',index=False)
summary={'versions':{'python':platform.python_version(),'pandas':pd.__version__,'numpy':np.__version__,'sklearn':sklearn.__version__},
'train_samples':len(ytr),'refit_samples':len(yref),'validation_samples':len(yv),'test_samples':len(yt),
'validation':valmetrics,'test':testmetrics,'horizons':horizon,'selected':best,'budget_per_review':basebudget,
'simulations':sims,'sigma_mean':float(sigma.mean()),
'hashes':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in DATA.glob('*.csv')}}
(OUT/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2))
pd.DataFrame(valmetrics).T.to_csv(OUT/'validation_metrics.csv')
pd.DataFrame(testmetrics).T.to_csv(OUT/'test_metrics.csv')
for key,pred in testpred.items():
 pd.DataFrame({'actual':yt,'prediction':pred}).to_csv(OUT/(key+'_test_predictions.csv'),index=False)
print(json.dumps(summary,indent=2),flush=True)

# Charts
fig, axs = plt.subplots(1, 2, figsize=(9, 3.2))

df.groupby(df.date.dt.month).sales.mean().plot.bar(
    ax=axs[0], color='#245b78', rot=0
)
axs[0].set(
    title='Average sales by month',
    xlabel='Month',
    ylabel='Units per store-item-day'
)

df.groupby(df.date.dt.dayofweek).sales.mean().plot.bar(
    ax=axs[1], color='#59866d', rot=0
)
axs[1].set(
    title='Average sales by weekday',
    xlabel='0 Monday to 6 Sunday',
    ylabel='Units per store-item-day'
)

fig.tight_layout()
fig.savefig(AS / 'seasonality.png', dpi=180)
plt.close(fig)
fig,ax=plt.subplots(figsize=(9,3.2));monthly=df.groupby(df.date.dt.to_period('M')).sales.sum()
ax.plot(monthly.index.to_timestamp(),monthly.values,color='#245b78');ax.set(ylabel='Units sold',title='Monthly sales across all stores and items');ax.grid(alpha=.2);fig.tight_layout();fig.savefig(AS/'monthly.png',dpi=180);plt.close(fig)
fig,ax=plt.subplots(figsize=(9,3));g=df.groupby('store').sales.sum();ax.bar(g.index,g/1e6,color='#245b78');ax.set(xticks=g.index,xlabel='Store',ylabel='Million units',title='Total sales by store 2013 to 2017');fig.tight_layout();fig.savefig(AS/'stores.png',dpi=180);plt.close(fig)
fig,ax=plt.subplots(figsize=(9,3)); actual=yt.reshape(4,30,N)[1,:,0]; pred=testpred[best].reshape(4,30,N)[1,:,0]
ax.plot(range(1,31),actual,label='Actual');ax.plot(range(1,31),pred,label='Forecast');ax.set(title=f'Store 1 Item 1 April 2017 - {best}',xlabel='Day',ylabel='Units');ax.legend();fig.tight_layout();fig.savefig(AS/'forecast.png',dpi=180);plt.close(fig)
fig,axs=plt.subplots(2,1,figsize=(9,5),sharex=True)
for pol in ['Fixed','DSS']:
 h=pd.DataFrame(histories['Base_'+pol]);axs[0].plot(pd.to_datetime(h.date),h.stock,label=pol);axs[1].plot(pd.to_datetime(h.date),h.lost.cumsum(),label=pol)
axs[0].set(ylabel='End-day inventory',title='Inventory simulation April to June 2017');axs[1].set(ylabel='Cumulative lost units');axs[0].legend();fig.tight_layout();fig.savefig(AS/'simulation.png',dpi=180);plt.close(fig)
