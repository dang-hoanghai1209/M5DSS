# Chỉnh lý cấu hình và bằng chứng trajectory 1 1

## Kết luận và cấu hình mặc định

Policy quỹ đạo (quyết định thiết kế lost sales); allocation Cân đối (Q2 chọn
giữa V1/V2, không V0); safety none (thiết kế ablation đã khóa); model HGB120 /
HGB120_train2016_v2, không thay hoặc fit lại. V1 thắng V2 không chứng minh
V1 tốt hơn V0. V1/V2 vẫn có operating cost cao hơn V0 ở cả 8 ca evaluation cơ sở.
Không tự bật buffer sau khi xem evaluation.

Phiên bản thực tế: {"release_version": "trajectory-1.1", "policy_version": "trajectory-1", "allocation_version": "balanced-risk-1", "model_version": "HGB120_train2016_v2", "calibration_version": "none", "result_schema_version": "trajectory-results-2"}.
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

| variant | operating_cost | lost_units | purchase | ordering_cost | cash_outflow |
|---|---|---|---|---|---|
| Fixed | 4443563744.0 | 461054 | 102240008000.0 | 353680000.0 | 102593688000.0 |
| MA28_path | 5354308541.0 | 614905 | 89877208000.0 | 399320000.0 | 90276528000.0 |
| V0_original | 4358088116.0 | 475573 | 91618715000.0 | 400000000.0 | 92018715000.0 |
| V1_path | 5301371450.0 | 610653 | 88309207000.0 | 398840000.0 | 88708047000.0 |
| V2_counterfactual | 6028804965.0 | 786552 | 88246615000.0 | 322060000.0 | 88568675000.0 |

Đối chiếu hash 20 artifact được bảo vệ, baseline/original và data/model
không đổi. 2017 đã được xem; đây là đánh giá hồi cứu, không blind test.

## Chẩn đoán bổ sung sau evaluation

Khóa protocol trước lần chạy bổ sung: một cửa sổ 2017-10-01, 30 ngày, budget .7,
8 tổ hợp need aggregate/path × buffer none/legacy × priority pre/post;
Cân đối cố định, cùng model/demand/tồn đầu/pipeline/giá/capacity/review/budget.
Aggregate legacy ghép buffer vào target trước khi trừ IP; path legacy cộng
ceil(z*sigma*sqrt(H)) vào service_need. Hai phép ghép khác nhau, không cùng
policy hiệu chỉnh. Hai anchor V0/V1 khớp đúng sáu metric đã công bố. Không dùng
chẩn đoán này chọn lại mặc định; không huấn luyện hay tìm tham số lớn.

| need_mode | buffer_mode | priority_mode | operating_cost | lost_units | purchase |
|---|---|---|---|---|---|
| aggregate | none | pre | 787018766.0 | 93848 | 9065161000.0 |
| aggregate | none | post | 786308800.0 | 93697 | 9065148000.0 |
| aggregate | legacy | pre | 618671228.0 | 70015 | 9412481000.0 |
| aggregate | legacy | post | 618306275.0 | 69984 | 9412466000.0 |
| path | none | pre | 786055453.0 | 93746 | 9065137000.0 |
| path | none | post | 786016709.0 | 93692 | 9065144000.0 |
| path | legacy | pre | 617484683.0 | 69798 | 9414350000.0 |
| path | legacy | post | 617689059.0 | 69867 | 9414347000.0 |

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
gốc. Ở review đầu: 13 dòng dừng do gain
không dương, còn khoảng 2013.990 triệu VND. Bốn
review sau còn dưới 8.000 VND, budget_limited_lines nhiều; objective dự báo
giảm ở từng review nhưng điều đó không đảm bảo operating cost thực tốt hơn.
Phí 20.000 mở dòng nằm một lần trong objective và một lần trong biểu thức
cash (hai vai trò khác nhau, không ghi phí hai lần vào cash). Xem trace để
phân biệt nonpositive và thiếu tiền, không quy toàn chênh lệch V1–V2 cho phí.

## QA thực thi

python -B run_qa.py: 67 tests, failures=0, errors=0,
skipped=0, exit=0; Python 3.11.8, Windows.
Constructor guard từ chối DB ngoài temp. Test nghiệp vụ/kernel/storage/budget,
adapter/metadata/calibration/replay và AppTest được ghi rõ theo tên trong log.
Browser thật: 8 luồng, exit=0, Chromium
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
