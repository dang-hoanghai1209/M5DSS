"""One final archive; verify hashes and execute tests after extraction. No DBs."""
from pathlib import Path
import json,hashlib,zipfile,tempfile,subprocess,sys,os,time
from src.data import ROOT
from run_study import verify_baseline
from run_supplementary import protected
from src.versions import RELEASE_VERSION

def main():
    verify_baseline()
    protected()
    qa=json.loads((ROOT/'reports_refinement/latest_tests.json').read_text())
    if qa['exit_code']!=0 or not qa.get('db_guard_passed'):raise RuntimeError('Latest guarded QA not successful')
    nb=json.loads((ROOT/'02_Quyet_dinh_theo_quy_dao.ipynb').read_text(encoding='utf-8'))
    assert all(c.get('execution_count') and not any(o.get('output_type')=='error' for o in c.get('outputs',[])) for c in nb['cells'] if c['cell_type']=='code')
    browser=json.loads((ROOT/'reports_refinement/browser/result.json').read_text())
    assert browser['exit_code']==0
    word=json.loads((ROOT/'reports_refinement/word_status.json').read_text())
    assert word['created'] and word['structural_checks']
    dest=ROOT/'delivery'/'trajectory_1_1';dest.mkdir(parents=True,exist_ok=True);archive=dest/'DA_Nhom12_trajectory_1_1.zip'
    if archive.exists():raise RuntimeError('Final ZIP already exists; do not overwrite')
    excluded={'data_m5','models_m5','results_m5','runtime','delivery','__pycache__','.git','.ipynb_checkpoints','.venv','venv','.agents','.codex'}
    files=[p for p in ROOT.rglob('*') if p.is_file() and not any(x in excluded for x in p.relative_to(ROOT).parts) and not p.name.startswith('~$') and p.suffix not in {'.sqlite','.db','.pyc'} and p!=ROOT/'MANIFEST_SHA256.json']
    manifest={p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    (ROOT/'MANIFEST_SHA256.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    files.append(ROOT/'MANIFEST_SHA256.json')
    with zipfile.ZipFile(archive,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for p in files:z.write(p,'DA_Nhom12/'+p.relative_to(ROOT).as_posix())
    with tempfile.TemporaryDirectory(prefix='extract_check_',dir=dest) as temp:
        stage=Path(temp).resolve()
        assert stage.is_relative_to(dest.resolve())
        with zipfile.ZipFile(archive) as z:
            assert z.testzip() is None
            for name in z.namelist():
                assert (stage/name).resolve().is_relative_to(stage)
                assert not name.lower().endswith(('.sqlite','.db','.pyc'))
            z.extractall(stage)
        extracted=stage/'DA_Nhom12'
        for name,h in manifest.items():assert hashlib.sha256((extracted/name).read_bytes()).hexdigest()==h,name
        env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1',OMP_NUM_THREADS='4')
        with (dest/'extracted_tests_console.log').open('w',encoding='utf-8') as log:
            result=subprocess.run([sys.executable,'-B','run_qa.py'],cwd=extracted,env=env,stdout=log,stderr=subprocess.STDOUT)
        status=json.loads((extracted/'reports_refinement/latest_tests.json').read_text())
        (dest/'extracted_tests.log').write_bytes((extracted/'reports_refinement'/status['log']).read_bytes())
        status.update(archive=archive.name,archive_sha256=hashlib.sha256(archive.read_bytes()).hexdigest(),manifest_files=len(manifest),crc_ok=True,extracted_execution_exit_code=result.returncode,dbs_in_archive=0,cache_in_archive=False,word_complete=word['complete'],word_rendered_pages=word['rendered_pages'],old_archive_preserved=str(ROOT/'delivery/DA_Nhom12_trajectory_1.zip'))
        (dest/'verification.json').write_text(json.dumps(status,indent=2),encoding='utf-8')
        if result.returncode:raise RuntimeError('Extracted QA failed; archive is not accepted; inspect delivery/verification.json')
    print(json.dumps(status))

if __name__=='__main__':main()
