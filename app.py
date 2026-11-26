import os
os.environ.setdefault('OMP_NUM_THREADS','4')
from dataclasses import replace,asdict
from datetime import date
import json,hashlib
import numpy as np
import pandas as pd
import streamlit as st
import altair as alt
from src.data import ROOT,load_sales,to_wide,csv_bytes
from src.forecast import ForecastService,metrics
from src.policy import Settings,catalog,plan,default_budget
from src.storage import Repository
from src.simulation import compare
from src.provenance import capture
from src.uncertainty import load_scenarios
from src.decision import decide,default_policy,ResidualProvider,signature
from src.versions import RELEASE_VERSION,metadata as version_metadata

PROTOCOL_PATH=ROOT/'results_trajectory/development_selection.json'
SELECTED_ALLOCATION=json.loads(PROTOCOL_PATH.read_text(encoding='utf-8'))['selected_allocation'] if PROTOCOL_PATH.exists() else 'Cân đối'
ALLOCATION_OPTIONS=[SELECTED_ALLOCATION]+[m for m in ['Phản thực tế','Lợi ích biên','Cân đối','Ưu tiên rủi ro'] if m!=SELECTED_ALLOCATION]

st.set_page_config(page_title='Bổ sung hàng hóa · DSS',page_icon='📦',layout='wide',initial_sidebar_state='expanded')
st.markdown("""
<style>
.block-container{padding-top:2rem;max-width:1440px}
h1{font-weight:750;letter-spacing:-.035em}
[data-testid="stMetric"]{background:white;border:1px solid #E0E7ED;border-radius:12px;padding:14px}
[data-testid="stSidebar"]{border-right:1px solid #E0E7ED}
.stButton>button[kind="primary"]{border-radius:8px}
[data-testid="stVerticalBlockBorderWrapper"]{background:#FBFDFE;border-color:#D7E1E8}
</style>""",unsafe_allow_html=True)

@st.cache_data(show_spinner=False)
def dataset():
    frame=load_sales();return frame,to_wide(frame)

@st.cache_resource(show_spinner='Đang nạp mô hình dự báo…')
def forecast_service():
    return ForecastService.from_disk(dataset()[1])

@st.cache_data(show_spinner=False)
def forecast_frame(origin,horizon,method):
    return forecast_service().frame(origin,horizon,method)

def n(value):return f'{value:,.0f}'.replace(',','.')
def money(value):return f'{value/1e6:,.1f}'.replace(',','X').replace('.',',').replace('X','.')+' tr. đ'
def filter_rows(frame,store,item):
    x=frame
    if store!='Tất cả':x=x[x.store==store]
    if item!='Tất cả':x=x[x.item==item]
    return x

def line_chart(frame,x,y,color=None,height=300):
    enc={'x':alt.X(x,axis=alt.Axis(title=None)),'y':alt.Y(y,axis=alt.Axis(title=None))}
    if color:enc['color']=alt.Color(color,legend=alt.Legend(title=None))
    return alt.Chart(frame).mark_line(strokeWidth=2).encode(**enc).properties(height=height)

def show_table(frame,**kwargs):
    st.dataframe(frame,hide_index=True,use_container_width=True,**kwargs)

def policy_fields(prefix='',budget_default=0.,show_budget=True):
    shared=Settings(**st.session_state.get('shared_policy',{'allocation':SELECTED_ALLOCATION}))
    keys={field:prefix+field for field in ['lead','review','z','fee','factor','allocation','safety_mode','alpha','holding_rate','shortage_rate']}
    if prefix:keys['allocation']='sim_mode'
    revision=st.session_state.get('shared_policy_revision',0)
    changed=st.session_state.get(prefix+'loaded_policy_revision')!=revision
    for field,key in keys.items():
        if changed or key not in st.session_state:st.session_state[key]=getattr(shared,'demand_factor' if field=='factor' else field)
    st.session_state[prefix+'loaded_policy_revision']=revision
    a,b,c=st.columns(3)
    L=a.number_input('Thời gian giao hàng (ngày)',1,21,key=keys['lead'])
    R=b.number_input('Chu kỳ xem xét (ngày)',1,14,key=keys['review'])
    z=c.number_input('Hệ số dự phòng z',0.,3.,step=.1,format='%.3f',key=keys['z'],help='none: z KHÔNG ảnh hưởng need/quantity. legacy_margin hoặc residual fallback: z tham gia quantity margin. Residual hợp lệ dùng alpha, không dùng z.')
    a,b,c=st.columns(3)
    budget=a.number_input('Ngân sách chung / kỳ (VND)',min_value=0.,value=float(budget_default),step=10000000.,format='%.0f',key='budget') if show_budget else 0.
    fee=b.number_input('Phí mỗi dòng đặt hàng (VND)',0.,1000000.,step=1000.,key=keys['fee'])
    factor=c.number_input('Hệ số nhu cầu dự kiến',.1,3.,step=.1,key=keys['factor'],help='Chỉ nhân dự báo, KHÁC hệ số sốc nhu cầu thực trong mô phỏng.')
    mode=st.selectbox('Phân bổ khi mô phỏng' if prefix else 'Cách phân bổ ngân sách',ALLOCATION_OPTIONS,key=keys['allocation'])
    safety=st.selectbox('Dự phòng',['none','legacy_margin','residual'],key=keys['safety_mode'])
    st.caption('none: `need=service_need`, `safety_increment=0`, z không ảnh hưởng. legacy_margin: `need=service_need+ceil(z*sigma*sqrt(H))`, xấp xỉ chưa hiệu chỉnh. residual: artifact hợp lệ tại từng Origin; nếu thiếu/không đủ điều kiện thì fallback legacy có cảnh báo. Không có mục tiêu tồn cuối kỳ.')
    a,b,c=st.columns(3)
    alpha=a.number_input('Alpha yêu cầu dự phòng',.01,.99,step=.01,key=keys['alpha'],help='Chỉ dùng residual hợp lệ; không cam kết service level.')
    holding=b.number_input('Holding rate / ngày',0.,1.,step=.0005,format='%.4f',key=keys['holding_rate'])
    shortage=c.number_input('Shortage penalty / giá vốn',0.,10.,step=.05,key=keys['shortage_rate'])
    return Settings(lead=int(L),review=int(R),z=z,budget=budget,fee=fee,demand_factor=factor,allocation=mode,safety_mode=safety,alpha=alpha,holding_rate=holding,shortage_rate=shortage)

