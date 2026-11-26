"""Derive report and replay evidence from actual runs, not expected outcomes."""
from pathlib import Path
import json,hashlib,time
from dataclasses import asdict
import numpy as np
import pandas as pd
from src.data import ROOT,load_sales,to_wide
from src.forecast import ForecastService
from src.policy import Settings,plan,default_budget
from src.provenance import capture,replay
from src.simulation import simulate
from run_study import verify_baseline,original
from baseline.original.src.simulation import simulate as original_simulate
from baseline.original.src.policy import Settings as OriginalSettings

def main():
    out=ROOT/'reports_trajectory';out.mkdir(exist_ok=True);r=ROOT/'results_trajectory'
    verify_baseline()
    scores=pd.concat([pd.read_csv(r/x) for x in ['development.csv','evaluation.csv','sensitivity_stress.csv']],ignore_index=True)
    assert np.allclose(scores.demand,scores.served_units+scores.lost_units)
    assert np.allclose(scores.operating_cost,scores.holding_cost+scores.ordering_cost+scores.shortage_cost)
    assert np.allclose(scores.cash_outflow,scores.purchase+scores.ordering_cost)
    assert (scores.max_review_spend<=scores.budget_per_review+.01).all()
    assert (scores.stock_balance_error.abs()<1e-7).all()
    assert (scores[['lost_units','end_inventory','pipeline','unused_budget']].to_numpy()>=-1e-6).all()
    checks=dict(cases=len(scores),demand_balance=True,stock_balance=True,budget=True,cost_components=True,cash_components=True,nonnegative=True,operational_db='not accessed')
    (out/'invariants.json').write_text(json.dumps(checks,indent=2),encoding='utf-8')
    dates=pd.date_range('2015-01-01','2017-12-31');wide=pd.DataFrame(20.,index=dates,columns=pd.MultiIndex.from_tuples([(1,1)]))
    inventory=pd.DataFrame([dict(store=1,item=1,on_hand=60)]);orders=pd.DataFrame([dict(store=1,item=1,qty=300,expected_at='2017-04-14',status='open')]);pred=np.full((30,1),20.)
    cfg=Settings(z=0,fee=0,budget=1e9,allocation='Phản thực tế');result,info=plan(wide,'2017-04-01',pred,np.zeros(1),inventory,orders,cfg)
    provenance=capture(wide,'2017-04-01',pred,np.zeros(1),inventory,orders,cfg,{'model_version':'synthetic-constant20-not-HGB'})
    reproduced,_=replay(provenance);pd.testing.assert_frame_equal(result,reproduced)
    (r/'example_inputs.json').write_text(json.dumps(provenance,ensure_ascii=False,indent=2),encoding='utf-8');result.to_csv(r/'example_decision.csv',index=False)
    trace=pd.DataFrame(dict(k=range(14),date=pd.date_range('2017-04-01',periods=14),demand=20,old_receipts=[0]*13+[300],new_receipts=[0]*7+[120]+[0]*6,end_before=info['projected_stock_before'][:14,0],end_after=info['projected_stock_after'][:14,0],lost_before=info['lost_before'][:14,0],lost_after=info['lost_after'][:14,0]))
    trace.to_csv(r/'example_daily_trace.csv',index=False)
    # Verify final source against locked-run numbers: replay support was added,
    # but ordinary planner calls have no catalog override. No retuning occurred.
    service=ForecastService.from_disk(to_wide(load_sales()));b=default_budget(service.wide,'2017-07-01')*.7
    evaluation=pd.read_csv(r/'evaluation.csv');agreement=[]
    keys=['fill_rate','lost_units','served_units','end_inventory','pipeline','purchase','ordering_cost','holding_cost','shortage_cost','operating_cost','cash_outflow','stock_balance_error']
    for variant,mode in [('V1_path','Cân đối'),('V2_counterfactual','Phản thực tế')]:
        actual,_=simulate(service,'2017-07-01',30,Settings(budget=b,allocation=mode))
        saved=evaluation[(evaluation.start=='2017-07-01')&(evaluation.budget_factor==.7)&(evaluation.variant==variant)].iloc[0]
        for key in keys:assert np.isclose(actual[key],saved[key],rtol=1e-12,atol=1e-6),(variant,key)
        agreement.append(dict(variant=variant,metrics=len(keys),match=True))
    original_cfg=OriginalSettings(budget=b,allocation='Cân đối')
    actual,_=original_simulate(service,'2017-07-01',30,original_cfg)
    saved=evaluation[(evaluation.start=='2017-07-01')&(evaluation.budget_factor==.7)&(evaluation.variant=='V0_original')].iloc[0]
    for key in ['fill_rate','lost_units','end_inventory','pipeline','purchase','ordering_cost','holding_cost','shortage_cost','operating_cost']:assert np.isclose(actual[key],saved[key],rtol=1e-12,atol=1e-6),key
    agreement.append(dict(variant='V0 original frozen simulator',metrics=9,match=True))
    fixed,_=simulate(service,'2017-07-01',30,Settings(budget=b),policy='Fixed')
    frozen_fixed,_=original_simulate(service,'2017-07-01',30,original_cfg,policy='Fixed')
    saved=evaluation[(evaluation.start=='2017-07-01')&(evaluation.budget_factor==.7)&(evaluation.variant=='Fixed')].iloc[0]
    for key in ['fill_rate','lost_units','end_inventory','pipeline','purchase','ordering_cost','holding_cost','shortage_cost','operating_cost']:
        assert np.isclose(fixed[key],saved[key],rtol=1e-12,atol=1e-6),('Fixed CSV',key)
        assert np.isclose(fixed[key],frozen_fixed[key],rtol=1e-12,atol=1e-6),('Fixed frozen',key)
    agreement.append(dict(variant='Fixed app/runner/frozen simulator',metrics=9,match=True))
    locked=json.loads((r/'locked_protocol.json').read_text(encoding='utf-8'))
    delta={name:dict(locked=h,current=hashlib.sha256((ROOT/name).read_bytes()).hexdigest()) for name,h in locked['source_hashes'].items() if hashlib.sha256((ROOT/name).read_bytes()).hexdigest()!=h}
    (out/'source_alignment.json').write_text(json.dumps(dict(post_lock_changes=delta,reason='policy.py: optional persisted catalog replay/validation; default path unchanged. provenance.py added. simulation.py: restore Fixed legacy pre-lead risk independently of DSS planner, matching locked-study and frozen-simulator outputs. No retuning need/allocation/calibration after evaluation.',reexecuted_cases=agreement),indent=2),encoding='utf-8')
    residual=np.load(r/'residual_paths.npz')['residual'];sigma=service.sigma;diagnostics=[]
    for horizon in [7,14,17,30]:
        cumulative=residual[:,:horizon].sum(1);emp=cumulative.std(0,ddof=1)
        diagnostics.append(dict(horizon=horizon,bias_mean=float(cumulative.mean()),empirical_sd_mean=float(emp.mean()),legacy_sqrt_sd_mean=float((sigma*np.sqrt(horizon)).mean()),ratio_sd_mean=float(np.mean(emp/np.maximum(sigma*np.sqrt(horizon),1e-9))),origins=len(residual),warning='overlapping Q1 origins; exploratory, not coverage evidence'))
    pd.DataFrame(diagnostics).to_csv(r/'sigma_diagnostics.csv',index=False)
    correlations=[]
    for lag in [1,2,7]:
        # Each day-position correlation across origin-pair observations; dependence remains.
        x=residual[:,:30-lag].reshape(-1);y=residual[:,lag:].reshape(-1)
        correlations.append(dict(lag=lag,correlation=float(np.corrcoef(x,y)[0,1]),warning='pooled overlapping observations, descriptive only'))
    (r/'residual_correlations.json').write_text(json.dumps(correlations,indent=2),encoding='utf-8')
    totals=evaluation.groupby('variant')[['operating_cost','lost_units','purchase','ordering_cost','cash_outflow']].sum()
    table='| Variant | Operating cost VND | Lost units | Purchase VND | Order fees VND | Cash VND |\n|---|---:|---:|---:|---:|---:|\n'
    for name,row in totals.iterrows():table+='| '+name+' | '+' | '.join(f'{v:,.0f}' for v in row)+' |\n'
    gap=pd.read_csv(r/'exhaustive_reference.csv');selection=json.loads((r/'development_selection.json').read_text(encoding='utf-8'));performance=json.loads((r/'performance.json').read_text())
    qa=json.loads((out/'latest_tests.json').read_text());browser=json.loads((out/'browser/result.json').read_text()) if (out/'browser/result.json').exists() else dict(exit_code='not completed')
    text=f'''# Báo cáo triển khai quyết định theo quỹ đạo

## Kết luận

Đã sửa ngữ nghĩa lost sales theo lịch nhận và bổ sung kiểm chứng phản thực tế.
Không có bằng chứng hiệu quả tổng quát tốt hơn bản gốc. V1 và V2 đều có
operating cost cao hơn V0 ở cả 8 trường hợp evaluation cơ sở. Giữ Cân đối
trong hai ứng viên mới theo development đã khóa; không chọn Phản thực tế.
Sửa tính đúng need không đồng nghĩa thắng mục tiêu mô phỏng có sai số.

## Công thức và phạm vi

Cũ: max(0,ceil(D_H+SS_H-on_hand-open_PO_in_H)). Mới: service_need là ceil
tổng lost baseline sau ETA, tương đương prefix thiếu lớn nhất sau ETA. Không
bù lost trước ETA. Kernel nhận trước nhu cầu, tồn không âm, không backlog.
need gồm service_need và phần safety yêu cầu nếu bật; không có b/lambda.
Objective allocator: expected lost penalty + daily holding + một opening fee.
Purchase là ràng buộc cash; không phải lợi nhuận. Xem METHOD_TRAJECTORY.md.

## Ví dụ truy nguyên

example_inputs.json lưu toàn input; example_daily_trace.csv lưu từng ngày;
example_decision.csv lưu output. Tồn 60, demand 20/ngày, L=R=7, PO cũ 300 về
k=13, sigma/z/fee=0. Giá 11.000, capacity 280, budget 1 tỷ. Service_need=120,
safety=0, requested=quantity=120, purchase=1.320.000. Lost trước ETA=80;
lost sau ETA giảm từ 120 xuống 0, tổng từ 200 xuống 80, tồn cuối cả hai=280.
Replay từ input lưu tái tạo DataFrame chính xác. Đây là ca tổng hợp số học,
không giả danh tồn thực hay số liệu HGB.

## Thực nghiệm thật

20 development, 40 evaluation, 20 sensitivity/stress; HGB120 không fit lại.
Q1 calibration, Q2 development, Q3–Q4 retrospective; 2017 đã được xem, không
blind. Selection khóa trước evaluation: {selection['selected_variant']}.
Development cost V1={selection['development_costs']['V1_path']:,.0f},
V2={selection['development_costs']['V2_counterfactual']:,.0f} VND.

Tổng dưới đây cộng 8 cửa sổ/kịch bản, không phải một chuỗi vận hành liên tục.

{table}

Các metric chi tiết fill rate, served, stockouts, average/end inventory,
pipeline/value, pre-first-ETA lost, purchase/fees/holding/penalty, budget,
cash và wall time nằm trong CSV. V1/V2 không có buffer trong ablation danh
định; V0 giữ sigma legacy. Đây là khác biệt cố ý, không quy toàn chênh lệch
cho allocator. Không retune theo kết quả cuối.

## Độ đúng và hiệu năng

40 bài vét cạn: {(gap.gap>1e-7).sum()} bài có gap dương;
max gap={gap.gap.max():.9f}, mean gap={gap.gap.mean():.9f} VND trong bài giá
nhỏ. Không ngoại suy gap này sang 500 cặp. Heuristic không tối ưu toàn cục.
500 cặp, một kịch bản, một quyết định: {performance['nominal_decision_seconds']:.3f}s
trên môi trường đã ghi. Không coi là benchmark nhiều máy/p95.
Các bất biến số học đạt trên {len(scores)} dòng mô phỏng; simulator assert
bảo toàn theo từng cặp. Nghiệm cost curve khớp daily kernel trong tests.
Final-source V1/V2 chạy lại 12 metric; simulator V0 đóng băng chạy lại 9
metric, đều khớp evaluation. Thêm replay catalog sau lock không đổi numeric
decision; Fixed trong app được đưa về đúng priority legacy như runner đã khóa,
đối chiếu thêm 9 metric với simulator gốc. source_alignment.json ghi hash và
phạm vi kiểm tra, không giả định hash source còn y nguyên sau tích hợp.

## Hiệu chỉnh chưa đủ bằng chứng

Artifact 9 origin tuần nhưng chỉ 2 origin 30 ngày không chồng lấn. Không đạt
ngưỡng 12 đã định; V3 không chạy/promote. Sigma diagnostics/correlation/bias
chỉ mô tả, không xác nhận IID hoặc mức phục vụ. Fallback legacy có nhãn,
không được coi là hiệu chỉnh mới. Safety_increment chỉ có giá trị khi làm
giảm objective trên cùng kịch bản; không phải tồn đích hay lượng đã cấp.

## QA và lệnh

python -B run_qa.py: {qa['tests']} tests, failures={qa['failures']},
errors={qa['errors']}, skipped={qa['skipped']}, exit={qa['exit_code']}.
Lệnh/môi trường/log chi tiết trong latest_tests.json và log được tham chiếu.
python -B execute_notebook.py: notebook 02 có output thật, kiểm tra lại 12
metric trên một lần chạy 30 ngày. python -B tests/browser_smoke.py:
exit={browser['exit_code']}; browser thực riêng, DB tạm rõ ràng. Lần đầu
Playwright thiếu browser revision mặc định; dùng Chromium 1248 đã cài, không
cài/nâng cấp. Không gọi AppTest là browser-render. Failed intermediate QA
logs giữ riêng, không đổi thành PASS.

## Giới hạn và phần chưa hoàn thành

Chưa có calibration đủ tin cậy, chưa kiểm chứng service level, chưa dữ liệu
giá/penalty/capacity/tồn thực. Concurrency chỉ kiểm tra hai luồng SQLite,
không chứng nhận tải phân tán. Không nối dài mô phỏng, không terminal credit;
purchase bao gồm đơn chưa về cuối kỳ, xem pipeline riêng. Ngân sách mỗi
review không rollover; app ledger trong snapshot khác cơ chế đó.

Word trajectory chưa tạo/render: thiếu dependency loader/runtime và marker
đóng gói theo skill documents. Report_G12.docx giữ nguyên là lịch sử, không
đại diện bản mới. Không dùng Word người dùng đang mở. Báo cáo này và notebook
là tài liệu mới có số thật. Không tuyên bố hoàn tất toàn bộ yêu cầu Word.

## File và đối chứng

Mã chính: src/inventory.py, policy.py, allocation.py, uncertainty.py,
provenance.py, storage.py, simulation.py; app và runner/test cập nhật tương
ứng. Baseline nguyên trạng/hash/môi trường ở baseline/original; data/model
được đối chiếu hash không thay đổi. Không đọc/ghi DB vận hành để làm fixture.
Manifest chỉ phục vụ toàn vẹn, không thay bằng chứng tính đúng/hiệu quả.
'''
    (out/'REPORT_TRAJECTORY.md').write_text(text,encoding='utf-8')
    print(json.dumps(dict(invariants=checks,alignment=agreement,report='reports_trajectory/REPORT_TRAJECTORY.md'),ensure_ascii=False))

if __name__=='__main__':main()
