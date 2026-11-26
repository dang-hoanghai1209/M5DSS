"""Build the final Vietnamese report from measured CSV results and UI captures.
Requires python-docx, pandas and Pillow. Run from the project folder.
"""
from pathlib import Path
import json,re
import pandas as pd
from docx import Document
from docx.shared import Inches,Pt,RGBColor
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT,WD_CELL_VERTICAL_ALIGNMENT
from src.data import ROOT,load_sales

out=ROOT/'results';summary=json.loads((out/'summary_v2.json').read_text(encoding='utf-8'))
protocol=summary['protocol'];selected=protocol['selected_allocation']
fm=pd.read_csv(out/'forecast_metrics.csv');sim=pd.read_csv(out/'simulation_metrics_v2.csv')
dev=pd.read_csv(out/'development_metrics.csv');chosen=pd.read_csv(out/'selected_comparison.csv')
sens=pd.read_csv(out/'sensitivity.csv');example=pd.read_csv(out/'decision_example.csv').iloc[0]
old=json.loads((ROOT/'legacy/progress_I/results/summary.json').read_text())
data=load_sales();doc=Document();sec=doc.sections[0]
sec.page_height=Inches(11.69);sec.page_width=Inches(8.27)
sec.top_margin=sec.bottom_margin=Inches(.7);sec.left_margin=Inches(.82);sec.right_margin=Inches(.7)
for name in ['Normal','Title','Subtitle','Heading 1','Heading 2','Heading 3']:
 st=doc.styles[name];st.font.name='Times New Roman';st.font.color.rgb=RGBColor(0,0,0)
 st._element.rPr.rFonts.set(qn('w:eastAsia'),'Times New Roman')
doc.styles['Normal'].font.size=Pt(11)
doc.styles['Normal'].paragraph_format.line_spacing=1.12
doc.styles['Normal'].paragraph_format.space_after=Pt(6)
for n,size in [('Title',18),('Heading 1',15),('Heading 2',12)]:doc.styles[n].font.size=Pt(size)
foot=sec.footer.paragraphs[0];foot.alignment=WD_ALIGN_PARAGRAPH.RIGHT
foot.add_run('Nhóm 12  |  ')
fld=OxmlElement('w:fldSimple');fld.set(qn('w:instr'),'PAGE');foot._p.append(fld)
for r in foot.runs:r.font.size=Pt(9)
fig_no=0

def num(v,d=0):return f'{float(v):,.{d}f}'.replace(',','X').replace('.',',').replace('X','.')
def pct(v):return num(100*float(v),2)+'%'
def million(v):return num(float(v)/1e6,2)
def p(text):doc.add_paragraph(str(text))
def h(text):doc.add_heading(text,2)
def page(title):
 if len(doc.paragraphs)>1:doc.add_page_break()
 doc.add_heading(title,1)
def table(headers,rows,widths=None):
 t=doc.add_table(rows=1,cols=len(headers));t.alignment=WD_TABLE_ALIGNMENT.CENTER;t.autofit=False
 if widths:
  for c,w in zip(t.columns,widths):c.width=Inches(w)
 for c,x in zip(t.rows[0].cells,headers):c.text=str(x)
 for values in rows:
  cells=t.add_row().cells
  for c,x in zip(cells,values):c.text=str(x)
 for i,row in enumerate(t.rows):
  for c in row.cells:
   c.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
   tcPr=c._tc.get_or_add_tcPr();borders=OxmlElement('w:tcBorders')
   for edge in ['top','left','bottom','right']:
    el=OxmlElement('w:'+edge);el.set(qn('w:val'),'single');el.set(qn('w:sz'),'4');el.set(qn('w:color'),'D9D9D9');borders.append(el)
   tcPr.append(borders)
   shading=OxmlElement('w:shd');shading.set(qn('w:fill'),'E8EEF3' if i==0 else ('F6F8FA' if i%2==0 else 'FFFFFF'));tcPr.append(shading)
   margins=OxmlElement('w:tcMar')
   for edge in ['top','left','bottom','right']:
    el=OxmlElement('w:'+edge);el.set(qn('w:w'),'65');el.set(qn('w:type'),'dxa');margins.append(el)
   tcPr.append(margins)
   for par in c.paragraphs:
    par.paragraph_format.space_after=Pt(2);par.paragraph_format.line_spacing=1.03
    for run in par.runs:run.font.size=Pt(9.5);run.bold=(i==0)
 trPr=t.rows[0]._tr.get_or_add_trPr();repeat=OxmlElement('w:tblHeader');trPr.append(repeat)
 doc.add_paragraph().paragraph_format.space_after=Pt(1)
 return t

def image(name,caption,width=6.25):
 global fig_no
 fig_no+=1
 par=doc.add_paragraph();par.alignment=WD_ALIGN_PARAGRAPH.CENTER
 par.add_run().add_picture(str(ROOT/'assets'/name),width=Inches(width))
 par=doc.add_paragraph(f'Hình {fig_no}. {caption}');par.alignment=WD_ALIGN_PARAGRAPH.CENTER
 for r in par.runs:r.italic=True;r.font.size=Pt(9)