def commit_policy(cfg,prefix=''):
    if st.session_state.get('shared_policy')!=asdict(cfg):
        st.session_state['shared_policy']=asdict(cfg)
        st.session_state['shared_policy_revision']=st.session_state.get('shared_policy_revision',0)+1
    st.session_state[prefix+'loaded_policy_revision']=st.session_state.get('shared_policy_revision',0)

def settings_form(default_budget):
    # Reactive controls invalidate old exports/approval immediately, not only
    # after a batched Streamlit form submission.
    cfg=policy_fields(budget_default=default_budget)
    submit=st.button('Tính phương án nhập hàng',type='primary')
    if submit:commit_policy(cfg)
    return cfg,submit

frame,wide=dataset();service=forecast_service()
provider=ResidualProvider(ROOT/'results_trajectory/residual_paths.npz',service.metadata['model_version'])
repo=Repository(os.environ.get('DSS_DB_PATH') or None)
with st.sidebar:
    st.markdown('### 📦 STORE DSS')
    st.caption('Phòng thực hành quyết định nhập hàng')
    page=st.radio('Chức năng',['Tổng quan','Phân tích bán hàng','Dự báo nhu cầu','Tồn kho và đơn chờ',
                              'Đề xuất nhập hàng','Mô phỏng kịch bản'],key='page')
    st.divider()
    st.markdown('#### Bộ lọc hiển thị')
    origin=st.date_input('Ngày đánh giá',value=date(2017,4,1),min_value=date(2017,1,1),max_value=date(2018,1,1),key='origin')
    store=st.selectbox('Cửa hàng',['Tất cả']+list(range(1,11)),key='store')
    st.caption('Gõ 10 để tìm cửa hàng 10.')
    item=st.selectbox('Mặt hàng',['Tất cả']+list(range(1,51)),key='item')
    st.caption('Gõ 50 để tìm mặt hàng 50.')
    st.caption('Lịch sử: 2013–2017. Các ngày đánh giá là mốc nghiên cứu, không phải ngày hiện tại.')
origin=pd.Timestamp(origin);day=origin.strftime('%Y-%m-%d');repo.seed(wide,day)
revision=repo.rev(day);inventory=repo.inventory(day);orders=repo.orders(day)
cat=catalog(wide,origin);budget_default=default_budget(wide,origin)
st.caption('ĐỒ ÁN HỆ HỖ TRỢ QUYẾT ĐỊNH  /  STORE ITEM DEMAND')
st.title(page)
st.caption(f'Ngày đánh giá {origin.strftime("%d/%m/%Y")} · 10 cửa hàng · 50 mặt hàng · Mô hình {service.metadata["model_version"]}')
selected=filter_rows(frame,store,item)
past=selected[selected.date<origin]

if page=='Tổng quan':
    st.markdown('#### Từ lịch sử bán hàng đến một kế hoạch nhập có giải thích')
    a,b,c,d=st.columns(4)
    a.metric('Bản ghi lịch sử',n(len(frame)));b.metric('Chuỗi dự báo',n(wide.shape[1]))
    c.metric('Tổng lượng bán 2013–2017',n(frame.sales.sum()))
    d.metric('Ngày có dữ liệu',n(wide.shape[0]))
    a,b=st.columns([2,1])
    with a:
        st.subheader('Xu hướng bán hàng toàn chuỗi')
        m=frame.groupby(frame.date.dt.to_period('M')).sales.sum().reset_index()
        m['date']=m.date.dt.to_timestamp()
        st.altair_chart(line_chart(m,'date:T','sales:Q'),use_container_width=True)
    show_table(pd.DataFrame([{'Tệp':'train.csv','Dòng':913000,'Vai trò':'Nhãn lượng bán 2013–2017'},
        {'Tệp':'test.csv','Dòng':45000,'Vai trò':'Dự báo 2018; không có nhãn'},
        {'Tệp':'sample_submission.csv','Dòng':45000,'Vai trò':'Mẫu id/sales; sales=52 không là đáp án'}]))
    if (ROOT/'results/forecast_metrics.csv').exists():
        fm=pd.read_csv(ROOT/'results/forecast_metrics.csv')
        show_table(fm[(fm.split=='test') & (fm.horizon==30)].round(3))
    else:st.info('Chạy python research.py để tạo kết quả nghiên cứu.')

