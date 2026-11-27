# Vì sao E dự báo tốt hơn nhưng B đáp ứng tốt hơn?

Nguồn là `results_m5_steps_4_6_v1/`. Đọc các bảng đã khóa từ thí nghiệm
hồi cứu trên 500 chuỗi. Báo cáo này dùng 96 ca đã chạy, không huấn luyện
hoặc chạy mô phỏng mới.

## So sánh đúng phạm vi

Ở tập test 30 ngày, trên 60.000 dự báo, E (LightGBM + giá/sự kiện) đạt
MAE 1,075013 và RMSE 2,300774; B (HGB120) đạt 1,081175 và 2,364951.
Mức giảm so với B khoảng 0,57% MAE và 2,71% RMSE. Các điểm này tính
trên 4 mốc dự báo. Fill rate đo lượng đáp ứng từ quỹ đạo tồn kho trong
các ca 90 ngày, qua nhiều kỳ review và với lịch giao, hạn mức, tồn đầu cố định.

| Chỉ tiêu, 16 ca DSS cùng cửa sổ/kịch bản | B | E | E trừ B |
|---|---:|---:|---:|
| Fill rate trung bình đều theo ca | 77,303% | 76,796% | −0,506 điểm % |
| Tổng lượng thiếu | 231.613 | 236.699 | +5.086 |
| Tổng operating cost giả định | 3.263.638.678 đ | 3.294.237.200 đ | +30.598.522 đ |
| Tổng cash outflow giả định | 12.502.768.000 đ | 12.401.244.000 đ | −101.524.000 đ |

Script đối chiếu đủ 96 khóa (cửa sổ, kịch bản, biến thể), cấu hình và nhu
cầu chung của DSS. So sánh theo cặp E–B cho thấy:

- **E có fill rate thấp hơn ở 13/16 ca.** Ba ca E cao hơn đều thuộc
  BudgetMinus30 (tháng 4, 7 và 10). Tháng 1 ở kịch bản đó vẫn thấp hơn.
- **Toàn bộ 5.086 đơn vị thiếu tăng thêm xuất hiện sau lần nhận đầu.**
  Tồn đầu giống nhau và lượng thiếu trước lần nhận đầu bằng nhau ở cả
  16 cặp. E đặt ít hơn 6.812 đơn vị qua cả lô, có tồn cuối thấp hơn ở
  cả 16 ca và còn nhiều hơn 1.939 đơn vị trên pipeline khi cộng các ca.
  Đây là bằng chứng về quỹ đạo thực hiện đơn, chưa quy được nguyên nhân
  cho từng SKU, đặc trưng giá hay riêng thuật toán.
- **Ngân sách không giải thích toàn bộ.** E dùng ít tiền mua và phí
  hơn 101,524 triệu đồng khi cộng toàn lô, trong khi hạn mức mỗi review
  giống nhau cho từng cặp. Tổng tiền chưa dùng không chỉ ra chính xác
  kỳ nào bị chặn ngân sách. Ba ca E thắng khi cắt ngân sách cho thấy
  quan hệ giữa dự báo và quyết định thay đổi theo kịch bản.
- Giữ cùng họ mô hình cũng thấy đánh đổi tương tự: D–B giảm
  0,453 điểm % fill rate và tăng thiếu 4.716 đơn vị; E–C giảm 0,460
  điểm % và tăng thiếu 4.751 đơn vị. Các đặc trưng bổ sung chưa cải
  thiện kết quả đặt hàng dưới chính sách đã khóa trong mẫu này.

**Diễn giải:** MAE/RMSE thưởng cho mức gần đúng theo đơn vị bán mỗi ngày;
fill rate phụ thuộc lượng còn có thể bán khi nhu cầu thực xảy ra. Sai số
nhỏ hơn ở những ngày hoặc mặt hàng vốn đủ tồn có thể cải thiện điểm dự
báo mà ít tác động đến hàng thiếu. Bảng gộp xác nhận E đặt ít hơn và mất
đáp ứng sau lần nhận đầu. Kiểm tra cơ chế cụ thể theo SKU và kỳ review
cần dự báo, lượng cấp và lịch nhận chi tiết của cả B và E; bảng công bố
hiện có chưa chứa các đầu vào đó. Kết quả này chưa dùng để đổi mặc định
hoặc hiệu chỉnh theo test 2015.

## Tái lập

```powershell
python analyze_m5_decisions.py
python -m unittest discover -s tests -p test_m5_decision_analysis.py -v
```

Script xuất 48 hàng chênh lệch B–D, C–E và B–E theo chiều ứng viên
trừ đối chứng: D−B, E−C, E−B. Mỗi so sánh có 16 ca. Tỷ lệ chênh lệch
được xuất dưới dạng điểm phần trăm; chi phí và dòng tiền tính bằng VND
giả định. Fixed vẫn có trong 96 ca nguồn, với quy tắc riêng đã khóa.
