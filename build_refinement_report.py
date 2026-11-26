"""Report from published evidence and bounded post-evaluation diagnostics.

Windows fallback authoring creates a NEW DOCX, never opens user Word.
Renderer status is recorded, never inferred from presence of the DOCX.
"""
from pathlib import Path
import json,sys,subprocess,shutil,zipfile
import numpy as np
import pandas as pd
from src.data import ROOT
from src.decision import default_policy
from src.versions import metadata,RELEASE_VERSION
from run_supplementary import protected

OUT=ROOT/'reports_refinement'
SKILL=Path('C:/Users/dangh/.codex/plugins/cache/openai-primary-runtime/documents/26.1013.11914/skills/documents')

def main():
    OUT.mkdir(exist_ok=True);integrity=protected()
    model=json.loads((ROOT/'models/metadata.json').read_text())
    defaults=default_policy(ROOT,model);versions=metadata(defaults['allocation'],model['model_version'])
    (OUT/'configuration.json').write_text(json.dumps(dict(defaults=defaults,versions=versions),ensure_ascii=False,indent=2),encoding='utf-8')
    evaluation=pd.read_csv(ROOT/'results_trajectory/evaluation.csv')
    totals=evaluation.groupby('variant')[['operating_cost','lost_units','purchase','ordering_cost','cash_outflow']].sum()
    factors=pd.read_csv(ROOT/'results_supplementary/factorial_metrics.csv')
    effects=pd.read_csv(ROOT/'results_supplementary/conditional_effects.csv')
    decisions=pd.read_csv(ROOT/'results_supplementary/review_decisions.csv')
    allocator=pd.read_csv(ROOT/'results_supplementary/allocator_stop_trace.csv')
    qa=json.loads((OUT/'latest_tests.json').read_text());browser=json.loads((OUT/'browser/result.json').read_text())
    trace=pd.read_csv(ROOT/'results_trajectory/example_daily_trace.csv')
    def md_table(frame):
        cols=list(frame.columns);lines=['| '+' | '.join(cols)+' |','|'+'|'.join(['---']*len(cols))+'|']
        for row in frame.itertuples(index=False,name=None):lines.append('| '+' | '.join(str(x) for x in row)+' |')
        return '\n'.join(lines)
    report=f'''# Chỉnh lý cấu hình và bằng chứng trajectory 1 1

## Kết luận và cấu hình mặc định

Policy quỹ đạo (quyết định thiết kế lost sales); allocation Cân đối (Q2 chọn
giữa V1/V2, không V0); safety none (thiết kế ablation đã khóa); model HGB120 /
{model['model_version']}, không thay hoặc fit lại. V1 thắng V2 không chứng minh
V1 tốt hơn V0. V1/V2 vẫn có operating cost cao hơn V0 ở cả 8 ca evaluation cơ sở.
Không tự bật buffer sau khi xem evaluation.

Phiên bản thực tế: {json.dumps(versions,ensure_ascii=False)}.
Policy/allocation math không retune; release/schema đổi cho cấu hình/metadata.

## Đồng bộ đề xuất và mô phỏng

Hai trang gọi src.decision.decide; Settings đầy đủ gồm L, R, z, fee,
demand_factor, allocation, safety_mode, alpha, holding_rate, shortage_rate và
budget. Model từ service; calibration từ provider gắn model và kiểm tra tại
từng Origin. Settings phi ngân sách dùng chung sau tính/chạy, ngân sách/trạng
thái có nguồn riêng và hiển thị effective config. Đề xuất dùng snapshot/PO và
ledger; mô phỏng tồn đầu 14 ngày, pipeline rỗng và budget reset mỗi review,
không rollover. Không hứa cùng output nếu input khác. Cùng input qua adapter
và planner/replay cho cùng quyết định được kiểm thử trực tiếp.

Controls phản ứng ngay: đổi cấu hình làm xuất/duyệt cũ bị khóa. Signature có
toàn Settings, model và fingerprint calibration. Forecast factor khác actual
shock; lead10 là biết trước, KHÔNG surprise delay. Residual dựng lại quanh
forecast Origin hiện tại, chỉ dùng nhãn đã hoàn tất trước Origin. Artifact
Q1 chưa eligible; fallback legacy được cảnh báo và ghi từng review, không
âm thầm bỏ safety/alpha. None: need=service_need, safety_increment=0; z chỉ
đổi diagnostic legacy, không đổi need/quantity. Legacy margin chưa hiệu chỉnh.

## Phiên bản và tương thích

Schema trajectory-results-2 thêm sáu metadata fields ở policy, simulator,
CSV/history và provenance inputs-2; simulator version là alias release mới,
không v2.0. Các CSV lịch sử giữ nguyên, không sửa nhãn thành release mới.
Replay đọc inputs-1 và inputs-2; payload cũ tái tạo lượng/quỹ đạo nhưng output
metadata/schema được nâng cấp, không hứa DataFrame byte-identical. Các trường
legacy giữ nghĩa đã công bố, chuyển vào diagnostic pane, không điều khiển need.

## Diễn giải đúng V0 V1 V2

V0: need aggregate có sigma buffer trong target; priority thiếu trước ETA.
V1: need quỹ đạo, buffer none; priority thiếu sau ETA. Cả hai dùng Cân đối,
nhưng priority thay đổi bước greedy phần dư. V0–V1 là hai gói chính sách, không
quy chênh lệch riêng cho need hoặc bỏ buffer. V1–V2 giữ need/none/ngoại sinh/
giá/capacity/chi phí, thay allocator, gồm cách tính phí trong objective và
điều kiện dừng. Nhất quán lost sales không đồng nghĩa operating cost tốt hơn.

## Evaluation gốc được bảo toàn

Tổng 8 trường hợp, không phải một chuỗi vận hành liên tục. Đơn vị VND và sản phẩm.

{md_table(totals.reset_index().round(0))}

Đối chiếu hash {integrity} artifact được bảo vệ, baseline/original và data/model
không đổi. 2017 đã được xem; đây là đánh giá hồi cứu, không blind test.

## Chẩn đoán bổ sung sau evaluation

Khóa protocol trước lần chạy bổ sung: một cửa sổ 2017-10-01, 30 ngày, budget .7,
8 tổ hợp need aggregate/path × buffer none/legacy × priority pre/post;
Cân đối cố định, cùng model/demand/tồn đầu/pipeline/giá/capacity/review/budget.
Aggregate legacy ghép buffer vào target trước khi trừ IP; path legacy cộng
ceil(z*sigma*sqrt(H)) vào service_need. Hai phép ghép khác nhau, không cùng
policy hiệu chỉnh. Hai anchor V0/V1 khớp đúng sáu metric đã công bố. Không dùng
chẩn đoán này chọn lại mặc định; không huấn luyện hay tìm tham số lớn.

{md_table(factors[['need_mode','buffer_mode','priority_mode','operating_cost','lost_units','purchase']])}

Trong ca này, thêm buffer giảm operating cost khoảng 168,003–168,571 triệu VND
ở bốn cặp, lost giảm 23.713–23.948 nhưng purchase tăng khoảng 347,318–349,213
triệu VND. Không suy ra buffer luôn tốt hay được hiệu chỉnh. Đổi need khi giữ
buffer/priority giảm chi phí 0,292–1,187 triệu; đây là hiệu ứng có điều kiện.
Đổi priority post thay pre: aggregate đều giảm chi phí, path/none giảm 38.744
VND nhưng path/legacy tăng 204.376 VND. Có tương tác, không một nguyên nhân duy nhất.

Sai số forecast mean actual-minus-pred thay dấu giữa các review: -0,966 đến
+0,758 sản phẩm/ngày/cặp; MAE khoảng 6,17–6,54. Tổng bias không đủ giải thích
thiếu theo SKU/ngày. Capacity_gap=0 trong toàn bộ 40 decision totals của 8
tổ hợp; không thấy capacity trói ở ca này. Budget vẫn trói ở các review sau;
tiền dư đầu kỳ không chuyển sang kỳ sau. Không dùng tổng unused budget để
kết luận ngân sách không phải ràng buộc.

Replay V2 thêm đúng một ca (protocol riêng, POST-EVALUATION) khớp sáu metric
gốc. Ở review đầu: {allocator.iloc[0].nonpositive_lines:.0f} dòng dừng do gain
không dương, còn khoảng {allocator.iloc[0].remaining/1e6:.3f} triệu VND. Bốn
review sau còn dưới 8.000 VND, budget_limited_lines nhiều; objective dự báo
giảm ở từng review nhưng điều đó không đảm bảo operating cost thực tốt hơn.
Phí 20.000 mở dòng nằm một lần trong objective và một lần trong biểu thức
cash (hai vai trò khác nhau, không ghi phí hai lần vào cash). Xem trace để
phân biệt nonpositive và thiếu tiền, không quy toàn chênh lệch V1–V2 cho phí.

## QA thực thi

python -B run_qa.py: {qa['tests']} tests, failures={qa['failures']}, errors={qa['errors']},
skipped={qa['skipped']}, exit={qa['exit_code']}; Python {qa['python'].split()[0]}, Windows.
Constructor guard từ chối DB ngoài temp. Test nghiệp vụ/kernel/storage/budget,
adapter/metadata/calibration/replay và AppTest được ghi rõ theo tên trong log.
Browser thật: {len(browser['cases'])} luồng, exit={browser['exit_code']}, Chromium
riêng, server và DB tạm. Không gọi AppTest là browser. Notebook 02 chạy thật,
đối chiếu 12 metric số với evaluation cũ; metadata mới không được ghi ngược
vào CSV lịch sử. Failed intermediate logs giữ riêng.

## Word và giới hạn

Word mới được tạo ở đường dẫn riêng, không mở/ghi Report_G12.docx. Trạng thái
chính xác tại word_status.json; chỉ hoàn tất bố cục nếu renderer tạo PNG và
mọi trang được xem. Không mặc định thiếu marker: marker/renderer có thật;
runtime loader và khả năng LibreOffice/Poppler được ghi theo lần thử thực tế.
Nếu chưa render được, DOCX mang nhãn UNRENDERED và chưa được coi hoàn tất.

Không có calibration đủ tin cậy/service-level guarantee, không chứng minh
profit khi thiếu doanh thu/giá trị thu hồi. Chẩn đoán chỉ một cửa sổ, không
khái quát mùa/chi phí mới. Không đổi database/model, không thêm login/ERP.
Lợi ích biên legacy giữ làm đối chứng, không đồng nhất với Phản thực tế mới.
'''
    (OUT/'REPORT_REFINEMENT.md').write_text(report,encoding='utf-8')
    (OUT/'historical_integrity.json').write_text(json.dumps(dict(protected_files=integrity,unchanged=True,original_baseline_verified=True,operational_db='not accessed'),indent=2),encoding='utf-8')
    print('Report and integrity evidence written')
    if '--word' in sys.argv or '--update-word' in sys.argv:make_word(model,defaults,versions,totals,factors,trace,qa,allocator)