elif page == 'Phân tích bán hàng':
    st.info(
        'Màn hình này chỉ phân tích dữ liệu trước ngày đánh giá '
        'để cùng mốc thông tin với quyết định.'
    )

    a, b, c = st.columns(3)
    a.metric('Lượng bán trong phạm vi', n(past.sales.sum()))
    b.metric(
        'Trung bình / mặt hàng / ngày',
        f'{past.sales.mean():.2f}'
    )
    c.metric('Bản ghi', n(len(past)))

    frequency = st.selectbox(
        'Gộp dữ liệu theo',
        ['Tuần', 'Ngày', 'Tháng']
    )
    freq = {'Tuần': 'W', 'Ngày': 'D', 'Tháng': 'MS'}[frequency]

    g = (
        past.groupby(pd.Grouper(key='date', freq=freq))
        .sales.sum()
        .reset_index()
    )

    st.altair_chart(
        line_chart(g, 'date:T', 'sales:Q'),
        use_container_width=True
    )

    a, b = st.columns(2)

    with a:
        st.subheader('Trung bình theo thứ')

        weekday_order = ['T2', 'T3', 'T4', 'T5', 'T6', 'T7', 'CN']

        g = (
            past.groupby(past.date.dt.dayofweek)
            .sales.mean()
            .rename_axis('weekday')
            .reset_index()
        )
        g['Thứ'] = g['weekday'].map(
            dict(enumerate(weekday_order))
        )

        chart = alt.Chart(g).mark_bar().encode(
            x=alt.X(
                'Thứ:N',
                sort=weekday_order,
                axis=alt.Axis(
                    title='Thứ trong tuần',
                    labelAngle=0
                )
            ),
            y=alt.Y(
                'sales:Q',
                title='Lượng bán trung bình'
            ),
            tooltip=[
                alt.Tooltip('Thứ:N'),
                alt.Tooltip(
                    'sales:Q',
                    title='Trung bình',
                    format='.2f'
                )
            ]
        ).properties(height=300)

        st.altair_chart(chart, use_container_width=True)

    with b:
        st.subheader('Mặt hàng bán nhiều')

        g = (
            past.groupby('item').sales.sum()
            .nlargest(10)
            .rename_axis('item')
            .reset_index()
        )
        g['Mặt hàng'] = g['item'].astype(str)
        item_order = g['Mặt hàng'].tolist()

        chart = alt.Chart(g).mark_bar().encode(
            x=alt.X(
                'Mặt hàng:N',
                sort=item_order,
                axis=alt.Axis(
                    title='Mã mặt hàng',
                    labelAngle=0
                )
            ),
            y=alt.Y(
                'sales:Q',
                title='Tổng lượng bán'
            ),
            tooltip=[
                alt.Tooltip('Mặt hàng:N'),
                alt.Tooltip(
                    'sales:Q',
                    title='Lượng bán',
                    format=',.0f'
                )
            ]
        ).properties(height=300)

        st.altair_chart(chart, use_container_width=True)

    st.download_button(
        'Tải thống kê theo mặt hàng',
        csv_bytes(
            past.groupby('item').sales
            .agg(['sum', 'mean', 'std'])
            .reset_index()
        ),
        file_name='thong_ke_mat_hang.csv',
        mime='text/csv'
    )

    with st.expander('Kiểm tra cấu trúc và chất lượng'):
        st.write({
            'giá_trị_thiếu': int(frame.isna().sum().sum()),
            'trùng_khóa': int(
                frame.duplicated(['date', 'store', 'item']).sum()
            ),
            'sales_âm': int((frame.sales < 0).sum()),
            'sales_bằng_0': int((frame.sales == 0).sum())
        })

        show_table(
            frame.sales.describe()
            .to_frame('sales')
            .reset_index()
        )

