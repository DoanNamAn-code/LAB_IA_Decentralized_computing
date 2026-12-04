# Edge–Cloud Collaborative AI Pipeline (ESP32 24/7 Surveillance Simulator)

Hệ thống mô phỏng toàn bộ vòng đời **Edge–Cloud Collaborative AI** dành cho camera giám sát chạy 24/7 trên phần cứng tài nguyên hạn chế (ESP32 không PSRAM + cảm biến OV7670). Kiến trúc kết hợp giao thức lai **MQTT + HTTP**, phễu lọc chống tràn 4 tầng và vòng lặp tự học khép kín **Hard-Error Mining $\rightarrow$ Distillation $\rightarrow$ OTA**.

---

## 1. Tổng quan kiến trúc & Thành phần

| Thành phần | File | Công nghệ / Thư viện | Vai trò chính |
| :--- | :--- | :--- | :--- |
| **Edge Node (ESP32 + OV7670 Sim)** | `esp32_simulator.py` | OpenCV, TFLite INT8 (`person_detect_int8.tflite`), `paho-mqtt`, `requests` | Đọc Webcam, chuẩn hóa ảnh xám OV7670 ($160 \times 120$), chạy phễu lọc tại biên, suy luận AI và nạp nóng (hot-reload) mô hình OTA. |
| **Custom MQTT Broker** | `mqtt_broker.py` | Python `asyncio` + `struct` (cổng `1883`) | Tự cài đặt giao thức nhị phân **MQTT v3.1.1** (`CONNECT`, `PUBLISH/PUBACK`, `SUBSCRIBE`, `PING`, `RETAIN`), không phụ thuộc Mosquitto/Docker. |
| **PC / SBC Server** | `server.py` | Flask (cổng `5000`), `paho-mqtt`, SQLite (`WAL`), `LargeModelTeacher` (HOG / MobileNetV2) | Hứng telemetry MQTT, giải mã & chấm chéo ảnh ca khó qua HTTP, lưu DB + `REPORT_YYYY-MM-DD.CSV`, chạy Distillation ngầm, phát lệnh OTA và tự dọn rác chống tràn. |
| **Web Dashboard** | `templates/dashboard.html` | HTML / CSS / Fetch API (poll mỗi `1.5s`) | Theo dõi trạng thái Online/Offline, phiên bản model, ảnh + nhãn mới nhất, 4 chỉ số KPI, bảng 20 sự kiện gần nhất, nút ép chụp, chạy Distill và tải CSV. |

### Vì sao tách riêng MQTT và HTTP?
* **MQTT (Control & Telemetry Plane):** Giữ một kết nối TCP duy nhất với header chỉ 2 byte cho các gói telemetry nhỏ (~150–200 byte) khi chạy 24/7 (tránh phân mảnh Heap trên ESP32), hỗ trợ phát hiện mất nguồn tức thì (`LWT`), đẩy lệnh OTA bất đồng bộ sau Distillation không cần Polling, và dễ mở rộng Pub/Sub sang nhiều camera/dịch vụ.
* **HTTP (Data Plane):** Chuyên chở dữ liệu nhị phân nặng (ảnh thô $160 \times 120$ nặng `19.200 byte` và file mô hình `.tflite` khi tải OTA), đồng thời hỗ trợ Request–Response đồng bộ để Edge nhận ngay nhãn cứu viện từ `Large Model`.

---

## 2. Cơ chế chống tràn Database & Ổ cứng 24/7

Hệ thống kết hợp **9 thuật toán** chia thành 2 tuyến phòng thủ (tại Edge và tại Server) để đảm bảo chạy giám sát liên tục nhiều tháng mà dung lượng `pipeline.db` lẫn thư mục ảnh luôn nằm trong ngưỡng cố định vài chục MB.

### 2.1. Nhóm thuật toán chặn dữ liệu thừa tại Edge (`esp32_simulator.py`)

Thay vì đẩy mọi khung hình lên Server rồi mới tìm cách xóa, Edge áp dụng 5 thuật toán lọc ngay từ nguồn:

