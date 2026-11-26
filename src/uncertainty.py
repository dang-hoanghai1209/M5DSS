"""Residual paths are empirical scenarios, not a service-level certificate."""
from dataclasses import dataclass
import numpy as np
import pandas as pd

@dataclass
class ScenarioSet:
    demand: np.ndarray
    weights: np.ndarray
    pairs: list
    labels_end: str
    version: str
    eligible: bool=True

    def validate(self,origin,pairs,horizon):
        if not self.eligible:raise ValueError('Calibration artifact not eligible')
        if pd.Timestamp(self.labels_end)>=pd.Timestamp(origin):raise ValueError('Calibration labels not completed before origin')
        if list(map(tuple,self.pairs))!=list(map(tuple,pairs)):raise ValueError('Calibration pair mismatch')
        x=np.asarray(self.demand,float);w=np.asarray(self.weights,float)
        if x.ndim!=3 or x.shape[0]<2 or x.shape[1]<horizon or x.shape[2]!=len(pairs) or not np.isfinite(x).all() or (x<0).any():raise ValueError('Invalid residual scenarios')
        if w.shape!=(len(x),) or not np.isfinite(w).all() or (w<0).any() or not np.isclose(w.sum(),1):raise ValueError('Invalid scenario weights')

def load_scenarios(path,prediction,origin,pairs,model_version=None):
    """No pooling/standardization: whole historical paths preserve joint time/pair dependence.
    Ineligible artifacts return None, explicitly invoking labelled fallback in plan.
    """
    import json
    from pathlib import Path
    path=Path(path)
    if not path.exists():return None
    meta=json.loads(path.with_suffix('.json').read_text(encoding='utf-8'))
    if pd.Timestamp(meta['labels_end'])>=pd.Timestamp(origin):return None
    if not meta['eligible']:return None
    if model_version is not None and meta.get('model_version')!=model_version:raise ValueError('Residual artifact model mismatch')
    if list(map(tuple,meta['pairs']))!=list(map(tuple,pairs)):raise ValueError('Residual artifact pair mismatch')
    residual=np.load(path,allow_pickle=False)['residual']
    demand=np.maximum(0,np.asarray(prediction)[None,:,:]+residual)
    return ScenarioSet(demand,np.full(len(demand),1/len(demand)),pairs,meta['labels_end'],meta['version'])