# 1
par=doc.add_paragraph('BÁO CÁO ĐỒ ÁN CUỐI KỲ',style='Title');par.alignment=WD_ALIGN_PARAGRAPH.CENTER
par=doc.add_paragraph('HỆ HỖ TRỢ QUYẾT ĐỊNH BỔ SUNG HÀNG HÓA',style='Title');par.alignment=WD_ALIGN_PARAGRAPH.CENTER
par=doc.add_paragraph('Dựa trên dự báo nhu cầu bán hàng cho chuỗi cửa hàng',style='Subtitle');par.alignment=WD_ALIGN_PARAGRAPH.CENTER
p('Học phần Hệ hỗ trợ quyết định  •  Nhóm 12')
p('Đặng Hoàng Hải — Nhóm trưởng\nBùi Hoán — Thành viên\nPhiên bản 2.0 — 08/11/2026')
h('Tóm tắt')
m=fm.query("model=='HGB120' and split=='test' and horizon==30").iloc[0]
p(f'Hệ thống kết hợp dữ liệu bán hàng, dự báo HGB120 và chính sách bổ sung theo chu kỳ với Safety Stock, ROP, năng lực cung ứng và ngân sách. Bản hoàn thiện gồm ứng dụng Streamlit, lưu trữ SQLite, mô phỏng, notebook thực thi và bộ kiểm thử. Mục tiêu là giúp quản lý xem và phê duyệt phương án có giải thích, không tự động mua hàng.')
p(f'Tái lập phiên bản 2 đạt MAE {num(m.MAE,4)}, RMSE {num(m.RMSE,4)} và sMAPE {num(m["sMAPE (%)"],4)}% trên 60.000 dự báo tại bốn cửa sổ năm 2017. Đây không phải đánh giá toàn bộ năm. Kết quả đợt I là MAE 6,31 và sMAPE 12,52%, được giữ riêng thay vì thay bằng số mới.')
p(f'Thử ba phương án phân bổ; {selected} được chọn bằng tổng chi phí vận hành trên hai cửa sổ phát triển năm 2016. Có 48 mô phỏng cuối và 9 ca độ nhạy đã chạy. DSS cải thiện một số tình huống nhưng không thắng Fixed trong mọi giai đoạn; kết quả bất lợi được báo cáo đầy đủ.')
p('Tồn kho, chi phí và lead time là giả định nghiên cứu. Các kết quả không chứng minh lợi nhuận hoặc hiệu quả vận hành của chuỗi cửa hàng thực.')
# 2
page('1 Bài toán và phạm vi ra quyết định')
p('Người dùng chính là quản lý cửa hàng hoặc quản lý bổ sung hàng toàn chuỗi. Tại một ngày đánh giá, người dùng cần biết mặt hàng nào có nguy cơ thiếu, cần bổ sung bao nhiêu, đơn mới có thể về khi nào và phân bổ số tiền hữu hạn như thế nào.')
table(['Thành phần DSS','Cách thể hiện trong hệ thống'],[
 ['Mục tiêu','Cân bằng đáp ứng nhu cầu, tồn và chi phí vận hành giả định.'],
 ['Phương án','Fixed và DSS; ba heuristic phân bổ; thay ngân sách, nhu cầu, lead time.'],
 ['Ràng buộc','Tồn hiện tại, lịch hàng về, L+R≤30, năng lực cung ứng, ngân sách gồm phí.'],
 ['Tiêu chí','MAE/RMSE/sMAPE cho dự báo; fill rate, lost, tồn và chi phí cho chính sách.'],
 ['Khuyến nghị','Need, quantity khả thi, phần thiếu cấp, ngày thiếu và lý do.'],
 ['Phê duyệt','Người quản lý xem toàn bộ kế hoạch, tự khai tên/lý do, duyệt hoặc từ chối.']],[1.2,5.0])
h('Phạm vi sản phẩm')
p('Prototype chạy cục bộ trên dữ liệu 10 cửa hàng × 50 mặt hàng. App dùng snapshot độc lập theo ngày để thực hành quyết định; mỗi ngày được chọn được coi là một ngày đến kỳ xem xét. Không có việc tự chuyển tồn hoặc ngân sách từ snapshot ngày A sang ngày B. Mô phỏng mới vận hành tồn liên tục theo ngày, đặt hàng mỗi 7 ngày.')
p('Chưa có vận tải liên cửa hàng, hạn sử dụng, khuyến mãi, xác thực tài khoản, kết nối nhà cung cấp hoặc tối ưu lợi nhuận. Các giới hạn này được thông báo để không nhầm prototype với ERP thực tế.')
# 3
page('2 Dữ liệu và kiểm tra chất lượng')
p('Nguồn dữ liệu là Store Item Demand Forecasting Challenge của Kaggle [1]. Một dòng train biểu diễn lượng bán của một mặt hàng tại một cửa hàng trong một ngày; không phải một giao dịch hoặc một khách hàng.')
table(['Tệp','Quy mô','Vai trò'],[['train.csv','913.000 dòng; 01/01/2013–31/12/2017','Có sales để huấn luyện và giữ lịch sử đánh giá.'],['test.csv','45.000 dòng; 01/01–31/03/2018','Không có sales thực; không dùng để tính sai số.'],['sample_submission\n.csv','45.000 dòng; id, sales','Định dạng nộp Kaggle, sales=52 không là đáp án.']],[1.25,2.0,3.0])
table(['Thuộc tính','Ý nghĩa và xử lý'],[['date','Ngày, chuyển datetime; không dùng thứ tự vật lý file để chia train/test.'],['store','Mã cửa hàng 1–10; biến định danh.'],['item','Mã mặt hàng 1–50; biến định danh.'],['sales','Lượng bán nguyên không âm, giữ số 0.'],['id','Chỉ có test/submission, không dùng làm đặc trưng.']],[1.0,5.2])
table(['Kiểm tra đã chạy','Kết quả'],[['Khóa date–store–item','Không trùng; 500 chuỗi.'],['Ngày trên mỗi chuỗi','1.826 ngày; không thiếu ngày trong train.'],['Ô thiếu, sales âm hoặc không nguyên','Không có trên dữ liệu đi kèm.'],['Sales bằng 0','1 dòng; giữ nguyên.'],['Tổng lượng bán',num(data.sales.sum())+' đơn vị.'],['Khoảng giá trị',f'{data.sales.min()}–{data.sales.max()} đơn vị.']],[3.2,3.0])
p('Mã kiểm tra dữ liệu nằm tại src/data.py. Giá trị thiếu/ngày không hợp lệ, số không hữu hạn, mã lỗi, trùng khóa hoặc khoảng ngày thiếu sẽ bị từ chối thay vì tự sửa im lặng. CSV gốc không bị ghi đè.')
#4
page('3 Xu hướng và mùa vụ')
image('monthly.png','Tổng lượng bán theo tháng trên dữ liệu gốc')
years=data.groupby(data.date.dt.year).sales.agg(['sum','mean'])
table(['Năm','Tổng lượng bán','TB mỗi store–item–ngày'],[[i,num(x['sum']),num(x['mean'],2)] for i,x in years.iterrows()],[1,2.4,2.8])
p('Mức bán tăng qua các năm, đồng thời có chu kỳ tháng. Trung bình theo bản ghi cũng tăng nên chênh lệch không chỉ do số ngày của năm nhuận. Nhu cầu theo mùa là lý do cần đối chiếu chính sách nhập cố định bằng mô phỏng, không phải bằng chứng mọi chính sách dự báo đều tốt hơn.')
image('seasonality.png','Mùa vụ theo tháng và thứ trong tuần',5.8)
#5
page('4 Khác biệt cửa hàng và mặt hàng')
image('stores.png','Lượng bán gộp theo cửa hàng')
top=data.groupby('item').sales.sum().sort_values(ascending=False)
table(['Nhóm','Item','Tổng lượng bán'],[['Cao',int(i),num(v)] for i,v in top.head(5).items()]+[['Thấp',int(i),num(v)] for i,v in top.tail(5).sort_values().items()],[1,1.3,3.9])
p('Store 2 có tổng lượng bán cao nhất, store 7 thấp nhất. Các cửa hàng cùng số ngày và mặt hàng nên có thể đối chiếu lượng bán trực tiếp. Item bán nhiều không đồng nghĩa lợi nhuận hoặc tầm quan trọng lớn nhất.')
p('Dữ liệu không có tồn thực, giá, thời gian giao hàng, mất doanh số vì hết hàng hay nhà cung cấp. Sales được dùng làm đại diện nhu cầu trong nghiên cứu. Nếu sales bị giới hạn bởi tồn thật, dự báo có thể thấp hơn nhu cầu tiềm năng; mô hình hiện chưa hiệu chỉnh nhu cầu bị kiểm duyệt.')
#6
page('5 Bài toán dự báo và đặc trưng')
p('Gọi o là đầu ngày dự báo. Chỉ dùng sales đến hết o−1 để dự báo từng ngày o đến o+H−1, H thuộc 7,14,30. Mô hình gộp 500 chuỗi, giữ số thực không âm; chỉ làm tròn khi chuyển sang đơn đặt.')
table(['Đặc trưng','Cách tính tại origin'],[['store, item','Hai mã định danh đưa dạng số vào mô hình cây.'],['horizon','Ngày thứ 1 đến 30 từ origin.'],['weekday, month','Lịch của ngày đích, được biết trước.'],['sin_doy, cos_doy','Chu kỳ ngày trong năm 365,25 ngày.'],['mean28','Trung bình 28 ngày trước origin.'],['weekday_mean28','Trung bình bốn ngày cùng thứ trong 28 ngày trước origin.'],['lag364, lag371','Sales ngày đích lùi 364/371 ngày, luôn trước origin khi H≤30.'],['growth_ratio','mean28 chia trung bình ngày o−392 đến o−365, mẫu số tối thiểu 1.']],[1.75,4.45])
p('Tổng cộng 12 cột số. Đặc trưng lịch sử không cập nhật bằng nhãn thật trong 30 ngày đang dự báo. Cần đủ 392 ngày liên tục cho HGB; mã mới hoặc thiếu lịch sử không tự được hỗ trợ bằng mô hình gộp này. App có baseline MA28/Seasonal Naive 7 để đối chiếu khi có ít nhất 28 ngày.')
h('Chống rò rỉ')
p('feature_matrix lọc ngày trước origin. Kiểm thử thay toàn bộ sales từ origin trở đi bằng 999.999 cho thấy đặc trưng không đổi. Mô hình HGB chặn ngày dự báo không sau mốc huấn luyện. Store/item hiện là mã số, chưa đối chiếu mã hóa phân loại native; đây là hướng cải tiến thay vì mặc nhiên coi thứ tự mã có ý nghĩa kinh doanh.')
#7
page('6 Thiết kế đánh giá dự báo')
table(['Giai đoạn','Thiết lập'],[['Train ban đầu','23 origin đầu tháng 01/02/2014–01/12/2015; 345.000 mẫu.'],['Validation','01/01,01/04,01/07,01/10/2016; 60.000 dự báo.'],['Chọn mô hình','MAE validation là tiêu chí chính; RMSE/sMAPE đối chiếu.'],['Refit','35 origin đầu tháng đến 01/12/2016; 525.000 mẫu. Nhãn cuối 30/12/2016.'],['Test cuối của dự báo','01/01,01/04,01/07,01/10/2017; mỗi origin 30 ngày × 500 chuỗi.'],['Horizon 7/14','Đo trên 7/14 ngày đầu mỗi cửa sổ; không huấn luyện mô hình riêng.']],[1.55,4.65])
table(['Phương pháp','Thiết lập'],[['MA28','Lặp trung bình 28 ngày trước origin.'],['Seasonal Naive 7','Lặp lại mẫu bảy ngày cuối trước origin.'],['HGB60/HGB120','HistGradientBoostingRegressor, 60/120 vòng; learning_rate=0,08; max_leaf_nodes=31; min_samples_leaf=30; L2=1; early_stopping=False; random_state=42.']],[1.55,4.65])
p('HGB là thuật toán của scikit-learn [3], không phải XGBoost hay LightGBM. Hai cấu hình thuộc cùng thuật toán. Không dùng nhãn test Kaggle 2018 để chọn hoặc đánh giá.')
p('MAE=mean(|y−ŷ|); RMSE=sqrt(mean((y−ŷ)²)); sMAPE=100×mean(2|y−ŷ|/(|y|+|ŷ|)), quy ước số hạng bằng 0 nếu cả hai bằng 0. MAE/RMSE có đơn vị hàng; sMAPE không phải phần trăm chính xác.')
p('Các origin huấn luyện tháng 2 với 30 ngày có thể chồng một số ngày sang tháng 3. Chúng không giao nhãn với validation/test theo năm; không coi số mẫu là số ngày độc lập. Đây là đánh giá nhiều origin với mô hình cố định, không phải dự báo mọi ngày năm 2017 [2].')
#8
page('7 Kết quả dự báo và đối chiếu phiên bản')
for split,title in [('validation','Validation năm 2016'),('test','Bốn cửa sổ kiểm tra năm 2017')]:
 h(title);x=fm[(fm.split==split)&(fm.horizon==30)]
 table(['Mô hình','MAE','RMSE','sMAPE %'],[[r.model,num(r.MAE,4),num(r.RMSE,4),num(r['sMAPE (%)'],4)] for _,r in x.iterrows()],[2,1.4,1.4,1.4])
