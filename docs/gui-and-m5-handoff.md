# Bàn giao GUI và phân tích quyết định M5

Mốc xuất phát là main tại `2d13a28`. Trang Đề xuất nhập hàng là mẫu thử:
kết quả toàn chuỗi và cảnh báo ở đầu, bảng theo bộ lọc ở giữa, thao tác
ghi dữ liệu ở một khối riêng. Chốt mẫu trước khi mở rộng các trang khác.

## Phạm vi và điểm kiểm tra

| Worktree | Phạm vi | Bằng chứng trước khi ghép |
|---|---|---|
| DA_Nhom12_V3 | Nhánh tích hợp, QA trên mã ghép, cập nhật main | SHA hai đầu vào, log mới, ảnh Chromium, diff mã lõi |
| M5DSS-ui | app.py, CSS/asset giao diện và test UI | Ảnh các trang đổi, smoke qua DB tạm, commit theo nhóm |
| M5DSS-m5 | Phân tích kết quả 96 ca đã khóa, script và báo cáo | Ghép cặp đúng kịch bản, đối chiếu đầu vào và đầu ra |

- Chạy kiểm thử UI trên SQLite tạm. `run_qa.py` chặn Repository mở DB ngoài
  thư mục tạm. Đặt `DSS_QA_OUTPUT` và `DSS_BROWSER_OUTPUT` sang thư mục chạy
  riêng để bảo toàn log cũ.
- Mốc chốt GUI: lọc 10–50, tải CSV đang xem đúng 1 dòng và CSV toàn chuỗi
  đủ 500 cặp duy nhất với cùng mã phương án. Đổi cấu hình khóa hai nút xuất
  và nút duyệt của phương án cũ; tính lại khôi phục xuất CSV với cấu hình mới.
- Các trang triển khai theo thứ tự Tồn kho/Đơn chờ, Dự báo, Mô phỏng rồi
  Tổng quan/Phân tích bán hàng. Kiểm tra nhận hàng một lần và đổi lịch,
  nhãn dự báo theo mốc, kết quả mô phỏng cũ sau khi đổi tham số.
- Phân tích M5 chỉ đọc kết quả đã công bố. So cặp cùng cửa sổ và kịch bản,
  đối chiếu cấu hình chung và ghi rõ phạm vi của kết luận. Nếu thiếu bằng
  chứng theo SKU/kỳ đặt hàng thì ghi phần chưa xác định. Chi phí mô phỏng
  và dòng tiền mua phải được đọc riêng.
- Stage từng nhóm file. So diff của nhánh tích hợp với main để phát hiện
  thay đổi ngoài phạm vi, DB, dữ liệu M5 và đầu ra khối lượng lớn. Chỉ cửa
  sổ tích hợp fast-forward main và push sau khi QA trên mã ghép đạt.
  Nếu kiểm tra lỗi, giữ main tại mốc đã kiểm và sửa trên nhánh tích hợp.