1. **Downsampled Grid Frame Differencing (Phát hiện chuyển động trên lưới thu nhỏ $32 \times 24$):**
   Gộp trung bình từng ô $5 \times 5$ từ ảnh gốc $160 \times 120$ về lưới siêu nhỏ $32 \times 24$ (`768 byte` DRAM) để triệt tiêu nhiễu hạt cảm biến. Sau đó tính tỷ lệ diện tích thay đổi vượt ngưỡng sáng $\tau = 15$ so với KeyFrame gần nhất:
   $$\text{MotionRatio} = \frac{1}{32 \times 24} \sum_{x,y} \mathbb{I}\Big(|I_{\text{curr}}(x,y) - I_{\text{prev\_kf}}(x,y)| > 15\Big)$$
   Nếu $\text{MotionRatio} < 5\%$ và chưa tới chu kỳ nhịp tim (`Heartbeat = 30s`), khung hình tĩnh bị loại bỏ ngay trước khi gọi AI và trước khi gửi dữ liệu lên DB.

2. **State-Change Filtering + Heartbeat (Lọc đổi trạng thái):**
   Edge lưu nhãn gần nhất đã báo cáo (`last_reported_label`). Khi AI suy luận xong với độ tin cậy cao ($\text{conf} > 0.8$), hệ thống chỉ bắn MQTT nếu nhãn thay đổi (`person` $\leftrightarrow$ `non_person`) hoặc đã quá `30 giây` kể từ lần báo trước — tránh ghi hàng nghìn dòng trùng lặp khi một người ngồi yên làm việc nhiều giờ.

3. **Truncated Exponential Backoff (Lùi thời gian theo hàm mũ có chặn trên):**
   Trị lỗi vật thể mờ đứng yên gây $\text{conf} \le 0.8$ và spam ảnh HTTP liên tục (khi nhãn có thể nhảy bập bênh nên không dùng được State-Change Filtering). Khi gặp `low_conf`, Edge so sánh lưới $32 \times 24$ hiện tại với ảnh HTTP gần nhất (`last_http_grid`); nếu khung cảnh không đổi ($\text{MotionRatio} < 5\%$), cấp độ lùi tăng dần ($\text{level} \in [0..4]$) theo công thức:
   $$T_{\text{cooldown}} = \min\left(5 \times 2^{\text{level}},\; 60\right)\text{ giây} \quad (5\text{s} \rightarrow 10\text{s} \rightarrow 20\text{s} \rightarrow 40\text{s} \rightarrow 60\text{s})$$
   Ngay khi phát hiện chuyển động mới ($\text{MotionRatio} \ge 5\%$), $\text{level}$ lập tức reset về `0` (`5s`).

4. **Sliding Window Rate Limiter (Giới hạn tốc độ theo cửa sổ trượt):**
   Vá điểm mù của Backoff khi gặp nhiễu động liên tục (gió lay rèm, mưa, đèn nhấp nháy làm Backoff bị reset về `5s` liên tục). Dùng hàng đợi hai đầu (`collections.deque`) lưu mốc thời gian của các lần gọi HTTP trong `3.600 giây` gần nhất; trước mỗi lần gửi đều loại bỏ mốc cũ hơn 1 giờ. Nếu đạt trần cứng **`60 ảnh/giờ`**, hệ thống khóa kênh HTTP (`MQTT_THROTTLED`) để bảo vệ băng thông, tải `Large Model` và ổ cứng.

5. **Event Deduplication Flag (`sent_to_server`):**
   Mỗi khung hình ca khó đều bắn cả MQTT telemetry lẫn HTTP POST ảnh. Cờ `sent_to_server = True` báo cho hàm nhận MQTT trên Server bỏ qua không ghi DB, nhường cho nhánh HTTP ghi 1 dòng duy nhất đã hợp nhất đủ dữ liệu, loại bỏ hoàn toàn bản ghi trùng lặp.

---

### 2.2. Nhóm thuật toán khóa trần & thu gom rác trên Server (`server.py`)

Vì camera giám sát chạy 24/7 vô thời hạn, `server.py` áp đặt 4 cơ chế quản lý dung lượng cứng trực tiếp lên `pipeline.db`, file báo cáo và thư mục ảnh:

1. **Time-Based Retention Policy (Chính sách lưu trữ theo tuổi dữ liệu - TTL):**
   Tự động xóa các bản ghi có `timestamp` cũ hơn ngưỡng `DB_RETENTION_DAYS = 7` ngày để DB luôn chỉ giữ cửa sổ dữ liệu vận hành gần nhất.