x=fm[(fm.model=='HGB120')&(fm.split=='test')]
table(['Horizon','Số dự báo','MAE','sMAPE %'],[[int(r.horizon),int(r.n),num(r.MAE,4),num(r['sMAPE (%)'],4)] for _,r in x.iterrows()],[1.1,1.8,1.7,1.6])
p('HGB120 tiếp tục tốt nhất theo MAE validation. Tái lập v2 cho kết quả hơi khác đợt I (MAE 6,3077; sMAPE 12,5157%). Môi trường đợt I dùng Python 3.13.9; v2 dùng Python '+summary['versions']['python']+'. Không ép khớp số hoặc xác định chắc chắn nguyên nhân chỉ từ khác biệt nền tảng. Các phiên bản, tham số và hash CSV đều được lưu trong summary_v2.json.')
image('forecast.png','Ví dụ store 1 item 1, tháng 4/2017',5.7)
#9
page('8 Dữ liệu giả định và cấu hình thống nhất')
p('Các tham số sau là lựa chọn kịch bản để tái lập, không phải thông số ngành hay giá thị trường. Nguồn gốc là quy tắc nghiên cứu công bố; chưa có dữ liệu vận hành thật để hiệu chuẩn.')
table(['Tham số','Quy tắc và ý nghĩa'],[['μ tham chiếu','Trung bình năm lịch trước origin. Mô phỏng năm 2017 dùng 2016; phát triển 2016 dùng 2015.'],['Tồn đầu mô phỏng','ceil(14μ): đủ khoảng hai tuần ở mức tham chiếu; không có pipeline ban đầu.'],['R / L','R=7 ngày; L=7 cơ sở, 10 khi giao chậm; H=L+R≤30.'],['Giá nhập c','10.000+1.000×(item mod 10), 10.000–19.000 VND/đơn vị.'],['Lưu kho','0,001c mỗi đơn vị tồn cuối ngày; tham số độ nhạy, không là chuẩn ngành.'],['Thiếu hàng','0,5c mỗi đơn vị nhu cầu không được đáp ứng; mất doanh số, không nợ hàng.'],['Phí đặt','20.000 VND/cặp store–item có lượng đặt >0 trong một kỳ.'],['Ngân sách kỳ','1,10×sum(7μc); năm 2017 khoảng 3,18 tỷ VND/kỳ toàn chuỗi, gồm tiền mua và phí.'],['Năng lực cung ứng','ceil(14μ) đơn vị/cặp/lần đặt, giả định giới hạn hai tuần tham chiếu.'],['Lô và trọng số','Lô 1, không có MOQ khác; trọng số mặt hàng mặc định 1.'],['Tồn an toàn','z=1,645 cơ sở; sigma sai số validation theo chuỗi. Độ nhạy z=0 và 2,326.']],[1.4,4.8])
p('Snapshot app dùng dữ liệu demo riêng: ceil(mean28×số ngày trong {2,5,9,14,20}) và một số đơn mẫu về sau 3/10 ngày. Đây là tình huống tương tác, không dùng để khởi tạo mô phỏng. Màn hình mô phỏng và notebook dùng cùng μ năm trước, cùng Fixed/capacity/ngân sách. App cho nhập tồn thực nếu có, với nguồn và bối cảnh do người dùng chịu trách nhiệm.')
#10
page('9 Lịch nhận và lượng cần bổ sung')
p('Trong mô phỏng, đầu ngày nhận đơn đến hạn, xem xét đặt nếu đến chu kỳ, sau đó đáp ứng nhu cầu trong ngày. Đặt đầu ngày t với lead time L nhận đầu t+L. Nhu cầu không được phục vụ bị mất, không chuyển nợ.')
p('D(t,H)=tổng dự báo H ngày. SS(H)=ceil(zσ√H). ROP=D(t,L)+SS(L). S=D(t,L+R)+SS(L+R). IP_protection=I+O_in, trong đó O_in chỉ có đơn về từ t đến t+L+R−1. Q_need=max(0,ceil(S−IP_protection)). Sau đó giới hạn cung ứng và ngân sách để có quantity khả thi.')
p('ROP là ngưỡng cảnh báo; không dùng điều kiện IP≤ROP để chặn tất cả đơn theo chính sách chu kỳ. Cảnh báo ROP chỉ tính đơn về trong L ngày. Nếu L+R vượt horizon, hệ thống từ chối chứ không cắt phần ngày còn thiếu.')
table(['Ngày về khi t=01/04 L=7 R=7','Xử lý'],[['14/04, offset=13','Trong kỳ bảo vệ; tính vào IP nhưng vẫn kiểm tra thiếu sớm.'],['15/04, offset=14','Ngoài kỳ bảo vệ; không giảm Q_need của kỳ 01–14/04.'],['30/04, offset=29','Trong horizon 30 nhưng ngoài kỳ bảo vệ; không giảm Q_need.'],['01/05 hoặc muộn hơn','Ngoài cả horizon; vẫn giữ tổng đơn chờ và cảnh báo.'],['Đã nhận','Không còn trong pipeline; lượng hàng chỉ ở on_hand.']],[2.7,3.5])
h('Ví dụ tính tay')
p('Dự báo 20/ngày, L=R=7, σ=8, z=1,645, tồn=60. SS(14)=50 và S=330. Nếu đơn 300 về 15/04 thì O_in=0, Q_need=270; cách trừ mọi đơn chờ trước đây cho 0 là sai đối với kỳ hiện tại. Nếu đơn về 14/04, Q_need=0 nhưng thiếu bắt đầu 04/04, vẫn cảnh báo Cao.')
p('Ngày thiếu được duyệt theo lịch nhận khi chưa thêm đơn đề xuất. Ngày đặt muộn nhất là ngày thiếu−L, chỉ là chỉ báo. Đơn chuẩn không giải quyết thiếu trước ngày t+L. Công thức tổng kỳ chưa tối ưu lịch nhận đa kỳ; loại đơn muộn có thể dẫn đến dư khi chúng về sau, nên quản lý phải xem cả pipeline.')
#11
page('10 Phân bổ ngân sách và lựa chọn phương pháp')
table(['Phương pháp','Quy tắc'],[['Ưu tiên rủi ro','Xếp giảm tỷ lệ thiếu dự kiến trước ngày đơn mới về; hòa theo thứ tự store/item. Cấp lần lượt theo tiền còn sau phí.'],['Cân đối','Dành phí cho các dòng cần đặt, cấp ban đầu theo tỷ trọng chi phí, rồi cấp dư theo rủi ro. Giảm hiện tượng các mã cuối danh sách không được cấp.'],['Lợi ích biên','Chia lượng thiếu có thể tránh sau ngày t+L thành các khối theo ngày. Điểm=(chi phí thiếu tránh được có trọng số−lưu kho đến ngày dùng)/(tiền mua+phí mở dòng). Ưu tiên điểm cao, ngày cần sớm, rồi quy tắc hòa ổn định. Phần tồn an toàn có điểm thấp hơn phần thiếu dự báo.']],[1.45,4.75])
p('Đây là heuristic khối ngày, không phải nghiệm tối ưu quy hoạch nguyên. Phí mở dòng được xét theo khối và ngân sách còn; xếp hạng không tái tối ưu toàn bộ khi mức đủ tiền thay đổi. Lợi ích dự báo không là lợi nhuận thật. Chỉ thiếu sau ngày đơn chuẩn có thể về mới được coi là có thể tránh bằng đơn này.')
p('Trọng số nghiệp vụ có thể truyền qua item_weights trong API plan; thử nghiệm để tất cả bằng 1 vì chưa có căn cứ xác định mặt hàng quan trọng hơn. Không tự gán tên hoặc mức quan trọng theo mã hàng.')
table(['Origin phát triển','Phân bổ','Fill rate','Chi phí triệu VND'],[[r.start,r['mode'],pct(r.fill_rate),million(r.operating_cost)] for _,r in dev.iterrows()],[1.3,1.65,1.25,2.0])
p(f'Chọn {selected} theo tổng chi phí vận hành nhỏ nhất trên hai cửa sổ 90 ngày, ngân sách 70%. Dịch vụ phát triển dùng model fit đến 2015 và sigma chỉ 01–30/01/2016, có sẵn trước cả hai cửa sổ. Ghi lựa chọn vào protocol_locked.json trước khi chạy kết quả chính sách v2 năm 2017. Không chọn lại theo final.')
#12
page('11 Thiết kế mô phỏng và thước đo')
table(['Thành phần','Cấu hình v2'],[['Giai đoạn','01/04/2017 trong 91 ngày; 01/07 và 01/10/2017 trong 90 ngày.'],['Phương án','Mỗi giai đoạn × 4 kịch bản × (Fixed+3 DSS) = 48 lần mô phỏng.'],['Fixed','Đặt ceil(7μ) mỗi 7 ngày bất kể tồn; cùng giới hạn, ngân sách, chi phí; phân bổ theo rủi ro cố định.'],['DSS','Dự báo lại mỗi kỳ, model không fit lại; cùng plan() với app.'],['Nhu cầu quan sát','Được biết sau quyết định trong ngày; mô phỏng giả định quan sát cả nhu cầu mất.'],['Pipeline cuối kỳ','Giữ và báo riêng, không xóa khỏi cân bằng.']],[1.4,4.8])
table(['Kịch bản','Thay đổi'],[['Base','L=7, nhu cầu gốc, ngân sách cơ sở.'],['DemandPlus20','Nhu cầu thực round(1,2×sales); mô hình không được báo trước cú sốc.'],['LeadTime10','L=10 được biết khi ra quyết định, các yếu tố khác giữ nguyên.'],['BudgetMinus30','Ngân sách kỳ nhân 0,7, các yếu tố khác giữ nguyên.']],[1.7,4.5])
p('served=min(available,demand); lost=demand−served; tồn cuối=available−served. Fill rate=sum(served)/sum(demand). Số ngày–cặp hàng thiếu đếm lost>0, không phải đợt thiếu liên tiếp. Chi phí vận hành=lưu kho+đặt hàng+thiếu hàng, không gồm tiền mua.')
p('Cân bằng kiểm tra: tồn đầu+tổng đã đặt=đã phục vụ+tồn cuối+pipeline cuối. Mỗi lần đặt phải có tiền mua+phí≤ngân sách kỳ. Báo cả tiền mua, tồn và pipeline; không diễn giải chênh lệch chi phí vận hành thành chênh lệch lợi nhuận.')
p('Q2/2017 đã được xem trong đợt I; Q3/Q4 là cửa sổ mô phỏng chính sách bổ sung. Mô hình dự báo cũng từng được đánh giá ở các origin 2017. Vì vậy đây là đánh giá riêng cho chọn phân bổ v2, không tuyên bố toàn bộ 2017 hoàn toàn chưa từng được xem.')
#13
page('12 Kết quả mô phỏng phiên bản 2')
rows=[]
for (start,scenario),g in chosen.groupby(['start','scenario'],sort=False):
 a=g[g.policy=='Fixed'].iloc[0];b=g[g.policy=='DSS'].iloc[0]
 rows.append([start,scenario,pct(a.fill_rate)+' / '+pct(b.fill_rate),million(a.operating_cost)+' / '+million(b.operating_cost)])
