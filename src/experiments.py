"""Forecast experiments and the original v2 policy study."""
import os
os.environ.setdefault('OMP_NUM_THREADS','4')
from pathlib import Path
from dataclasses import dataclass
import json,hashlib,platform,time
import numpy as np
import pandas as pd
import joblib,sklearn
from sklearn.base import clone
from sklearn.ensemble import HistGradientBoostingRegressor
from .data import ROOT,load_sales,to_wide
from .forecast import ForecastService,feature_matrix,FEATURES,metrics
from .policy import Settings,default_budget,plan
from .simulation import simulate

MODES=['Ưu tiên rủi ro','Cân đối','Lợi ích biên']
SCENARIOS={'Base':(7,1.,1.),'DemandPlus20':(7,1.2,1.),
           'LeadTime10':(10,1.,1.),'BudgetMinus30':(7,1.,.7)}

@dataclass(frozen=True)
class ForecastExperiment:
    training_start: str
    training_until: str
    refit_until: str
    model_dir: Path
    result_dir: Path
    models: tuple[str, ...]
    model_version: str
    extended_metrics: bool = False

    @property
    def origins(self):
        return {
            'train': pd.date_range(self.training_start, self.training_until, freq='MS'),
            'refit': pd.date_range(self.training_start, self.refit_until, freq='MS'),
            'validation': pd.date_range(pd.Timestamp(self.training_until) + pd.Timedelta(days=1),
                                        periods=4, freq='QS-JAN'),
            'test': pd.date_range(pd.Timestamp(self.refit_until) + pd.Timedelta(days=1),
                                  periods=4, freq='QS-JAN'),
        }


KAGGLE = ForecastExperiment(
    '2014-02-01', '2015-12-31', '2016-12-31', ROOT/'models', ROOT/'results',
    ('HGB60', 'HGB120', 'MA28', 'Seasonal Naive 7'), 'HGB120_train2016_v2',
)
M5 = ForecastExperiment(
    '2012-03-01', '2013-12-31', '2014-12-31', ROOT/'models_m5', ROOT/'results_m5',
    ('Seasonal Naive 7', 'HGB120', 'LightGBM'), 'HGB120_m5_train2014_mvp',
    extended_metrics=True,
)


def collect(wide,origins):
    return (np.vstack([feature_matrix(wide,o,30) for o in origins]),
            np.concatenate([wide.loc[pd.date_range(o,periods=30)].to_numpy().reshape(-1) for o in origins]))

def make_model(iterations):
    return HistGradientBoostingRegressor(max_iter=iterations,learning_rate=.08,
        max_leaf_nodes=31,min_samples_leaf=30,l2_regularization=1,early_stopping=False,random_state=42)

class CachedService(ForecastService):
    def predict(self,origin,horizon=30,method='HGB120'):
        if not hasattr(self,'_cache'):self._cache={}
        key=(str(pd.Timestamp(origin)),horizon,method)
        if key not in self._cache:self._cache[key]=super().predict(origin,horizon,method)
        return self._cache[key]

def make_estimators(config):
    estimators = {}
    for name in config.models:
        if name.startswith('HGB'):
            estimators[name] = make_model(int(name.removeprefix('HGB')))
        elif name == 'LightGBM':
            try:
                from lightgbm import LGBMRegressor
            except ImportError as exc:
                raise RuntimeError('Cài LightGBM bằng python -m pip install -r requirements-dev.txt') from exc
            estimators[name] = LGBMRegressor(
                objective='regression', n_estimators=120, learning_rate=.08,
                num_leaves=31, min_child_samples=30, reg_lambda=1, max_bin=255,
                random_state=42, deterministic=True, force_col_wise=True,
                n_jobs=4, verbosity=-1,
            )
    return estimators


def _extra_metrics(wide, origins, actual, prediction):
    # Arrays have shape (origin, forecast day, series). Each scale uses
    # first differences from the observed history before its own origin.
    scales = np.stack([wide.loc[wide.index < day].diff().pow(2).mean().to_numpy()
                       for day in origins])
    valid = np.isfinite(scales) & (scales > 0)
    mse = ((prediction.astype(float) - actual) ** 2).mean(axis=1)
    rmsse = np.sqrt(mse[valid] / scales[valid])
    return {'bias_pred_minus_actual': float(np.mean(prediction - actual)),
            'mean_series_rmsse': float(rmsse.mean()) if rmsse.size else np.nan,
            'rmsse_origin_series_n': int(rmsse.size)}


