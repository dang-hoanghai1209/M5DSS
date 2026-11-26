# Phương pháp quyết định theo quỹ đạo

## Cấu hình và phiên bản vòng chỉnh lý

Release trajectory-1.1; policy trajectory-1 không retune phép tính. Mặc định
policy quỹ đạo do thiết kế; allocation Cân đối do Q2 chọn trong V1/V2; safety
none do thiết kế ablation đã khóa; HGB120_train2016_v2 giữ nguyên. None:
need=service_need, safety_increment=0, z chỉ còn ảnh hưởng chẩn đoán legacy,
không ảnh hưởng need/quantity. Ô z có giải thích, không bị coi là tham số
điều khiển khi none. Residual hợp lệ dùng alpha; fallback legacy dùng z.

V0–V1 không phải ablation riêng need: V0 dùng aggregate+sigma buffer trong
target và priority thiếu trước ETA; V1 dùng service_need, không buffer và
priority thiếu sau ETA. Cân đối chia tỷ lệ rồi phần dư greedy theo priority,
nên đổi priority có thể đổi lượng cấp. V1–V2 giữ cùng need/none và ngoại sinh,
thay allocator; trường priority của V2 chỉ là chẩn đoán, không xếp block mới.
Khác cả phí mở dòng trong objective và điều kiện dừng là một phần allocator.

Schema mới trajectory-results-2 thêm release_version, policy_version,
allocation_version, model_version, calibration_version, result_schema_version.
Simulator version là alias release_version, không v2.0. Không sửa metadata
CSV lịch sử. Policy direct không biết model thì ghi unspecified, adapter
service ghi model thật. Provenance decision-inputs-2 lưu metadata này; replay
đọc cả inputs-1 và inputs-2. Replay payload cũ tái tạo quyết định bằng code
hiện tại nhưng thêm schema/metadata mới, không hứa DataFrame byte-identical.

Adapter src.decision.decide dùng chung prediction/scenario/model metadata.
Settings gồm L/R/z/fee/demand_factor/allocation/safety_mode/alpha/holding_rate/
shortage_rate/budget; model qua service, calibration qua provider. Mô phỏng
gọi provider tại MỖI Origin, không tái dùng đường demand đã dựng ở Origin cũ.
Chưa mô phỏng surprise delivery delay: lead10 là thông tin biết trước.
UI dùng Settings phi ngân sách chung, ngân sách/trạng thái khác có ghi rõ;
thay input phản ứng ngay và làm xuất/duyệt kết quả cũ hết hiệu lực.

Chẩn đoán sau evaluation ở results_supplementary: một cửa sổ 30 ngày, 8 tổ
hợp need/buffer/priority, không chọn lại default. Aggregate buffer nằm trong
target như V0; path buffer cộng quantity margin như định nghĩa đã duyệt;
hai phép ghép không cùng phương pháp hiệu chỉnh. Xem conditional effects,
không quy kết một nguyên nhân từ tổng chênh lệch V0–V1.

## Thời gian và thông tin

Ngày k=0 là Origin; chỉ sales trước Origin được dùng tạo đặc trưng.
Model, residual và cấu hình phải có sẵn trước quyết định. Không dùng demand
thực tương lai trong planner. Nhận open PO trước nhu cầu ngày đó; received
đã nằm trong on_hand và không nhận lại. Overdue phải xử lý nhận/dời lịch.
H=L+R, bảo vệ k=0..H-1. Giữ toàn pipeline để báo cáo, không trừ đơn về sau H.

Mảng demand/receipts [T,N], scenarios [S,T,N], inventory/quantity [N].
Thứ tự pairs cố định; demand float, quantity nguyên; đơn vị sản phẩm/ngày,
tiền VND. Dự báo sales được coi như nhu cầu, chưa sửa censoring do hết hàng.

## Kernel và lượng cần

available[k]=end[k-1]+receipts[k]+quantity*1(k=L).
served=min(available,demand); lost=demand-served; end=available-served.
Không backlog. Kernel chung src.inventory dùng trong plan và simulation.

service_need=ceil(sum(lost_without_new_order[L:H])), với dung sai 1e-9.
Tương đương phần thiếu prefix lớn nhất sau ETA khi tồn tại ETA đã tính theo
lost sales. Đẳng thức áp dụng một đơn mới, một ETA, không hao hụt/hủy hàng.
Need là mục tiêu danh định, không phải nghiệm tối ưu kinh tế và không phải
tồn cuối kỳ. requested=min(need,capacity); capacity_gap=need-requested;
unfunded=unallocated=requested-quantity. Lý do riêng phân biệt capacity,
ngân sách, lợi ích không dương, heuristic legacy, fallback.

## Dự phòng

none: need=service_need. legacy_margin: need=service_need+ceil(z*sigma*sqrt(H));
quantity margin xấp xỉ chưa kiểm chứng, không phải target tồn cuối kỳ. Sigma
gốc gộp horizon/các cửa sổ 2016 từ model trước refit; không giả định IID đúng.

Residual: chỉ các đường sai số ngoài mẫu đã hoàn tất trước Origin.
Tái tính cả tồn trước ETA cho từng đường, không giữ tồn danh định tại ETA.
need=max(service_need,ceil(quantile_linear(service_need_s,alpha))).
safety_increment=need-service_need. Alpha định hướng lượng yêu cầu, không
cam kết coverage/fill rate; capacity/ngân sách/objective có thể cấp ít hơn.

