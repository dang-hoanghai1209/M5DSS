"""One-shot immutable baseline, excluding operational DBs and caches."""
from pathlib import Path
import hashlib,json,platform,shutil,sys,importlib.metadata

ROOT=Path(__file__).resolve().parent
DEST=ROOT/'baseline'/'original'

def freeze():
    if DEST.exists():
        raise RuntimeError('Baseline already exists; never overwrite')
    excluded={'baseline','runtime','__pycache__','.git','.ipynb_checkpoints','.venv','venv','delivery','results_trajectory','reports_trajectory'}
    files=[p for p in ROOT.rglob('*') if p.is_file() and not any(x in excluded for x in p.relative_to(ROOT).parts)
           and not p.name.startswith('~$') and p.suffix not in {'.sqlite','.db','.pyc'}]
    manifest={}
    for p in files:
        rel=p.relative_to(ROOT);target=DEST/rel;target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(p,target);manifest[rel.as_posix()]=hashlib.sha256(p.read_bytes()).hexdigest()
    env={'python':sys.version,'platform':platform.platform(),'packages':{n:importlib.metadata.version(n) for n in ['numpy','pandas','scikit-learn','streamlit','joblib']}}
    (DEST/'BASELINE_HASHES.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    (DEST/'BASELINE_ENVIRONMENT.json').write_text(json.dumps(env,indent=2),encoding='utf-8')
    print('Frozen',len(manifest),'files; runtime excluded')

if __name__=='__main__':freeze()