2. **FIFO Hard-Cap Pruning (Cắt ngọn hàng đợi FIFO khóa trần dòng):**
   Kiểm tra tổng số dòng `COUNT(*)`; nếu vượt ngưỡng cứng `MAX_DB_ROWS = 50.000`, thuật toán tính phần dư $\Delta = \text{total} - 50.000$ và xóa đúng $\Delta$ bản ghi có `id` nhỏ nhất (`ORDER BY id ASC LIMIT ?`), giữ kích thước `pipeline.db` luôn nằm dưới ~10–15 MB.

3. **Priority-Protected Garbage Collection (Thu gom rác có bảo vệ mẫu ưu tiên):**
   Cả hai lệnh xóa TTL và FIFO ở trên đều kèm điều kiện lọc `WHERE need_distill = 0 OR distilled = 1`. Nhờ vậy, các mẫu đoán sai thật (`HARD_ERROR`) đang chờ huấn luyện lại (`need_distill = 1 AND distilled = 0`) được **miễn nhiễm khỏi việc bị xóa** cho tới khi luồng Distillation hoàn tất và cập nhật `distilled = 1`.

4. **Oldest-First Disk Quota & Daily Log Rotation (Giới hạn ảnh theo `mtime` & Xoay vòng CSV):**
   * Thư mục `storage/photos/` giới hạn tối đa **`1.000` ảnh**; khi vượt ngưỡng, thuật toán sắp xếp file theo thời gian sửa đổi (`os.path.getmtime`) và xóa các ảnh cũ nhất trước (bỏ qua danh sách `protected_photos` của các ca `HARD_ERROR`).
   * File báo cáo tự tách theo ngày (`REPORT_YYYY-MM-DD.CSV`) để tránh phình một file duy nhất, đồng thời tự xóa các file CSV cũ hơn **`30 ngày`**.

5. **Hybrid Cleanup Scheduling & SQLite WAL:**
   Việc dọn dẹp được kích hoạt theo cơ chế lai: chạy ngay sau mỗi `50` lần ghi (`write_counter % 50 == 0`) kết hợp luồng nền quét định kỳ mỗi `10 phút`, đi kèm chế độ `PRAGMA journal_mode=WAL` để thao tác xóa/ghi nền không làm treo truy vấn đọc của giao diện Web.

---

## 3. Phân biệt `need_distill` và `distilled`

| Thông số | Lưu ở đâu | Quy ước giá trị | Vai trò trong hệ thống |
| :--- | :--- | :--- | :--- |
| **`need_distill`** | `pipeline.db` & `REPORT.CSV` | **0:** Không cần chưng cất (mẫu `OK`).<br>**1:** Cần chưng cất (`HARD_ERROR` — Edge đoán lệch nhãn so với Large Model). | Phân loại mẫu lỗi thật để không chạy Distillation lãng phí cho các ca đoán đúng nhưng độ tự tin thấp. |
| **`distilled`** | Chỉ có trong `pipeline.db` | **0:** Chưa được đưa vào chạy Distillation.<br>**1:** Đã chạy Distillation xong và đã sinh ra bản mô hình mới. | Theo dõi tiến độ gom lô lỗi, tránh dùng lặp lại các lỗi cũ đã học cho các đợt Distillation sau. |

**Tổ hợp 2 cờ trong `pipeline.db` quyết định 3 trạng thái thực tế:**

| `need_distill` | `distilled` | Ý nghĩa trạng thái | Ảnh hưởng tới Dashboard & Chống tràn 24/7 |
| :---: | :---: | :--- | :--- |
| **0** | **0** | Mẫu bình thường (`OK`) | Không tính vào bộ đếm `x/5`; được phép xóa khi hết hạn `7 ngày` hoặc vượt trần `50.000` dòng. |
| **1** | **0** | **`HARD_ERROR` đang chờ học** | Được đếm vào ô **Hard Error chờ Distill (`x/5`)**; **khóa bảo vệ tuyệt đối** (không bị xóa cả dòng DB lẫn file ảnh). |
| **1** | **1** | **`HARD_ERROR` đã học xong** | Không còn tính vào bộ đếm `x/5`; mở khóa cho phép cơ chế dọn rác tự động xóa khi dữ liệu cũ đi. |

---

## 4. Chú thích các thông số trên `REPORT.CSV`