table(['Origin','Kịch bản','Fill Fixed / DSS','Chi phí Fixed / DSS triệu'],rows,[1.1,1.35,1.75,2.0])
p('Bảng dùng phương án Cân đối đã khóa trên development. Không thay phương án mặc định theo từng hàng final. Tất cả ba DSS vẫn được lưu trong simulation_metrics_v2.csv để minh bạch.')
p('Ở cơ sở quý II và quý III, DSS cải thiện tỷ lệ đáp ứng và chi phí vận hành. Quý IV cơ sở, Fixed có tỷ lệ đáp ứng cao hơn một chút, nhưng DSS có chi phí vận hành thấp hơn. Trong cú sốc nhu cầu quý IV, DSS kém Fixed cả đáp ứng và chi phí. Cần nhìn đồng thời các chỉ tiêu thay vì chỉ chọn một hàng có lợi.')
p('Khi giao chậm, DSS tăng mức mục tiêu bảo vệ; ở kỳ hữu hạn điều này có thể làm nó đặt nhiều hơn và giảm thiếu so với cấu hình cơ sở. Không suy ra giao chậm có lợi. Tiền mua, tồn và pipeline phải được đọc cùng nhau.')
image('simulation.png','Diễn biến cơ sở quý II theo cấu hình v2',5.4)
#14
page('13 Ngân sách hạn chế và độ nhạy')
image('budget_comparison.png','Kết quả ngân sách giảm 30 phần trăm của cả ba DSS')
p('So với DSS rủi ro cùng v2, Cân đối nâng fill rate quý II từ 68,74% lên 70,48%; quý III từ 70,18% lên 72,39%; quý IV từ 81,23% lên 84,32%. Tuy nhiên, Fixed vẫn cao hơn Cân đối ở quý II và IV. Phương án lợi ích biên không thắng tổng tiêu chí development nên không được chọn dù đã triển khai và thử thật.')
table(['Ngân sách cơ sở','z','Fill DSS quý III','Chi phí triệu VND'],[[pct(r.budget_factor),num(r.z,3),pct(r.fill_rate),million(r.operating_cost)] for _,r in sens.iterrows()],[1.55,1.0,1.7,1.95])
p('Chín ca độ nhạy giữ nguyên phương pháp đã chọn, chỉ thay tỷ lệ ngân sách và z; không dùng bảng này để chọn lại. Trong thiếu tiền nặng, tăng SS không bảo đảm đáp ứng tốt hơn vì có thể dồn tiền vào mức dự phòng hoặc thời điểm chưa phù hợp. Cần dữ liệu thực và kiểm định sai số tích lũy để chọn mức an toàn có ý nghĩa nghiệp vụ.')
#15
page('14 Kiến trúc phần mềm đã triển khai')
image('architecture.png','Kiến trúc module thực tế của phiên bản 2')
table(['Module','Trách nhiệm và luồng dữ liệu'],[['data.py','Đọc CSV, xác thực, pivot theo ngày × chuỗi, xuất CSV BOM.'],['forecast.py','Nạp đúng artifact, kiểm tra ngày gốc, tạo đặc trưng, dự báo.'],['policy.py','SS/ROP/S, lịch nhận, lượng cần/khả thi, ba cách phân bổ, giải thích.'],['simulation.py','Nhận hàng, đặt theo chu kỳ, phục vụ/mất nhu cầu, chi phí và cân bằng.'],['storage.py','Snapshot, revision, đơn chờ, nháp, duyệt/từ chối, ledger ngân sách và audit.'],['experiments.py','Train/validation/final, khóa chọn trước final, lưu số liệu tái lập.'],['app.py và notebook','Hai lớp sử dụng cùng dịch vụ dự báo/chính sách/mô phỏng, không sao chép công thức.']],[1.5,4.7])
p('Model được nạp bằng cache_resource; dữ liệu/dự báo dùng cache_data; session_state giữ kết quả đang xem; SQLite giữ trạng thái sau khi tắt app. Thay model cần khởi động lại app để tránh cache cũ. Không fit mô hình khi người dùng thay widget.')
#16
page('15 Cơ sở dữ liệu và tính nhất quán')
image('database.png','Bảng SQLite và các quan hệ logic')
table(['Bảng','Khóa và nội dung'],[['snapshot','PK(as_of,store,item); on_hand.'],['revision','PK(as_of); số phiên bản tăng khi tồn/đơn thay đổi.'],['orders','PK(order_id); as_of, store,item,qty,expected_at,status,run_id.'],['runs','PK(run_id); revision,params,rows_json,status,created_at.'],['budget_ledger','PK(run_id); as_of,amount,actor,note,created_at.'],['audit','PK(id); thời gian UTC, action và detail JSON.']],[1.45,4.75])
p('Quan hệ trong sơ đồ được kiểm tra trong mã và transaction; chưa khai báo foreign key vật lý. Lệnh duyệt chạy BEGIN IMMEDIATE: kiểm tra nháp, revision, tổng đã dùng và hạn mức; ghi ledger và đơn chờ trong cùng transaction; đổi trạng thái và tăng revision. Nếu lỗi, toàn bộ bị rollback.')
p('Số tiền không được cấp lại khi nhận hàng, từ chối hoặc tính nháp mới. Cơ chế này áp dụng trong một snapshot độc lập, không phải quản lý ngân sách thực xuyên ngày của doanh nghiệp. Tên người duyệt tự khai không thay thế xác thực tài khoản.')
#17
page('16 Chức năng tổng quan và phân tích')
image('ui/overview.png','Ảnh chụp giao diện tổng quan đang chạy',6.25)
p('Sidebar chọn ngày đánh giá, cửa hàng và mặt hàng. Tổng quan mô tả dữ liệu và kết quả forecast ở đúng phạm vi bốn cửa sổ; màn hình phân tích chỉ lấy lịch sử trước ngày đánh giá để không lẫn thông tin tương lai vào bối cảnh quyết định.')
p('Phân tích có gộp ngày/tuần/tháng, mùa vụ theo thứ, mặt hàng bán nhiều, thống kê và xuất CSV. Tổng quan toàn bộ dữ liệu là bối cảnh mô tả, không phải đầu vào quyết định có sử dụng nhãn tương lai.')
#18
page('17 Chức năng dự báo nhu cầu')
image('ui/forecast.png','Ảnh chụp màn hình dự báo với dữ liệu lịch sử',6.25)
p('Người dùng chọn HGB120, Seasonal Naive 7 hoặc MA28 và horizon 7/14/30. Biểu đồ đối chiếu dự báo với thực tế nếu còn nhãn trong lịch sử; bảng và file xuất dùng cùng bộ lọc. MAE hiển thị tại đây chỉ minh họa bộ lọc hiện tại, không dùng để chọn lại mô hình.')
p('Ngày 01/01/2018 có thể dự báo từ lịch sử đến cuối 2017 nhưng không có sales thực để tính sai số. Decision engine hiện dùng HGB120 và sigma tương ứng; chọn baseline tại màn hình dự báo không tự thay mô hình quyết định.')
#19
page('18 Chức năng tồn kho và đơn chờ')
image('ui/inventory.png','Ảnh chụp màn hình chỉnh tồn kho và quản lý đơn',6.25)
p('Bảng chỉnh sửa khóa store/item, cho phép sửa on_hand. CSV nhập chỉ cập nhật các dòng có trong file sau khi kiểm tra mã, trùng, số nguyên và không âm. Cập nhật tăng revision để mọi đề xuất cũ cần tính lại.')
p('Đơn chờ có lịch nhận và trạng thái. Đơn đến hạn nhận được cộng tồn đúng một lần; đơn đã nhận bị chặn nhận lại. Đơn chưa đến hạn không thể nhận trước. Có chức năng đổi lịch nhận với lý do và làm mất hiệu lực đề xuất cũ.')
#20
page('19 Chức năng đề xuất và phê duyệt')
image('ui/plan.png','Ảnh chụp màn hình đề xuất với ngân sách toàn chuỗi',6.25)
p('Người dùng đặt L,R,z, hạn mức, phí và hệ số nhu cầu. Bảng trả về tồn, pipeline trong/ngoài kỳ, ROP, mức mục tiêu, need, quantity, capacity_gap, unfunded, ngày thiếu và reason. Lọc giao diện không thu hẹp ngân sách toàn chuỗi.')
p('Phương án được lưu nháp với run_id, revision và tham số. Xuất CSV có origin, model_version, policy_version và ngân sách. Nhập tên/lý do để duyệt hoặc từ chối. Duyệt tạo đơn cho toàn bộ kế hoạch, không chỉ dòng đang lọc; có thông báo rõ trước thao tác. App không thanh toán hoặc gửi đơn ra nhà cung cấp.')
#21
page('20 Chức năng so sánh kịch bản')
image('ui/simulation.png','Ảnh chụp màn hình mô phỏng sau khi thực thi',6.25)
p('Màn hình cho chọn origin mô phỏng độc lập với sidebar, 30/60/90/91 ngày, scenario, L, tỷ lệ ngân sách và hệ số nhu cầu thực. Ngân sách cơ sở tính theo origin mô phỏng, đã sửa việc lệ thuộc ngày sidebar. Mỗi kỳ được cấp hạn mức mới và không cộng dồn phần chưa dùng.')
p('Fixed luôn dùng phân bổ rủi ro, DSS dùng lựa chọn người dùng. Hai phương án có cùng nhu cầu, tồn đầu, hạn mức và chi phí. Khi tham số đổi mà chưa chạy lại, app cảnh báo và khóa xuất kết quả cũ. Để khớp CSV quý II cơ sở: 01/04/2017, 91 ngày, Base, L=7, tỷ lệ ngân sách=1, Cân đối.')
#22
page('21 Ví dụ một quyết định cụ thể')
p('Ví dụ tái lập trong results/decision_example.csv dùng origin 01/04/2017, mô hình v2, ngân sách 70%, phân bổ Cân đối. Các cặp khác khởi tạo ceil(14μ); riêng store 1 item 1 có tồn 20 và đơn 1.000 về 15/05/2017. Đây là ví dụ nghiên cứu, không phải đơn thực.')
fields=[('Tồn hiện tại','on_hand'),('Tổng hàng đang chờ','on_order'),('Hàng chờ trong kỳ bảo vệ','on_order_protection'),('Hàng chờ ngoài kỳ','on_order_outside_protection'),('Dự báo kỳ L','demand_lead'),('Dự báo kỳ L+R','demand_protection'),('SS kỳ bảo vệ','safety_stock'),('ROP','rop'),('Mục tiêu S','target'),('Lượng cần need','need'),('Sau giới hạn cung ứng','requested'),('Được cấp quantity','quantity'),('Thiếu do ngân sách','unfunded'),('Thiếu do cung ứng','capacity_gap')]
table(['Đại lượng','Giá trị'],[[label,num(example[key],2 if key.startswith('demand') else 0)] for label,key in fields],[3.7,2.5])
p('Ngày thiếu trước khi bổ sung: '+str(example.first_shortage)+'. Ngày nhận đơn chuẩn: '+str(example.expected_at)+'. Ngày cuối kỳ bảo vệ: '+str(example.protection_end)+'.')
p('Giải thích do engine sinh: '+str(example.reason)+'.')
p('Đơn 1.000 về tháng 5 không có tác dụng bảo đảm kỳ đầu tháng 4, nhưng vẫn được lưu để quản lý đánh giá dư trong tương lai. Người quản lý cần xem cảnh báo giao chuẩn không tránh được thiếu sớm, cân nhắc giao nhanh hoặc điều chỉnh phục vụ ngoài phạm vi thuật toán.')
#23
page('22 Kiểm thử và xác minh kết quả')
log=(ROOT/'reports/final_tests.log').read_text(errors='replace');match=re.search(r'Ran (\d+) tests',log);count=match.group(1) if match else 'chưa xác định'
p(f'Bằng chứng lịch sử v2: {count} ca; trạng thái trong log: '+('OK' if re.search(r'^OK\s*$',log,re.M) and not re.search(r'^FAILED',log,re.M) else 'KHÔNG XÁC NHẬN OK')+'. Không thay thế QA trajectory trong reports_trajectory/latest_tests.json; đây không phải báo cáo cho thuật toán mới.')
table(['Nhóm ca','Bằng chứng được kiểm tra'],[['Dự báo','Không đọc nhãn tương lai; tạo đặc trưng 2018; lịch sử đủ.'],['Công thức và lịch nhận','Lượng cần tính tay; nhận hôm nay một lần; offset 13 trong kỳ, 14 ngoài kỳ; ngoài horizon; thiếu ngày nhận bị chặn.'],['Ngân sách','Bằng 0, đủ đúng phí, nhiều lần duyệt không cấp lại, hạn mức thấp hơn đã dùng bị chặn; hai nháp cùng revision chỉ một được duyệt.'],['Trạng thái','Không duyệt trùng, từ chối không tạo đơn/ghi chi phí, nhận một lần, đổi lịch làm kế hoạch cũ hết hiệu lực.'],['Phân bổ cải tiến','Thiếu có thể tránh được ưu tiên trước buffer; trọng số thay thứ tự; kiểm tra nhiều mức tiền và phí.'],['Mô phỏng','Cùng nhu cầu, xác định theo cấu hình; ngày không hợp lệ bị chặn; bảo toàn tồn.'],['Giao diện','Mở các trang, tính kế hoạch, đổi ngân sách, duyệt, dự báo 2018 và chạy mô phỏng.']],[1.45,4.75])
checks=pd.read_csv(out/'invariant_checks_v2.csv')
table(['Kiểm tra trên kết quả thực nghiệm','Số trường hợp','Kết quả'],[[x['check'],int(x['cases']),x['result']] for _,x in checks.iterrows()],[3.7,1.2,1.3])
browser_cases=json.loads((ROOT/'reports/browser_smoke.json').read_text(encoding='utf-8'))
p(f'Kiểm tra trình duyệt thật có {len(browser_cases)} luồng PASS: mở bốn màn hình, đổi ngân sách và xuất đủ 500 dòng có run_id, duyệt một lần làm kế hoạch mất hiệu lực, và chạy Fixed/DSS. Các ảnh được chụp trong cùng quy trình với DB thử tạm.')
p('Notebook đã thực thi tuần tự bằng IPython run_cell, lưu output thật; kiểm chứng app/notebook/CSV cùng sáu chỉ tiêu cho hai chính sách ở cơ sở 91 ngày đạt. Ảnh giao diện trong báo cáo chụp app đang chạy bằng trình duyệt headless, không phải wireframe hoặc ảnh tạo sinh.')
#24
page('23 Cài đặt và tái lập')
p('Khuyến nghị Python 3.12. Giải nén toàn bộ vào một thư mục mới, không chạy trong ZIP. Dùng Anaconda Prompt tại thư mục Store_DSS:')
for line in ['conda create -n dss-final python=3.12 -y','conda activate dss-final','python -m pip install -r requirements.txt','python -m streamlit run app.py']:
 par=doc.add_paragraph(line);par.paragraph_format.left_indent=Inches(.15)
 for run in par.runs:run.font.name='Consolas';run.font.size=Pt(10)
