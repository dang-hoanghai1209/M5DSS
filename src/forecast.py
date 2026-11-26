"""Dự báo nhiều ngày, chỉ đọc dữ liệu trước origin. Không cần sales tương lai."""
from dataclasses import dataclass
from pathlib import Path
import json
import joblib
import numpy as np
import pandas as pd
from .data import ROOT

FEATURES=['store','item','horizon','weekday','month','sin_doy','cos_doy',
          'mean28','weekday_mean28','lag364','lag371','growth_ratio']

def feature_matrix(wide, origin, horizon=30):
    origin=pd.Timestamp(origin).normalize()
    if not 1<=horizon<=30:
        raise ValueError('Kỳ dự báo phải từ 1 đến 30 ngày.')
    past=wide.loc[wide.index<origin]
    needed=pd.date_range(origin-pd.Timedelta(days=392),origin-pd.Timedelta(days=1))
    hist=past.reindex(needed)
    if hist.isna().any().any():
        raise ValueError('Mô hình HGB cần đủ 392 ngày lịch sử trước ngày dự báo.')
    pairs=list(wide.columns);n=len(pairs)
    store=np.array([x[0] for x in pairs]);item=np.array([x[1] for x in pairs])
    last=hist.iloc[-28:];recent=last.mean().to_numpy()
    week=np.stack([last.loc[last.index.dayofweek==k].mean().to_numpy() for k in range(7)])
    previous=hist.iloc[:28].mean().to_numpy()
    rows=[]
    for h,date in enumerate(pd.date_range(origin,periods=horizon)):
        rows.append(np.column_stack([
            store,item,np.full(n,h+1),np.full(n,date.dayofweek),np.full(n,date.month),
            np.full(n,np.sin(2*np.pi*date.dayofyear/365.25)),
            np.full(n,np.cos(2*np.pi*date.dayofyear/365.25)),
            recent,week[date.dayofweek],
            past.loc[date-pd.Timedelta(days=364)].to_numpy(),
            past.loc[date-pd.Timedelta(days=371)].to_numpy(),
            recent/np.maximum(previous,1)]))
    return np.vstack(rows).astype('float32')

@dataclass
class ForecastService:
    wide: pd.DataFrame
    model: object = None
    metadata: dict = None
    sigma: np.ndarray = None

    @classmethod
    def from_disk(cls,wide):
        path=ROOT/'models/hgb120.joblib'
        if not path.exists():
            return cls(wide,metadata={'model_version':'baseline','trained_until':None},
                       sigma=wide.diff(7).iloc[-365:].std().to_numpy())
        model=joblib.load(path) # Chỉ nạp model đi kèm dự án, không nhận pickle từ người dùng.
        meta=json.loads((ROOT/'models/metadata.json').read_text())
        sigma=np.load(ROOT/'models/sigma.npy')
        if [list(x) for x in wide.columns]!=meta['pairs']:
            raise ValueError('Thứ tự chuỗi không khớp mô hình.')
        return cls(wide,model,meta,sigma)

    def predict(self,origin,horizon=30,method='HGB120'):
        origin=pd.Timestamp(origin).normalize()
        if not 1<=horizon<=30:raise ValueError('Horizon ngoài 1–30.')
        history=self.wide.loc[self.wide.index<origin]
        if len(history)<28 or history.index.max()!=origin-pd.Timedelta(days=1):
            raise ValueError('Cần lịch sử liên tục đến ngày trước mốc dự báo.')
        n=self.wide.shape[1]
        if method=='MA28':
            return np.tile(history.iloc[-28:].mean().to_numpy(),(horizon,1))
        if method=='Seasonal Naive 7':
            return np.tile(history.iloc[-7:].to_numpy(),((horizon+6)//7,1))[:horizon]
        if self.model is None:
            raise ValueError('Chưa có mô hình. Chạy train_models.py hoặc chọn Seasonal Naive 7.')
        if origin<=pd.Timestamp(self.metadata['trained_until']):
            raise ValueError('Ngày dự báo phải sau ngày chốt huấn luyện để tránh rò rỉ.')
        return np.maximum(0,self.model.predict(feature_matrix(self.wide,origin,horizon))).reshape(horizon,n)

    def frame(self,origin,horizon=30,method='HGB120'):
        prediction=self.predict(origin,horizon,method)
        rows=[]
        for h,date in enumerate(pd.date_range(origin,periods=horizon)):
            for j,(store,item) in enumerate(self.wide.columns):
                actual=self.wide.at[date,(store,item)] if date in self.wide.index else np.nan
                rows.append((date,store,item,float(prediction[h,j]),actual,h+1))
        return pd.DataFrame(rows,columns=['date','store','item','prediction','actual','horizon'])

def metrics(actual,prediction):
    actual=np.asarray(actual,float);prediction=np.asarray(prediction,float)
    den=abs(actual)+abs(prediction)
    return {'MAE':float(np.mean(abs(actual-prediction))),
            'RMSE':float(np.sqrt(np.mean((actual-prediction)**2))),
            'sMAPE (%)':float(100*np.mean(np.divide(2*abs(actual-prediction),den,
                         out=np.zeros_like(den),where=den>0)))}
