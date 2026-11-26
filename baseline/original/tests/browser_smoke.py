from pathlib import Path
import os,subprocess,tempfile,time,json,io
import pandas as pd
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1]

def main():
    results=[]
    with tempfile.TemporaryDirectory() as temp:
        env=dict(os.environ,DSS_DB_PATH=str(Path(temp)/'smoke.sqlite'),OMP_NUM_THREADS='4')
        log=open(Path(temp)/'server.log','w')
        proc=subprocess.Popen(['python','-m','streamlit','run','app.py','--server.port','8517',
            '--server.headless','true','--browser.gatherUsageStats','false'],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
        try:
            with sync_playwright() as p:
                options={'headless':True}
                if os.environ.get('BROWSER_EXECUTABLE'):
                    options.update(executable_path=os.environ['BROWSER_EXECUTABLE'],args=[
                      '--no-sandbox','--single-process','--no-zygote','--in-process-gpu',
                      '--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader','--disable-dev-shm-usage'])
                browser=p.chromium.launch(**options)
                page=browser.new_page(viewport={'width':1440,'height':1050})
                for _ in range(40):
                    try:page.goto('http://127.0.0.1:8517');break
                    except Exception:time.sleep(.25)
                page.get_by_role('heading',name='Tổng quan',exact=True).wait_for(timeout=60000)
                def idle():
                    page.wait_for_function("document.querySelector('[data-testid=stApp]')?.getAttribute('data-test-script-state') === 'notRunning'",timeout=60000)
                idle()
                for label,name in [('Tổng quan','overview'),('Dự báo nhu cầu','forecast'),('Tồn kho và đơn chờ','inventory'),('Đề xuất nhập hàng','plan')]:
                    if name!='overview':page.get_by_text(label,exact=True).first.click()
                    page.get_by_role('heading',name=label,exact=True).wait_for();idle()
                    if name=='plan':
                        page.get_by_role('button',name='Tính phương án nhập hàng',exact=True).click();idle()
                    page.screenshot(path=str(ROOT/'assets/ui'/f'{name}.png'),full_page=True)
                    results.append({'flow':name,'result':'PASS'})
                page.get_by_label('Ngân sách chung / kỳ (VND)',exact=True).fill('100000000')
                page.get_by_role('button',name='Tính phương án nhập hàng',exact=True).click();idle()
                with page.expect_download() as downloaded:
                    page.get_by_role('button',name='Xuất toàn bộ kế hoạch',exact=True).click()
                frame=pd.read_csv(downloaded.value.path())
                assert frame.run_id.nunique()==1 and len(frame)==500
                assert frame.budget_total.eq(100000000).all()
                assert frame.purchase_cost.sum()+frame.order_fee.sum()<=100000000+.01
                results.append({'flow':'change_budget_export_500_rows','result':'PASS'})
                page.get_by_role('button',name='Xác nhận kế hoạch vào đơn chờ cục bộ',exact=True).click();idle()
                expect(page.get_by_role('button',name='Xác nhận kế hoạch vào đơn chờ cục bộ',exact=True)).to_be_disabled()
                results.append({'flow':'approve_once_and_invalidate','result':'PASS'})
                page.get_by_text('Mô phỏng kịch bản',exact=True).first.click();idle()
                page.get_by_role('button',name='Chạy so sánh hai chính sách',exact=True).click();idle()
                expect(page.get_by_text('Đáp ứng DSS',exact=True)).to_be_visible()
                page.screenshot(path=str(ROOT/'assets/ui/simulation.png'),full_page=True)
                results.append({'flow':'run_fixed_dss_in_browser','result':'PASS'})
                browser.close()
        finally:
            proc.terminate();proc.wait(timeout=15);log.close()
    (ROOT/'reports/browser_smoke.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(results,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
