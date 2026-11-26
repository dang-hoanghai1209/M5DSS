# Báo cáo triển khai quyết định theo quỹ đạo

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
blind. Selection khóa trước evaluation: V1_path.
Development cost V1=3,209,312,260,
V2=3,980,674,926 VND.

Tổng dưới đây cộng 8 cửa sổ/kịch bản, không phải một chuỗi vận hành liên tục.

| Variant | Operating cost VND | Lost units | Purchase VND | Order fees VND | Cash VND |
|---|---:|---:|---:|---:|---:|
| Fixed | 4,443,563,744 | 461,054 | 102,240,008,000 | 353,680,000 | 102,593,688,000 |
| MA28_path | 5,354,308,541 | 614,905 | 89,877,208,000 | 399,320,000 | 90,276,528,000 |
| V0_original | 4,358,088,116 | 475,573 | 91,618,715,000 | 400,000,000 | 92,018,715,000 |
| V1_path | 5,301,371,450 | 610,653 | 88,309,207,000 | 398,840,000 | 88,708,047,000 |
| V2_counterfactual | 6,028,804,965 | 786,552 | 88,246,615,000 | 322,060,000 | 88,568,675,000 |


Các metric chi tiết fill rate, served, stockouts, average/end inventory,
pipeline/value, pre-first-ETA lost, purchase/fees/holding/penalty, budget,
cash và wall time nằm trong CSV. V1/V2 không có buffer trong ablation danh
định; V0 giữ sigma legacy. V0–V1 còn đổi priority từ thiếu trước ETA sang thiếu
sau ETA (ảnh hưởng bước greedy phần dư của Cân đối), ngoài đổi công thức need.
Đây là so sánh các gói chính sách, không quy toàn chênh lệch cho need, buffer
hay allocator riêng lẻ. V1–V2 giữ need/none/ngoại sinh/chi phí và thay allocator.
Không retune theo kết quả cuối.

## Độ đúng và hiệu năng

40 bài vét cạn: 2 bài có gap dương;
max gap=0.722522803, mean gap=0.027156665 VND trong bài giá
nhỏ. Không ngoại suy gap này sang 500 cặp. Heuristic không tối ưu toàn cục.
500 cặp, một kịch bản, một quyết định: 1.601s
trên môi trường đã ghi. Không coi là benchmark nhiều máy/p95.
Các bất biến số học đạt trên 80 dòng mô phỏng; simulator assert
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

## QA trajectory 1 lịch sử và lệnh

python -B run_qa.py: 58 tests, failures=0,
errors=0, skipped=0, exit=0.
Lệnh/môi trường/log chi tiết trong latest_tests.json và log được tham chiếu.
python -B execute_notebook.py: notebook 02 có output thật, kiểm tra lại 12
metric trên một lần chạy 30 ngày. python -B tests/browser_smoke.py:
exit=0; browser thực riêng, DB tạm rõ ràng. Lần đầu
Playwright thiếu browser revision mặc định; dùng Chromium 1248 đã cài, không
cài/nâng cấp. Không gọi AppTest là browser-render. Failed intermediate QA
logs giữ riêng, không đổi thành PASS.

## Giới hạn và phần chưa hoàn thành

Chưa có calibration đủ tin cậy, chưa kiểm chứng service level, chưa dữ liệu
giá/penalty/capacity/tồn thực. Concurrency chỉ kiểm tra hai luồng SQLite,
không chứng nhận tải phân tán. Không nối dài mô phỏng, không terminal credit;
purchase bao gồm đơn chưa về cuối kỳ, xem pipeline riêng. Ngân sách mỗi
review không rollover; app ledger trong snapshot khác cơ chế đó.

Ở lần bàn giao trajectory-1, Word chưa được tạo/render. Vòng 1.1 kiểm tra lại
khả năng thực tế, không giữ nhận định cũ rằng marker thiếu: marker và renderer
có trong skill documents; dependency runtime/render được kiểm tra riêng.
Report_G12.docx giữ nguyên là lịch sử. Trạng thái Word mới và QA 1.1 nằm trong
reports_refinement/REPORT_REFINEMENT.md và word_status.json; không dùng file
Word đang mở của người dùng và không suy ra hoàn tất từ sự tồn tại DOCX.

## Chỉnh lý sau evaluation

Mặc định: policy quỹ đạo do thiết kế, Cân đối do Q2 chọn giữa V1/V2, none do
ablation đã khóa, HGB120_train2016_v2 giữ nguyên. Không xem V1 thắng V2 là
thắng V0. Kết quả evaluation trong bảng trên giữ nguyên. Chẩn đoán giới hạn
ở results_supplementary là POST-EVALUATION, không dùng chọn lại mặc định.
Xem reports_refinement/REPORT_REFINEMENT.md về hiệu ứng có điều kiện và tương
tác, cấu hình chung, metadata/schema mới và kiểm chứng đang áp dụng.

## File và đối chứng

Mã chính: src/inventory.py, policy.py, allocation.py, uncertainty.py,
provenance.py, storage.py, simulation.py; app và runner/test cập nhật tương
ứng. Baseline nguyên trạng/hash/môi trường ở baseline/original; data/model
được đối chiếu hash không thay đổi. Không đọc/ghi DB vận hành để làm fixture.
Manifest chỉ phục vụ toàn vẹn, không thay bằng chứng tính đúng/hiệu quả.