elif page == 'Dự báo nhu cầu':
    st.markdown('#### 1. Thiết lập dự báo')
    with st.container(border=True):
        a,b,c=st.columns([1,1,1.2])
        horizon=a.selectbox('Kỳ dự báo (ngày)',[7,14,30],index=1,key='forecast_horizon')
        method=b.selectbox('Phương pháp',['HGB120','Seasonal Naive 7','MA28'],key='method')
        c.markdown('**Mốc dự báo**')
        c.write(origin.strftime('%d/%m/%Y'))
        c.caption(f'Bộ lọc hiển thị: cửa hàng {store} · mặt hàng {item}')
        st.caption('Chọn kỳ 7, 14 hoặc 30 ngày. Bộ lọc chỉ giới hạn các chuỗi hiển thị và tệp CSV tải xuống.')
    try:
        with st.spinner('Đang tính dự báo…'):fc=filter_rows(forecast_frame(day,horizon,method),store,item)
        st.markdown('#### 2. Kết quả dự báo')
        a,b,c=st.columns(3)
        a.metric('Tổng dự báo',n(fc.prediction.sum()),help='Đơn vị sản phẩm trong toàn kỳ và phạm vi đang lọc.')
        b.metric('Số chuỗi được chọn',n(fc[['store','item']].drop_duplicates().shape[0]))
        c.metric('Kỳ dự báo',f'{horizon} ngày')
        chart=fc.groupby('date')[['prediction','actual']].sum(min_count=1).reset_index().melt('date',var_name='Loại',value_name='units')
        chart['Loại']=chart['Loại'].map({'prediction':'Dự báo','actual':'Thực tế'})
        forecast_chart=alt.Chart(chart).mark_line(strokeWidth=2).encode(
            x=alt.X('date:T',axis=alt.Axis(title='Ngày')),
            y=alt.Y('units:Q',axis=alt.Axis(title='Số lượng (đơn vị/ngày)')),
            color=alt.Color('Loại:N',legend=alt.Legend(title=None)),
            tooltip=[alt.Tooltip('date:T',title='Ngày'),alt.Tooltip('Loại:N'),alt.Tooltip('units:Q',title='Số lượng',format=',.2f')]
        ).properties(height=320)
        st.altair_chart(forecast_chart,use_container_width=True)
        known=fc.dropna(subset=['actual'])
        if len(known):
            st.caption('Sai số minh họa trên dữ liệu lịch sử của bộ lọc hiện tại; không dùng để chọn lại mô hình.')
            a,b,c=st.columns(3)
            for col,(name,value) in zip([a,b,c],metrics(known.actual,known.prediction).items()):col.metric(name,f'{value:.2f}')
        else:st.info('Giai đoạn này không có sales thực tế trong dữ liệu Kaggle để tính sai số.')
        st.markdown('#### 3. Dữ liệu chi tiết và xuất CSV')
        with st.container(border=True):
            show_table(fc.round(2))
            forecast_export=fc.assign(origin=day,**version_metadata('not_applicable',service.metadata['model_version'] if method=='HGB120' else method,policy_version='not_applicable_forecast_only'))
            forecast_export['allocation_version']='not_applicable_forecast_only'
            st.caption('CSV giữ nguyên dữ liệu và schema hiện tại; tên tệp gắn với mốc dự báo.')
            st.download_button('Tải dự báo theo bộ lọc',csv_bytes(forecast_export),f'du_bao_{day}.csv','text/csv')
    except ValueError as e:st.error(str(e))
    with st.expander('Học cách dựng phần dự báo'):
        st.markdown('Xem **src/forecast.py**. Đặc trưng chỉ đọc ngày trước mốc đánh giá; 30 ngày tương lai không dùng nhãn thật. Mô hình huấn luyện đến 2016. Các mã mới hoặc không đủ 392 ngày cần baseline.')
        st.code('frame → pivot date × (store, item)\nfeature_matrix(history, origin, horizon)\nmodel.predict(X) → forecast theo ngày',language='text')

