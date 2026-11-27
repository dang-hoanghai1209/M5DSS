import sys,tempfile,os,unittest,gc,time
from pathlib import Path
from datetime import date
from pandas.testing import assert_frame_equal
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from streamlit.testing.v1 import AppTest

class UiTests(unittest.TestCase):
    def setUp(self):
        self.previous_db=os.environ.get('DSS_DB_PATH')
        self.temp=tempfile.TemporaryDirectory()
        os.environ['DSS_DB_PATH']=str(Path(self.temp.name)/'ui.sqlite')
        self.at=AppTest.from_file(str(Path(__file__).resolve().parents[1]/'app.py'),default_timeout=90).run()
        self.assertEqual(len(self.at.exception),0)
    def tearDown(self):
        self.at=None
        gc.collect()
        if self.previous_db is None:os.environ.pop('DSS_DB_PATH',None)
        else:os.environ['DSS_DB_PATH']=self.previous_db
        for attempt in range(10):
            try:
                self.temp.cleanup()
                break
            except PermissionError:
                if attempt==9:raise
                time.sleep(.1)
    def go(self,name):
        self.at.radio(key='page').set_value(name).run()
        self.assertEqual(len(self.at.exception),0,str(self.at.exception))
    def test_all_pages(self):
        pages=['Tổng quan','Phân tích bán hàng','Dự báo nhu cầu','Tồn kho và đơn chờ','Đề xuất nhập hàng','Mô phỏng kịch bản']
        self.assertEqual(self.at.radio(key='page').options,pages)
        for p in pages[1:]:
            self.go(p)

    def test_sales_analysis_excludes_forecast_controls(self):
        self.go('Phân tích bán hàng')
        labels={x.label for x in self.at.selectbox}
        self.assertNotIn('Kỳ dự báo (ngày)',labels)
        self.assertNotIn('Phương pháp',labels)
        self.assertFalse(any(x.label=='Tổng dự báo' for x in self.at.metric))

    def test_inventory_filters_are_discoverable_and_read_only(self):
        from src.storage import Repository
        repo=Repository(os.environ['DSS_DB_PATH'])
        inventory_before=repo.inventory('2017-04-01')
        orders_before=repo.orders('2017-04-01')

        self.go('Tồn kho và đơn chờ')
        captions=[x.value for x in self.at.caption]
        self.assertGreaterEqual(captions.count('Gõ 10 để tìm cửa hàng 10.'),2)
        self.assertGreaterEqual(captions.count('Gõ 50 để tìm mặt hàng 50.'),2)
        self.assertEqual(self.at.selectbox(key='store').options,['Tất cả']+list(map(str,range(1,11))))
        self.assertEqual(self.at.selectbox(key='item').options,['Tất cả']+list(map(str,range(1,51))))
        order_store=next(x for x in self.at.selectbox if x.label=='Cửa hàng của đơn')
        order_item=next(x for x in self.at.selectbox if x.label=='Mặt hàng của đơn')
        self.assertEqual(order_store.options,list(map(str,range(1,11))))
        self.assertEqual(order_item.options,list(map(str,range(1,51))))

        cases=[('Tất cả','Tất cả',500),(10,'Tất cả',50),('Tất cả',50,10),(10,50,1)]
        for store,item,expected_rows in cases:
            self.at.selectbox(key='store').set_value(store)
            self.at.selectbox(key='item').set_value(item).run()
            visible=self.at.dataframe[0].value
            self.assertEqual(len(visible),expected_rows,(store,item))
            if store!='Tất cả':self.assertTrue(visible.store.eq(store).all())
            if item!='Tất cả':self.assertTrue(visible.item.eq(item).all())

        pair=self.at.dataframe[0].value
        self.assertEqual(pair[['store','item']].astype(int).values.tolist(),[[10,50]])
        assert_frame_equal(repo.inventory('2017-04-01'),inventory_before)
        assert_frame_equal(repo.orders('2017-04-01'),orders_before)

    def test_inventory_add_reschedule_and_receive_once(self):
        from src.storage import Repository

        self.go('Tồn kho và đơn chờ')
        day = '2017-04-01'
        repo = Repository(os.environ['DSS_DB_PATH'])
        stock_before = repo.inventory(day).set_index(['store', 'item']).loc[(10, 50), 'on_hand']
        for field, value in [('Cửa hàng của đơn', 10), ('Mặt hàng của đơn', 50)]:
            next(control for control in self.at.selectbox if control.label == field).set_value(value)
        next(button for button in self.at.button if button.label == 'Thêm đơn chờ').click().run()
        orders = repo.orders(day)
        order = orders.loc[orders.store.eq(10) & orders.item.eq(50)].iloc[0]
        self.assertEqual(order.status, 'open')
        self.assertGreater(order.expected_at, day)

        next(control for control in self.at.selectbox if control.label == 'Đơn cần sửa ngày nhận').set_value(order.order_id)
        next(field for field in self.at.text_input if field.label == 'Lý do đổi lịch').set_value('Thử lịch nhận')
        next(button for button in self.at.button if button.label == 'Lưu lịch nhận mới').click().run()
        self.assertEqual(repo.orders(day).set_index('order_id').loc[order.order_id, 'expected_at'], day)

        next(control for control in self.at.selectbox if control.label == 'Đơn đến hạn có thể nhận').set_value(order.order_id)
        next(button for button in self.at.button if button.label == 'Ghi nhận đã nhận hàng').click().run()
        self.assertEqual(len(self.at.exception), 0, str(self.at.exception))
        self.assertEqual(repo.orders(day).set_index('order_id').loc[order.order_id, 'status'], 'received')
        stock_after = repo.inventory(day).set_index(['store', 'item']).loc[(10, 50), 'on_hand']
        self.assertEqual(stock_after - stock_before, order.qty)
        for control in self.at.selectbox:
            if control.label == 'Đơn đến hạn có thể nhận':
                self.assertNotIn(order.order_id, control.options)

    def test_forecast_page_default_case(self):
        self.at.date_input(key='origin').set_value(date(2017,4,1)).run()
        self.at.selectbox(key='store').set_value(1).run()
        self.at.selectbox(key='item').set_value(1).run()
        self.go('Dự báo nhu cầu')
        self.at.selectbox(key='forecast_horizon').set_value(14).run()
        self.at.selectbox(key='method').set_value('HGB120').run()

        self.assertEqual(self.at.selectbox(key='forecast_horizon').value,14)
        self.assertEqual(self.at.selectbox(key='method').value,'HGB120')
        self.assertTrue(any(x.label=='Tổng dự báo' for x in self.at.metric))
        self.assertGreaterEqual(len(self.at.get('arrow_vega_lite_chart')),1)
        self.assertEqual(len(self.at.dataframe),1)
        forecast=self.at.dataframe[0].value
        self.assertEqual(len(forecast),14)
        self.assertEqual(set(forecast.columns),{'date','store','item','prediction','actual','horizon'})
        self.assertTrue(forecast.store.eq(1).all())
        self.assertTrue(forecast.item.eq(1).all())
        self.assertTrue(forecast.prediction.notna().all())
        self.assertTrue(forecast.actual.notna().all())
        self.assertTrue(any('CSV giữ nguyên dữ liệu và schema hiện tại' in x.value for x in self.at.caption))
        self.assertTrue({'MAE','RMSE','sMAPE (%)'}.issubset({x.label for x in self.at.metric}))

    def test_plan_summary_uses_engine_reasons_and_filter_is_display_only(self):
        self.go('Đề xuất nhập hàng')
        self.at.number_input(key='budget').set_value(100000000.)
        self.at.button[0].click().run()
        self.assertEqual(len(self.at.exception),0,str(self.at.exception))
        saved=self.at.session_state['last_plan']
        total_quantity=saved['result'].quantity.sum()
        self.assertEqual(len(saved['result']),500)
        self.assertTrue(saved['result'].reason_codes.str.contains('BUDGET_LIMIT').any())
        limited = saved['result'].reason_codes.str.contains('BUDGET_LIMIT').sum()
        self.assertTrue(any(f'{limited} cặp bị giới hạn bởi ngân sách' in x.value for x in self.at.warning))
        labels = {x.label for x in self.at.metric}
        self.assertTrue({'Lượng thực cấp', 'Vượt giới hạn lượng đặt', 'Phần chưa cấp'}.issubset(labels))
        self.assertTrue(any('đơn vị thiếu nhờ lượng thực cấp' in x.value for x in self.at.caption))

        self.at.selectbox(key='store').set_value(10)
        self.at.selectbox(key='item').set_value(50).run()
        filtered=next(x.value for x in self.at.dataframe if {'store','item','alert'}.issubset(x.value.columns))
        self.assertEqual(filtered[['store','item']].astype(int).values.tolist(),[[10,50]])
        self.assertEqual(len(self.at.session_state['last_plan']['result']),500)
        self.assertEqual(self.at.session_state['last_plan']['result'].quantity.sum(),total_quantity)
    def test_plan_and_invalidation(self):
        self.go('Đề xuất nhập hàng')
        self.at.button[0].click().run()
        self.assertEqual(len(self.at.exception),0)
        self.assertIn('last_plan',self.at.session_state)
        saved=self.at.session_state['last_plan']
        self.assertTrue((saved['result'].quantity>=0).all())
        self.at.number_input(key='budget').set_value(0.).run()
        self.assertEqual(self.at.session_state['last_plan']['run'], saved['run'])
        downloads = self.at.get('download_button')
        self.assertEqual(len(downloads), 2)
        self.assertTrue(all(control.disabled for control in downloads))
        approve = next(button for button in self.at.button
                       if button.label == 'Xác nhận kế hoạch vào đơn chờ cục bộ')
        self.assertTrue(approve.disabled)
        self.at.button[0].click().run()
        self.assertEqual(self.at.session_state['last_plan']['result'].quantity.sum(),0)
        # Changing origin must hide the previous date's proposal.
        self.at.date_input(key='origin').set_value(date(2017,5,1)).run()
        self.assertEqual(len(self.at.exception),0)

    def test_approve_plan_once(self):
        self.go('Đề xuất nhập hàng')
        self.at.button[0].click().run()
        run=self.at.session_state['last_plan']['run']
        button=[b for b in self.at.button if b.label=='Xác nhận kế hoạch vào đơn chờ cục bộ'][0]
        button.click().run()
        self.assertEqual(len(self.at.exception),0)
        from src.storage import Repository
        repo=Repository(os.environ['DSS_DB_PATH'])
        self.assertEqual(repo.runs().set_index('run_id').loc[run,'status'],'approved')
        self.assertGreater(len(repo.orders('2017-04-01').query('run_id==@run')),0)
        button=[b for b in self.at.button if b.label=='Xác nhận kế hoạch vào đơn chờ cục bộ'][0]
        self.assertTrue(button.disabled)

    def test_future_forecast(self):
        self.at.date_input(key='origin').set_value(date(2018,1,1)).run()
        self.at.selectbox(key='store').set_value(1).run()
        self.at.selectbox(key='item').set_value(1).run()
        self.go('Dự báo nhu cầu')
        self.assertEqual(len(self.at.error),0)
        self.assertTrue(any('không có sales' in x.value for x in self.at.info))
        self.assertGreaterEqual(len(self.at.get('arrow_vega_lite_chart')),1)
        self.assertEqual(len(self.at.dataframe),1)
        forecast=self.at.dataframe[0].value
        self.assertEqual(len(forecast),14)
        self.assertTrue(forecast.prediction.notna().all())
        self.assertTrue(forecast.actual.isna().all())
        self.assertTrue({'MAE','RMSE','sMAPE (%)'}.isdisjoint({x.label for x in self.at.metric}))
    def test_simulation_executes(self):
        self.go('Mô phỏng kịch bản')
        self.at.button[0].click().run(timeout=120)
        self.assertEqual(len(self.at.exception),0,str(self.at.exception))
        scores=self.at.session_state['simulation'][1]
        self.assertEqual(len(scores),2)
        self.assertEqual(scores.demand.nunique(),1)
        self.assertTrue(scores.fill_rate.between(0,1).all())
        self.assertTrue({'Thiếu DSS','Tồn bình quân DSS','Tiền mua + phí DSS'}.issubset({x.label for x in self.at.metric}))

    def test_provenance_replays_500_pairs(self):
        import json,sqlite3
        from src.provenance import replay
        self.go('Đề xuất nhập hàng')
        self.at.button[0].click().run()
        self.assertEqual(len(self.at.exception),0,str(self.at.exception))
        saved=self.at.session_state['last_plan']
        with sqlite3.connect(os.environ['DSS_DB_PATH']) as c:
            raw=c.execute('SELECT params FROM runs WHERE run_id=?',(saved['run'],)).fetchone()[0]
        c.close()
        reproduced,info=replay(json.loads(raw)['provenance'])
        self.assertEqual(len(reproduced),500)
        for field in ['quantity','service_need','lost_reduction','end_inventory_after']:
            self.assertTrue(reproduced[field].equals(saved['result'][field]),field)

    def test_shared_configuration_and_simulation_stale_export(self):
        import json
        self.go('Đề xuất nhập hàng')
        for key,value in [('lead',3),('review',5),('z',.8),('fee',10000.),('factor',1.1),('alpha',.82),('holding_rate',.002),('shortage_rate',.7)]:self.at.number_input(key=key).set_value(value)
        self.at.selectbox(key='safety_mode').set_value('legacy_margin')
        self.at.button[0].click().run()
        proposal=self.at.session_state['last_plan']['info']['effective_settings']
        self.go('Mô phỏng kịch bản')
        for key,field in [('sim_lead','lead'),('sim_review','review'),('sim_z','z'),('sim_fee','fee'),('sim_factor','demand_factor'),('sim_alpha','alpha'),('sim_holding_rate','holding_rate'),('sim_shortage_rate','shortage_rate')]:self.assertEqual(self.at.number_input(key=key).value,proposal[field],field)
        self.assertEqual(self.at.selectbox(key='sim_safety_mode').value,'legacy_margin')
        self.at.button[0].click().run(timeout=120)
        self.assertEqual(len(self.at.exception),0,str(self.at.exception))
        params=self.at.session_state['simulation'][3]
        for key in proposal:
            if key!='budget':self.assertEqual(params[key],proposal[key],key)
        self.at.number_input(key='sim_alpha').set_value(.84).run()
        self.assertTrue(any('Tham số đã đổi' in w.value for w in self.at.warning))
        self.assertTrue(all(x.disabled for x in self.at.get('download_button')))

    def test_stale_plan_uses_saved_horizon(self):
        self.go('Đề xuất nhập hàng');self.at.button[0].click().run()
        self.assertEqual(len(self.at.exception),0,str(self.at.exception))
        self.at.number_input(key='lead').set_value(21)
        self.at.number_input(key='review').set_value(14).run()
        self.assertEqual(len(self.at.exception),0,str(self.at.exception))
        self.assertTrue(any('Kết quả đã cũ' in w.value for w in self.at.warning))
        self.assertTrue(all(x.disabled for x in self.at.get('download_button')))

if __name__=='__main__':unittest.main()
