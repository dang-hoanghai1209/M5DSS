"""Replayable decision inputs; hashes supplement, never replace inputs."""
import json,hashlib
from dataclasses import asdict
import numpy as np
import pandas as pd
from .policy import Settings,plan

def capture(wide,origin,prediction,sigma,inventory,orders,settings,model_metadata,scenario_set=None,decision_metadata=None):
    # Only the catalog's already-known reference quantities are needed to replay policy.
    # Preserve the actual past table as a compact daily shared reference, not future sales.
    from .policy import catalog
    cat=catalog(wide,origin)
    from .versions import metadata
    calibration='none' if settings.safety_mode=='none' else 'legacy_sigma_quantity_margin_unvalidated' if settings.safety_mode=='legacy_margin' else scenario_set.version if scenario_set is not None else 'unavailable_or_ineligible_legacy_margin'
    versions=decision_metadata or metadata(settings.allocation,'unspecified',calibration)
    versions={k:versions[k] for k in metadata(settings.allocation) if k in versions}
    data=dict(schema='decision-inputs-2',origin=str(pd.Timestamp(origin).date()),pairs=[list(x) for x in wide.columns],prediction=np.asarray(prediction).tolist(),sigma=np.asarray(sigma).tolist(),inventory=json.loads(inventory.to_json(orient='records',date_format='iso')),orders=json.loads(orders.to_json(orient='records',date_format='iso')),settings=asdict(settings),model_metadata=model_metadata,catalog=cat.to_dict('records'),versions=versions,scenario=None)
    if scenario_set is not None:
        data['scenario']=dict(demand=scenario_set.demand.tolist(),weights=scenario_set.weights.tolist(),pairs=[list(x) for x in scenario_set.pairs],labels_end=scenario_set.labels_end,version=scenario_set.version,eligible=scenario_set.eligible)
    json.dumps(data,allow_nan=False)
    return data

def replay(data):
    # Replay uses an explicit catalog, not a reconstructed approximation to history.
    from . import policy
    from .uncertainty import ScenarioSet
    pairs=[tuple(x) for x in data['pairs']];origin=pd.Timestamp(data['origin'])
    wide=pd.DataFrame(columns=pd.MultiIndex.from_tuples(pairs))
    scenario=data.get('scenario')
    if scenario:
        scenario=ScenarioSet(np.array(scenario['demand']),np.array(scenario['weights']),scenario['pairs'],scenario['labels_end'],scenario['version'],scenario['eligible'])
    orders=pd.DataFrame(data['orders']) if data['orders'] else pd.DataFrame(columns=['store','item','qty','expected_at','status'])
    if data.get('schema') not in ['decision-inputs-1','decision-inputs-2']:raise ValueError('Unsupported provenance schema')
    model=data.get('versions',{}).get('model_version','unspecified')
    result,info=plan(wide,origin,np.array(data['prediction']),np.array(data['sigma']),pd.DataFrame(data['inventory']),orders,Settings(**data['settings']),scenario_set=scenario,catalog_override=pd.DataFrame(data['catalog']),model_version=model)
    info['replayed_input_schema']=data['schema']
    return result,info
