# Nhóm 12 — DSS bổ sung hàng hóa phiên bản 2

Nhóm: Đặng Hoàng Hải (nhóm trưởng), Bùi Hoán.
Dự án nghiên cứu: dự báo nhu cầu và hỗ trợ quyết định bổ sung hàng theo cửa hàng–mặt hàng.
Có app chạy cục bộ, notebook, dữ liệu mẫu đầy đủ, mô hình huấn luyện, thực nghiệm và báo cáo.

## 1. Cài và chạy trên Windows bằng Anaconda Prompt

Khuyến nghị Python 3.12, đúng môi trường đã kiểm thử. Giải nén toàn bộ vào thư mục có đường dẫn ngắn, ví dụ D:\DSS\Store_DSS. Không chạy trong ZIP.

```bat
conda create -n dss-final python=3.12 -y
conda activate dss-final
cd /d D:\DSS\Store_DSS
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Mở http://localhost:8501 và giữ terminal chạy. Dừng bằng Ctrl+C.
Lần sau chỉ cần activate môi trường, cd đúng thư mục rồi chạy lệnh cuối.
VS Code dùng cùng môi trường Python này; không dùng Run Python File để mở Streamlit.
Nếu port bận: `python -m streamlit run app.py --server.port 8502`.

Nếu đã có Python 3.12 trong PATH, có thể chạy CAI_DAT_WINDOWS.bat rồi CHAY_APP_WINDOWS.bat.
BAT chỉ là lệnh tiện ích, không bắt buộc. Nếu Gmail chặn BAT trong ZIP, gửi bộ đầy đủ qua Drive; không đổi đuôi để giả loại file.
Không cần tài khoản Kaggle hoặc API key để mở app. CSV và model đều có trong gói.

## 2. Chạy demo và dùng đúng dữ liệu

1. Giữ ngày đánh giá 01/04/2017; chọn cửa hàng 1 và mặt hàng 1.
2. Dự báo: thử 7/14/30 ngày và ba phương pháp; xuất CSV.
3. Tồn kho: sửa on_hand=20 rồi Lưu. Có thể nhập CSV store,item,on_hand; chỉ các dòng được cung cấp sẽ được cập nhật.
4. Thêm đơn chờ 1.000 đơn vị, ngày về 15/05/2017. Kỳ bảo vệ L=7,R=7 chỉ đến 14/04: đơn này vẫn xuất hiện trong tổng pipeline nhưng không được trừ khỏi lượng cần kỳ hiện tại.
5. Đề xuất: tính phương án. Bộ lọc chỉ thay phần xem/xuất; phân bổ luôn chung 500 cặp.
6. Thử ngân sách 0, 100 triệu rồi mức cơ sở khoảng 3,18 tỷ VND. Đơn vị nhập là đồng; +/- tăng giảm 10 triệu. Xem need, quantity, capacity_gap, unfunded và reason.
7. Điền người duyệt và lý do, xác nhận toàn bộ kế hoạch. Hoặc từ chối phương án. App chỉ ghi đơn cục bộ, không mua thật.
8. Tính lại: lượng đã duyệt được trừ khỏi hạn mức tổng của snapshot. Sửa tồn/đơn chờ khiến kế hoạch cũ bị chặn.
9. Mô phỏng: chọn 01/04/2017, 91 ngày, Base, tỷ lệ ngân sách 1, L=7, phân bổ Cân đối để khớp hàng Base trong results/selected_comparison.csv.
10. Chạy thêm BudgetMinus30, DemandPlus20, LeadTime10. Đổi tham số phải bấm chạy lại; xuất kết quả cũ bị khóa.

Mỗi ngày đánh giá là một snapshot/phiên quyết định độc lập và được coi là ngày đến kỳ xem xét. L/R dùng xác định kỳ bảo vệ; không có lịch đặt ngoài chu kỳ trong snapshot. Không chuyển tồn, đơn hoặc ngân sách từ snapshot ngày A sang B. Mô phỏng mới cập nhật tồn liên tục theo ngày và đặt mỗi 7 ngày.
Ngân sách trên màn hình đề xuất là hạn mức tổng của snapshot, không phải khoản bổ sung mỗi lần tính. Chỉ kế hoạch được duyệt mới ghi chi phí vào budget_ledger; tạo nháp, từ chối, nhận hàng không cấp lại ngân sách. Đơn nhập tay/demo được coi là cam kết có trước snapshot và không ghi ngược chi phí vào hạn mức này. Thay hạn mức không được thấp hơn phần đã duyệt.
Đơn về hôm nay được tính một lần khi lập kế hoạch; thao tác nhận hàng chuyển từ pipeline sang on_hand một lần. Đơn quá hạn phải nhận hoặc cập nhật lịch với lý do trước khi tính.

## 3. Tái lập thực nghiệm

```bat
python research.py
python make_figures.py
python checks.py
python -m unittest discover -s tests -v
```

research.py huấn luyện lại HGB60/HGB120, đánh giá baseline, chọn phương pháp phân bổ trên 2016, rồi chạy 48 mô phỏng cuối và 9 ca độ nhạy. Các số trong results/ là kết quả đã chạy thật. Thời gian tùy máy. Chênh lệch nhỏ theo nền tảng được công bố, không ép số giống bản cũ.
App không huấn luyện trong mỗi lần chạy; model đi kèm dùng scikit-learn 1.8.0. Chỉ nạp model do dự án tạo, không nhận joblib từ nguồn ngoài.
train_models.py dùng cùng hàm huấn luyện, chỉ cập nhật model và bảng dự báo; nếu thay model phải chạy research.py để cập nhật toàn bộ mô phỏng rồi khởi động lại app để xóa cache model.

Notebook:
```bat
python -m pip install -r requirements-notebook.txt
python -m jupyterlab
```
Mở 01_Phan_tich_va_thuc_nghiem.ipynb trong chính Store_DSS và Run All.
RUN_FULL_EXPERIMENTS=False mặc định đọc CSV đã chạy; ô cuối vẫn chạy lại mô phỏng 91 ngày bằng cùng hàm của app và so sánh sáu chỉ tiêu. Đặt True để tái lập toàn bộ huấn luyện và mô phỏng.
Có thể dùng `python execute_notebook.py` để thực thi các ô bằng IPython trong một tiến trình, lưu rich outputs và dừng khi có lỗi. Notebook đi kèm đã được thực thi theo cách này vì môi trường tạo gói hạn chế ZMQ.

## 4. Phương pháp và phạm vi kết quả

- Train forecast: 23 origin đầu tháng 02/2014–12/2015. Validation: đầu bốn quý 2016. Refit: 35 origin đến 12/2016. Test: 01/01,01/04,01/07,01/10/2017, mỗi origin 30 ngày × 500 chuỗi = 60.000 dự báo, không phải toàn năm.
- Forecast chỉ đọc trước origin. Dự báo 2018 không có sales thực để đánh giá. H=7/14 là phần đầu cửa sổ 30 ngày.
- Các giả định thống nhất: mean_reference là trung bình năm lịch trước; tồn mô phỏng ceil(14*mu); Fixed ceil(7*mu); capacity ceil(14*mu); ngân sách 1,10*sum(7*mu*cost); giá 10.000+1.000*(item mod 10).
- Holding=0,001*giá*tồn cuối ngày; shortage=0,5*giá*lost; phí=20.000/dòng có đặt. Operating cost không bao gồm tiền mua. Không kết luận lợi nhuận.
- SS(H)=ceil(z*sigma*sqrt(H)), ROP=D_L+SS(L), S=D_(L+R)+SS(L+R), need=max(0,ceil(S-IP_protection)). Sigma là xấp xỉ; z không bảo đảm fill rate 95%.
- IP_protection chỉ gồm tồn và đơn về trong [origin,origin+L+R-1]. Tổng pipeline vẫn giữ. Hàng ngoài kỳ có thể gây dư ở kỳ sau; chưa tối ưu lịch nhận đa kỳ. Ngày thiếu hiển thị là dự kiến khi chưa thêm đơn đề xuất.
- Cân đối: chia theo tỷ trọng chi phí trước, rồi cấp phần dư theo rủi ro. Rủi ro: xếp theo thiếu sớm. Lợi ích biên: phân bổ các khối thiếu theo ngày sau ngày đơn mới có thể về, chấm lợi ích thiếu tránh được trừ giữ hàng trên chi phí mua và phí mở dòng. Các phương án đều là heuristic.
- Trọng số ưu tiên mặt hàng mặc định 1 vì không có thông tin quan trọng kinh doanh. API plan(...,item_weights=...) cho phép trọng số do nghiệp vụ cung cấp; chưa dùng trọng số giả để làm đẹp kết quả.
- Fixed luôn phân bổ theo rủi ro, không thay theo dropdown của DSS. Cùng đầu vào ngân sách, cung ứng, chi phí, nhu cầu trong mỗi lần so sánh.
- Chọn phân bổ bằng tổng operating cost ở 01/04 và 01/10/2016, 90 ngày, 70% ngân sách. Model development fit đến 2015; sigma chỉ tháng 1/2016. Khóa chọn trước đánh giá v2/2017.
- Q2/2017 đã được xem ở đợt I; Q3/Q4 là mô phỏng chính sách bổ sung, không phải toàn bộ dataset hoàn toàn chưa từng xem. Không tinh chỉnh theo kết quả v2 cuối.
- Cú sốc tăng nhu cầu chỉ tác động nhu cầu thực; dự báo tiếp tục dùng lịch sử gốc, không học thích nghi cú sốc.

## 5. Cấu trúc

app.py — giao diện và điều phối.
src/data.py — đọc/kiểm tra dữ liệu.
src/forecast.py — đặc trưng và dự báo.
src/policy.py — chính sách, lịch nhận, phân bổ.
src/storage.py — SQLite, revision, duyệt/từ chối, ngân sách, audit.
src/simulation.py — mô phỏng dùng chung.
src/experiments.py — giao thức train/validation/final, chọn phân bổ và độ nhạy.
results/ — kết quả v2 và giao thức lựa chọn.
models/ — mô hình và metadata.
assets/ — biểu đồ và ảnh giao diện thực tế.
reports/ — log chạy/kiểm thử.
report.docx — báo cáo cuối kỳ.
legacy/progress_I/ — báo cáo và kết quả đã nộp trước, không dùng làm số mới.

## 6. Lưu trữ và giới hạn

runtime/app.sqlite được tạo khi chạy, không kèm DB người dùng trong ZIP. Không chép database cũ của đợt I sang bản này: ledger ngân sách v2 bắt đầu trên DB mới; có thể nhập lại CSV tồn sau khi kiểm tra nghiệp vụ. Tắt app rồi sao lưu/đổi tên DB để khôi phục demo; không xóa DB khi app đang chạy. Snapshot mới có tồn/đơn giả định rõ nguồn; không sửa CSV gốc.
Tên người duyệt là thông tin tự khai, chưa có xác thực/phân quyền. SQLite dùng transaction và revision cho xung đột cơ bản; chưa phải ERP nhiều người, không đồng bộ nhiều máy. Có giao diện cập nhật tồn, đơn chờ, sửa lịch, nhận một lần, duyệt/từ chối; chưa sửa lượng từng dòng trực tiếp trước duyệt. Muốn thay phương án thì đổi đầu vào và tính lại.
Không cam kết DSS luôn hơn Fixed. Không suy ra nhu cầu bị mất thật, giá thật, lợi nhuận hoặc hiệu quả chuỗi cửa hàng thực từ mô phỏng.

Nguồn: https://www.kaggle.com/competitions/demand-forecasting-kernels-only/data ; https://otexts.com/fpp3/tscv.html ; https://scikit-learn.org/1.8/modules/generated/sklearn.ensemble.HistGradientBoostingRegressor.html ; https://docs.streamlit.io/get-started/installation/command-line

## 7. Kiểm thử trình duyệt và tạo báo cáo (tùy chọn)

`tests/browser_smoke.py` là mã đã dùng kiểm tra trình duyệt thật với database tạm; log ở reports/browser_smoke.log và browser_smoke.json. Không cần Playwright để chạy app hoặc unittest. Muốn chạy lại: cài requirements-dev.txt, chạy `python -m playwright install chromium`, rồi `python tests/browser_smoke.py`. Có thể đặt BROWSER_EXECUTABLE để dùng Chromium headless shell đã cài; không đưa browser binary vào ZIP.
`python build_report.py` tạo report.docx từ CSV, ảnh giao diện và log hiện có. Cần python-docx trong requirements-dev.txt. Nếu sửa kết quả, chạy lại figures/notebook/tests và chụp giao diện trước khi tạo lại báo cáo.
