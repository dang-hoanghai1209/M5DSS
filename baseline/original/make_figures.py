from pathlib import Path
import json
import numpy as np,pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from matplotlib.patches import FancyBboxPatch
from src.data import ROOT,load_sales

def save(fig,name):
    fig.tight_layout();fig.savefig(ROOT/'assets'/name,dpi=170,bbox_inches='tight');plt.close(fig)

def figures():
    (ROOT/'assets').mkdir(exist_ok=True)
    d=load_sales();out=ROOT/'results'
    plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10})
    fig,ax=plt.subplots(figsize=(9,3));g=d.groupby(d.date.dt.to_period('M')).sales.sum()
    ax.plot(g.index.to_timestamp(),g.values,color='#245b78');ax.set(title='Monthly sales 2013–2017',ylabel='Units');save(fig,'monthly.png')
    fig,axs=plt.subplots(1,2,figsize=(9,3.3))
    d.groupby(d.date.dt.month).sales.mean().plot.bar(ax=axs[0],rot=0,color='#245b78')
    d.groupby(d.date.dt.dayofweek).sales.mean().plot.bar(ax=axs[1],rot=0,color='#59866d')
    axs[0].set(title='Average sales by month',xlabel='Month',ylabel='Units / store-item-day')
    axs[1].set(title='Average sales by weekday',xlabel='0 Monday to 6 Sunday',ylabel='Units / store-item-day');save(fig,'seasonality.png')
    fig,ax=plt.subplots(figsize=(8,3));d.groupby('store').sales.sum().plot.bar(ax=ax,rot=0,color='#245b78');ax.set(ylabel='Units',title='Sales by store');save(fig,'stores.png')
    p=pd.read_csv(out/'forecast_predictions.csv',parse_dates=['date','origin'])
    p=p[(p.origin=='2017-04-01')&(p.store==1)&(p.item==1)]
    fig,ax=plt.subplots(figsize=(9,3));ax.plot(p.date,p.actual,label='Actual');ax.plot(p.date,p.HGB120,label='HGB120');ax.legend();ax.set(ylabel='Units',title='Store 1 / Item 1 — April 2017');ax.xaxis.set_major_locator(mdates.DayLocator(interval=7));ax.xaxis.set_major_formatter(mdates.DateFormatter('%d/%m'));save(fig,'forecast.png')
    h=pd.read_csv(out/'simulation_history_v2.csv',parse_dates=['date']);chosen=json.loads((out/'protocol_locked.json').read_text())['selected_allocation']
    h=h[(h.start=='2017-04-01')&(h.scenario=='Base')&((h.policy=='Fixed')|((h.policy=='DSS')&(h['mode']==chosen)))]
    fig,axs=plt.subplots(2,1,figsize=(9,5),sharex=True)
    for pol,g in h.groupby('policy'):
        axs[0].plot(g.date,g.inventory,label=pol);axs[1].plot(g.date,g.lost.cumsum(),label=pol)
    axs[0].set(ylabel='End-day inventory',title='v2 Base — April–June 2017');axs[0].legend();axs[1].set(ylabel='Cumulative lost units');save(fig,'simulation.png')
    s=pd.read_csv(out/'simulation_metrics_v2.csv');s=s[s.scenario=='BudgetMinus30']
    fig,ax=plt.subplots(figsize=(9,3.5))
    labels=['Fixed','Risk DSS','Balanced DSS','Marginal DSS'];starts=s.start.unique();x=np.arange(len(starts));width=.2
    for i,(pol,mode) in enumerate([('Fixed','Ưu tiên rủi ro'),('DSS','Ưu tiên rủi ro'),('DSS','Cân đối'),('DSS','Lợi ích biên')]):
        vals=[100*s[(s.start==start)&(s.policy==pol)&(s['mode']==mode)].iloc[0].fill_rate for start in starts]
        ax.bar(x+(i-1.5)*width,vals,width,label=labels[i])
    ax.set(xticks=x,xticklabels=starts,ylabel='Fill rate (%)',title='Budget reduced 30% — all methods retained');ax.set_ylim(0,105);ax.legend(ncol=2);save(fig,'budget_comparison.png')
    # Exact module topology and actual SQLite schema, rendered deterministically.
    def diagram(name,nodes,edges):
        fig,ax=plt.subplots(figsize=(9,4 if name=='database.png' else 5));ax.set(xlim=(0,10),ylim=((1.8,5.9) if name=='database.png' else (0,6)));ax.axis('off')
        for key,(x,y,label) in nodes.items():
            ax.add_patch(FancyBboxPatch((x,y),2.6,.8,boxstyle='round,pad=.08',facecolor='#eef3f6',edgecolor='#245b78'))
            ax.text(x+1.3,y+.4,label,ha='center',va='center',fontsize=9)
        for a,b in edges:
            x,y,_=nodes[a];xx,yy,_=nodes[b]
            dx=xx-x;dy=yy-y
            scale=max(abs(dx)/1.42,abs(dy)/.5)
            start=(x+1.3+dx/scale,y+.4+dy/scale)
            end=(xx+1.3-dx/scale,yy+.4-dy/scale)
            ax.annotate('',xy=end,xytext=start,arrowprops=dict(arrowstyle='->',color='#667788'))
        save(fig,name)
    diagram('architecture.png',{
      'a':(.3,4.6,'CSV sales / model artifacts'),'b':(3.7,4.6,'src.forecast'),'c':(7,4.6,'Streamlit app.py'),
      'd':(.3,2.5,'Notebook / research.py'),'e':(3.7,2.5,'src.policy / simulation'),'f':(7,2.5,'src.storage / SQLite'),
      'g':(3.7,.4,'CSV results / report')},[('a','b'),('a','d'),('b','c'),('c','e'),('c','f'),('d','e'),('e','g'),('b','e')])
    diagram('database.png',{
      'a':(.3,4.6,'snapshot\nas_of + store + item'),'b':(3.7,4.6,'revision\nas_of → value'),'c':(7,4.6,'orders\norder_id, run_id, status'),
      'd':(.3,2.5,'runs\nrun_id, revision, params'),'e':(3.7,2.5,'budget_ledger\nrun_id UNIQUE, amount'),'f':(7,2.5,'audit\naction, detail, timestamp')},[('a','b'),('b','d'),('d','c'),('d','e'),('e','f')])
if __name__=='__main__':figures()