| Tên thông số | Kiểu / Đơn vị | Ý nghĩa & Quy ước giá trị |
| :--- | :--- | :--- |
| **`id`** | Số nguyên | Số thứ tự bản ghi tự tăng trong `pipeline.db` (`1, 2, 3...`). |
| **`timestamp`** | `YYYY-MM-DD HH:MM:SS` | Thời điểm Server ghi nhận sự kiện vào Database và xuất dòng CSV. |
| **`device_id`** | Chuỗi | Tên định danh của thiết bị Edge gửi dữ liệu (vd: `esp32_ov7670_sim`). |
| **`channel`** | Chuỗi (4 giá trị) | Nhãn cho biết luồng xử lý và kênh ghi nhận dữ liệu của sự kiện:<br>• **`MQTT_HIGH_CONF`:** $\text{conf} > 0.80$ (không trúng `5%` kiểm toán). Edge tự chốt tại chỗ, chỉ gửi JSON telemetry qua MQTT khi đổi nhãn hoặc tới nhịp Heartbeat `30s`.<br>• **`HTTP_LOW_CONF`:** $\text{conf} \le 0.80$ và qua được Tầng 3. Gửi trọn gói ảnh + thông số qua HTTP POST `/api/infer_hard` để Large Model cứu viện (gói MQTT cùng lúc mang cờ `sent_to_server = true` nên không ghi trùng DB).<br>• **`HTTP_5PCT_AUDIT`:** $\text{conf} > 0.80$ nhưng trúng `5%` kiểm toán ngẫu nhiên (và qua được Tầng 3). Gửi ảnh qua HTTP POST để Large Model chấm chéo phát hiện lỗi tự tin ảo.<br>• **`MQTT_THROTTLED`:** Đáng lẽ cần gửi ảnh HTTP ($\text{conf} \le 0.80$ hoặc trúng `5%` audit) nhưng bị Tầng 3 chặn do đang Cooldown/Backoff hoặc chạm trần `60 ảnh/giờ`. Bỏ gửi ảnh, chỉ báo JSON nhẹ qua MQTT. |
| **`edge_label`** | Chuỗi | Nhãn do mô hình TFLite INT8 trên Edge dự đoán (`person` hoặc `non_person`). |
| **`edge_conf`** | Số thực (`0.0–1.0`) | Độ tự tin của mô hình Edge đối với `edge_label` (vd: `0.912` = `91,2%`). |
| **`large_label`** | Chuỗi | Nhãn do Large Model trên Server chấm lại từ ảnh (`person` / `non_person` khi đi nhánh `HTTP_*`, hoặc `-` nếu không gọi Large Model). |
| **`large_conf`** | Số thực (`0.0–1.0`) | Độ tự tin của Large Model. Bằng **`0.0`** nếu không gửi ảnh lên Server. |
| **`final_label`** | Chuỗi | Nhãn đầu ra cuối cùng hệ thống chốt (`person` / `non_person`): lấy **`large_label`** nếu là `HTTP_LOW_CONF`, lấy **`edge_label`** ở 3 ca còn lại. |
| **`match_edge`** | Cờ (`0` / `1`) | Kết quả đối chiếu giữa Edge và Large Model:<br>• **0:** Edge đoán sai (`edge_label != large_label`).<br>• **1:** Edge đoán khớp (`edge_label == large_label`), hoặc mặc định `1` khi không gọi Large Model. |
| **`need_distill`** | Cờ (`0` / `1`) | Cờ đánh dấu mẫu lỗi phục vụ Distillation:<br>• **0:** Không cần chưng cất (mẫu `OK`).<br>• **1:** Mẫu đoán sai thật (`HARD_ERROR`, tương ứng `match_edge = 0`). |
| **`time_solving_ms`** | Số thực (`ms`) | Thời gian tiền xử lý + suy luận mô hình TFLite INT8 tại Edge. |
| **`time_transfer_ms`** | Số thực (`ms`) | Độ trễ truyền mạng từ lúc Edge bấm gửi (`sent_ts_ms`) tới lúc Server nhận được (đo theo kênh ghi DB tương ứng: MQTT hoặc HTTP). |
| **`photo_bright`** | Số thực (`0–255`) | Độ sáng trung bình của ảnh xám $160 \times 120$ (`0`: tối đen, `255`: trắng xóa). |
| **`photo_sharpness`** | Số thực ($\ge 0$) | Độ sắc nét của ảnh theo phương sai bộ lọc Laplacian (giá trị càng nhỏ ảnh càng mờ/out-net). |
| **`photo_file`** | Chuỗi | Tên file `.jpg` lưu trong `storage/photos/` (chỉ có ở `HTTP_LOW_CONF` và `HTTP_5PCT_AUDIT`; để **trống** ở 2 ca `MQTT_*`). |
| **`model_version`** | Số nguyên | Phiên bản mô hình `.tflite` Edge đang chạy lúc ghi nhận sự kiện (`1, 2, 3...`). |

