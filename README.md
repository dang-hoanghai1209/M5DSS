# DSS bổ sung hàng hóa theo quỹ đạo

Nhóm 12 — Đặng Hoàng Hải, Bùi Hoán. Release `trajectory-1.1`.
HGB120 và dataset gốc giữ nguyên. Bản này sửa quyết định nhập hàng và bằng
chứng, không phải model mới. Không cam kết hiệu quả tốt hơn bản gốc.

## Chạy app

Python 3.11 hoặc 3.12, phiên bản thư viện trong requirements.txt. QA mới ghi
rõ Python 3.11.8 Windows; log Linux cũ không chứng nhận Windows.

```powershell
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Cũng có CAI_DAT_WINDOWS.bat và CHAY_APP_WINDOWS.bat. SQLite mặc định
runtime/app.sqlite; DSS_DB_PATH đổi đường dẫn. Không xóa/đổi DB đang dùng.
Snapshot ngày độc lập, không phải ledger tồn liên tục. Không thêm login/ERP/POS.

## Quyết định hiện tại

Lost sales; nhận hàng trước nhu cầu. Origin k=0; đơn mới về k=L; bảo vệ [0,L+R).
service_need là lượng nguyên nhỏ nhất tránh thiếu danh định sau ETA, không
bù nhu cầu mất trước ETA. Phân bổ toàn chuỗi 500 cặp, không theo bộ lọc.
Capacity là giới hạn lượng đặt, không phải sức chứa.

Xem [phương pháp](METHOD_TRAJECTORY.md) và [báo cáo thực nghiệm](reports_trajectory/REPORT_TRAJECTORY.md).
Before/after dùng quantity thực cấp. Unfunded/unallocated là mục tiêu chưa
cấp, không mặc định do ngân sách. Dự báo trang đề xuất vẫn là HGB120.

Cân đối/rủi ro/Lợi ích biên legacy giữ để đối chiếu trên need mới. V0 nguyên
trạng nằm trong baseline/original và runner. Phản thực tế dùng giảm penalty
thiếu trừ tăng holding/phí, không b/lambda tồn cuối kỳ, không tối ưu toàn cục.
Mặc định allocation đọc development_selection.json, không chọn theo evaluation.

Mặc định riêng: policy **quỹ đạo** (thiết kế lost sales), allocation **Cân đối**
(Q2 chọn giữa V1/V2), safety **none** (thiết kế/ablation đã khóa), model
**HGB120_train2016_v2** (giữ nguyên). V1 thắng V2 trên development KHÔNG chứng
minh V1 tốt hơn V0. Không tự bật buffer sau evaluation.

V0–V1 thay cả need, buffer và priority pre-ETA → post-ETA: so sánh các gói
chính sách. V1–V2 giữ need/none/ngoại sinh/chi phí, thay allocator. Chẩn đoán
nhỏ trong results_supplementary là POST-EVALUATION, không chọn lại mặc định.

Đề xuất và mô phỏng dùng src.decision.decide và Settings đầy đủ. Cấu hình
phi ngân sách chia sẻ sau khi tính/chạy; đổi tham số chặn xuất/duyệt cũ.
Mô phỏng không dùng inventory/PO snapshot của đề xuất, không hứa cùng kết quả
nếu trạng thái khác. Forecast demand_factor khác actual shock. Lead10 trong
app được biết trước, không mô phỏng chậm giao bất ngờ. Residual dựng quanh
forecast tại từng Origin, kiểm tra model/pairs/labels; nếu không hợp lệ thì
fallback có cảnh báo và review_configurations ghi từng lần.

Dự phòng mặc định none. z chỉ dùng legacy_margin: cộng ceil(z*sigma*sqrt(H))
vào service_need, chưa hiệu chỉnh và có thể đặt dư. Residual chỉ dùng artifact
đủ điều kiện; thiếu thì fallback có nhãn. Q1 không đủ đường độc lập, chưa đưa
V3 vào đánh giá/mặc định. Với allocator danh định, margin không tự có lợi ích.

## Bằng chứng và lịch sử

- `results_trajectory/`: protocol khóa, calibration, development/selection,
  evaluation, stress, nghiệm vét cạn, hiệu năng và log.
- `reports_trajectory/`: QA JSON/log, browser thực, notebook log và báo cáo mới.
- `reports_refinement/`: QA/browser/notebook và báo cáo vòng 1.1; trạng thái
  Word tạo/render/kiểm tra ghi riêng, không suy ra hoàn tất từ việc có DOCX.
- `02_Quyet_dinh_theo_quy_dao.ipynb`: notebook mới có output thật, chạy lại
  một ca 30 ngày và đối chiếu 12 metric với runner.
- `results/`, `reports/`, notebook 01, Report_G12.docx, assets/ui: lịch sử v2,
  không chứng nhận thuật toán mới. Word 1.1 có file mới UNRENDERED; thiếu
  LibreOffice soffice.exe trên PATH nên chưa render/kiểm tra trang, xem status.
- `baseline/original/`: snapshot 97 file bất biến và môi trường; không có DB.
- `legacy/Progress_I/`: nghiên cứu cũ hơn, không điều khiển app.

2017 đã từng được xem. Q1 calibration, Q2 development, Q3–Q4 đánh giá hồi cứu
đã khóa, KHÔNG blind test. Mô phỏng cấp budget mỗi review, không rollover;
app cộng ledger trong snapshot. Không nối dài hay credit thu hồi cuối kỳ;
báo cáo riêng tồn/pipeline theo giá vốn. Operating cost = holding + penalty
+ phí; cash outflow = purchase + phí. Không gọi là lợi nhuận.

## Kiểm chứng

```powershell
python -B run_qa.py
python -B execute_notebook.py
python -B tests/browser_smoke.py
```

QA đặt DSS_DB_PATH tạm và chặn Repository ngoài thư mục tạm. Browser có thể
cần BROWSER_EXECUTABLE trỏ Chromium đã cài; không đóng tiến trình người dùng.
AppTest không được gọi là browser-render.

`run_study.py` từ chối ghi đè protocol đã có. Muốn tái lập toàn bộ, dùng bản
sao nghiên cứu và thư mục kết quả phiên bản mới; khóa giao thức trước khi chạy.
Không xóa bằng chứng cũ. `research.py`/`train_models.py` là pipeline huấn luyện
lịch sử, không cần chạy. `build_report.py` chỉ dành báo cáo v2, không trajectory.

Gói cuối không có DB/cache/môi trường ảo. Manifest không thay kiểm chứng.
Người duyệt tự khai, không xác thực; chưa phải hệ thống vận hành nhiều người.

## Thử nghiệm dự báo trên M5

Tải và giải nén `sales_train_evaluation.csv`, `calendar.csv`, `sell_prices.csv`
từ [M5 Forecasting](https://www.kaggle.com/competitions/m5-forecasting-accuracy/data).
Kiểm tra [điều khoản cuộc thi](https://www.kaggle.com/competitions/m5-forecasting-accuracy/rules)
trước khi sử dụng hoặc chia sẻ dữ liệu.

```powershell
python -m pip install -r requirements-dev.txt
python research_m5.py --data-dir data_m5
```

Mã kiểm tra lịch từ 29/01/2011 đến 19/06/2016. Nhãn sales trong CSV chỉ đến
22/05/2016 (`d_1941`). Các mốc dự báo M5 dùng ngày thật trong lịch.
Chương trình khóa mốc đánh giá, tham số và hash dữ liệu vào
`results_m5/protocol_locked_m5.json` trước khi huấn luyện. Dùng
`results_m5/series_mapping.csv` để tra mã số nội bộ. Tập gồm 500 sản phẩm,
mỗi sản phẩm lấy một cặp cửa hàng–sản phẩm. Điều kiện chọn gồm có giá tuần đầu
và phân tầng theo danh mục, doanh số trước mốc huấn luyện. Số 0 khi đã có giá
vẫn được giữ làm số bán quan sát. Giá tuần đầu chỉ là dấu hiệu mặt hàng có bán,
không xác minh được tồn kho thực tế mỗi ngày.

Kết quả A (Seasonal Naive 7), B (HGB120), C (LightGBM) có trong
`results_m5/forecast_metrics.csv` và `results_m5/forecast_predictions.csv`.
`results_m5/forecast_delta_c_minus_b.csv` ghi chênh lệch LightGBM trừ HGB120.
Các mô hình dùng 12 đặc trưng hiện tại và các mốc 7/14/30 ngày. RMSSE được
tính theo từng chuỗi và mỗi mốc rồi lấy trung bình không trọng số, bỏ chuỗi
có mẫu số bằng 0. Cột `rmsse_origin_series_n` ghi số quan sát được tính.
Đây là thước đo của thử nghiệm tập con. MVP chỉ đánh giá dự báo.

Mô hình được lưu trong `models_m5/`. Mỗi lần chạy cần hai thư mục
`models_m5/` và `results_m5/` chưa tồn tại. Chuyển các thư mục của lần chạy
trước sang vị trí lưu riêng để chạy lại.

Các bước 4-6 (D/E dùng giá-sự kiện, mô phỏng A-E và Fixed, kiểm thử rò rỉ/cân
bằng) được mô tả trong [M5_STEPS_4_6.md](M5_STEPS_4_6.md). Runner mới chỉ đọc
artifact MVP và ghi vào `models_m5_steps_4_6_v1/` cùng
`results_m5_steps_4_6_v1/`; không thay `models/`, `results/`, `models_m5/` hoặc
`results_m5/`. Kết quả 2015 là hồi cứu đã được xem ở MVP, không phải blind test.
