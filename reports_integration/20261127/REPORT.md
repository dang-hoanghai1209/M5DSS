# Kiểm chứng tích hợp M5DSS — 27/11/2026

## Phạm vi và nguồn mã

Repo gốc thực tế: `D:\DSS\saved\DA_Nhom12_V3`. Không có `AGENTS.md`
trong repo hoặc các thư mục cha đã kiểm tra. Không dùng bản BTCK để suy đoán.
Trước tích hợp, main và working tree sạch tại
`b365366c08616198ed5f7e1b20012cd91d2b65b3`.
`git pull --ff-only m5dss main` trả về Already up to date.
Remote đã xác minh: `https://github.com/dang-hoanghai1209/M5DSS.git`.

Hai đầu vào được merge nguyên lịch sử trên `codex/integrate-m5-ui-20261127`:

- UI: `79b2caf90ce0904a10c9a57052bd32627966a9df`, chứa `99f71ac`.
- M5: `48c62c1e5e14bd0b6f69bf8cde376f1ac142a4ae`.

Không có conflict. Commit ghép trước khi thêm công cụ/bằng chứng tích hợp:
`3bb363b6cc693469b3c187766a65bdbdeaa11ad4`.
Không sửa công thức, model, tham số hay lựa chọn chính sách.
Thay đổi thêm: cho browser smoke nhận `DSS_BROWSER_OUTPUT`, thêm
`verify_m5_integration.py`, 5 test của bộ đối chiếu và ignore bằng chứng lớn/log.

## Review diff và API

Đã đọc diff app/test/M5 và toàn bộ runner study. Mặc định vẫn là trajectory,
Cân đối, safety none, model đóng gói HGB120_train2016_v2. App vẫn gọi
`src.decision.decide`, mô phỏng gọi cùng adapter; không đổi policy/simulation/
forecast lõi. M5ForecastService giữ giao diện dự báo; A/B/C được chạy replay
bằng wrapper trên các origin đã khóa. Giá kế hoạch của D/E vẫn là giả định
biết trước tại origin, không biến thành dữ liệu tồn kho thật.

Runner `research_m5_steps_4_6.py` chỉ có chế độ full study, gồm fit D/E và
96 ca. Đã đọc runner và API thực tế, không gọi full study. Công cụ tích hợp
chỉ dùng `validate_mvp`, `locked_protocol`, `_settings`, M5ForecastService và
`simulate` hiện có. `--help` của công cụ mới mô tả rõ phạm vi chỉ replay/pilot.

## Kết quả chạy mới trên mã đã ghép

- QA cuối: `python -B run_qa.py`, 80 tests, failures/errors/skipped = 0,
  exit 0, 26.881s; 75 lần mở Repository đều qua guard DB tạm.
  Lần QA đầu trước khi thêm 5 test công cụ: 75/75, cũng exit 0.
- Browser thực bằng Edge có sẵn: 8/8 luồng, exit 0; máy chủ riêng và DB tạm.
  Có chọn cửa hàng 10/mặt hàng 50 rồi xuất toàn chuỗi 500 dòng; đổi budget
  chặn xuất và duyệt phương án cũ; duyệt một lần làm phương án hết hiệu lực;
  dự báo 30 ngày và mô phỏng Fixed–DSS chạy được. Đã xem ảnh plan_summary
  và simulation; không coi ảnh viewport là kiểm tra toàn bộ layout.
- M5: CSV thật có hash khớp MVP; mapping đủ 500 chuỗi và đúng thứ tự.
  Replay A/B/C trên 4 origin test khóa: max sai khác dự báo A=0,
  B=C=7.105427357601002e-15, trong tolerance 1e-10.
  Đối chiếu 9 dòng metric 7/14/30 ngày; không fit lại validation.
  Mọi trường protocol hiện tại khớp bản khóa, ngoại trừ đường dẫn nơi ghi/đọc.

Pilot mới B/Base: 01/01/2015, 90 ngày, 500 chuỗi, 13 kỳ review.