### Tóm tắt nhanh 4 giá trị của cột `channel`

| Giá trị `channel` | Có lưu ảnh? | Có gọi Large Model? | Output cuối (`final_label`) | Có thể sinh `HARD_ERROR`? |
| :--- | :---: | :---: | :--- | :---: |
| **`MQTT_HIGH_CONF`** | Không | Không | `edge_label` | Không |
| **`HTTP_LOW_CONF`** | **Có** | **Có** | **`large_label`** | **Có** (nếu `edge_label != large_label`) |
| **`HTTP_5PCT_AUDIT`** | **Có** | **Có** | `edge_label` | **Có** (nếu `edge_label != large_label`) |
| **`MQTT_THROTTLED`** | Không | Không | `edge_label` | Không |

---

## 5. Chú thích các MQTT Topic

| Topic | Chiều truyền | QoS / Retain | Ý nghĩa & Nội dung gói tin |
| :--- | :--- | :---: | :--- |
| **`esp32/cam/telemetry`** | Edge $\rightarrow$ Server | `QoS 0` / Không Retain | **Kênh báo cáo số liệu vận hành.** Edge gửi JSON gồm `device_id`, `label`, `conf`, `time_solving_ms`, `sent_ts_ms`, `photo_bright`, `photo_sharpness`, `model_version`, `sent_to_server`, `channel_hint`, `trigger`.<br>• Nếu `sent_to_server = false`: Server ghi ngay 1 dòng vào DB với nhãn `channel` là `MQTT_HIGH_CONF` hoặc `MQTT_THROTTLED`.<br>• Nếu `sent_to_server = true`: Server bỏ qua không ghi DB ở nhánh MQTT, nhường nhánh HTTP `/api/infer_hard` ghi 1 dòng đầy đủ duy nhất. |
| **`esp32/cam/status`** | Edge $\rightarrow$ Server | `QoS 0` / **Retain** | **Kênh trạng thái sống/chết của thiết bị.** Gửi `"ONLINE"` khi kết nối và `"OFFLINE"` khi tắt chương trình (hoặc tự phát qua LWT khi mất nguồn trên ESP32 thật). |
| **`esp32/cam/cmd`** | Server $\rightarrow$ Edge | `QoS 0` / Không Retain | **Kênh điều khiển từ xa.** Server gửi chuỗi `"CAPTURE"` khi bấm nút trên Web để ép Edge chụp và xử lý ngay 1 khung hình (bỏ qua phễu lọc Tầng 1–3). |
| **`esp32/cam/ota`** | Server $\rightarrow$ Edge | `QoS 1` / *(Bật Retain khi chạy thật)* | **Kênh đẩy thông báo cập nhật mô hình.** Sau khi Distillation tạo xong `person_detect_v{N}.tflite`, Server gửi JSON gồm `model_version`, `filename`, `url`, `sha256`, `size_bytes` để Edge tự mở HTTP GET tải file và hot-reload mô hình. |

---

## 6. Hướng dẫn khởi chạy mô phỏng

Mở 3 cửa sổ Terminal riêng biệt trong thư mục `simulate_all_pipeline/` và chạy theo đúng thứ tự:

```bash
# Terminal 1: Khởi chạy Mini MQTT v3.1.1 Broker (cổng 1883)
python mqtt_broker.py

# Terminal 2: Khởi chạy Flask HTTP Server + MQTT Client + SQLite + Web Dashboard (cổng 5000)
python server.py

# Terminal 3: Khởi chạy giả lập ESP32 Camera 24/7
python esp32_simulator.py
```

* **Truy cập Dashboard:** `http://127.0.0.1:5000`
* **Phím tắt trên cửa sổ Webcam (`esp32_simulator.py`):**
  * `M`: Bật / Tắt chế độ giám sát tự động 24/7
  * `Space`: Ép chụp 1 khung hình ngay lập tức (bỏ qua bộ lọc chuyển động & cooldown)
  * `Q`: Thoát an toàn (gửi trạng thái `OFFLINE` lên Broker)