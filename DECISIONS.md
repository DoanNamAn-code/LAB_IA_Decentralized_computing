# Quyết định 1 (11/11/2026)

* Hải Đăng bàn giao cho Nam An ESP32 và bộ cảm biến để Nam An thực hiện lấy dữ liệu thật từ \
môi trường thay cho dữ liệu mẫu tạo ngẫu nhiên.
* Tạo thêm thư mục document để các thành viên chia sẻ các nguồn tài liệu hữu ích hoặc các khái niệm \
  lý thuyết
* Hai thành viên tiếp tục thực hiện theo kế hoạch đã để ra
---
# Quyết định 2 (16/11/2026)

* Thay đổi từ sử dụng dữ liệu giả lập dể mô phỏng truyền tin từ server sang client sang \
  thu thập dữ liệu trực tiếp từ môi trường cụ thể sử dụng (Camera OV7670 + ESP32)
* Thay đổi từ truyền tin qua TCP thông thường sang truyền tin có sử dụng thêm giao thức HTTP
## Nhiệm vụ cụ thể sau quyết định:
* Nam An: Thu thập dữ liệu ảnh từ camera và xây dựng http client ở ESP32; Xây dựng một mô hình mẹ dự đoán dữ liệu ảnh trên server
* Hải Đăng: Xây dựng HTTP server tiếp nhận ảnh từ Nam An và dùng SQLite hoặc PostgreSQL lưu trữ thông tin và hiện thị bức ảnh đó lên màn hình \
            Sau đó sử dụng kỹ thuật sliding window viết các hàm phân tích ba số liệu là: Độ sáng,
            độ nét, thời gian gửi dữ liệu \
            Cuối cùng, tạo mẫu giả lập bằng Go hoặc Python để kiểm tra các hàm phân tích đó có đang vận hành chuẩn không. 
---
# Quyết định 3 (26/11/2026)

* Thay đổi từ truyền tin qua HTTP sang truyền tin qua MQTT (hoàn toàn)
## Nhiệm vụ cụ thể sau quyết định:
* Nam An: Xây dựng broker và web để hiển thị luồng ảnh; Xây dựng model để xử lý ngay tại biên; tích hợp thêm hai tính năng là \
          Wifi Provisioning và mDNS
          Tìm hiểu đê chuẩn bị xây dựng bridge từ MQTT sang HTTP bằng go
* Hải Đăng: Tiếp tục nhiệm vụ ở quyết định 2 
