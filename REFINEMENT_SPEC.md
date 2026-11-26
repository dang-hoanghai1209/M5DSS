# Vòng chỉnh lý trajectory 1 1

Không retune. Giữ policy quỹ đạo, allocation Cân đối (Q2 development giữa
V1/V2), safety none (quyết định thiết kế/ablation), HGB120_train2016_v2.
Không xem V1 thắng V2 là thắng V0. Baseline/original, kết quả results_trajectory,
Word lịch sử và ZIP trajectory-1 bất biến. DB test chỉ trong thư mục tạm.

Thêm metadata nhất quán và adapter quyết định chung; UI dùng cùng Settings
đầy đủ cho đề xuất và mô phỏng. Snapshot/ledger khác trạng thái mô phỏng và
ngân sách mỗi chu kỳ. Residual được dựng lại quanh forecast tại từng Origin,
kiểm tra artifact/model/pairs/thời điểm; thiếu thì fallback công khai.
Không hỗ trợ giao chậm không báo trước trong app; kịch bản lead10 biết trước.

Kết quả QA/chẩn đoán mới ở reports_refinement/results_supplementary; không
ghi đè evaluation cũ. Chẩn đoán post-evaluation: một cửa sổ Oct 1 2017, 30 ngày,
budget .7; nhân tố need aggregate/path, buffer none/legacy, priority pre/post.
Allocation Cân đối cố định, các ngoại sinh cố định. Aggregate buffer:
max(0,ceil(D_H+ceil(z*sigma*sqrt(H))-IP_H)); path buffer:
service_need+ceil(z*sigma*sqrt(H)). Không gọi hai phép ghép là cùng phương pháp
hiệu chỉnh. Chạy 8 tổ hợp để mô tả tương tác, không chọn lại mặc định.

Word mới chỉ được coi hoàn tất khi tạo, render và xem mọi trang theo workflow
khả dụng; không dùng file Word đang mở. Một gói cuối mới, bảo toàn gói cũ.
