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
                    expect(page.locator('[data-testid="stException"]')).to_have_count(0)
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
                for label, name in [('Tổng quan', 'overview'), ('Phân tích bán hàng', 'sales'),
                                    ('Dự báo nhu cầu', 'forecast'), ('Tồn kho và đơn chờ', 'inventory'),
                                    ('Đề xuất nhập hàng', 'plan')]:
                    if name!='overview':page.get_by_text(label,exact=True).first.click()
                    page.get_by_role('heading',name=label,exact=True).wait_for();idle()
                    if name == 'sales':
                        with page.expect_download() as downloaded:
                            page.get_by_role('button', name='Tải thống kê theo mặt hàng').click()
                        sales = pd.read_csv(downloaded.value.path())
                        assert len(sales) == 50 and {'item', 'sum', 'mean', 'std'} == set(sales.columns)
                    if name=='forecast':
                        for horizon in (7, 14, 30):
                            search_select('Kỳ dự báo (ngày)', horizon)
                        search_select('Phương pháp', 'Seasonal Naive 7')
                        expect(page.get_by_text(
                            'Dữ liệu xuất: Seasonal Naive 7 · 30 ngày từ 01/04/2017.', exact=True
                        )).to_be_visible(timeout=60000)
                        with page.expect_download() as downloaded:
                            page.get_by_role('button', name='Tải dự báo theo bộ lọc').click()
                        forecasts = pd.read_csv(downloaded.value.path())
                        assert len(forecasts) == 30 * 500 and forecasts.actual.notna().all()
                        assert forecasts.model_version.eq('Seasonal Naive 7').all(), forecasts.model_version.unique()
                    if name=='inventory':
                        search_select('Cửa hàng',10)
                        search_select('Mặt hàng',50)
                        expect(page.get_by_text('Đang hiển thị 1/500 cặp · cửa hàng 10 · mặt hàng 50. Lọc không sửa dữ liệu lưu.',exact=True)).to_be_visible()
                        page.get_by_text('1. Tồn kho trong phạm vi đang xem',exact=True).scroll_into_view_if_needed()
                        page.screenshot(path=str(output/'inventory_filter.png'),full_page=True)
                        page.get_by_text('Thêm đơn hàng đang về',exact=True).click()
                        search_select('Cửa hàng của đơn',10)
                        search_select('Mặt hàng của đơn',50)
                    if name == 'plan':
                        main = page.locator('[data-testid="stMain"]')
                        main.evaluate('(element) => element.scrollTop = 0')
                        page.screenshot(path=str(output / 'plan_initial.png'))
                        page.get_by_role('button', name='Tính phương án nhập hàng', exact=True).click()
                        idle()
                        expect(page.get_by_role('heading', name='Kết quả toàn chuỗi')).to_be_visible()
                        expect(page.get_by_text('Thiếu dự kiến sau ngày nhận hàng', exact=True)).to_be_visible()
                        expect(page.get_by_text('Đang xem 1/500 cặp.', exact=False)).to_be_visible()
                        expect(page.get_by_role('button', name='Stop', exact=True)).to_be_hidden()
                        main.evaluate('(element) => element.scrollTop = 0')
                        page.screenshot(path=str(output / 'plan_summary.png'))
                    if name != 'plan':
                        page.screenshot(path=str(output/f'{name}.png'),full_page=True)
                    results.append({'flow':name,'result':'PASS'})

                def download_csv(label):
                    with page.expect_download() as downloaded:
                        page.get_by_role('button',name=label,exact=True).click()
                    return pd.read_csv(downloaded.value.path())

                filtered = download_csv('Xuất đề xuất đang xem')
                frame = download_csv('Xuất toàn bộ kế hoạch')
                assert filtered[['store','item']].values.tolist() == [[10, 50]]
                assert frame.run_id.nunique() == 1 and len(frame) == 500
                assert len(frame[['store','item']].drop_duplicates()) == 500
                assert filtered.run_id.iloc[0] == frame.run_id.iloc[0]
                approver = page.get_by_label('Người phê duyệt', exact=True)
                approver.fill('Quản lý demo')
                approver.press('Enter')
                idle()
                page.get_by_role('heading', name='Chi tiết theo cửa hàng và mặt hàng').evaluate(
                    '(element) => element.scrollIntoView({block: "start"})')
                page.screenshot(path=str(output / 'plan.png'))
                results.append({'flow':'filtered_pair_10_50_export_full_plan_500_rows','result':'PASS'})

                settings = page.locator('details').filter(
                    has=page.get_by_text('Thiết lập phương án', exact=True))
                if settings.get_attribute('open') is None:
                    settings.locator('summary').click()
                budget = page.get_by_label('Ngân sách chung / kỳ (VND)', exact=True)
                budget.fill('100000000')
                budget.press('Enter')
                idle()
                expect(page.get_by_text('Kết quả đã cũ.', exact=False)).to_be_visible()
                for label in ('Xuất đề xuất đang xem', 'Xuất toàn bộ kế hoạch',
                              'Xác nhận kế hoạch vào đơn chờ cục bộ'):
                    expect(page.get_by_role('button', name=label, exact=True)).to_be_disabled()
                main.evaluate('(element) => element.scrollTop = 0')
                page.screenshot(path=str(output / 'plan_stale.png'))
                results.append({'flow':'reactive_configuration_invalidates_export_approval','result':'PASS'})

                page.get_by_role('button',name='Tính phương án nhập hàng',exact=True).click();idle()
                frame = download_csv('Xuất toàn bộ kế hoạch')
                assert len(frame) == 500 and frame.budget_total.eq(100000000).all()
                assert frame.release_version.eq('trajectory-1.1').all()
                assert frame.result_schema_version.eq('trajectory-results-2').all()
                assert frame.safety_increment.eq(0).all()
                assert frame.purchase_cost.sum()+frame.order_fee.sum()<=100000000+.01
                page.get_by_role('button',name='Xác nhận kế hoạch vào đơn chờ cục bộ',exact=True).click();idle()
                expect(page.get_by_text('Đã duyệt và tạo', exact=False)).to_be_visible()
                expect(page.get_by_role('button',name='Xác nhận kế hoạch vào đơn chờ cục bộ',exact=True)).to_be_disabled()
                results.append({'flow':'approve_once_and_invalidate','result':'PASS'})
                page.get_by_text('Mô phỏng kịch bản',exact=True).first.click();idle()
                page.get_by_role('button',name='Chạy so sánh hai chính sách',exact=True).click();idle()
                expect(page.get_by_text('Đáp ứng DSS',exact=True)).to_be_visible(timeout=120000)
                idle()
                main.evaluate('(element) => element.scrollTop = 0')
                page.screenshot(path=str(output / 'simulation.png'))
                results.append({'flow':'run_fixed_dss_in_browser','result':'PASS'})
                page.get_by_text('Thiết lập kịch bản', exact=True).click()
                search_select('Kịch bản', 'Ngân sách giảm 30%')
                expect(page.get_by_text('Tham số đã đổi.', exact=False)).to_be_visible()
                exports_label = page.get_by_text('Bảng chỉ tiêu và xuất CSV', exact=True)
                exports = page.locator('details').filter(has=exports_label)
                exports.locator('summary').click()
                expect(page.get_by_role('button', name='Tải chỉ tiêu mô phỏng')).to_be_disabled()
                expect(page.get_by_role('button', name='Tải diễn biến theo ngày')).to_be_disabled()
                page.get_by_role('button', name='Chạy so sánh hai chính sách', exact=True).click()
                idle()
                expect(page.get_by_text('Tham số đã đổi.', exact=False)).to_be_hidden(timeout=60000)
                if exports.get_attribute('open') is None:
                    exports.locator('summary').click()
                expect(page.get_by_role('button', name='Tải chỉ tiêu mô phỏng')).to_be_enabled()
                scores = download_csv('Tải chỉ tiêu mô phỏng')
                assert scores.policy.tolist() == ['Fixed', 'DSS']
                assert scores.budget_per_review.nunique() == 1
                results.append({'flow': 'budget_minus_30_simulation_and_stale_exports', 'result': 'PASS'})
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
