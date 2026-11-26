"""Preserve trajectory-1 inputs and protect all published numeric evidence."""
from pathlib import Path
import hashlib,json,shutil
ROOT=Path(__file__).resolve().parent
DEST=ROOT/'baseline/trajectory_1'

def main():
    if DEST.exists():raise RuntimeError('Refinement snapshot already exists')
    files=[ROOT/'app.py',ROOT/'README.md',ROOT/'METHOD_TRAJECTORY.md',ROOT/'reports_trajectory/REPORT_TRAJECTORY.md',ROOT/'02_Quyet_dinh_theo_quy_dao.ipynb',ROOT/'run_qa.py',ROOT/'execute_notebook.py',ROOT/'package_delivery.py']
    files+=list((ROOT/'src').glob('*.py'))+list((ROOT/'tests').glob('*.py'))
    for p in files:
        target=DEST/p.relative_to(ROOT);target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,target)
    protected=list((ROOT/'results_trajectory').rglob('*'))+[ROOT/'delivery/DA_Nhom12_trajectory_1.zip',ROOT/'Report_G12.docx']
    hashes={p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in protected if p.is_file()}
    (DEST/'PROTECTED_HASHES.json').write_text(json.dumps(hashes,indent=2),encoding='utf-8')
    print('Preserved',len(files),'source/document files; protected',len(hashes),'published artifacts; no runtime DB access')

if __name__=='__main__':main()
