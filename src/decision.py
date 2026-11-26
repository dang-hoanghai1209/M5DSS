"""Shared proposal/simulation adapter. No Streamlit, storage or formulas here."""
import hashlib,json
from dataclasses import asdict
from pathlib import Path
from .policy import Settings,plan
from .uncertainty import load_scenarios
from .versions import metadata

def default_policy(root,model_metadata):
    source=Path(root)/'results_trajectory/development_selection.json'
    allocation=json.loads(source.read_text(encoding='utf-8'))['selected_allocation'] if source.exists() else 'Cân đối'
    return dict(policy='trajectory',allocation=allocation,safety_mode='none',model='HGB120',model_version=model_metadata.get('model_version','unspecified'),sources=dict(policy='design: consistent lost sales',allocation='locked Q2 development V1 vs V2 only' if source.exists() else 'design fallback, no selection evidence',safety_mode='locked nominal ablation/design; NOT selected to beat V0',model='unchanged packaged HGB120'))

class ResidualProvider:
    def __init__(self,path,model_version):self.path=Path(path);self.model_version=model_version
    def __call__(self,origin,prediction,pairs):
        return load_scenarios(self.path,prediction,origin,pairs,model_version=self.model_version)
    def fingerprint(self):
        return {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in [self.path,self.path.with_suffix('.json')] if p.exists()}

def signature(settings,model_metadata,provider=None):
    return json.dumps(dict(settings=asdict(settings),model=model_metadata,calibration=provider.fingerprint() if provider else None),sort_keys=True,default=str)

def decide(service,origin,inventory,orders,settings,method='HGB120',scenario_provider=None):
    settings.validate(30)
    prediction=service.predict(origin,30,method)
    version=service.metadata.get('model_version','unspecified') if method=='HGB120' else method
    scenarios=None
    if settings.safety_mode=='residual' and scenario_provider is not None:
        if hasattr(scenario_provider,'model_version') and scenario_provider.model_version!=version:raise ValueError('Scenario provider incompatible with forecast model')
        scenarios=scenario_provider(origin,prediction*settings.demand_factor,list(service.wide.columns))
    result,info=plan(service.wide,origin,prediction,service.sigma,inventory,orders,settings,scenario_set=scenarios,model_version=version)
    info.update(prediction_input=prediction,scenario_set=scenarios,effective_settings=asdict(settings),forecast_method=method)
    return result,info