elif page=='Tồn kho và đơn chờ':
    st.info('Đây là snapshot mẫu tại ngày '+day+'. Lưu tại máy chạy app; không tự cập nhật sang ngày khác.')
    st.markdown('#### 1. Tồn kho trong phạm vi đang xem')
    visible=filter_rows(inventory,store,item)
    st.caption(f'Đang hiển thị {n(len(visible))}/500 cặp · cửa hàng {store} · mặt hàng {item}. Lọc không sửa dữ liệu lưu.')
    with st.container(border=True):
        with st.form('inventory_form'):
            edited=st.data_editor(visible,disabled=['store','item'],hide_index=True,use_container_width=True,key='editor_'+day+str(revision))
            save=st.form_submit_button('Lưu tồn kho',type='primary')
    if save:
        try:
            repo.update_inventory(day,edited,list(wide.columns),revision)
            st.success('Đã lưu tồn kho. Các đề xuất cũ sẽ cần tính lại.');st.rerun()
        except ValueError as e:st.error(str(e))
    st.markdown('#### 2. Nhập hoặc xuất toàn bộ snapshot')
    with st.container(border=True):
        st.caption('Tải mẫu luôn gồm toàn bộ 500 cặp; nhập CSV là thao tác ghi dữ liệu và làm đề xuất cũ hết hiệu lực.')
        a,b=st.columns(2)
        a.download_button('Tải mẫu tồn kho hiện tại',csv_bytes(inventory),'ton_kho.csv','text/csv')
        upload=b.file_uploader('Nhập tồn kho từ CSV',type=['csv'])
        if upload and st.button('Lưu CSV tồn kho'):
            try:
                imported=pd.read_csv(upload)
                repo.update_inventory(day,imported,list(wide.columns),revision)
                st.success('Đã lưu CSV.');st.rerun()
            except (ValueError,pd.errors.ParserError) as e:st.error(str(e))
    st.markdown('#### 3. Đơn hàng đang chờ và đã nhận')
    visible_orders=filter_rows(orders,store,item).drop(columns=['as_of'],errors='ignore')
    st.caption(f'Đang hiển thị {n(len(visible_orders))} đơn theo cùng bộ lọc. Thêm, nhận hoặc dời lịch là thao tác ghi dữ liệu.')
    with st.container(border=True):show_table(visible_orders)
    with st.expander('Thêm đơn hàng đang về'):
        with st.form('new_order'):
            a,b,c,d=st.columns(4)
            osel=a.selectbox('Cửa hàng của đơn',list(range(1,11)))
            a.caption('Gõ 10 để tìm cửa hàng 10.')
            isel=b.selectbox('Mặt hàng của đơn',list(range(1,51)))
            b.caption('Gõ 50 để tìm mặt hàng 50.')
            qty=c.number_input('Số lượng',1,100000,100)
            eta=d.date_input('Ngày dự kiến nhận',value=(origin+pd.Timedelta(days=3)).date(),min_value=origin.date())
            if st.form_submit_button('Thêm đơn chờ'):
                try:repo.add_order(day,osel,isel,int(qty),eta,list(wide.columns),revision);st.rerun()
                except ValueError as e:st.error(str(e))
    due=orders[(orders.status=='open') & (orders.expected_at<=day)]
    if len(due):
        oid=st.selectbox('Đơn đến hạn có thể nhận',due.order_id.tolist())
        if st.button('Ghi nhận đã nhận hàng'):
            try:repo.receive(day,oid);st.rerun()
            except ValueError as e:st.error(str(e))
    open_orders=orders[orders.status=='open']
    if len(open_orders):
        with st.expander('Điều chỉnh lịch nhận đơn chờ'):
            with st.form('reschedule'):
                oid2=st.selectbox('Đơn cần sửa ngày nhận',open_orders.order_id.tolist())
                new_eta=st.date_input('Ngày nhận mới',value=origin.date(),min_value=origin.date())
                why=st.text_input('Lý do đổi lịch')
                if st.form_submit_button('Lưu lịch nhận mới'):
                    try:repo.reschedule(day,oid2,new_eta,revision,why);st.rerun()
                    except ValueError as e:st.error(str(e))
    st.caption('Chỉ nhận đơn đến hạn; trạng thái chuyển một lần để tránh cộng tồn hai lần.')