def evaluate_forecast(wide, config=KAGGLE):
    origins = config.origins
    val, test = origins['validation'], origins['test']
    for split, cutoff in [('train', config.training_until), ('refit', config.refit_until)]:
        if origins[split][-1] + pd.Timedelta(days=29) > pd.Timestamp(cutoff):
            raise ValueError(f'Nhãn {split} vượt ngày chốt huấn luyện.')
    estimators = make_estimators(config)
    x,y=collect(wide,origins['train']);xv,yv=collect(wide,val);xt,yt=collect(wide,test)
    xr,yr=collect(wide,origins['refit'])
    rows=[];predictions={};first_models={};final_models={};val_predictions={}
    baseline = ForecastService(wide)
    for name in config.models:
        if name not in estimators:
            val_predictions[name] = np.concatenate([baseline.predict(o,30,name).reshape(-1) for o in val])
            predictions[name] = np.concatenate([baseline.predict(o,30,name).reshape(-1) for o in test])
            continue
        train_x, val_x, refit_x, test_x = x, xv, xr, xt
        if name == 'LightGBM':
            train_x, val_x, refit_x, test_x = (
                pd.DataFrame(matrix, columns=FEATURES) for matrix in (x, xv, xr, xt)
            )
        first_models[name] = clone(estimators[name]).fit(train_x, y)
        val_predictions[name] = np.maximum(0, first_models[name].predict(val_x))
        final_models[name] = clone(estimators[name]).fit(refit_x, yr)
        predictions[name] = np.maximum(0, final_models[name].predict(test_x))
    for name in predictions:
        for split,actual,pred in [('validation',yv,val_predictions[name]),('test',yt,predictions[name])]:
            for h in [7,14,30]:
                a = actual.reshape(len(origins[split]),30,-1)[:,:h]
                p = pred.reshape(len(origins[split]),30,-1)[:,:h]
                scores = metrics(a.reshape(-1), p.reshape(-1))
                if config.extended_metrics:
                    scores.update(_extra_metrics(wide, origins[split], a, p))
                rows.append(dict(model=name,split=split,horizon=h,n=a.size,**scores))
    sigma=(yv-val_predictions['HGB120']).reshape(-1,len(wide.columns)).std(0,ddof=1)
    meta={'model_version':config.model_version,'trained_until':config.refit_until,
        'training_last_target':str((origins['refit'][-1]+pd.Timedelta(days=29)).date()),'features':FEATURES,'pairs':[list(p) for p in wide.columns],
        'sklearn':sklearn.__version__,'validation':metrics(yv,val_predictions['HGB120']),
        'note':'Chosen by validation MAE; sigma uses four 2016 windows. Policy development sigma uses Jan 2016 only.'}
    if config.extended_metrics:
        meta['note'] = 'Fixed HGB120 comparator. Sigma is based on 2014 validation; policy was not run.'
    config.model_dir.mkdir(exist_ok=True)
    joblib.dump(final_models['HGB120'],config.model_dir/'hgb120.joblib')
    if 'LightGBM' in final_models:
        joblib.dump(final_models['LightGBM'], config.model_dir/'lightgbm.joblib')
    (config.model_dir/'metadata.json').write_text(json.dumps(meta,indent=2),encoding='utf-8')
    np.save(config.model_dir/'sigma.npy',sigma)
    # Development service uses errors from the first validation origin only.
    jan=val_predictions['HGB120'].reshape(len(val),30,-1)[0]
    jan_y=yv.reshape(len(val),30,-1)[0]
    dev=CachedService(wide,first_models['HGB120'],{'trained_until':config.training_until},(jan_y-jan).std(0,ddof=1))
    final=CachedService(wide,final_models['HGB120'],meta,sigma)
    index=pd.MultiIndex.from_product([test,range(1,31),list(wide.columns)],names=['origin','horizon','pair'])
    predframe=index.to_frame(index=False)
    predframe['store']=[p[0] for p in predframe['pair']];predframe['item']=[p[1] for p in predframe['pair']]
    predframe=predframe.drop(columns='pair');predframe['actual']=yt
    predframe['date']=predframe.origin+pd.to_timedelta(predframe.horizon-1,unit='D')
    for k,p in predictions.items():predframe[k]=p
    return pd.DataFrame(rows),predframe,dev,final,meta

