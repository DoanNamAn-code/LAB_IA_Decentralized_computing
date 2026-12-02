# MQTT_FastAPI

## 1. Giới thiệu

Dự án mô phỏng hệ thống nhận tin nhắn qua MQTT, lưu dữ liệu vào SQLite và cung cấp API để xem dữ liệu đã lưu.

```text
Publisher → MQTT Broker → Backend → SQLite
                                ↑
                         FastAPI API
                                ↑
                            Browser
```

- **Publisher:** gửi tin nhắn đến Broker.
- **Broker:** trung gian chuyển tiếp tin nhắn MQTT.
- **Backend:** nhận tin nhắn, lưu vào SQLite và cung cấp API.
- **SQLite:** lưu topic, nội dung và thời gian nhận tin nhắn.
- **FastAPI:** cung cấp API để truy vấn dữ liệu.

Backend đã có MQTT Subscriber bên trong, nên không cần file `subscriber.py` riêng. PostgreSQL chưa được tích hợp.

## 2. Cấu trúc thư mục

```text
MQTT_FastAPI/
├── BACKEND/
│   ├── main.py
│   ├── messages.db
│   └── requirements.txt
├── BROKER/
│   └── broker.py
├── PUBLISHER/
│   └── publisher.py
├── README.md
└── requirements.txt
```

| File | Chức năng |
|---|---|
| `BROKER/broker.py` | Khởi chạy MQTT Broker bằng `amqtt`. |
| `PUBLISHER/publisher.py` | Gửi tin nhắn đến topic `chat/message`. |
| `BACKEND/main.py` | Nhận MQTT, lưu SQLite và cung cấp API FastAPI. |
| `BACKEND/messages.db` | Cơ sở dữ liệu được tạo khi Backend chạy. |
| `BACKEND/requirements.txt` | Các thư viện cần cho Backend. |

## 3. Khái niệm chính

- **MQTT:** giao thức truyền tin theo mô hình Publisher/Subscriber.
- **Topic:** tên kênh nhận tin, trong dự án là `chat/message`.
- **Payload:** nội dung tin nhắn được gửi.
- **Broker:** nhận tin từ Publisher và chuyển đến client đã đăng ký topic.
- **Backend/API:** xử lý dữ liệu và cho phép ứng dụng khác truy vấn dữ liệu qua HTTP.
- **SQLite:** cơ sở dữ liệu dạng file, lưu tại `BACKEND/messages.db`.

## 4. Cài đặt và chạy trên Windows

Mở thư mục dự án trong VS Code. Tạo terminal bằng **Terminal → New Terminal** và đảm bảo terminal đang ở thư mục gốc `MQTT_FastAPI`.

Cài thư viện:

```powershell
python -m pip install -r .\BACKEND\requirements.txt
python -m pip install amqtt
```

Mở **3 terminal** riêng trong VS Code và chạy lần lượt:

**Terminal 1 — MQTT Broker**

```powershell
python .\BROKER\broker.py
```

**Terminal 2 — Backend**

```powershell
python -m uvicorn BACKEND.main:app --reload
```

**Terminal 3 — Publisher**

```powershell
python .\PUBLISHER\publisher.py
```

Nhập nội dung tin nhắn vào Publisher. Backend sẽ nhận và lưu tin nhắn vào SQLite.

## 5. Xem dữ liệu qua trình duyệt

Mở trang tài liệu API:

```text
http://127.0.0.1:8000/docs
```

Các endpoint chính:

| Endpoint | Chức năng |
|---|---|
| `GET /` | Kiểm tra API đang hoạt động. |
| `GET /messages` | Lấy danh sách tin nhắn đã lưu. |
| `GET /messages/latest` | Lấy tin nhắn mới nhất. |

Có thể xem trực tiếp danh sách tin nhắn tại:

```text
http://127.0.0.1:8000/messages
```

## 6. Luồng hoạt động

1. Publisher gửi tin nhắn đến Broker qua topic `chat/message`.
2. Broker chuyển tiếp tin nhắn đến Backend.
3. Backend lưu topic, payload và thời gian nhận vào SQLite.
4. FastAPI đọc dữ liệu từ SQLite và trả về khi có yêu cầu API.

**Lưu ý:** Broker và Backend phải đang chạy trước khi gửi tin nhắn. Nếu chạy Uvicorn từ thư mục gốc dự án, dùng `BACKEND.main:app` trong lệnh khởi động.