elif page=='Đề xuất nhập hàng':
    st.info('Mỗi ngày đánh giá là một phiên ra quyết định độc lập, được coi là ngày đến kỳ xem xét. Không chuyển tồn hoặc ngân sách tự động giữa các snapshot. Mô phỏng mới là luồng vận hành liên tục.')
    st.markdown('#### 1. Giả định và cấu hình quyết định')
    with st.container(border=True):
        st.caption(f'Phương pháp mặc định được chọn trên dữ liệu phát triển: {SELECTED_ALLOCATION}.')
        st.caption('Ngân sách tính chung 500 cặp hàng–cửa hàng. Bộ lọc bên trái chỉ thay đổi phần xem và xuất, không thay đổi phạm vi phân bổ.')
        cfg,submit=settings_form(budget_default)
        spent_before=repo.budget_spent(day)
        a,b,c,d=st.columns(4)
        a.metric('Lead',f'{cfg.lead} ngày')
        b.metric('Review',f'{cfg.review} ngày')
        c.metric('Ngân sách kỳ',money(cfg.budget))
        d.metric('Hệ số nhu cầu',f'{cfg.demand_factor:.1f}×')
        st.caption(f'Đã duyệt trong snapshot này: {money(spent_before)}. Ngân sách nhập là hạn mức tổng, không phải khoản cấp thêm.')
        sig=signature(cfg,service.metadata,provider)
        st.caption(f'Release {RELEASE_VERSION}; policy quỹ đạo; model HGB120 / {service.metadata["model_version"]}; safety mặc định none do thiết kế. Allocation mặc định từ Q2 V1–V2, không chứng minh V1 tốt hơn V0.')
        with st.expander('Cấu hình mặc định và nguồn lựa chọn'):st.json(default_policy(ROOT,service.metadata))
    if submit:
        try:
            cfg.validate()
            if cfg.budget<spent_before:raise ValueError('Hạn mức mới thấp hơn số đã duyệt. Không thể hoàn lại ngân sách đã dùng.')
            available_cfg=replace(cfg,budget=cfg.budget-spent_before)
            with st.spinner('Đang dự báo và lập kế hoạch…'):
                result,info=decide(service,origin,inventory,orders,available_cfg,scenario_provider=provider)
                pred=info['prediction_input'];scenarios=info['scenario_set']
            provenance=capture(wide,origin,pred,service.sigma,inventory,orders,available_cfg,service.metadata,scenarios,decision_metadata=info)
            run=repo.save_run(day,revision,{**asdict(available_cfg),'budget_total':cfg.budget,'budget_spent_before':spent_before,'model_version':service.metadata['model_version'],'provenance':provenance,'versions':provenance['versions']},result)
            result['run_id']=run;result['origin']=day
            result['model_version']=service.metadata['model_version'];result['policy_version']='trajectory-1'
            result['budget_total']=cfg.budget;result['budget_available']=available_cfg.budget
            st.session_state['last_plan']={'origin':day,'revision':revision,'signature':sig,'result':result,'info':info,'run':run}
        except ValueError as e:st.error(str(e))
    saved=st.session_state.get('last_plan')
    if saved and saved['origin']==day:
        stale=(saved['revision']!=repo.rev(day) or saved['signature']!=sig or saved.get('rejected',False))
        if stale:st.warning('Kết quả đã cũ do dữ liệu/tham số thay đổi. Nhấn Tính phương án để cập nhật.')
        result=saved['result'];info=saved['info']
        st.markdown('#### 2. Kết quả toàn chuỗi theo lượng thực cấp')
        if result.reason_codes.str.contains('UNCERTAINTY_FALLBACK').any():st.warning('Residual không khả dụng/không đủ điều kiện tại Origin này: đã dùng legacy quantity margin chưa hiệu chỉnh, không phải residual-path.')
        with st.expander('Cấu hình thực sự dùng cho đề xuất'):st.json({'settings':info['effective_settings'],'model_version':info['model_version'],'calibration_version':info['calibration_version'],'result_schema_version':info['result_schema_version'],'budget_total':cfg.budget,'budget_available':info['effective_settings']['budget']})
        a,b,c,d=st.columns(4)
        a.metric('Cảnh báo cao',n((result.alert=='Cao').sum()))
        b.metric('Lượng đề xuất toàn chuỗi',n(result.quantity.sum()))
        c.metric('Mua hàng + phí đặt',money(info['spent']))
        d.metric('Ngân sách còn',money(info['remaining']))
        a,b,c,d=st.columns(4)
        a.metric('Thiếu trước ETA',n(result.lost_before_lead.sum()),help='Không thể được đơn mới bù vì xảy ra trước ngày nhận dự kiến.')
        b.metric('Thiếu sau ETA · trước cấp',n(result.lost_after_lead_before.sum()))
        c.metric('Thiếu sau ETA · sau cấp',n(result.lost_after_lead_after.sum()),delta=f'-{n(result.lost_reduction.sum())} đơn vị',delta_color='inverse')
        d.metric('Giảm thiếu nhờ lượng thực cấp',n(result.lost_reduction.sum()),help='Chênh lệch before–after dùng quantity thực tế được allocator cấp.')
        a,b,c=st.columns(3)
        a.metric('Lượng thực cấp',n(result.quantity.sum()))
        b.metric('Vượt giới hạn lượng đặt',n(result.capacity_gap.sum()),help='need − requested; do capacity, không phải do ngân sách.')
        c.metric('Phần chưa cấp',n(result.unallocated.sum()),help='requested − quantity; không tự động đồng nghĩa thiếu ngân sách.')
        budget_limited=result.reason_codes.fillna('').str.contains('BUDGET_LIMIT')
        if budget_limited.any():
            st.warning(f'Engine ghi nhận BUDGET_LIMIT ở {n(budget_limited.sum())} cặp; ghi chú thiếu ngân sách chỉ áp dụng cho các dòng này.')
        elif result.unallocated.sum()>0:
            st.info('Có phần chưa cấp nhưng engine không gắn BUDGET_LIMIT; xem reason từng dòng trước khi kết luận nguyên nhân.')
        st.caption('Before/after dùng đúng quantity thực cấp. Thiếu trước ETA, capacity_gap và unallocated là ba khái niệm riêng.')
        st.markdown('#### 3. Chi tiết theo bộ lọc hiển thị')
        x=filter_rows(result,store,item)
        alert=st.multiselect('Lọc mức cảnh báo',['Cao','Trung bình','Thấp'],default=['Cao','Trung bình','Thấp'])
        x=x[x.alert.isin(alert)].sort_values(['priority','need'],ascending=False)
        st.caption('Quỹ đạo lost sales; nhận hàng trước nhu cầu. Unfunded là yêu cầu chưa cấp, không mặc định chỉ do ngân sách. Thấp không phải cam kết hết rủi ro thực tế. Dự báo vẫn là HGB120; z chỉ dùng trong legacy_margin.')
        columns=['store','item','alert','alert_pre_lead','alert_post_plan','on_hand','on_order','service_need','safety_increment','need','requested','quantity','capacity_gap','unallocated','lost_before_lead','lost_after_lead_before','lost_after_lead_after','lost_reduction','end_inventory_before','end_inventory_after','first_shortage_before','first_shortage_after','reason']
        show_table(x[columns])
        st.download_button('Xuất đề xuất đang xem',csv_bytes(x),f'de_xuat_dang_xem_{day}.csv','text/csv',disabled=stale)
        st.download_button('Xuất toàn bộ kế hoạch',csv_bytes(result),f'ke_hoach_toan_chuoi_{day}.csv','text/csv',disabled=stale)
        st.caption('Xác nhận bên dưới tạo đơn chờ cho TOÀN BỘ kế hoạch, không chỉ các dòng đang lọc. Không gửi đơn đến nhà cung cấp.')
        actor=st.text_input('Người phê duyệt',value='Đặng Hoàng Hải',key='approver')
        note=st.text_input('Lý do quyết định',value='Đã xem cảnh báo và giới hạn ngân sách',key='approval_note')
        if st.button('Xác nhận kế hoạch vào đơn chờ cục bộ',type='primary',disabled=stale or result.quantity.sum()==0):
            try:
                count=repo.approve(saved['run'],actor,note)
                st.success(f'Đã tạo {count} dòng đơn chờ. Không có giao dịch mua hàng thực tế.');st.rerun()
            except ValueError as e:st.error(str(e))
        if st.button('Từ chối phương án',disabled=stale):
            try:
                repo.reject(saved['run'],actor,note);saved['rejected']=True;st.rerun()
            except ValueError as e:st.error(str(e))
        with st.expander('Giải thích từng mặt hàng và công thức'):
            st.latex(r'q_{service}=\left\lceil\sum_{k=L}^{H-1} lost_k(q=0)\right\rceil')
            st.caption('Phản thực tế: giảm penalty thiếu sau ETA trừ tăng holding và phí mở dòng, trên cùng các kịch bản. Tiền mua là ràng buộc tiền mặt; không phải lợi nhuận. Không có b/lambda tồn cuối kỳ. Cân đối/rủi ro dùng need mới; Lợi ích biên giữ heuristic legacy để đối chiếu. Các trường legacy_*, rop/target/safety_stock chỉ là chẩn đoán công thức cũ, không điều khiển need mới. first_shortage và projected_stock là alias BEFORE.')
            if len(x):
                keys=[f'{int(r.store)} / {int(r.item)}' for r in x.itertuples()]
                choice=st.selectbox('Cửa hàng / mặt hàng',keys)
                detail=x.iloc[keys.index(choice)]
                st.write(detail['reason'])
                j=list(wide.columns).index((int(detail['store']),int(detail['item'])))
                used=info['effective_settings']
                H=used['lead']+used['review']
                path=pd.DataFrame({'date':pd.date_range(day,periods=H),'Trước':info['projected_stock_before'][:H,j],'Sau':info['projected_stock_after'][:H,j]}).melt('date',var_name='Phương án',value_name='Tồn cuối ngày')
                st.altair_chart(line_chart(path,'date:T','Tồn cuối ngày:Q','Phương án:N'),use_container_width=True)
                show_table(detail[columns].to_frame('Giá trị').astype(str).reset_index())
                with st.expander('Chẩn đoán công thức legacy không điều khiển need mới'):
                    diagnostics=[k for k in detail.index if k.startswith('legacy_') or k in ['rop','target','safety_stock','latest_order','avoidable_shortage']]
                    show_table(detail[diagnostics].to_frame('Chẩn đoán').astype(str).reset_index())
    else:
        st.info('Nhấn Tính phương án để tạo một kế hoạch có dữ liệu và tham số được lưu theo phiên bản.')
    with st.expander('Lịch sử kế hoạch và nhật ký'):
        show_table(repo.runs());show_table(repo.log())

