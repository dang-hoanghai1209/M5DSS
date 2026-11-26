from pathlib import Path
import os,subprocess,tempfile,time,json,io,socket,sys,sqlite3
import pandas as pd
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1]

def main():
    results=[];output=Path(os.environ.get('DSS_BROWSER_OUTPUT',str(ROOT/'reports_refinement'/'browser')));output.mkdir(parents=True,exist_ok=True)
    with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    with tempfile.TemporaryDirectory() as temp:
        env=dict(os.environ,DSS_DB_PATH=str(Path(temp)/'smoke.sqlite'),OMP_NUM_THREADS='4')
        log=open(output/'server.log','w',encoding='utf-8')
        proc=subprocess.Popen([sys.executable,'-m','streamlit','run','app.py','--server.port',str(port),
            '--server.headless','true','--browser.gatherUsageStats','false'],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
        try:
            with sync_playwright() as p:
                options={'headless':True}
                if os.environ.get('BROWSER_EXECUTABLE'):
                    options.update(executable_path=os.environ['BROWSER_EXECUTABLE'],args=[] if os.name=='nt' else [
                      '--no-sandbox','--single-process','--no-zygote','--in-process-gpu',
                      '--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader','--disable-dev-shm-usage'])
                browser=p.chromium.launch(**options)
                page=browser.new_page(viewport={'width':1440,'height':1050})
                for _ in range(40):
                    if proc.poll() is not None:raise RuntimeError('Own test server exited; never connect to another server')
                    try:page.goto(f'http://127.0.0.1:{port}');break
                    except Exception:time.sleep(.25)
                page.get_by_role('heading',name='Tổng quan',exact=True).wait_for(timeout=60000)
                def idle():
                    page.wait_for_function("document.querySelector('[data-testid=stApp]')?.getAttribute('data-test-script-state') === 'notRunning'",timeout=60000)
                    page.wait_for_function("document.querySelectorAll('[data-testid=stSkeleton]').length === 0",timeout=60000)
                    page.evaluate('document.fonts.ready')
                def search_select(label,value):
                    widget=page.locator('[data-testid="stSelectbox"]').filter(has=page.get_by_text(label,exact=True))
                    expect(widget).to_have_count(1)
                    control=widget.get_by_role('combobox')
                    control.click()
                    page.keyboard.type(str(value))
                    option=page.get_by_role('option',name=str(value),exact=True)
                    expect(option).to_be_visible()
                    option.click()
                    idle()
                idle()
                for label,name in [('Tổng quan','overview'),('Dự báo nhu cầu','forecast'),('Tồn kho và đơn chờ','inventory'),('Đề xuất nhập hàng','plan')]:
                    if name!='overview':page.get_by_text(label,exact=True).first.click()
                    page.get_by_role('heading',name=label,exact=True).wait_for();idle()
                    if name=='forecast':
                        search_select('Kỳ dự báo (ngày)',30)
                        expect(page.get_by_text('CSV giữ nguyên dữ liệu và schema hiện tại; tên tệp gắn với mốc dự báo.',exact=True)).to_be_visible()
                    if name=='inventory':
                        search_select('Cửa hàng',10)
                        search_select('Mặt hàng',50)
                        expect(page.get_by_text('Đang hiển thị 1/500 cặp · cửa hàng 10 · mặt hàng 50. Lọc không sửa dữ liệu lưu.',exact=True)).to_be_visible()
                        page.get_by_text('1. Tồn kho trong phạm vi đang xem',exact=True).scroll_into_view_if_needed()
                        page.screenshot(path=str(output/'inventory_filter.png'),full_page=True)
                        page.get_by_text('Thêm đơn hàng đang về',exact=True).click()
                        search_select('Cửa hàng của đơn',10)
                        search_select('Mặt hàng của đơn',50)
                    if name=='plan':
                        page.get_by_role('button',name='Tính phương án nhập hàng',exact=True).click();idle()
                        expect(page.get_by_text('Before/after dùng đúng quantity thực cấp. Thiếu trước ETA, capacity_gap và unallocated là ba khái niệm riêng.',exact=True)).to_be_visible()
                        page.get_by_text('2. Kết quả toàn chuỗi theo lượng thực cấp',exact=True).scroll_into_view_if_needed()
                        page.screenshot(path=str(output/'plan_summary.png'),full_page=True)
                        page.get_by_text('Giải thích từng mặt hàng và công thức',exact=True).click()
                        expect(page.get_by_text('Cửa hàng / mặt hàng',exact=True)).to_be_visible()
                        idle()
                    page.screenshot(path=str(output/f'{name}.png'),full_page=True)
                    results.append({'flow':name,'result':'PASS'})
                page.get_by_label('Ngân sách chung / kỳ (VND)',exact=True).fill('100000000')
                page.get_by_label('Ngân sách chung / kỳ (VND)',exact=True).press('Enter');idle()
                expect(page.get_by_role('button',name='Xuất toàn bộ kế hoạch',exact=True)).to_be_disabled()
                expect(page.get_by_role('button',name='Xác nhận kế hoạch vào đơn chờ cục bộ',exact=True)).to_be_disabled()
                results.append({'flow':'reactive_configuration_invalidates_export_approval','result':'PASS'})
                page.get_by_role('button',name='Tính phương án nhập hàng',exact=True).click();idle()
                with page.expect_download() as downloaded:
                    page.get_by_role('button',name='Xuất toàn bộ kế hoạch',exact=True).click()
                frame=pd.read_csv(downloaded.value.path())
                assert frame.run_id.nunique()==1 and len(frame)==500
                assert frame.budget_total.eq(100000000).all()
                assert frame.release_version.eq('trajectory-1.1').all()
                assert frame.result_schema_version.eq('trajectory-results-2').all()
                assert frame.safety_increment.eq(0).all()
                assert frame.purchase_cost.sum()+frame.order_fee.sum()<=100000000+.01
                results.append({'flow':'filtered_pair_10_50_export_full_plan_500_rows','result':'PASS'})
                page.get_by_role('button',name='Xác nhận kế hoạch vào đơn chờ cục bộ',exact=True).click();idle()
                expect(page.get_by_role('button',name='Xác nhận kế hoạch vào đơn chờ cục bộ',exact=True)).to_be_disabled()
                results.append({'flow':'approve_once_and_invalidate','result':'PASS'})
                page.get_by_text('Mô phỏng kịch bản',exact=True).first.click();idle()
                page.get_by_role('button',name='Chạy so sánh hai chính sách',exact=True).click();idle()
                expect(page.get_by_text('Đáp ứng DSS',exact=True)).to_be_visible(timeout=120000)
                idle()
                page.screenshot(path=str(output/'simulation.png'),full_page=True)
                results.append({'flow':'run_fixed_dss_in_browser','result':'PASS'})
                browser.close()
        finally:
            proc.terminate();proc.wait(timeout=15);log.close()
        with sqlite3.connect(Path(temp)/'smoke.sqlite') as c:
            raw=c.execute('SELECT params FROM runs ORDER BY created_at LIMIT 1').fetchone()[0]
            assert 'prediction' in json.loads(raw)['provenance']
        c.close()
    (output/'result.json').write_text(json.dumps(dict(command=f'{sys.executable} tests/browser_smoke.py',browser_executable=os.environ.get('BROWSER_EXECUTABLE','playwright default'),exit_code=0,db='explicit temporary DSS_DB_PATH',cases=results),ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(results,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