Artifact Q1 dùng toàn đường residual tuyệt đối 30 ngày, không pooling hay
chuẩn hóa; chọn toàn bộ origin tuần đã khóa, không subsample, trọng số đều,
không phá phụ thuộc thời gian/cặp. Cộng residual vào forecast rồi clip âm 0
có thể thay bias; phải kiểm định trước triển khai. Seed 42 dự phòng, không
có sampling ngẫu nhiên trong cách hiện tại. Ngưỡng 12 đường không chồng lấn
là điều kiện sàng lọc định trước, không phải bảo đảm thống kê. Artifact hiện
chỉ có 2 đường không chồng lấn; V3 không được đánh giá/promote. Chẩn đoán
bias, RMSE và độ lệch chuẩn cộng dồn ở calibration_diagnostics.csv; pooled
q90 chỉ để chẩn đoán, không gọi là quantile riêng đáng tin cho 500 cặp.

## Định giá và phân bổ

J_j(q)=E_s[p_j*sum(lost_s[L:H])+h_j*sum(end_s[L:H])]+F*1(q>0).
p=unit_cost*shortage_rate (VND/unit), h=unit_cost*holding_rate (VND/unit/day).
Không b, lambda hay thưởng mặc định cho nhãn safety_increment. Giá trị của
đơn vị dự phòng đến từ tác động trên cùng kịch bản/trọng số. Phí được tính
một lần ngoài kỳ vọng; cash constraint gồm q*unit_cost+F*1(q>0).

Chấm block delta_J/delta_cash, cập nhật toàn ứng viên theo cash còn lại.
Xét floor/ceil điểm gãy tích lũy thiếu, 1 đơn vị, requested và biên affordable.
Tie: pair order rồi điểm gãy tăng dần. Chỉ cấp gain>1e-8. Không bắt buộc tiêu
hết tiền. Có thể bỏ lỡ tổ hợp vì phí mở dòng; vét cạn bài nhỏ đo gap, không
gọi heuristic tối ưu toàn cục. Không có doanh thu/giá trị thu hồi nên J không
phải lợi nhuận. Nghiệm tốt trong một kỳ theo forecast không đảm bảo tốt trong
mô phỏng nhiều kỳ với sai số và chi phí hẹp horizon.

Đường cost nhanh dùng đẳng thức chính xác cho một receipt tại L:
lost_total(q)=max(0,lost_total(0)-q) sau ETA;
end_k(q)=end_k(0)+max(0,q-cumulative_lost_through_k).
Kiểm thử đối chiếu trực tiếp project_path trên nhiều kịch bản; không giả định
mỗi đơn vị tác động riêng một ngày hoặc làm tròn thiếu từng ngày.

## Giải thích và tương thích

lost_reduction là chênh lệch BEFORE-AFTER của quantity thực trên forecast,
không phải mất bán thực đã ngăn được. Có cả first_shortage/end_inventory
before/after. Alert tổng Cao khi thiếu trước ETA hoặc còn thiếu sau ETA;
Thấp chỉ nghĩa không thiếu danh định trong kỳ, không bảo đảm rủi ro thực.
first_shortage là alias first_shortage_before trong H (khác phạm vi T của v2;
legacy_first_shortage giữ chẩn đoán v2 trên toàn T). info.projected_stock là
alias BEFORE trên T. latest_order là chẩn đoán v2, không phải cam kết deadline
đơn mới giải quyết được thiếu. rop/target/safety_stock,
avoidable_shortage cùng legacy_* giữ để chẩn đoán/đối chiếu, không điều khiển
need mới. avoidable_shortage cũ là thiếu tiềm năng sau ETA khi chưa có đơn.

Provenance lưu actual inventory, orders, forecast, sigma, catalog giá/capacity,
settings, metadata model và scenario nếu có. Replay dùng catalog đã lưu, không
giả tạo lịch sử. Model/data bất biến còn trong package, không chỉ có hash.
SQLite validates lại khi save/approve; chỉ approved tạo PO/ledger, transaction
rollback toàn bộ. Snapshot riêng từng ngày, không mở rộng sang ledger nhiều ngày.

## Đánh giá

Giao thức trong experiment_protocol.json và bản locked trong results_trajectory.
Chỉ chọn default allocation trên Q2 trong hai ứng viên V1/V2; V0 là đối chứng
nguyên trạng, không xóa khi thua/thắng. Sửa tính đúng need không đồng nghĩa
tăng hiệu quả thực nghiệm. Các bảng và báo cáo ghi riêng ablation/giới hạn.
Mô phỏng dùng cùng ngoại sinh, cấp budget mỗi review, không rollover.
App giữ cơ chế total budget/ledger snapshot. Tồn bình quân là tổng toàn chuỗi
bình quân theo ngày. Stockout SKU-days đếm ngày có lost>0. Pipeline cuối kỳ
chưa phục vụ nhưng đã chi tiền; không credit thu hồi hay nối dài trong protocol.

## Giới hạn bàn giao tài liệu

Report_G12.docx là bản v2 giữ nguyên để đối chiếu, không mô tả trajectory.
Báo cáo vòng đầu ở reports_trajectory/REPORT_TRAJECTORY.md; chỉnh lý 1.1 ở
reports_refinement/REPORT_REFINEMENT.md. DOCX mới đã tạo và kiểm tra cấu trúc,
nhưng renderer thất bại vì không tìm thấy LibreOffice soffice.exe trên PATH;
0 trang render và 0 trang kiểm tra trực quan. Marker và renderer thực tế có
trong skill documents; nhận định thiếu marker trước đây đã được sửa. File
Word mới mang nhãn UNRENDERED, không gọi hoàn tất và không dùng Word đang mở.