elif page=='Mô phỏng kịch bản':
    st.markdown('So sánh **nhập cố định** và **DSS** với cùng nhu cầu, tồn khởi tạo, ngân sách và chi phí. Không dùng snapshot chỉnh sửa ở màn hình tồn kho; mô phỏng tự khởi tạo 14 ngày bán trung bình của năm trước kỳ. Fixed dùng lượng R ngày trung bình năm trước, với R từ cấu hình bên dưới. Giá/capacity giữ giả định nghiên cứu gốc; policy DSS là quỹ đạo.')
    st.markdown('#### 1. Kịch bản và cấu hình')
    with st.container(border=True):
        a,b,c=st.columns(3)
        start=a.date_input('Ngày bắt đầu mô phỏng',date(2017,4,1),min_value=date(2017,1,1),max_value=date(2017,12,1))
        days=b.selectbox('Số ngày mô phỏng',[30,60,90,91],index=0)
        scenario=c.selectbox('Kịch bản',['Cơ sở','Nhu cầu tăng 20%','Giao hàng chậm','Ngân sách giảm 30%','Tùy chỉnh'])
        a,b,c=st.columns(3)
        budget_multiplier=b.number_input('Tỷ lệ ngân sách cơ sở',min_value=0.,max_value=3.,value=1.,step=.1,
            help='Cơ sở = 1,10 × nhu cầu R ngày trung bình năm trước × giá nhập. Tính theo ngày bắt đầu mô phỏng, không theo sidebar.')
        shock=c.number_input('Hệ số nhu cầu thực tế',.1,3.,1.,step=.1)
        config=policy_fields('sim_',show_budget=False)
        budget=default_budget(wide,pd.Timestamp(start),review=config.review)*budget_multiplier
        config=replace(config,budget=budget)
        a,b,c,d=st.columns(4)
        a.metric('Lead',f'{config.lead} ngày')
        b.metric('Review',f'{config.review} ngày')
        c.metric('Ngân sách / review',money(budget))
        d.metric('Hệ số dự báo',f'{config.demand_factor:.1f}×')
        st.caption(f'Ngân sách {money(budget)} / kỳ {config.review} ngày. Cấu hình phi ngân sách dùng chung với đề xuất sau khi bấm tính/chạy. Snapshot/PO đầu vào khác nên không hứa cùng kết quả.')
        run=st.button('Chạy so sánh hai chính sách',type='primary')
    actual=1.2 if scenario=='Nhu cầu tăng 20%' else shock if scenario=='Tùy chỉnh' else 1.
    effective=replace(config,lead=10 if scenario=='Giao hàng chậm' else config.lead,budget=budget*.7 if scenario=='Ngân sách giảm 30%' else budget)
    st.caption('Giao hàng chậm: lead=10 được biết trước khi lập đơn, KHÔNG mô phỏng chậm giao bất ngờ. Nhu cầu tăng là shock thực không báo trước; demand_factor chỉ điều chỉnh dự báo.')
    simsignature=json.dumps([str(start),days,scenario,actual,signature(effective,service.metadata,provider)])
    if run:
        try:
            config.validate();effective.validate();commit_policy(config,'sim_')
            with st.spinner('Đang chạy hai chính sách theo từng ngày…'):
                scores,history=compare(service,pd.Timestamp(start),int(days),effective,actual,scenario_provider=provider)
            st.session_state['simulation']=(simsignature,scores,history,asdict(effective),actual)
        except ValueError as e:st.error(str(e))
    if 'simulation' in st.session_state:
        saved_sig,scores,history,params,actual=st.session_state['simulation']
        sim_stale=saved_sig!=simsignature
        if sim_stale:st.warning('Tham số đã đổi. Chạy lại để cập nhật; bảng dưới vẫn là lần chạy trước.')
        if scores.calibration_version.str.contains('unavailable_or_ineligible').any():st.warning('Một số review không có residual hợp lệ; đã fallback legacy_margin. Xem review_configurations trong kết quả.')
        st.markdown('#### 2. Kết quả so sánh Fixed và DSS')
        a,b,c=st.columns(3);fixed,dss=scores.iloc[0],scores.iloc[1]
        a.metric('Đáp ứng Fixed',f'{100*fixed.fill_rate:.2f}%')
        b.metric('Đáp ứng DSS',f'{100*dss.fill_rate:.2f}%',f'{100*(dss.fill_rate-fixed.fill_rate):+.2f} điểm %')
        c.metric('Chi phí vận hành DSS',money(dss.operating_cost))
        a,b,c=st.columns(3)
        a.metric('Thiếu DSS',n(dss.lost_units),f'{n(dss.lost_units-fixed.lost_units)} so với Fixed',delta_color='inverse')
        b.metric('Tồn bình quân DSS',n(dss.avg_inventory),f'{n(dss.avg_inventory-fixed.avg_inventory)} so với Fixed',delta_color='off')
        c.metric('Tiền mua + phí DSS',money(dss.cash_outflow))
        show_table(scores)
        tabs=st.tabs(['Tồn kho theo ngày','Thiếu hàng tích lũy','Giả định lần chạy'])
        with tabs[0]:st.altair_chart(line_chart(history,'date:T','inventory:Q','policy:N'),use_container_width=True)
        with tabs[1]:
            h=history.copy();h['lost_cumulative']=h.groupby('policy').lost.cumsum()
            st.altair_chart(line_chart(h,'date:T','lost_cumulative:Q','policy:N'),use_container_width=True)
        with tabs[2]:st.json({**params,'actual_demand_factor':actual})
        st.download_button('Tải chỉ tiêu mô phỏng',csv_bytes(scores),'ket_qua_mo_phong.csv','text/csv',disabled=sim_stale)
        st.download_button('Tải diễn biến theo ngày',csv_bytes(history),'dien_bien_ton_kho.csv','text/csv',disabled=sim_stale)
    st.caption('Cú sốc nhu cầu chỉ tác động nhu cầu thực, không báo trước cho mô hình. Operating cost không gồm tiền mua; cash outflow = tiền mua + phí. Không có doanh thu/giá trị thu hồi nên không gọi là lợi nhuận. Mô phỏng cấp ngân sách mỗi review, không rollover; app cộng ledger trong snapshot. Engine trajectory-1 dùng chung với notebook 02; results/ và notebook 01 là lịch sử v2. DSS không được bảo đảm tốt hơn Fixed.')
