"""Execute tests with isolated DB and machine-readable honest status."""
import os,sys,json,time,tempfile,unittest,platform,contextlib
from pathlib import Path
ROOT=Path(__file__).resolve().parent

def main():
    output=ROOT/os.environ.get('DSS_QA_OUTPUT','reports_refinement');output.mkdir(exist_ok=True)
    start=time.perf_counter()
    with tempfile.TemporaryDirectory(prefix='dss_qa_') as temp:
        os.environ['DSS_DB_PATH']=str(Path(temp)/'guard.sqlite')
        os.environ['OMP_NUM_THREADS']='4'
        from src.storage import Repository
        original_init=Repository.__init__;opened=[]
        def temporary_only(self,path=None):
            target=Path(path) if path else ROOT/'runtime/app.sqlite'
            if not target.resolve().is_relative_to(Path(tempfile.gettempdir()).resolve()):
                raise AssertionError('QA refused non-temporary database: '+str(target))
            opened.append(str(target));original_init(self,path)
        Repository.__init__=temporary_only
        sys.path.insert(0,str(ROOT/'tests'))
        pattern=sys.argv[1] if len(sys.argv)>1 else 'test*.py'
        label=('tests' if pattern=='test*.py' else Path(pattern).stem)+'_'+str(time.time_ns())
        with (output/f'{label}.log').open('w',encoding='utf-8') as log:
            with contextlib.redirect_stdout(log),contextlib.redirect_stderr(log):
                suite=unittest.defaultTestLoader.discover(str(ROOT/'tests'),pattern=pattern)
                result=unittest.TextTestRunner(stream=log,verbosity=2).run(suite)
        code=0 if result.wasSuccessful() else 1
        status=dict(command=' '.join([sys.executable,'-B',*sys.argv]),python=sys.version,platform=platform.platform(),tests=result.testsRun,failures=len(result.failures),errors=len(result.errors),skipped=len(result.skipped),exit_code=code,seconds=time.perf_counter()-start,db='temporary; DSS_DB_PATH explicit; constructor rejects non-temp paths',repository_open_count=len(opened),db_guard_passed=True)
        from src.versions import RELEASE_VERSION,RESULT_SCHEMA_VERSION
        status.update(release_version=RELEASE_VERSION,result_schema_version=RESULT_SCHEMA_VERSION)
        (output/f'{label}.json').write_text(json.dumps(status,indent=2),encoding='utf-8');print(json.dumps(status))
        if pattern=='test*.py':(output/'latest_tests.json').write_text(json.dumps(dict(status,log=label+'.log'),indent=2),encoding='utf-8')
    return code
if __name__=='__main__':sys.exit(main())
