from pathlib import Path
import os,sys,contextlib,tempfile
os.environ.setdefault('OMP_NUM_THREADS','4')
import nbformat
from IPython.core.interactiveshell import InteractiveShell
from IPython.utils.capture import capture_output

def execute():
    root=Path(__file__).resolve().parent;os.chdir(root)
    path=root/(sys.argv[1] if len(sys.argv)>1 else '02_Quyet_dinh_theo_quy_dao.ipynb')
    notebook=nbformat.read(path,as_version=4);shell=InteractiveShell.instance()
    count=0
    for cell in notebook.cells:
        if cell.cell_type!='code':continue
        count+=1
        with capture_output() as cap:
            result=shell.run_cell(cell.source,store_history=True)
        if result.error_before_exec or result.error_in_exec:
            print(cap.stdout,cap.stderr);raise RuntimeError(f'Notebook cell {count} failed')
        cell.execution_count=count;cell.outputs=[]
        if cap.stdout:cell.outputs.append(nbformat.v4.new_output('stream',name='stdout',text=cap.stdout))
        if cap.stderr:cell.outputs.append(nbformat.v4.new_output('stream',name='stderr',text=cap.stderr))
        for output in cap.outputs:
            cell.outputs.append(nbformat.v4.new_output('display_data',data=output.data,metadata=output.metadata))
        print('Executed cell',count,flush=True)
    notebook.metadata['execution_method']='Executed sequentially with IPython run_cell; rich outputs captured; no cells skipped.'
    nbformat.write(notebook,path)
if __name__=='__main__':
    root=Path(__file__).resolve().parent;(root/'reports_trajectory').mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='dss_notebook_') as temp:
        os.environ['DSS_DB_PATH']=str(Path(temp)/'notebook.sqlite')
        with (root/'reports_trajectory/notebook_execution.log').open('w',encoding='utf-8') as log,contextlib.redirect_stdout(log),contextlib.redirect_stderr(log):execute()