def run_all():
    started=time.time();out=KAGGLE.result_dir;out.mkdir(exist_ok=True)
    frame=load_sales();wide=to_wide(frame)
    print('Training and evaluating forecast models...',flush=True)
    metric_rows,preds,dev,final,meta=evaluate_forecast(wide)
    metric_rows.to_csv(out/'forecast_metrics.csv',index=False);preds.to_csv(out/'forecast_predictions.csv',index=False)
    devrows=[]
    for start in ['2016-04-01','2016-10-01']:
        b=default_budget(wide,start)*.7
        for mode in MODES:
            s=Settings(budget=b,allocation=mode)
            score,_=simulate(dev,start,90,s)
            score.update(split='development',scenario='BudgetMinus30',mode=mode)
            devrows.append(score)
            print('Development',start,mode,score['fill_rate'],flush=True)
    development=pd.DataFrame(devrows)
    # Lock selection before evaluating any v2 final policy results.
    selection=development.groupby('mode').operating_cost.sum().sort_values()
    selected=str(selection.index[0])
    protocol={'version':'v2.0','selected_allocation':selected,
      'selection_criterion':'lowest summed operating cost on two development windows under 70% budget',
      'development_starts':['2016-04-01','2016-10-01'],'development_days':90,
      'development_model_trained_until':'2015-12-31','development_sigma':'Jan 1-30 2016 only',
      'final_starts':['2017-04-01','2017-07-01','2017-10-01'],
      'final_days':[91,90,90],
      'caveat':'2017 Q2 policy outcomes and quarterly forecast metrics were already inspected in progress I. Q3/Q4 are new policy simulation windows, not a wholly untouched dataset. No v2 selection uses these final policy outcomes.',
      'item_weights':'all 1, no business criticality evidence; configurable in Python API',
      'reference':'previous calendar-year average, fixed orders ceil(7*mu), inventory ceil(14*mu)',
      'fixed_allocation':'risk greedy for all comparisons; not switched with DSS method'}
    (out/'protocol_locked.json').write_text(json.dumps(protocol,ensure_ascii=False,indent=2),encoding='utf-8')
    development.to_csv(out/'development_metrics.csv',index=False)
    rows=[];histories=[]
    for start,days in zip(protocol['final_starts'],protocol['final_days']):
        for scenario,(lead,factor,bfactor) in SCENARIOS.items():
            for policy,mode in [('Fixed','Ưu tiên rủi ro')]+[('DSS',m) for m in MODES]:
                settings=Settings(lead=lead,budget=default_budget(wide,start)*bfactor,allocation=mode)
                score,hist=simulate(final,start,days,settings,policy,factor)
                score.update(split='final',scenario=scenario,mode=mode,selected=(policy=='DSS' and mode==selected))
                rows.append(score);hist['start']=start;hist['scenario']=scenario;hist['mode']=mode;hist['policy']=policy
                histories.append(hist)
            print('Final',start,scenario,flush=True)
    scores=pd.DataFrame(rows);scores.to_csv(out/'simulation_metrics_v2.csv',index=False)
    pd.concat(histories,ignore_index=True).to_csv(out/'simulation_history_v2.csv',index=False)
    sensitivity=[]
    for bfactor in [.5,.7,1.0]:
        for z in [0.,1.645,2.326]:
            config=Settings(budget=default_budget(wide,'2017-07-01')*bfactor,allocation=selected,z=z)
            score,_=simulate(final,'2017-07-01',90,config)
            score.update(budget_factor=bfactor,z=z)
            sensitivity.append(score)
    pd.DataFrame(sensitivity).to_csv(out/'sensitivity.csv',index=False)
    # A concrete reproducible decision, with a receipt after the protection window.
    origin=pd.Timestamp('2017-04-01');cat=__import__('src.policy',fromlist=['catalog']).catalog(wide,origin)
    inv=cat[['store','item']].copy();inv['on_hand']=np.ceil(14*cat.mean_reference).astype(int)
    inv.loc[0,'on_hand']=20
    orders=pd.DataFrame([{'store':1,'item':1,'qty':1000,'expected_at':'2017-05-15','status':'open'}])
    cfg=Settings(budget=default_budget(wide,origin)*.7,allocation=selected)
    example,info=plan(wide,origin,final.predict(origin,30),final.sigma,inv,orders,cfg)
    example.to_csv(out/'decision_example.csv',index=False)
    selectedrows=scores[(scores.policy=='Fixed')|scores.selected]
    selectedrows.to_csv(out/'selected_comparison.csv',index=False)
    summary={'version':'v2.0','protocol':protocol,'forecast':metric_rows.to_dict(orient='records'),
      'model':meta,'elapsed_seconds':time.time()-started,
      'versions':{'python':platform.python_version(),'numpy':np.__version__,'pandas':pd.__version__,'sklearn':sklearn.__version__},
      'data_hashes':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (ROOT/'data').glob('*.csv')},
      'selected_comparison':selectedrows.to_dict(orient='records')}
    (out/'summary_v2.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    print('Completed, selected:',selected,'seconds',summary['elapsed_seconds'],flush=True)
    return summary