p('Mở http://localhost:8501. Có thể sửa bằng VS Code và chạy bằng môi trường Anaconda đã cài. Không dùng Run Python File để mở app. Giữ terminal trong lúc dùng, Ctrl+C để dừng.')
table(['Tác vụ','Lệnh hoặc vị trí'],[['Tái lập thực nghiệm','python research.py'],['Tạo lại biểu đồ','python make_figures.py'],['Kiểm chứng CSV','python checks.py'],['Kiểm thử','python -m unittest discover -s tests -v'],['Notebook','pip install -r requirements-notebook.txt; mở JupyterLab trong Store_DSS.'],['Thực thi notebook một tiến trình','python execute_notebook.py'],['Huấn luyện riêng','python train_models.py; sau đó cần research.py nếu dùng model mới.'],['Báo cáo và hướng dẫn','report.docx, README.md, HOC_CACH_DUNG_APP.md.']],[2.1,4.1])
p('BAT cài/chạy đã được giữ trong bộ đầy đủ. README cũng có lệnh thủ công tương ứng để không phụ thuộc BAT. Model/CSV có sẵn; app không cần mạng hoặc Kaggle API. Kết quả phụ thuộc môi trường có thể khác nhỏ; model joblib cần phiên bản scikit-learn đã khóa.')
p('runtime/app.sqlite không nằm trong ZIP. App tạo DB demo mới khi mở. Muốn làm sạch demo, dừng app và đổi tên DB để giữ bản sao. Không xóa dữ liệu khi tiến trình đang chạy. Gói không kèm .venv, cache hoặc thông tin đăng nhập.')
#25
page('24 Responsible DSS và hạn chế')
table(['Vấn đề','Biện pháp và giới hạn'],[['Nguồn gốc dữ liệu','Phân biệt sales quan sát với tồn/giá/chi phí giả định. Không gán hiệu quả mô phỏng thành hiệu quả chuỗi thật.'],['Giải thích','Hiển thị nhu cầu, tồn, pipeline theo kỳ, giới hạn cung ứng/tiền và reason. Ngày thiếu là khi chưa thêm đơn mới.'],['Quyền quyết định','Duyệt/từ chối có tên và lý do, không gửi đơn ra ngoài. Chưa có xác thực tên hoặc phân quyền.'],['Chất lượng đầu vào','Chặn âm, thiếu, số lẻ, ngày nhận lỗi, dữ liệu trùng, horizon thiếu. Người dùng vẫn phải bảo đảm tính đúng nghiệp vụ.'],['Công bằng phân bổ','Cân đối hạn chế bỏ đói mã cuối; không bảo đảm công bằng theo cửa hàng. Trọng số mặc định bằng 1; chưa có căn cứ đặt ưu tiên kinh doanh khác nhau.'],['An toàn tồn','SS xấp xỉ giả định độc lập sai số; chưa hiệu chỉnh phân vị lỗi cộng dồn. Hàng muộn không giảm need kỳ này nhưng có thể gây dư kỳ sau.'],['Đánh giá','Ba giai đoạn final và độ nhạy, công bố thất bại. Dataset từng được xem; không tuyên bố đánh giá hoàn toàn mù.'],['Vận hành','Snapshot độc lập; mô phỏng liên tục nhưng quan sát nhu cầu kể cả hết hàng. Chưa có nhiều người, ERP, tối ưu vận tải hoặc lợi nhuận.']],[1.35,4.85])
p('Đối chứng Fixed là một chính sách đơn giản, không đại diện mọi cách nhập truyền thống. Chưa có mô phỏng nhiều seed cho lead time ngẫu nhiên hoặc kiểm định thống kê chênh lệch giữa các phương pháp. Chi phí, ngân sách và capacity là giả định; thứ tự xếp hạng có thể thay nếu thay các giả định này.')
p('Hướng phát triển sau bảo vệ: thu thập tồn và chi phí thật, dùng phân vị sai số tích lũy cho SS, tối ưu lịch nhận nhiều kỳ, xây cơ chế đồng bộ tồn/ngân sách xuyên ngày và xác thực người dùng. Các hướng này không được mô tả như chức năng đã triển khai.')
#26
page('25 Phân công và đối chiếu yêu cầu')
table(['Gói việc','Chủ trì','Đối chiếu'],[['Dữ liệu và EDA','Đặng Hoàng Hải','Bùi Hoán kiểm tra khóa, tổng, biểu đồ.'],['Đặc trưng và dự báo','Đặng Hoàng Hải','Bùi Hoán kiểm tra chia thời gian và rò rỉ.'],['Chính sách và phân bổ','Bùi Hoán','Hải kiểm tra công thức và ví dụ.'],['Mô phỏng và SQLite','Bùi Hoán','Hải đối chiếu cân bằng và ngân sách.'],['App và tích hợp','Bùi Hoán','Hải tích hợp dự báo và rà luồng.'],['Kiểm thử và báo cáo','Cả hai','Rà chéo, nắm kiến trúc chung, diễn tập bảo vệ.']],[2.0,1.8,2.4])
table(['Góp ý cần hoàn thiện','Bằng chứng trong bản v2'],[['Ghi đúng phạm vi forecast','Mục 6–7; 4 origin, 60.000 dự báo; CSV có origin/date/store/item.'],['Thử phân bổ cải tiến','Mục 10–13; ba cách, chọn trên 2016, giữ cả kết quả bất lợi.'],['Đơn chờ ngoài kỳ','Mục 9 và ca test_receipt_window; cột pipeline riêng.'],['Thống nhất app/notebook','Module dùng chung, notebook kiểm chứng sáu chỉ tiêu.'],['Cập nhật báo cáo phần mềm','Mục 14–23; kiến trúc, DB, ảnh thật, ví dụ, kiểm thử, hướng dẫn.'],['README và BAT','Đều có trong bộ chạy; hướng dẫn Anaconda không phụ thuộc BAT.']],[2.1,4.1])
p('Kết luận: hệ thống đã tích hợp dự báo, đề xuất và phê duyệt cục bộ, so sánh kịch bản và lưu vết quyết định. Cân đối được chọn từ thực nghiệm phát triển; lợi ích biên được thử nhưng chưa thắng tổng tiêu chí chọn. Giá trị của DSS là tạo phương án có cơ sở và giải thích được, không bảo đảm luôn hơn mọi chính sách trong mọi điều kiện.')
#27
page('Tài liệu tham khảo và danh mục bàn giao')
p('[1] Kaggle. Store Item Demand Forecasting Challenge. https://www.kaggle.com/competitions/demand-forecasting-kernels-only/data')
p('[2] Hyndman, R. J. và Athanasopoulos, G. Forecasting Principles and Practice, ấn bản 3. Time series cross-validation. https://otexts.com/fpp3/tscv.html')
p('[3] scikit-learn 1.8. HistGradientBoostingRegressor. https://scikit-learn.org/1.8/modules/generated/sklearn.ensemble.HistGradientBoostingRegressor.html')
p('[4] Streamlit. Install using command line. https://docs.streamlit.io/get-started/installation/command-line')
p('[5] Oracle Inventory User’s Guide. Reorder Point Planning. https://docs.oracle.com/cd/E18727-01/doc.121/e13450/T291651T292324.htm')
p('Các quy tắc giả định, heuristic, giao thức lựa chọn và số liệu mô phỏng là thực nghiệm của dự án; không gán cho tài liệu tham khảo. Nguồn công thức kiểm thử và số liệu là mã/CSV đi kèm.')
table(['Thư mục hoặc file','Nội dung'],[['app.py, src/','Mã app và module nghiệp vụ dùng chung.'],['data/, models/','CSV gốc và artifact HGB120/sigma/metadata.'],['research.py, notebook','Mã tái lập và notebook đã thực thi.'],['results/','Forecast, phát triển, final, sensitivity, decision example và checks v2.'],['reports/','Log chạy thật và log kiểm thử.'],['assets/','Biểu đồ từ CSV và ảnh giao diện chạy thật.'],['tests/','Unit, hồi quy, AppTest; bài kiểm tra ngân sách và lịch nhận.'],['README, requirements, BAT','Cài đặt/chạy và phiên bản thư viện.'],['legacy/progress_I/','Kết quả/báo cáo cũ để đối chiếu, không dùng làm số v2.'],['HOC_CACH_DUNG_APP.md','Demo và câu hỏi bảo vệ; giới hạn vận hành.']],[2.0,4.2])
p('SHA-256 của ba CSV dữ liệu, phiên bản môi trường, cấu hình và mốc đánh giá được ghi trong results/summary_v2.json. Số đo v2 lấy trực tiếp từ CSV thực thi; báo cáo không thay thế file kết quả chi tiết khi kiểm tra tái lập.')
#28 appendix complete item stats
page('Phụ lục Thống kê đủ 50 mặt hàng')
p('Tổng lượng bán 2013–2017 gộp 10 cửa hàng; trung bình một cửa hàng trong một ngày. Không suy ra giá, lợi nhuận hoặc mức quan trọng từ thứ tự mã.')
g=data.groupby('item').sales.agg(['sum','mean'])
rows=[]
for i in range(1,26):
 a=g.loc[i];b=g.loc[i+25];rows.append([i,num(a['sum']),num(a['mean'],2),i+25,num(b['sum']),num(b['mean'],2)])
table(['Item','Tổng','TB ngày','Item','Tổng','TB ngày'],rows,[.5,1.8,.8,.5,1.8,.8])
# Remove title/paragraph border residue inherited from the default template.
for style in doc.styles:
    for border in list(style.element.iter(qn('w:pBdr'))):
        border.getparent().remove(border)
for border in list(doc.element.iter(qn('w:pBdr'))):
    border.getparent().remove(border)
doc.core_properties.title='Hệ hỗ trợ quyết định bổ sung hàng hóa dựa trên dự báo nhu cầu bán hàng'
doc.core_properties.author='Nhóm 12 — Đặng Hoàng Hải và Bùi Hoán'
doc.core_properties.subject='Báo cáo hoàn thiện phiên bản 2 với kết quả thực nghiệm tái lập'
doc.save(ROOT/'report.docx')
print(ROOT/'report.docx')