| Chỉ tiêu | Chạy mới | Sai khác với bàn giao |
|---|---:|---:|
| Fill rate | 0.8206900199213722 | 0 |
| Lost units | 10.171 | 0 |
| Operating cost | 170.136.673 VND | 0 |
| Tiền mua | 642.161.000 VND | 0 |
| Phí đặt | 90.580.000 VND | 0 |
| Cash outflow | 732.741.000 VND | 0 |
| Budget/review | 77.769.029,5890411 VND | 0 |
| Review spend lớn nhất | 65.741.000 VND | 0 |
| Stock balance error | 0 | 0 |

Toàn bộ 30 trường số (trừ thời gian chạy), metadata, cấu hình review và
90 dòng lịch sử khớp. Đã tái dựng độc lập từng ngày theo từng cặp từ lượng
đặt đã ghi và sales thực: nhận trước demand, không âm, không vượt capacity/
budget, cân bằng hàng hóa; tổng served + lost = demand, chi phí cộng đúng.
A/C dùng B sigma trong kiểm tra wrapper dự báo; sigma không tham gia dự báo
và không tác động lượng đặt khi safety none. Pilot B dùng sigma B lưu sẵn.

Hash 72 file được bảo toàn trước/sau: raw M5, MVP models/results, batch study,
model/kết quả DSS đóng gói, trajectory và supplementary. Không chạy lại
batch 96 ca, không huấn luyện mới, không ghi/đọc DB vận hành để làm fixture.
Kết quả M5 vẫn hồi cứu 2015 đã được xem, với chi phí/tồn/capacity giả định;
không suy ra hiệu quả tốt hơn hay kiểm định ngoài mẫu mới.

## Phân biệt bằng chứng cũ/mới và phạm vi push

`results_m5_steps_4_6_v1/` và bằng chứng UI trong `reports_refinement/` là
bản bàn giao từ các nhánh, giữ nguyên. Kết quả chạy mới chỉ ở thư mục này.
Người dùng đã cho phép giữ hai log nhỏ có sẵn trong lịch sử UI; không rewrite
commit đầu vào. Log tích hợp mới, ảnh browser mới và lần lỗi trung gian được
giữ local, không stage/push. Protocol và các bảng kết quả nhỏ được giữ.
Audit object mới xác nhận không có raw M5, model M5, DB hay CSV >1 MiB;
CSV lớn nhất của hai nhánh là simulation_metrics.csv, 413.156 byte/96 ca.
Các dữ liệu/model DSS cũ đã có trên main không phải nội dung mới thêm.

Lần đối chiếu đầu gặp lỗi công cụ: metadata rỗng trong CSV được pandas đọc
thành NaN rồi bị nhận nhầm là metric số. Đã sửa phân loại, thêm test tái hiện
và test không bỏ qua metric thiếu/sai; không đổi thuật toán để làm test xanh.
Thư mục `failed_m5_csv_metadata/` giữ lần thất bại, bị ignore, không thay PASS.

## Bằng chứng và chạy lại

- `qa/latest_tests.json`: lệnh, môi trường, exit code, số test và tên log local.
- `browser/result.json`: 8 luồng chạy mới; `browser/server.log` và ảnh ở local.
- `m5/verification.json`: đối chiếu metric/protocol, hash và bất biến.
- `m5/pilot_90_day.csv`, `m5/pilot_90_day_history.csv`, `m5/review_checks.csv`.
- `m5/execution.log`: toàn bộ log M5 mới, local, không push.
- `push_scope.json`: audit phạm vi Git trước commit bằng chứng.

```powershell
$env:DSS_QA_OUTPUT='reports_integration/NEW_RUN/qa' # tạo thư mục này trước
python -B run_qa.py
$env:DSS_BROWSER_OUTPUT='D:\DSS\saved\DA_Nhom12_V3\reports_integration\NEW_RUN\browser'
$env:BROWSER_EXECUTABLE='C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'
python -B tests/browser_smoke.py
$env:OMP_NUM_THREADS='4'
python -B verify_m5_integration.py --output-dir reports_integration/NEW_RUN/m5
```

Công cụ M5 từ chối output có sẵn hoặc chồng lấn input. Muốn chạy lại phải
dùng tên run mới, giữ dữ liệu/model MVP ở local. Kết quả đủ điều kiện gate
fast-forward/push; trạng thái push thực tế được xác nhận riêng bằng ref remote,
không suy ra push thành công từ báo cáo này.