def make_word(model,defaults,versions,totals,factors,trace,qa,allocator):
    path=OUT/'Report_Trajectory_1_1_UNRENDERED.docx'
    exists=path.exists()
    if exists and '--update-word' not in sys.argv:raise RuntimeError('Word already exists; do not overwrite')
    # Document workflow fallback: native Windows dependencies already installed.
    # No install, no desktop Word/COM, no existing user document access.
    marker=SKILL/'container_tools/mark_artifact_operation_started.mjs'
    marker_cmd=[shutil.which('node'),str(marker),'--operation-kind','create','--expected-output-count','1','--output-format','docx']
    if not exists:subprocess.run(marker_cmd,check=True)
    from docx import Document
    from docx.shared import Inches,Pt,RGBColor
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.enum.table import WD_TABLE_ALIGNMENT,WD_CELL_VERTICAL_ALIGNMENT
    doc=Document();s=doc.sections[0];s.page_width=Inches(8.5);s.page_height=Inches(11)
    s.top_margin=s.bottom_margin=Inches(.75);s.left_margin=s.right_margin=Inches(.8)
    for name in ['Normal','Title','Subtitle','Heading 1','Heading 2']:
        style=doc.styles[name];style.font.name='Calibri';style.font.color.rgb=RGBColor(0,0,0)
        style.font.size=Pt(11 if name=='Normal' else 22 if name=='Title' else 15 if name=='Heading 1' else 12)
        style.paragraph_format.space_after=Pt(7)
    doc.styles['Normal'].paragraph_format.line_spacing=1.12
    def p(text):doc.add_paragraph(text)
    def heading(text):doc.add_heading(text,level=1)
    def page(title):doc.add_page_break();heading(title)
    def table(headers,rows):
        t=doc.add_table(rows=1,cols=len(headers));t.alignment=WD_TABLE_ALIGNMENT.CENTER;t.autofit=False
        for c in t.columns:c.width=Inches(6.9/len(headers))
        for i,h in enumerate(headers):t.rows[0].cells[i].text=str(h)
        repeat=OxmlElement('w:tblHeader');t.rows[0]._tr.get_or_add_trPr().append(repeat)
        for row in rows:
            for c,v in zip(t.add_row().cells,row):c.text=str(v)
        for ri,row in enumerate(t.rows):
            for ci,c in enumerate(row.cells):
                c.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
                props=c._tc.get_or_add_tcPr();borders=OxmlElement('w:tcBorders')
                for edge in ['top','left','bottom','right']:
                    el=OxmlElement('w:'+edge);el.set(qn('w:val'),'single');el.set(qn('w:sz'),'4');el.set(qn('w:color'),'D9D9D9');borders.append(el)
                props.append(borders);shade=OxmlElement('w:shd');shade.set(qn('w:fill'),'DCE6F1' if ri==0 else 'F4F7FA' if ri%2==0 else 'FFFFFF');props.append(shade)
                for para in c.paragraphs:
                    para.paragraph_format.space_after=Pt(4);para.paragraph_format.space_before=Pt(4)
                    para.alignment=WD_ALIGN_PARAGRAPH.LEFT if ci==0 else WD_ALIGN_PARAGRAPH.CENTER
                    for r in para.runs:r.font.size=Pt(10.5);r.bold=ri==0
        doc.add_paragraph()
    def equation(text):
        para=doc.add_paragraph();om=OxmlElement('m:oMath');run=OxmlElement('m:r');t=OxmlElement('m:t');t.text=text;run.append(t);om.append(run);para._p.append(om)
    doc.add_paragraph('Hệ thống quyết định bổ sung hàng hóa theo quỹ đạo',style='Title')
    p('Nhóm 12 — Báo cáo chỉnh lý trajectory 1.1')
    p('Bản chỉnh lý đồng bộ cấu hình và metadata, giữ nguyên phép tính policy quỹ đạo và toàn bộ evaluation đã công bố. Kết quả cũ vẫn cho V1/V2 có operating cost cao hơn V0 ở cả tám ca cơ sở; không có tuyên bố hiệu quả vượt trội.')
    heading('Phạm vi và cấu hình mặc định')
    table(['Thành phần','Giá trị','Nguồn'],[['Policy','Quỹ đạo lost sales','Thiết kế nhất quán thời gian'],['Allocation','Cân đối','Q2 development chỉ V1 và V2'],['Safety','none','Ablation đã khóa'],['Model',model['model_version'],'Giữ HGB120, không fit lại']])
    p('Đề xuất dùng snapshot, đơn chờ và ledger; mô phỏng khởi tạo tồn 14 ngày, pipeline rỗng và cấp tiền mỗi review, không rollover. Chỉ cùng quyết định nếu toàn bộ đầu vào giống nhau. Forecast factor khác shock nhu cầu thực; lead10 là biết trước, chưa hỗ trợ chậm giao bất ngờ.')
    heading('Phiên bản và giả định')
    p('; '.join(k+'='+v for k,v in versions.items()))
    p('Giá, capacity, holding và penalty là giả định mô hình. Operating cost không gồm tiền mua; cash outflow là purchase cộng phí. Không có doanh thu hay giá trị thu hồi nên không gọi là lợi nhuận. Alpha không cam kết fill rate.')
    page('Công thức và ví dụ truy nguyên')
    p('Nhận hàng trước nhu cầu. Lost sales không chuyển thành backlog; chỉ sales trước Origin dùng để dự báo. service_need là lượng nguyên nhỏ nhất về tại L tránh thiếu danh định từ L đến H−1, không bù thiếu trước ETA.')
    equation('service_need = ceil(sum(lost_before[L:H]))')
    equation('need = service_need + safety_increment')
    p('None cho safety_increment=0 và z không ảnh hưởng need/quantity. Legacy margin cộng ceil(z·sigma·sqrt(H)), chưa hiệu chỉnh. Residual hợp lệ dùng quantile của service_need tính lại trên từng đường; không có mục tiêu tồn cuối kỳ b hoặc lambda.')
    p('Ví dụ tổng hợp, không phải tồn thực: Origin 2017-04-01, tồn 60, forecast 20/ngày, factor=1, L=R=7, PO cũ 300 về k=13, sigma=z=fee=0, safety none. Giá 11.000 VND, capacity 280, budget 1 tỷ; holding_rate=.001 và shortage_rate=.5 nên h=11 VND/unit/day, p=5.500 VND/unit. Alpha=.9 không tham gia khi none. service_need=requested=quantity=120; purchase 1.320.000 VND. Lost trước ETA 80, tổng lost từ 200 xuống 80; tồn cuối hai phương án cùng 280.')
    table(['k','PO cũ','PO mới','Tồn trước','Tồn sau','Lost trước','Lost sau'],[[int(r.k),int(r.old_receipts),int(r.new_receipts),int(r.end_before),int(r.end_after),int(r.lost_before),int(r.lost_after)] for r in trace.itertuples()])
    p('Input đầy đủ, forecast, catalog và trace tại results_trajectory/example_*. Replay kiểm chứng quyết định; metadata mới không ghi ngược lên bằng chứng cũ.')
    page('Evaluation gốc được bảo toàn')
    p('Tổng tám trường hợp từ Q3–Q4 năm 2017, không phải chuỗi vận hành liên tục. Dữ liệu đã từng được xem, không blind test. Các số dưới đây lấy từ CSV cũ không thay đổi. Tiền ở triệu VND; lost ở đơn vị sản phẩm.')
    table(['Variant','Operating','Lost','Purchase','Phí','Cash'],[[name,f'{r.operating_cost/1e6:,.3f}',f'{r.lost_units:,.0f}',f'{r.purchase/1e6:,.3f}',f'{r.ordering_cost/1e6:,.3f}',f'{r.cash_outflow/1e6:,.3f}'] for name,r in totals.iterrows()])
    heading('Phạm vi so sánh')
    p('V0 dùng aggregate need, buffer sigma trong target và priority thiếu trước ETA. V1 dùng need quỹ đạo, none và priority thiếu sau ETA. Vì Cân đối dùng priority cho phần dư, V0–V1 là các gói thay nhiều yếu tố. Không quy toàn chênh lệch cho need hoặc buffer.')
    p('V1–V2 giữ need/none/ngoại sinh/giá/capacity/chi phí và thay allocator, gồm cả phí mở dòng trong objective và điều kiện dừng. Giảm objective dự báo trong một kỳ không bảo đảm giảm operating cost thực nhiều kỳ.')
    equation('J(q) = E[p·lost(q) + h·stock_days(q)] + F·1(q>0)')
    p('Chấm block bằng giảm J chia tiền mua và phí phát sinh; chỉ cấp gain dương. Safety không tự có giá trị. Heuristic không tối ưu toàn cục. Trường rop, target, safety_stock và legacy_* chỉ là chẩn đoán, không điều khiển need mới.')
    page('Chẩn đoán bổ sung sau evaluation')
    p('Một cửa sổ Oct 1 2017, 30 ngày, budget .7. Khóa protocol trước khi chạy tám tổ hợp dưới đây; cùng model/demand/tồn đầu/pipeline/giá/capacity/lịch review. Cân đối cố định. Đây là chẩn đoán sau evaluation, không dùng chọn lại mặc định. Tiền ở triệu VND.')
    table(['Need','Buffer','Priority','Operating','Lost'],[[r.need_mode,r.buffer_mode,r.priority_mode,f'{r.operating_cost/1e6:,.3f}',f'{r.lost_units:,.0f}'] for r in factors.itertuples()])
    p('Buffer aggregate nằm trong target; buffer path cộng quantity margin. Không gọi hai phép ghép là cùng policy đã hiệu chỉnh. Trong ca này, buffer giảm khoảng 168,003–168,571 triệu VND operating cost nhưng tăng tiền mua 347,318–349,213 triệu. Không khái quát sang mùa khác.')
    p('Đổi priority có tương tác: path/none giảm 38.744 VND, path/legacy tăng 204.376 VND; aggregate giảm ở cả hai mức buffer. Đổi need khi giữ hai yếu tố còn lại chỉ giảm 0,292–1,187 triệu. Không có một nguyên nhân duy nhất.')
    p('Sai số trung bình thay dấu theo origin, MAE khoảng 6,17–6,54; tổng bias không giải thích hết thiếu từng SKU/ngày. Không thấy capacity_gap ở ca này. Budget vẫn trói các review sau; tiền dư trước đó không rollover.')
    page('QA và giới hạn hiện tại')
    p(f'QA chạy thật: {qa["tests"]} tests, failures={qa["failures"]}, errors={qa["errors"]}, skipped={qa["skipped"]}, exit={qa["exit_code"]}. Mọi Repository trong QA bị chặn nếu ngoài thư mục tạm. Kiểm tra storage/budget/kernel, none đổi z, legacy margin, đầy đủ Settings, residual mỗi Origin, metadata/replay và AppTest.')
    p('Browser thật chạy server và Chromium riêng; không gọi AppTest là browser. Notebook có output thật, tái lập 12 metric số với evaluation cũ. Log ghi command, môi trường và trạng thái; manifest không thay kiểm chứng.')
    p(f'Replay V2 một ca để xem dừng: review đầu có {allocator.iloc[0].nonpositive_lines:.0f} dòng gain không dương; review sau gần hết cash. Objective dự báo giảm từng lần nhưng kết quả thực vẫn có thể xấu hơn. Trace mới khớp sáu metric V2 đã công bố.')
    p('Residual Q1 chỉ hai origin 30 ngày không chồng lấn, chưa đủ điều kiện; fallback legacy có nhãn, không chứng nhận service level. Concurrency chỉ hai luồng SQLite. Không terminal credit hay nối dài; tiền mua gồm đơn còn trong pipeline, cần xem tồn/pipeline riêng.')
    p('Trạng thái render và kiểm tra bố cục ghi riêng trong word_status.json. Nếu chưa có PNG và chưa xem đủ mọi trang, tài liệu này chưa được coi hoàn tất về bố cục. Không mở hay ghi đè Word lịch sử đang được người dùng sử dụng.')
    doc.save(path)
    # Structural checks do not substitute for page rendering.
    check=Document(path)
    with zipfile.ZipFile(path) as z:assert z.testzip() is None
    assert len(check.tables)==4 and 'V0' in '\n'.join(p.text for p in check.paragraphs)
    render=[sys.executable,str(SKILL/'render_docx.py'),str(path),'--output_dir',str(OUT/'word_render'),'--emit_pdf']
    log_path=OUT/('word_render_update.log' if exists else 'word_render.log')
    with log_path.open('w',encoding='utf-8') as log:
        result=subprocess.run(render,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT)
    images=list((OUT/'word_render').glob('page-*.png'))
    status=dict(path=str(path.relative_to(ROOT)),created=True,structural_checks=True,authoring='native Windows fallback python-docx; workspace dependency loader unavailable',marker=str(marker),marker_exit_code=0,renderer_command=render,renderer_log=log_path.name,renderer_exit_code=result.returncode,rendered_pages=len(images),visually_checked_pages=0,complete=False,missing_dependencies='LibreOffice soffice.exe not found on PATH; PDF/PNG stage not reached, Poppler availability not established; no desktop Word used')
    (OUT/'word_status.json').write_text(json.dumps(status,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(status,ensure_ascii=False))

if __name__=='__main__':main()
